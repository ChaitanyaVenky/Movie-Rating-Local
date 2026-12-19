import os
import subprocess
import sys

# Native Windows folder dialog via PowerShell: works from source and from the packaged .exe
# (where sys.executable is the app itself, so spawning "python -c" would relaunch CineVault).
_PICKER_PS = (
    "Add-Type -AssemblyName System.Windows.Forms;"
    "$o = New-Object System.Windows.Forms.Form -Property @{TopMost=$true};"
    "$f = New-Object System.Windows.Forms.FolderBrowserDialog;"
    "$f.Description = 'Select your movies folder'; $f.ShowNewFolderButton = $false;"
    "if ($f.ShowDialog($o) -eq 'OK') { [Console]::Out.Write($f.SelectedPath) }"
)


def pick_folder() -> str | None:
    """Open the native Windows folder dialog; returns the normalized path or None."""
    try:
        result = subprocess.run(
            ["powershell", "-NoProfile", "-STA", "-WindowStyle", "Hidden", "-Command", _PICKER_PS],
            capture_output=True,
            text=True,
            timeout=300,
            creationflags=subprocess.CREATE_NO_WINDOW,
        )
        picked = result.stdout.strip()
        return os.path.normpath(picked) if picked else None
    except Exception:
        return None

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