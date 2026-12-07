import os
import subprocess
import sys

# Runs in its own process: a tkinter mainloop must never touch the Streamlit
# worker thread, and -topmost keeps the dialog above the browser window.
_FOLDER_PICKER_SCRIPT = r"""
import tkinter as tk
from tkinter import filedialog

root = tk.Tk()
root.withdraw()
root.attributes("-topmost", True)
root.update()
folder = filedialog.askdirectory(title="Select your movies folder", parent=root, mustexist=True)
root.destroy()
print(folder)
"""


def pick_folder() -> str | None:
    """Open the native Windows folder dialog; returns the normalized path or None."""
    try:
        result = subprocess.run(
            [sys.executable, "-c", _FOLDER_PICKER_SCRIPT],
            capture_output=True,
            text=True,
            timeout=60,
            creationflags=subprocess.CREATE_NO_WINDOW,
        )
        picked = result.stdout.strip()
        return os.path.normpath(picked) if picked else None
    except Exception:
        return None


def open_folder_in_explorer(file_path: str) -> None:
    """Open Windows Explorer with the movie file highlighted."""
    target = os.path.normpath(file_path)
    if os.path.exists(target):
        subprocess.Popen(["explorer", "/select,", target])
    elif os.path.isdir(os.path.dirname(target)):
        subprocess.Popen(["explorer", os.path.dirname(target)])


def copy_to_clipboard(text: str) -> bool:
    try:
        subprocess.run("clip", input=str(text).encode(), check=False)
        return True
    except Exception:
        return False
