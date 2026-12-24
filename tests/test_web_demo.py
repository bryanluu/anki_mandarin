"""Tests for web_demo: a real lesson run offline from saved material. Needs data/lessons/2026-12-23.json,
which isn't committed, so on GitHub Actions it says so and passes."""
import hashlib
import sys
import threading
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts" / "study"))
import web_demo  # noqa: E402
import web_screen  # noqa: E402

DATA = Path(__file__).resolve().parents[1] / "data"


def fingerprint():
    return {p: hashlib.md5(p.read_bytes()).hexdigest() for p in DATA.rglob("*") if p.is_file() and p.name != "lesson.lock"}


def test_a_whole_lesson_runs_offline_and_changes_nothing():
    if not (web_demo.LESSONS / f"{web_demo.DEMO_DATE}.json").exists():
        print("   (skipped: no saved lesson here)")
        return
    before = fingerprint()
    screen, seen = web_screen.WebScreen(), []
    screen.listen(seen.append)
    done = threading.Event()

    def answer():   # Enter at every question, as fast as they come
        while not done.is_set():
            if screen.asking not in (None, -1):
                screen.answer(screen.asking, "")
            time.sleep(0.002)
    threading.Thread(target=answer, daemon=True).start()
    web_demo.offline_lesson()([], screen)
    done.set()
    sections = [e["key"] for e in seen if e["type"] == "section"]
    assert sections[:5] == ["intro", "reading", "words", "grammar", "practice"] and "anki" in sections
    assert sum(e["type"] == "prompt" for e in seen) > 10
    assert fingerprint() == before                                   # no log, progress or cache written


def line(text):
    return {"type": "line", "section": "practice", "spans": [["", text]]}


def test_a_recording_knows_each_expected_answer_and_marks_what_the_demo_replaces():
    events = [{"type": "prompt", "id": 1, "text": "Letter (A-D)", "choices": ["A", "B"]}, {"type": "answered", "id": 1, "text": ""},
              line("   ⏭️ Skipped. Answer: A. 切菜的时候"), line("💬 English"),
              {"type": "prompt", "id": 2, "text": "Press Enter", "choices": []}, {"type": "answered", "id": 2, "text": ""},
              {"type": "prompt", "id": 3, "text": "The missing word", "choices": []},
              line("   ⏭️ Skipped. Answer: 手指"),
              line("🎯 Result: 0/2 correct"), line("   ❌ Comprehension: 0/1"), line(""), line("🗂️ Adding 2 new cards"),
              line("⏱️ The lesson took 0 min, so today's Anki review gets 40 min."), line("⚠️ Sync skipped (--no-sync)."),
              line("⏱️ Time"), line("   🎓 Intro: 0 min (plan 1, -1)"), line(""), line("🗂️ Anki review")]
    out = web_demo.recording(events)
    assert [e["type"] for e in out].count("answered") == 0                         # the demo makes its own
    prompts = {e["id"]: e for e in out if e["type"] == "prompt"}
    assert prompts[1]["expected"] == "A" and prompts[3]["expected"] == "手指" and "expected" not in prompts[2]
    assert out[prompts[1]["skipped"]]["feedback"] and out[prompts[3]["skipped"]]["feedback"]
    assert [web_demo.text(e) for e in out if e.get("result")] == ["🎯 Result: 0/2 correct", "   ❌ Comprehension: 0/1"]
    assert [web_demo.text(e) for e in out if e.get("drop")] == [
        "⏱️ The lesson took 0 min, so today's Anki review gets 40 min.", "⚠️ Sync skipped (--no-sync).",
        "⏱️ Time", "   🎓 Intro: 0 min (plan 1, -1)"]
    assert "result" not in out[-1] and not events[2].get("feedback")              # the input is left as it was


def test_the_judge_stand_in_only_takes_exact_answers():
    assert web_demo.exact_only("any prompt")["verdict"] == "wrong"
    anki = web_demo.StandInAnki()
    nid = anki("addNote", note={"fields": {"Chinese": "手指"}, "tags": ["HSK4"]})
    assert anki("notesInfo", notes=[nid])[0]["tags"] == ["HSK4"] and anki("sync") is True


if __name__ == "__main__":
    tests = [(n, f) for n, f in sorted(globals().items()) if n.startswith("test_") and callable(f)]
    for name, fn in tests:
        fn()
    print(f"{len(tests)} passed")
