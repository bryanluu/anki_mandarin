"""Offline tests for the review-limit warning. Run: python tests/test_new_cards_warning.py"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts" / "study"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import anki_inject as k  # noqa: E402
import test_anki_inject as ta  # noqa: E402


def test_warning_only_when_due_reviews_fill_the_limit():
    assert k.review_limit_warning(50, 100, 9) == []
    assert k.review_limit_warning(99, 100, 9) == []
    lines = "\n".join(k.review_limit_warning(204, 100, 9))
    assert "204 reviews are due and the review limit is 100" in lines and "New cards ignore review limit" in lines
    assert k.review_limit_warning(100, 100, 9)            # exactly full counts too


def test_plan_anki_prints_it_after_the_limits_step():
    fake = ta.FakeAnki(due=204, unseen=9, stats=(10, 0, 100), cfg=(10, 100))
    out = []
    k.plan_anki(9, fake, 36, 0, True, lambda p: "n", out.append)
    assert "turn on 'New cards ignore review limit'" in "\n".join(out)
    fake = ta.FakeAnki(due=20, unseen=9, stats=(10, 0, 20), cfg=(10, 100))
    out.clear()
    k.plan_anki(9, fake, 36, 0, True, lambda p: "n", out.append)
    assert "ignore review limit" not in "\n".join(out)


def test_it_is_also_shown_with_no_limits_offered():
    fake = ta.FakeAnki(due=204, unseen=9, stats=(10, 0, 100), cfg=(10, 100))
    out = []
    k.plan_anki(9, fake, 36, 0, False, lambda p: "n", out.append)
    assert "ignore review limit" in "\n".join(out)


if __name__ == "__main__":
    names = [n for n in dir() if n.startswith("test_")]
    for n in names:
        globals()[n]()
    print(f"{len(names)} passed")
