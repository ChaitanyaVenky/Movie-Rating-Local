import os
import subprocess
import sys

def pick_folder() -> str | None:
    """Native Windows folder dialog, shown in-process on top of the app window.

    Uses SHBrowseForFolder through ctypes (no subprocess), so it behaves identically from source
    and from the packaged .exe, and the dialog is owned by the foreground window so it can't hide.
    """
    import ctypes
    from ctypes import wintypes

    BIF_RETURNONLYFSDIRS, BIF_NEWDIALOGSTYLE = 0x1, 0x40

    class BROWSEINFOW(ctypes.Structure):
        _fields_ = [
            ("hwndOwner", wintypes.HWND), ("pidlRoot", ctypes.c_void_p),
            ("pszDisplayName", wintypes.LPWSTR), ("lpszTitle", wintypes.LPCWSTR),
            ("ulFlags", wintypes.UINT), ("lpfn", ctypes.c_void_p),
            ("lParam", wintypes.LPARAM), ("iImage", ctypes.c_int),
        ]

    ole32, shell32, user32 = ctypes.windll.ole32, ctypes.windll.shell32, ctypes.windll.user32
    shell32.SHBrowseForFolderW.restype = ctypes.c_void_p
    shell32.SHBrowseForFolderW.argtypes = [ctypes.POINTER(BROWSEINFOW)]
    shell32.SHGetPathFromIDListW.argtypes = [ctypes.c_void_p, wintypes.LPWSTR]
    ole32.CoTaskMemFree.argtypes = [ctypes.c_void_p]
    user32.GetForegroundWindow.restype = wintypes.HWND

    ole32.CoInitialize(None)  # this runs on a worker thread; the dialog needs COM
    try:
        info = BROWSEINFOW()
        info.hwndOwner = user32.GetForegroundWindow()
        info.pszDisplayName = ctypes.cast(ctypes.create_unicode_buffer(260), wintypes.LPWSTR)
        info.lpszTitle = "Select your movies folder"
        info.ulFlags = BIF_RETURNONLYFSDIRS | BIF_NEWDIALOGSTYLE
        pidl = shell32.SHBrowseForFolderW(ctypes.byref(info))
        if not pidl:
            return None
        try:
            buf = ctypes.create_unicode_buffer(260)
            if shell32.SHGetPathFromIDListW(pidl, buf):
                return os.path.normpath(buf.value)
            return None
        finally:
            ole32.CoTaskMemFree(pidl)
    except Exception:
        return None
    finally:
        ole32.CoUninitialize()

def open_folder_in_explorer(file_path: str) -> str | None:
    """Reveal the movie in Windows Explorer. Returns an error message, or None on success."""
    target = os.path.normpath(file_path or "")
    try:
        if os.path.isfile(target):
            # Explorer needs "/select,<path>" as ONE argument, otherwise it just opens Documents.
            subprocess.Popen(f'explorer /select,"{target}"')
            return None
        folder = os.path.dirname(target)
        if folder and os.path.isdir(folder):
            os.startfile(folder)
            return None
    except OSError as exc:
        return f"Could not open Explorer: {exc}"
    return "This file is no longer on disk. Rescan your library to refresh it."