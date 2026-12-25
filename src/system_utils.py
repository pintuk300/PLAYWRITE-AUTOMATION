"""Windows system utilities: keep-awake, alert chimes, ephemeral profile & zero-trace wipe."""

from __future__ import annotations

import ctypes
import os
import shutil
import sys
import tempfile
import threading
import time
from pathlib import Path

ES_CONTINUOUS = 0x80000000
ES_SYSTEM_REQUIRED = 0x00000001
ES_DISPLAY_REQUIRED = 0x00000002


def set_keep_awake(enabled: bool) -> None:
    """Prevent Windows sleep/hibernation while automation runs."""
    if sys.platform != "win32":
        return
    try:
        flags = ES_CONTINUOUS | ES_SYSTEM_REQUIRED | ES_DISPLAY_REQUIRED if enabled else ES_CONTINUOUS
        ctypes.windll.kernel32.SetThreadExecutionState(flags)
    except Exception:
        pass


def play_alert_chime() -> None:
    """Play a distinct 3-tone alert chime on Windows without blocking."""
    def _beep() -> None:
        if sys.platform != "win32":
            return
        try:
            import winsound

            for freq, dur in ((1000, 220), (1250, 220), (1000, 280)):
                winsound.Beep(freq, dur)
                time.sleep(0.06)
        except Exception:
            pass

    threading.Thread(target=_beep, daemon=True).start()


def create_ephemeral_profile() -> str:
    """Create a temporary isolated browser profile directory."""
    return tempfile.mkdtemp(prefix="afp_")


def wipe_directory(path: str | None) -> None:
    """Securely remove temporary browser profile directory."""
    if not path:
        return
    try:
        p = Path(path)
        if p.exists() and p.is_dir():
            # Retry briefly in case browser process takes a moment to release locks.
            for _ in range(5):
                try:
                    shutil.rmtree(path, ignore_errors=False)
                    return
                except Exception:
                    time.sleep(0.25)
            shutil.rmtree(path, ignore_errors=True)
    except Exception:
        pass


def find_resource_dir(relative: str = "ui") -> Path:
    """Resolve bundled UI directory for both source run and PyInstaller --onefile."""
    base = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent))
    candidate = base / relative
    if candidate.exists():
        return candidate
    fallback = Path(__file__).resolve().parent / relative
    return fallback


def is_executable_present(path: str) -> bool:
    return bool(path) and os.path.isfile(path)


def detect_system_browser_channel() -> list[str]:
    """Return ordered list of installed browser channels preferring Chrome then Edge."""
    channels: list[str] = []
    if sys.platform == "win32":
        chrome_paths = [
            os.path.expandvars(r"%ProgramFiles%\Google\Chrome\Application\chrome.exe"),
            os.path.expandvars(r"%ProgramFiles(x86)%\Google\Chrome\Application\chrome.exe"),
            os.path.expandvars(r"%LocalAppData%\Google\Chrome\Application\chrome.exe"),
        ]
        edge_paths = [
            os.path.expandvars(r"%ProgramFiles(x86)%\Microsoft\Edge\Application\msedge.exe"),
            os.path.expandvars(r"%ProgramFiles%\Microsoft\Edge\Application\msedge.exe"),
            os.path.expandvars(r"%LocalAppData%\Microsoft\Edge\Application\msedge.exe"),
        ]
        if any(is_executable_present(p) for p in chrome_paths):
            channels.append("chrome")
        if any(is_executable_present(p) for p in edge_paths):
            channels.append("msedge")
    if not channels:
        channels = ["chrome", "msedge"]
    return channels


def bring_window_to_front_by_title(substring: str, exact: bool = False) -> bool:
    """Reliably bring a visible Windows window matching substring to foreground."""
    if sys.platform != "win32" or not substring:
        return False
    try:
        user32 = ctypes.windll.user32
        kernel32 = ctypes.windll.kernel32
        target_hwnd: list[int] = []
        needle = substring.lower().strip()
        if not needle:
            return False

        WNDENUMPROC = ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)

        def enum_cb(hwnd: int, _lparam: int) -> bool:
            if not user32.IsWindowVisible(hwnd):
                return True
            length = user32.GetWindowTextLengthW(hwnd)
            if length <= 0:
                return True
            buf = ctypes.create_unicode_buffer(length + 1)
            user32.GetWindowTextW(hwnd, buf, length + 1)
            title = buf.value.lower().strip()
            if (exact and title == needle) or (not exact and needle in title):
                target_hwnd.append(hwnd)
                return False
            return True

        user32.EnumWindows(WNDENUMPROC(enum_cb), 0)
        if not target_hwnd:
            return False

        hwnd = target_hwnd[0]
        # Only restore if minimized so maximized browser/app windows stay maximized.
        if user32.IsIconic(hwnd):
            user32.ShowWindow(hwnd, 9)  # SW_RESTORE

        fg_hwnd = user32.GetForegroundWindow()
        cur_tid = kernel32.GetCurrentThreadId()
        fg_tid = user32.GetWindowThreadProcessId(fg_hwnd, None) if fg_hwnd else 0

        attached = False
        try:
            if fg_tid and fg_tid != cur_tid:
                attached = bool(user32.AttachThreadInput(cur_tid, fg_tid, True))
            user32.BringWindowToFront(hwnd)
            ok = bool(user32.SetForegroundWindow(hwnd))
            if not ok:
                # Fallback topmost pulse bypasses Windows foreground lock safely.
                SWP_NOMOVE = 0x0002
                SWP_NOSIZE = 0x0001
                SWP_SHOWWINDOW = 0x0040
                user32.SetWindowPos(hwnd, -1, 0, 0, 0, 0, SWP_NOMOVE | SWP_NOSIZE | SWP_SHOWWINDOW)
                user32.SetWindowPos(hwnd, -2, 0, 0, 0, 0, SWP_NOMOVE | SWP_NOSIZE | SWP_SHOWWINDOW)
                user32.SetForegroundWindow(hwnd)
        finally:
            if attached:
                user32.AttachThreadInput(cur_tid, fg_tid, False)
        return True
    except Exception:
        return False
