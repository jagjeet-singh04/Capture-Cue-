import os
import shutil
import time
import subprocess
import stat
import PyInstaller.__main__

APP_NAME = os.getenv("APP_NAME", "InterviewHelper")

def _onerror(func, path, exc_info):
    """Error handler for shutil.rmtree to handle read-only files on Windows."""
    try:
        os.chmod(path, stat.S_IWRITE)
        func(path)
    except Exception:
        pass

def _try_kill_running_exe_names(base_name: str, max_suffix: int = 10):
    """Attempt to terminate running executables by common names (base and -N variants)."""
    names = [f"{base_name}.exe"] + [f"{base_name}-{i}.exe" for i in range(2, max_suffix + 1)]
    for n in names:
        try:
            subprocess.run([
                "taskkill", "/IM", n, "/F"
            ], check=False, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        except Exception:
            pass

def _rmdir_force(path, retries=3, delay=0.8):
    """Remove a directory tree with retries, trying to kill running EXE if locked."""
    if not os.path.exists(path):
        return
    for i in range(retries):
        try:
            shutil.rmtree(path, onerror=_onerror)
            return
        except PermissionError:
            _try_kill_running_exe_names(APP_NAME)
            time.sleep(delay)
        except Exception:
            time.sleep(delay)
    # Last attempt
    shutil.rmtree(path, onerror=_onerror)

# Clean previous builds (robustly on Windows when file is in use)
_rmdir_force('dist')
_rmdir_force('build')

# PyInstaller arguments
args = [
    'main.py',
    f'--name={APP_NAME}',
    '--onefile',
    '--windowed',
    '--icon=icon.ico',
    '--add-data=assets;assets',
    '--hidden-import=google.generativeai',
    '--hidden-import=PIL',
    '--hidden-import=pynput',
    '--hidden-import=PyQt5',
    '--hidden-import=speech_recognition',
    '--hidden-import=pydub',
    '--hidden-import=pyaudio',
    '--hidden-import=numpy',
    '--collect-submodules=numpy',
    '--collect-data=numpy',
    '--collect-binaries=numpy',
    '--clean',
    '--noconfirm',
]

print("Building executable...")

# Preemptively ensure no running EXE before build (base and -N variants)
_try_kill_running_exe_names(APP_NAME)

def _safe_run_pyinstaller(max_retries=1, wait=1.5):
    for attempt in range(max_retries + 1):
        try:
            PyInstaller.__main__.run(args)
            return True
        except PermissionError:
            if attempt < max_retries:
                print("PermissionError while writing EXE. Retrying after terminating running processes...")
                _try_kill_running_exe_names(APP_NAME)
                time.sleep(wait)
            else:
                raise

dist_exe = os.path.join('dist', f'{APP_NAME}.exe')

# Try removing any pre-existing exe (could be locked); if removal fails we'll rename output
def _rmfile_force(path, retries=3, delay=0.8):
    if not os.path.exists(path):
        return True
    for _ in range(retries):
        try:
            os.remove(path)
            return True
        except PermissionError:
            _try_kill_running_exe_names(APP_NAME)
            time.sleep(delay)
        except Exception:
            time.sleep(delay)
    try:
        os.remove(path)
        return True
    except Exception:
        return False

if not _rmfile_force(dist_exe):
    # Change output name to avoid locked file
    base = APP_NAME
    for i in range(2, 20):
        alt = f"{base}-{i}"
        alt_exe = os.path.join('dist', f'{alt}.exe')
        if not os.path.exists(alt_exe):
            # replace --name argument
            for idx, a in enumerate(args):
                if a.startswith('--name='):
                    args[idx] = f'--name={alt}'
                    APP_NAME = alt
                    break
            break

_safe_run_pyinstaller(max_retries=2, wait=1.5)

print("Build complete! Check the 'dist' folder.")
