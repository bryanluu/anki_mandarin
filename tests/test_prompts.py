"""Offline tests for prompts.py and the hints each prompt carries. Run: python tests/test_prompts.py"""
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts" / "study"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import exercises as e  # noqa: E402
import lesson_flow as f  # noqa: E402
import test_lesson_flow as tf  # noqa: E402
import test_pinyin_hints as tp  # noqa: E402
import test_warmup as tw  # noqa: E402
from prompts import Prompt, indent  # noqa: E402


def keys(prompt):
    """The keys a prompt lists; "n/Enter" is two."""
    return [part for k, _ in prompt.actions for part in k.split("/")]


def test_prompt_is_a_plain_string_with_extras():
    p = Prompt("Word (? shows it)", "Word", [("?", "show")])
    assert p == "Word (? shows it)" and p.short == "Word" and p.actions == (("?", "show"),)
    assert Prompt("x").short == "x" and Prompt("x").actions == ()
    assert indent(p) == "   Word (? shows it)" and indent(p).short == "   Word" and indent("a") == "   a"


def test_each_kind_lists_what_can_be_typed():
    got = {i["kind"]: [k for k, _ in e.item_actions(i)] for i in (tw.MCQ, tw.CLOZE, tw.FILL, tw.TR, tw.FIX)}
    assert got == {"mcq": ["Enter", "word", "!", ":q"], "cloze": ["Enter", "?", "?word", "!", ":q"],
                   "fill": ["Enter", "?", "?word", "!", ":q"], "translate": ["Enter", "?word", "!", ":q"],
                   "fix": ["Enter", "ok", "?word", "!", ":q"]}
    assert "?word" not in [k for k, _ in e.item_actions(tw.TR, lookup=None)]


def test_short_forms_have_no_key_hints():
    lines, hint = e.prompt_lines(tw.FIX)
    assert "type ok" in lines[1] and lines[1].short == "(it may have one mistake)" and hint.short == "The corrected sentence"
    assert e.prompt_lines(tw.FILL)[1].short == "The missing word"


def test_toggle_label_follows_the_state():
    prompts = []
    feed = iter(["?", "?需要", "材料"])

    def inp(p):
        prompts.append(p)
        return next(feed)
    with tempfile.TemporaryDirectory() as d:
        e.ask_items([tp.FILL], e.new_run(), Path(d) / "l.json", "2026-12-19", None, inp, lambda *_: None, lambda *_: None)
    assert [dict(p.actions)["?"] for p in prompts] == ["show pinyin", "hide pinyin", "hide pinyin"]
    assert prompts[0].short == "The missing word" and prompts[2].short == "↩️ Back to the question: The missing word"


def test_every_prompt_in_a_lesson_has_a_short_form_and_actions():
    with tempfile.TemporaryDirectory() as d:
        fake = tf.ta.FakeAnki(due=400, unseen=0, stats=(0, 0, 200), cfg=(20, 300))
        _, _, prompts, *_ = tf.run(d, [""] * 60, anki=fake)
        _, _, stopped, *_ = tf.run(d, ["", ":q", "n"])
    assert any("Set daily limits" in p for p in prompts) and any("You stopped early" in p for p in stopped)
    for p in prompts + stopped:
        assert isinstance(p, Prompt) and p.actions and "Enter" in keys(p), p
        assert "▶" not in p.short and ":q" not in p.short and "[y/N]" not in p.short and p.short == p.short.strip(), p


def test_headers_keep_the_count_but_not_the_keys():
    out = []
    f.header(out.append, "✏️", "Practice", "7 items", "Enter skips · :q stops")
    f.header(out.append, "📐", "Grammar")
    assert "7 items · Enter skips · :q stops" in out[0] and "7 items" in out[0].short and "Enter" not in out[0].short
    assert f.RULE in out[1] and out[1].short == "\n📐  Grammar"


if __name__ == "__main__":
    names = [n for n in list(globals()) if n.startswith("test_")]
    for n in names:
        globals()[n]()
    print(f"{len(names)} passed")
