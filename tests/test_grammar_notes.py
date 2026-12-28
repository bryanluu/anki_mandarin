"""Offline tests for the English grammar notes. Run: python tests/test_grammar_notes.py"""
import json
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts" / "study"))
sys.path.insert(0, str(ROOT / "tests"))
import ai_lesson as a  # noqa: E402
import grammar_notes as g  # noqa: E402
import lesson_flow as f  # noqa: E402
import tui  # noqa: E402

BING = {"name": "并", "type": "Conjunction", "pattern": "并", "examples": ["她考上了大学并申请到了奖学金。", "我并没有答应你。"]}
NOTE = {"meaning": "Joins two verb phrases with the same subject: 'and also'.", "structure": "Subject + verb phrase 1，并 + verb phrase 2",
        "usage": ["Mostly written or formal.", "Not used to join nouns."],
        "translations": ["She got into university and won a scholarship.", "I didn't agree to it at all."],
        "other_uses": "In example 2, 并 before a negative means 'not at all'."}


def day():
    sec = a.Section(id="4A-L02-T3", lesson=2, text=3, text_type="narrative", scene="s", grammar=BING, words=[])
    return a.Day([sec], [], [], [])


def test_check_keeps_a_good_note_and_refuses_a_bad_one():
    assert g.check(NOTE, BING["examples"])["translations"][1] == "I didn't agree to it at all."
    for bad in ({**NOTE, "translations": NOTE["translations"][:1]}, {**NOTE, "meaning": "并"}, {**NOTE, "usage": []}, ["x"]):
        try:
            g.check(bad, BING["examples"])
        except g.NoteError:
            continue
        raise AssertionError(bad)


def test_a_bad_reply_is_asked_again_once():
    replies = iter([{"meaning": "x"}, NOTE])
    asked = []
    note = g.write_note(BING, lambda prompt: (asked.append(prompt), next(replies))[1])
    assert note["meaning"].startswith("Joins") and "not usable" in asked[1] and "我并没有答应你。" in asked[0]


def test_notes_are_cached_and_problems_reported():
    with tempfile.TemporaryDirectory() as d:
        path = Path(d) / "day.json"
        path.write_text(json.dumps({"cards": {"x": 1}}), encoding="utf-8")
        calls = []
        notes, failed = g.build_grammar_notes(day(), path, lambda p: (calls.append(p), NOTE)[1], out=lambda *_: None)
        assert notes["4A-L02-T3"]["name"] == "并" and not failed
        again, _ = g.build_grammar_notes(day(), path, lambda p: 1 / 0, out=lambda *_: None)
        saved = json.loads(path.read_text(encoding="utf-8"))
        assert again == notes and len(calls) == 1 and saved["cards"] == {"x": 1}
        _, failed = g.build_grammar_notes(day(), path, lambda p: {}, regenerate=True, out=lambda *_: None)
        assert "4A-L02-T3" in failed


def test_fragments_are_the_chinese_of_the_pattern():
    assert set(g.fragments({"pattern": "不是……，而是……"})) == {"不是", "而是"}
    assert set(g.fragments({"pattern": "任何 + (N) + 都/也 + ..."})) == {"任何", "都", "也"}
    assert set(g.fragments({"name": "来得及/来不及", "pattern": "来得及 / 来不及"})) == {"来得及", "来不及"}


def test_grammar_shows_the_note_and_picks_out_the_pattern():
    lines = []

    class Screen:
        def section(self, key):
            pass

        def emphasise(self, found):
            self.found = found
    pacer = f.Pacer(inp=lambda p="": "", screen=Screen())
    f.grammar(day(), pacer, lines.append, notes=lambda: {"4A-L02-T3": {"name": "并", **NOTE}})
    text = "\n".join(map(str, lines))
    assert "💬 Joins" in text and "🧩 Subject" in text and "• Mostly written" in text and "🔀 In example 2" in text
    assert "2. 我并没有答应你。 (I didn't agree to it at all.)" in text and pacer.screen.found == {"并"}
    f.grammar(day(), f.Pacer(inp=lambda p="": ""), lines.append)   # without notes, as before


SOUNDS = {"pinyin": {"并": "bìng"}, "example_pinyin": ["tā kǎo shàng le dà xué bìng shēn qǐng dào le jiǎng xué jīn 。", "wǒ bìng méi yǒu dā yìng nǐ 。"]}


def test_pinyin_is_kept_when_good_and_left_out_when_not():
    assert g.check({**NOTE, **SOUNDS}, BING["examples"])["pinyin"] == {"并": "bìng"}
    bad = g.check({**NOTE, "pinyin": {"并": "bing"}, "example_pinyin": ["only one"]}, BING["examples"])
    assert bad["pinyin"] == {} and bad["example_pinyin"] == []       # the note itself is still fine
    assert g.fits("我并没有答应你。", "wǒ bìng méi yǒu dā yìng nǐ.")
    assert not g.fits("我并没有答应你。", "wǒ méi yǒu dā yìng nǐ.")          # 并 left out
    assert not g.fits("她想当医生。", "tā xiǎng dāng yīshēng.")              # syllables joined
    assert g.fits("高铁速度（sùdù, speed）真快。", "gāo tiě sù dù (sùdù, speed) zhēn kuài.")
    left_out = g.check({**NOTE, **SOUNDS, "example_pinyin": [SOUNDS["example_pinyin"][0], "wǒ méi yǒu dā yìng nǐ 。"]}, BING["examples"])
    assert left_out["example_pinyin"] == [SOUNDS["example_pinyin"][0], ""]   # only the bad one goes


def test_pinyin_that_leaves_something_out_is_asked_for_again():
    replies = iter([{**SOUNDS, "example_pinyin": [SOUNDS["example_pinyin"][0], "wǒ méi yǒu nǐ"]}, SOUNDS])
    asked = []
    found = g.write_pinyin(BING, lambda p: asked.append(p) or next(replies))
    assert found["example_pinyin"] == SOUNDS["example_pinyin"] and len(asked) == 2 and "left out" in asked[1]


def test_a_cached_note_without_pinyin_gets_it_once():
    with tempfile.TemporaryDirectory() as d:
        cache = Path(d) / "day.json"
        cache.write_text(json.dumps({g.KEY: {"4A-L02-T3": {"name": "并", **NOTE}}}))
        asked = []
        notes, _ = g.build_grammar_notes(day(), cache, lambda p: asked.append(p) or SOUNDS, out=lambda *_: None)
        assert notes["4A-L02-T3"]["pinyin"] == {"并": "bìng"} and len(asked) == 1 and "Words: 并" in asked[0]
        g.build_grammar_notes(day(), cache, lambda p: asked.append(p) or SOUNDS, out=lambda *_: None)
        assert len(asked) == 1                                         # saved: not asked again
        assert json.loads(cache.read_text())[g.KEY]["4A-L02-T3"]["example_pinyin"] == SOUNDS["example_pinyin"]


def test_grammar_shows_the_patterns_pinyin_and_question_mark_shows_the_examples():
    lines, answers = [], iter(["?", ""])
    pacer = f.Pacer(inp=lambda p="": next(answers))
    f.grammar(day(), pacer, lines.append, notes=lambda: {"4A-L02-T3": {"name": "并", **NOTE, **SOUNDS}})
    text = "\n".join(map(str, lines))
    assert "🔤 并 bìng" in text and "wǒ bìng méi yǒu dā yìng nǐ" in text
    lines.clear()
    f.grammar(day(), f.Pacer(inp=lambda p="": ""), lines.append, notes=lambda: {"4A-L02-T3": {"name": "并", **NOTE, **SOUNDS}},
              known={"并": "bìng (textbook)"})
    assert "🔤 并 bìng (textbook)" in "\n".join(map(str, lines))  # the textbook's pinyin comes first


def test_the_pattern_is_coloured_only_in_the_grammar_section():
    class App:
        emphasis = None
    app = App()
    tui.StudyApp.emphasise(app, {"并", "由于"})
    line = "   2. 她考上了大学并申请到了奖学金。"
    styles = tui.paint_in(line, "grammar", app)
    assert styles[line.index("并")] == "class:pattern" and styles[line.index("大")] != "class:pattern"
    assert "class:pattern" not in tui.paint_in(line, "practice", app)


if __name__ == "__main__":
    tests = [t for t in list(globals()) if t.startswith("test_")]
    for t in tests:
        globals()[t]()
    print(f"{len(tests)} passed")
