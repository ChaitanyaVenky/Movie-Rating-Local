import os
import subprocess
import ctypes
from ctypes import wintypes


def _modern_pick_folder() -> str | None:
    """Open the modern Windows Vista/10/11 IFileOpenDialog folder picker via ctypes COM.

    Shows the real File Explorer dialog (Quick Access, address bar, drives, search,
    path paste) directly on top of the active window with zero subprocess overhead.
    """
    ole32 = ctypes.windll.ole32
    user32 = ctypes.windll.user32

    class GUID(ctypes.Structure):
        _fields_ = [
            ("Data1", wintypes.DWORD),
            ("Data2", wintypes.WORD),
            ("Data3", wintypes.WORD),
            ("Data4", ctypes.c_ubyte * 8),
        ]

        @classmethod
        def from_str(cls, text: str) -> "GUID":
            import uuid
            u = uuid.UUID(text)
            g = cls()
            ole32.CLSIDFromString(ctypes.c_wchar_p(f"{{{str(u).upper()}}}"), ctypes.byref(g))
            return g

    CLSID_FileOpenDialog = GUID.from_str("DC1C5A9C-E88A-4DDE-A5A1-60F82A20AEF7")
    IID_IFileOpenDialog = GUID.from_str("D57C7288-D4AD-4768-BE02-9D969532D960")

    CLSCTX_INPROC_SERVER = 0x1
    FOS_PICKFOLDERS = 0x00000020
    FOS_FORCEFILESYSTEM = 0x00000040
    FOS_PATHMUSTEXIST = 0x00000800
    SIGDN_FILESYSPATH = 0x80058000
    COINIT_APARTMENTTHREADED = 0x2

    user32.GetForegroundWindow.restype = wintypes.HWND
    ole32.CoTaskMemFree.argtypes = [ctypes.c_void_p]

    hr = ole32.CoInitializeEx(None, COINIT_APARTMENTTHREADED)
    should_uninit = hr in (0, 1)  # S_OK or S_FALSE
    dialog = ctypes.c_void_p()
    item = ctypes.c_void_p()
    try:
        hr = ole32.CoCreateInstance(
            ctypes.byref(CLSID_FileOpenDialog),
            None,
            CLSCTX_INPROC_SERVER,
            ctypes.byref(IID_IFileOpenDialog),
            ctypes.byref(dialog),
        )
        if hr != 0 or not dialog.value:
            return None

        vtbl = ctypes.cast(
            ctypes.cast(dialog, ctypes.POINTER(ctypes.c_void_p))[0],
            ctypes.POINTER(ctypes.c_void_p),
        )

        def _method(idx, restype, *argtypes):
            return ctypes.WINFUNCTYPE(restype, ctypes.c_void_p, *argtypes)(vtbl[idx])

        # IUnknown::Release = 2
        # IModalWindow::Show = 3
        # IFileDialog::SetOptions = 9, GetOptions = 10, SetTitle = 17, GetResult = 20
        GetOptions = _method(10, ctypes.HRESULT, ctypes.POINTER(wintypes.DWORD))
        SetOptions = _method(9, ctypes.HRESULT, wintypes.DWORD)
        SetTitle = _method(17, ctypes.HRESULT, wintypes.LPCWSTR)
        Show = _method(3, ctypes.HRESULT, wintypes.HWND)
        GetResult = _method(20, ctypes.HRESULT, ctypes.POINTER(ctypes.c_void_p))
        Release = _method(2, wintypes.ULONG)

        try:
            opts = wintypes.DWORD(0)
            GetOptions(dialog, ctypes.byref(opts))
            SetOptions(dialog, opts.value | FOS_PICKFOLDERS | FOS_FORCEFILESYSTEM | FOS_PATHMUSTEXIST)
            SetTitle(dialog, "Select your movies folder")
            hwnd = user32.GetForegroundWindow()
            hr = Show(dialog, hwnd)
            if hr != 0:
                return None
            hr = GetResult(dialog, ctypes.byref(item))
            if hr != 0 or not item.value:
                return None

            item_vtbl = ctypes.cast(
                ctypes.cast(item, ctypes.POINTER(ctypes.c_void_p))[0],
                ctypes.POINTER(ctypes.c_void_p),
            )
            GetDisplayName = ctypes.WINFUNCTYPE(
                ctypes.HRESULT, ctypes.c_void_p, ctypes.c_ulong, ctypes.POINTER(ctypes.c_void_p)
            )(item_vtbl[5])
            ItemRelease = ctypes.WINFUNCTYPE(wintypes.ULONG, ctypes.c_void_p)(item_vtbl[2])
            try:
                path_ptr = ctypes.c_void_p()
                hr = GetDisplayName(item, SIGDN_FILESYSPATH, ctypes.byref(path_ptr))
                if hr == 0 and path_ptr.value:
                    try:
                        return os.path.normpath(ctypes.wstring_at(path_ptr.value))
                    finally:
                        ole32.CoTaskMemFree(path_ptr)
                return None
            finally:
                ItemRelease(item)
        finally:
            Release(dialog)
    except Exception:
        return None
    finally:
        if should_uninit:
            ole32.CoUninitialize()


def pick_folder() -> str | None:
    """Open the modern Windows Explorer folder picker; returns normalized path or None."""
    return _modern_pick_folder()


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


def copy_to_clipboard(text: str) -> bool:
    try:
        subprocess.run("clip", input=str(text).encode(), check=False)
        return True
    except Exception:
        return False
