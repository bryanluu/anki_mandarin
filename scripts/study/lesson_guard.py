"""One lesson at a time, across programs.

The terminal app, the Telegram bot and the web server are separate processes, so a flag in memory
can't stop two lessons from running at once (both would answer the same questions and write the same
log). An exclusive lock on a file can: the operating system holds it for whichever process took it,
and lets it go when that process ends, even if it crashes, so a stale lock can't block the next lesson.
"""
import fcntl
from contextlib import contextmanager
from pathlib import Path

LOCK = Path(__file__).resolve().parents[2] / "data" / "lesson.lock"


class Busy(Exception):
    """A lesson is already running; str(e) says where."""


@contextmanager
def only_lesson(where, path=None):
    """Hold the lesson lock while the block runs, or raise Busy if another program holds it.
    `where` ("the terminal", "Telegram", "the browser") is written into the file for that message."""
    path = path or LOCK   # read here, not as a default argument: defaults are fixed when the def runs
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "a+", encoding="utf-8") as f:
        try:
            fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)   # NB: fail at once instead of waiting
        except BlockingIOError:
            f.seek(0)
            raise Busy(f.read().strip() or "another program") from None
        f.seek(0)
        f.truncate()
        f.write(where)
        f.flush()
        try:
            yield
        finally:
            f.truncate(0)
            fcntl.flock(f, fcntl.LOCK_UN)


def running(path=None):
    """Where a lesson is running, or None. Only looks: takes the lock and lets it go at once."""
    try:
        with only_lesson("", path):
            return None
    except Busy as e:
        return str(e)
