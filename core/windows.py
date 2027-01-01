"""Calls to Windows: copy and drag files, show them in Explorer, and only one open window."""
import ctypes
import struct
import subprocess
import time
import uuid
from ctypes import HRESULT, POINTER, WINFUNCTYPE, byref, c_void_p, wintypes
from pathlib import Path, PurePath

CF_HDROP = 15  # a list of files, the same as Explorer uses
GMEM_MOVEABLE = 2
DROP_HEADER = struct.Struct("<IiiII")
CLIPBOARD_ATTEMPTS = 10
CLIPBOARD_RETRY_SECONDS = 0.02

DROPEFFECT_COPY = 1

DATA_OBJECT = "0000010e-0000-0000-c000-000000000046"
AS_DATA_OBJECT = "b8c0bd9f-ed24-455c-83e6-d5390c4fe8c4"

RELEASE = WINFUNCTYPE(wintypes.ULONG)(2, "Release")
BIND_TO_HANDLER = WINFUNCTYPE(HRESULT, c_void_p, c_void_p, c_void_p, POINTER(c_void_p))(3, "BindToHandler")

ERROR_ALREADY_EXISTS = 183
GW_ENABLEDPOPUP = 6
SW_RESTORE = 9
MOUSEEVENTF_MOVE = 1
WINDOW_CLASS = "TkTopLevel"  # an Explorer window can have the same title

_names: dict[str, int] = {}  # the open mutex of each name that this program has


def file_list(*paths: Path) -> bytes:
    header = DROP_HEADER.pack(DROP_HEADER.size, 0, 0, 0, 1)  # where the paths start, no drop position, paths in Unicode
    ended = "".join(f"{path.absolute()}\0" for path in paths)
    return header + f"{ended}\0".encode("utf-16-le")


def copy_files(paths: list[Path], window: int) -> None:
    """Copies the files themselves, so that they can be pasted into Explorer, Discord or a mail."""
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    user32 = ctypes.WinDLL("user32", use_last_error=True)
    kernel32.GlobalAlloc.argtypes = wintypes.UINT, ctypes.c_size_t
    kernel32.GlobalAlloc.restype = wintypes.HGLOBAL
    kernel32.GlobalLock.argtypes = kernel32.GlobalUnlock.argtypes = kernel32.GlobalFree.argtypes = (wintypes.HGLOBAL,)
    kernel32.GlobalLock.restype = wintypes.LPVOID
    user32.OpenClipboard.argtypes = (wintypes.HWND,)
    user32.SetClipboardData.argtypes = wintypes.UINT, wintypes.HANDLE
    user32.SetClipboardData.restype = wintypes.HANDLE

    data = file_list(*paths)
    memory = kernel32.GlobalAlloc(GMEM_MOVEABLE, len(data))
    if not memory:
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        ctypes.memmove(kernel32.GlobalLock(memory), data, len(data))
        kernel32.GlobalUnlock(memory)
        _open(user32, window)
        try:
            if not user32.EmptyClipboard() or not user32.SetClipboardData(CF_HDROP, memory):
                raise ctypes.WinError(ctypes.get_last_error())
            memory = None  # now it belongs to Windows
        finally:
            user32.CloseClipboard()
    finally:
        if memory:
            kernel32.GlobalFree(memory)


def _open(user32: ctypes.WinDLL, window: int) -> None:
    """Only one program can use the clipboard at a time, usually just for a moment."""
    for attempt in range(CLIPBOARD_ATTEMPTS):
        if attempt:
            time.sleep(CLIPBOARD_RETRY_SECONDS)
        if user32.OpenClipboard(window):
            return
    raise ctypes.WinError(ctypes.get_last_error())


def drag_files(paths: list[Path], window: int) -> None:
    """Lets the user drop the files somewhere and returns after that. They can only be copied, never moved.

    The window stands still during that time: Tk runs nothing else until the handler that called this is done.
    """
    ole32, shell32 = ctypes.OleDLL("ole32"), ctypes.OleDLL("shell32")
    ole32.CoTaskMemFree.argtypes, ole32.CoTaskMemFree.restype = (c_void_p,), None
    shell32.SHParseDisplayName.argtypes = (
        wintypes.LPCWSTR, c_void_p, POINTER(c_void_p), wintypes.DWORD, POINTER(wintypes.DWORD))
    shell32.SHCreateShellItemArrayFromIDLists.argtypes = wintypes.UINT, POINTER(c_void_p), POINTER(c_void_p)
    ids = (c_void_p * len(paths))()  # the files can be in different folders, so each needs its full ID list
    items, data, effect = c_void_p(), c_void_p(), wintypes.DWORD()
    ole32.OleInitialize(None)
    try:
        for index, path in enumerate(paths):
            found = c_void_p()
            shell32.SHParseDisplayName(str(path.absolute()), None, byref(found), 0, None)
            ids[index] = found
        shell32.SHCreateShellItemArrayFromIDLists(len(paths), ids, byref(items))
        BIND_TO_HANDLER(items, None, _guid(AS_DATA_OBJECT), _guid(DATA_OBJECT), byref(data))
        _do_drag_drop(window, data, None, DROPEFFECT_COPY, byref(effect))
    finally:
        for created in (data, items):
            if created:
                RELEASE(created)
        for id_list in ids:
            ole32.CoTaskMemFree(id_list)  # does nothing for the empty ones
        ole32.OleUninitialize()


def _do_drag_drop(*arguments) -> None:
    shell32 = ctypes.OleDLL("shell32")
    shell32.SHDoDragDrop.argtypes = wintypes.HWND, c_void_p, c_void_p, wintypes.DWORD, POINTER(wintypes.DWORD)
    shell32.SHDoDragDrop(*arguments)


def _guid(text: str) -> ctypes.Array:
    return ctypes.create_string_buffer(uuid.UUID(text).bytes_le, 16)


def explorer_command(path: PurePath) -> str:
    return f'explorer /select,"{path}"'


def show_in_explorer(path: PurePath) -> None:
    subprocess.Popen(explorer_command(path))


def claim(name: str) -> bool:
    """False if another running program has the name. Windows frees it when that program ends, even after a crash."""
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.CreateMutexW.restype = ctypes.c_void_p
    kernel32.CloseHandle.argtypes = [ctypes.c_void_p]
    mutex = kernel32.CreateMutexW(None, False, name)  # the name is only taken while the mutex is open
    if ctypes.get_last_error() == ERROR_ALREADY_EXISTS:
        kernel32.CloseHandle(mutex)
        return False
    _names[name] = mutex
    return True


def release(name: str) -> None:
    """For a program that is started while this one is still closing."""
    if name in _names:
        ctypes.windll.kernel32.CloseHandle(ctypes.c_void_p(_names.pop(name)))


def show_window(title: str) -> None:
    user32 = ctypes.windll.user32
    window = user32.FindWindowW(WINDOW_CLASS, title)
    if user32.IsIconic(window):
        user32.ShowWindow(window, SW_RESTORE)
    # An open dialog blocks the window behind it. It is hidden while minimized, so this comes after restoring.
    front = user32.GetWindow(window, GW_ENABLEDPOPUP) or window
    if not user32.IsWindowVisible(front):
        return  # still starting, it appears on its own
    # Windows only lets the program with the latest input change the front window. This moves the mouse by nothing.
    user32.mouse_event(MOUSEEVENTF_MOVE, 0, 0, 0, 0)
    user32.SetForegroundWindow(front)
