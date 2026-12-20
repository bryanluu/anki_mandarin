"""Offline tests for --limits-only. Run: python tests/test_limits_only.py"""
import json
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts" / "study"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import ai_lesson as a  # noqa: E402
import anki_inject as k  # noqa: E402
import test_anki_inject as ta  # noqa: E402


class Deck(ta.FakeAnki):
    """15 new cards in the deck, 3 of them not from a lesson."""

    def a_findCards(self, query):
        if "is:new" in query:
            return [0] * (3 if "-tag:lesson-*" in query else 15)
        return super().a_findCards(query)


def test_limits_only_sizes_for_every_new_card_and_syncs():
    fake = Deck(due=30, stats=(10, 0, 30), cfg=(10, 100))
    asked, out = [], []
    k.limits_only(fake, 36, ask=lambda p: asked.append(p) or "y", out=out.append)
    assert "15 new cards in the deck, 3 of them not from a lesson" in "\n".join(out)
    assert asked and "new 10 -> 15" in asked[0] and "reviews 100 -> 100" in asked[0]
    assert "saveDeckConfig" in fake.calls or "setDeckConfigId" in fake.calls or "cloneDeckConfigId" in fake.calls
    assert fake.calls[-1] == "sync"


def test_declining_changes_nothing_but_still_syncs_and_no_sync_is_honoured():
    fake = Deck(due=30, stats=(10, 0, 30), cfg=(10, 100))
    k.limits_only(fake, 36, ask=lambda p: "", out=lambda *_: None)
    assert "saveDeckConfig" not in fake.calls and fake.calls[-1] == "sync"
    fake = Deck(due=30, stats=(10, 0, 30), cfg=(10, 100))
    k.limits_only(fake, 36, ask=lambda p: "", out=lambda *_: None, sync=False)
    assert "sync" not in fake.calls


def test_logged_anki_minutes_reads_the_last_run():
    with tempfile.TemporaryDirectory() as d:
        p = Path(d) / "day.json"
        assert a.logged_anki_minutes(p) is None
        p.write_text(json.dumps({"runs": [{"anki_minutes_planned": 20}, {"items": []}, {"anki_minutes_planned": 36}, {}]}))
        assert a.logged_anki_minutes(p) == 36
        p.write_text("not json")
        assert a.logged_anki_minutes(p) is None


if __name__ == "__main__":
    names = [n for n in dir() if n.startswith("test_")]
    for n in names:
        globals()[n]()
    print(f"{len(names)} passed")
