"""Tests for lesson_guard: one lesson at a time, across programs."""
import subprocess
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts" / "study"))
import lesson_guard as g  # noqa: E402


def test_a_second_lesson_is_refused_and_says_where_the_first_runs():
    with tempfile.TemporaryDirectory() as d:
        lock = Path(d) / "lesson.lock"
        assert g.running(lock) is None
        with g.only_lesson("Telegram", lock):
            assert g.running(lock) == "Telegram"
            try:
                with g.only_lesson("the browser", lock):
                    raise AssertionError("two lessons at once")
            except g.Busy as e:
                assert str(e) == "Telegram"
        assert g.running(lock) is None                    # let go after the lesson


def test_another_process_sees_the_lock_and_a_crash_lets_it_go():
    with tempfile.TemporaryDirectory() as d:
        lock = Path(d) / "lesson.lock"
        study = Path(__file__).resolve().parents[1] / "scripts" / "study"
        hold = (f"import sys; sys.path.insert(0, {str(study)!r}); import lesson_guard as g, os\n"
                f"with g.only_lesson('the browser', __import__('pathlib').Path({str(lock)!r})):\n"
                f"    print('held', flush=True); sys.stdin.readline(); os._exit(1)\n")   # dies holding it
        child = subprocess.Popen([sys.executable, "-c", hold], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
        assert child.stdout.readline().strip() == "held"
        assert g.running(lock) == "the browser"
        child.communicate("\n", timeout=10)
        assert g.running(lock) is None                    # the OS let go when the process ended


def test_the_lock_file_is_looked_up_when_used():
    with tempfile.TemporaryDirectory() as d:
        saved, g.LOCK = g.LOCK, Path(d) / "lesson.lock"
        try:
            with g.only_lesson("Telegram"):
                assert (Path(d) / "lesson.lock").read_text() == "Telegram" and g.running() == "Telegram"
        finally:
            g.LOCK = saved


if __name__ == "__main__":
    tests = [(n, f) for n, f in sorted(globals().items()) if n.startswith("test_") and callable(f)]
    for name, fn in tests:
        fn()
    print(f"{len(tests)} passed")
