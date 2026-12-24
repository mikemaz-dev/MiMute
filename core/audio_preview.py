"""Cross-platform non-blocking WAV sound preview."""
import shutil
import subprocess
import sys
from pathlib import Path

_current_proc = None


def stop_preview():
    global _current_proc
    if _current_proc is not None and _current_proc.poll() is None:
        try:
            _current_proc.terminate()
            _current_proc.wait(timeout=0.3)
        except Exception:
            pass
    _current_proc = None
    if sys.platform == "win32":
        try:
            import winsound  # type: ignore
            winsound.PlaySound(None, winsound.SND_PURGE)
        except Exception:
            pass


def play_wav(path: Path):
    """Play a WAV file asynchronously on macOS, Windows, or Linux."""
    global _current_proc
    stop_preview()
    if not path or not path.is_file():
        return
    if sys.platform == "darwin":
        if shutil.which("afplay"):
            _current_proc = subprocess.Popen(
                ["afplay", str(path)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL
            )
    elif sys.platform == "win32":
        import winsound  # type: ignore
        winsound.PlaySound(str(path), winsound.SND_FILENAME | winsound.SND_ASYNC)
    else:
        for player in ("paplay", "aplay"):
            if shutil.which(player):
                _current_proc = subprocess.Popen(
                    [player, str(path)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL
                )
                break
