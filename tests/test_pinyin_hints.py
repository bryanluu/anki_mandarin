"""Offline tests for the optional pinyin hints. Run: python tests/test_pinyin_hints.py"""
import json
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts" / "study"))
import exercises as e  # noqa: E402

FILL = {"kind": "fill", "word": "材料", "pinyin": "cáiliào", "zh": "我需要材料。", "en": "I need materials."}
CLOZE = {"kind": "cloze", "section": "s", "text": "他在厨房练习。", "cloze": "他在____（chúfáng）____（liànxí）。",
         "blanks": [{"answer": "厨房", "pinyin": "chúfáng"}, {"answer": "练习", "pinyin": "liànxí"}]}
TRANSLATE = {"kind": "translate", "word": "材料", "zh": "我需要材料。", "en": "I need materials."}


def ask(item, answers, lookup=None):
    """Ask one item with scripted answers. Returns (output after each prompt, logged item)."""
    feed, shown, buf = iter(answers), [], []

    def inp(prompt=""):
        shown.append("\n".join(buf) + prompt)
        buf.clear()
        return next(feed)
    with tempfile.TemporaryDirectory() as d:
        log = Path(d) / "log.json"
        assert e.ask_items([item], e.new_run(), log, "2026-12-19", None, inp, buf.append, lookup)
        return shown, json.loads(log.read_text(encoding="utf-8"))["runs"][0]["items"][0]


def test_hidden_by_default_also_for_cached_items():
    for item in (FILL, CLOZE):
        lines, hint = e.prompt_lines(item)
        text = "".join(lines)
        assert "____" in text and "（" not in text and "? shows the pinyin" in hint
    assert e.prompt_lines(CLOZE)[0] == ["他在____ ____。"]  # neighbouring blanks stay apart


def test_shown_on_request():
    assert "____（cáiliào）" in e.prompt_lines(FILL, pinyin=True)[0][0]
    assert e.prompt_lines(CLOZE, pinyin=True)[0] == [CLOZE["cloze"]]


def test_question_mark_toggles_and_is_logged():
    for mark in ("?", "？", " ? "):
        shown, logged = ask(FILL, [mark, mark, "材料"], lookup=lambda *_: 1 / 0)  # never reaches the lookup
        assert ["cáiliào" in s for s in shown] == [False, True, False]
        assert logged["correct"] and logged["pinyin_hint"] is True and logged["response"] == "材料"
    shown, logged = ask(CLOZE, ["?", "厨房 练习"])  # works without a lookup too
    assert "chúfáng" not in shown[0] and "chúfáng" in shown[1] and logged["correct"]


def test_no_hint_is_logged_as_false():
    assert ask(FILL, ["材料"])[1]["pinyin_hint"] is False


def test_word_lookup_still_works_and_keeps_the_hint_available():
    asked = []
    shown, logged = ask(FILL, ["?需要", "?", "材料"], lookup=lambda q, item: asked.append(q))
    assert asked == ["需要"] and "cáiliào" in shown[2] and logged["correct"]


def test_other_kinds_leave_a_bare_question_mark_to_the_lookup():
    asked = []
    _, logged = ask(TRANSLATE, ["?", "我需要材料"], lookup=lambda q, item: asked.append(q))
    assert asked == [""] and logged["correct"] and "pinyin_hint" not in logged


if __name__ == "__main__":
    names = [n for n in dir() if n.startswith("test_")]
    for n in names:
        globals()[n]()
    print(f"{len(names)} passed")
