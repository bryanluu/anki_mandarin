"""Offline tests for card generation (a fake LLM stands in for Qwen). Run: python tests/test_cards.py"""
import sys
import tempfile
from pathlib import Path

root = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(root / "scripts" / "study"))
sys.path.insert(0, str(root / "scripts"))
import ai_lesson as a  # noqa: E402
from utils import ollama_client as oc  # noqa: E402

W = {"word": "证件", "pinyin": "zhèngjiàn", "pos": ["noun"], "english": "papers"}
GOOD = {"pinyin": "zhèng jiàn", "meanings": [{"pos": "noun", "gloss": "papers; documents"}], "structure": None,
        "examples": [{"zh": "请带好你的证件。", "en": "Please bring your papers."},
                     {"zh": "我的证件丢了。", "en": "I lost my papers."}], "note": None, "context": []}


def bad(**changes):
    return {**GOOD, **changes}


def test_pinyin_key():
    assert a.pinyin_key("zhèng jiàn") == a.pinyin_key("zhèngjiàn") == "zhengjian"
    assert a.pinyin_key("lǜ chá") == "lucha"


def test_valid_card_passes():
    assert a.validate_card(GOOD, W) == []


def test_problems_are_found():
    assert a.validate_card(bad(pinyin="zhèng jiǎn"), W) == []  # tones are not compared
    assert a.validate_card(bad(pinyin="zheng jie"), W)
    assert a.validate_card(bad(meanings=[{"pos": "verb", "gloss": "x"}]), W)
    assert a.validate_card(bad(examples=GOOD["examples"][:1]), W)
    assert a.validate_card(bad(examples=[{"zh": "我有证书。", "en": "x"}, GOOD["examples"][1]]), W)
    assert a.validate_card(bad(context=["slang"]), W)
    assert a.validate_card("nope", W)


def test_retry_feeds_back_problems_then_succeeds():
    prompts = []

    def llm(prompt):
        prompts.append(prompt)
        return bad(pinyin="wrong") if len(prompts) == 1 else GOOD

    card = a.generate_card(W, llm)
    assert len(prompts) == 2 and "pinyin must be zhèngjiàn" in prompts[1]
    assert card["pos"] == ["noun"] and card["pinyin"] == "zhèng jiàn"


def test_gives_up_after_three_attempts():
    try:
        a.generate_card(W, lambda p: bad(pinyin="wrong"))
    except a.CardError as e:
        assert "pinyin" in str(e)
    else:
        raise AssertionError("expected CardError")


def test_multi_pos_follows_textbook_order():
    w = {"word": "活动", "pinyin": "huódòng", "pos": ["noun", "verb"], "english": "activity"}
    card = {"pinyin": "huó dòng", "meanings": [{"pos": "verb", "gloss": "to move about"}, {"pos": "noun", "gloss": "activity"}],
            "examples": [{"zh": "我喜欢这个活动。", "en": "a"}, {"zh": "多活动对身体好。", "en": "b"}]}
    out = a.generate_card(w, lambda p: card)
    assert a.header_text(out) == "huó dòng [noun: activity; verb: to move about]"
    assert a.data_meaning(out) == "activity; to move about"


def test_particle_and_modal_labels():
    card = {"pinyin": "ba", "meanings": [{"pos": "particle", "gloss": "suggestion"}]}
    assert a.header_text(card) == "ba [part: suggestion]"


def test_build_cards_resumes_from_cache():
    day = a.Day([a.Section("4A-L01-T1", 1, 1, "dialogue", "s", {})], [W, {**W, "word": "材料", "pinyin": "cáiliào"}], [], [])
    calls = []

    def llm(prompt):
        calls.append(prompt)
        if "Word: 材料" in prompt:
            return {**GOOD, "pinyin": "cái liào", "examples": [{"zh": "这些材料很重要。", "en": "a"}, {"zh": "请准备材料。", "en": "b"}]}
        return GOOD

    with tempfile.TemporaryDirectory() as d:
        cache = Path(d) / "lessons" / "2026-12-18.json"
        cards, failed = a.build_cards(day, cache, llm, out=lambda *x: None)
        assert set(cards) == {"证件", "材料"} and not failed and len(calls) == 2
        cards, failed = a.build_cards(day, cache, llm, out=lambda *x: None)
        assert len(calls) == 2  # nothing regenerated
        a.build_cards(day, cache, llm, regenerate=True, out=lambda *x: None)
        assert len(calls) == 4


def test_failed_word_is_reported_not_fatal():
    day = a.Day([], [W], [], [])
    with tempfile.TemporaryDirectory() as d:
        cards, failed = a.build_cards(day, Path(d) / "c.json", lambda p: bad(pinyin="wrong"), out=lambda *x: None)
        assert not cards and "证件" in failed


def test_unsupported_pos_is_dropped_when_loading():
    lessons = [{"lesson": 1, "sections": [{"text_index": 1, "words": [
        {"word": "性", "pinyin": "xìng", "pos": ["suffix"]}, {"word": "甲", "pinyin": "jiǎ", "pos": ["noun", "suffix"]}]}]}]
    s = a.parse_lessons("4A", lessons)
    assert s[0].words[0]["pos"] == [] and s[0].words[1]["pos"] == ["noun"]
    assert [x["word"] for x in a.select_day(s, set(), []).new_words] == ["甲"]


def test_json_extraction():
    assert oc.extract_json('```json\n{"a": 1}\n```') == '{"a": 1}'
    assert oc.extract_json('Sure! {"a": {"b": 2}} Hope that helps') == '{"a": {"b": 2}}'


def test_generate_json_retries_on_bad_json():
    replies = iter(["not json", '```json\n{"ok": true}\n```'])
    original = oc.generate
    oc.generate = lambda prompt, timeout=oc.TIMEOUT: next(replies)
    try:
        assert oc.generate_json("p") == {"ok": True}
    finally:
        oc.generate = original


def test_generate_json_passes_temperature_only_when_given():
    seen = []
    original = oc.generate
    oc.generate = lambda prompt, timeout=oc.TIMEOUT, **kw: seen.append(kw) or '{"ok": 1}'
    try:
        oc.generate_json("p")
        oc.generate_json("p", temperature=0.1)
    finally:
        oc.generate = original
    assert seen == [{}, {"temperature": 0.1}]


if __name__ == "__main__":
    names = [n for n in dir() if n.startswith("test_")]
    for n in names:
        globals()[n]()
    print(f"{len(names)} tests passed")
