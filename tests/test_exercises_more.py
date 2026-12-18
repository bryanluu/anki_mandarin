"""More offline tests for exercises.py (single characters, fix verification, flags). Run: python tests/test_exercises_more.py"""
import json
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts" / "study"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import exercises as e  # noqa: E402
import test_exercises as base  # noqa: E402


def test_single_character_words_are_not_used_for_sentence_exercises():
    pool = [base.w("证", "zhèng"), base.w("加油", "jiāyóu"), base.w("奖学金", "jiǎngxuéjīn")]
    seen = []

    def llm(prompt):
        seen.append(prompt)
        return {"items": []}
    e.generate_batch("fill", pool, 2, llm, attempts=1)
    assert "- 加油 (" in seen[0] and "- 证 (" not in seen[0]
    only = [base.w("证", "zhèng")]  # nothing else to use: the single character stays
    seen.clear()
    e.generate_batch("fill", only, 1, llm, attempts=1)
    assert "- 证 (" in seen[0]


def test_fix_items_failing_verification_are_replaced():
    calls = []

    def llm(prompt):
        calls.append(prompt)
        if "You check Mandarin exercises" in prompt:
            return {"b_natural": False, "a_wrong": True}
        return base.FIX
    items, warn = e.generate_batch("fix", base.WORDS, 1, llm, attempts=2)
    assert items == [] and warn and any("not a natural sentence" in c for c in calls[2:])
    ok = lambda p: {"b_natural": True, "a_wrong": True} if "You check" in p else base.FIX  # noqa: E731
    assert len(e.generate_batch("fix", base.WORDS, 1, ok)[0]) == 1
    assert len(e.generate_batch("fix", base.WORDS, 1, lambda p: {} if "You check" in p else base.FIX)[0]) == 1  # no verdict: kept
    assert len(e.generate_batch("fix", base.WORDS, 1, lambda p: (_ for _ in ()).throw(ValueError("x")) if "You check" in p else base.FIX)[0]) == 1


def test_two_text_days_ask_one_question_per_text():
    tr = base.text_result()
    second = json.loads(json.dumps(tr["items"][0]))
    second["section"] = "4A-L01-T2"
    tr["items"].append(second)
    with tempfile.TemporaryDirectory() as d:
        res = e.build_exercises(base.day(), tr, Path(d) / "x.json", "2026-12-18", base.router(base.DEFAULT), out=lambda *_: None)
    assert [i["section"] for i in res["items"] if i["kind"] == "mcq"] == ["4A-L01-T1", "4A-L01-T2"]


def test_flagged_items_are_logged_but_not_counted():
    with tempfile.TemporaryDirectory() as d:
        path = Path(d) / "log.json"
        res = {"items": [{"kind": "fill", "word": "材料", "zh": "材料", "en": "x", "pinyin": "p"},
                         {"kind": "fill", "word": "练习", "zh": "练习", "en": "x", "pinyin": "p"},
                         {"kind": "rearrange", "chunks": ["我", "在", "家"], "shuffled": ["在", "家", "我"], "zh": "我在家", "en": "x"}],
               "warnings": []}
        feed = iter(["!", "练习", "!"])
        shown = []
        run = e.run_session(res, path, "d", base.router(), inp=lambda p: next(feed), out=shown.append)
        text = "\n".join(map(str, shown))
        assert run["finished"] and [i["how"] for i in run["items"]] == ["flagged", "exact", "flagged"]
        assert "Result: 1/1 correct" in text and "Flagged as bad items: 2" in text and "To revisit" not in text


if __name__ == "__main__":
    names = [n for n in list(globals()) if n.startswith("test_")]
    for n in names:
        globals()[n]()
    print(f"{len(names)} passed")
