"""Windowless launcher for Windows File Explorer context menu."""
from datetime import datetime
import os
import sys
import traceback

base = os.path.dirname(os.path.abspath(__file__))
if base not in sys.path:
    sys.path.insert(0, base)

log_path = os.path.join(base, 'launcher.log')


class _SafeLogStream:
    """Fallback stdout/stderr stream under pythonw.exe (where stdio is None)."""
    def __init__(self, path: str):
        self._path = path

    def write(self, data: str) -> int:
        if not data:
            return 0
        try:
            with open(self._path, 'a', encoding='utf-8') as f:
                f.write(data)
        except OSError:
            pass
        return len(data)

    def flush(self) -> None:
        pass


def _log_event(message: str) -> None:
    try:
        stamp = datetime.now().isoformat(timespec='seconds')
        with open(log_path, 'a', encoding='utf-8') as f:
            f.write(f'[{stamp}] {message}\n')
    except OSError:
        pass


if sys.stdout is None:
    sys.stdout = _SafeLogStream(log_path)
if sys.stderr is None:
    sys.stderr = _SafeLogStream(log_path)

from foldervault.app import main

if __name__ == '__main__':
    _log_event(f'Launch args={sys.argv[1:]!r}')
    try:
        main()
    except Exception:
        traceback.print_exc()
        raise
