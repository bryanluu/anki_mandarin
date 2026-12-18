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


def test_parse_verdict_accepts_three_levels_and_the_old_shape():
    assert e.parse_verdict({"verdict": "Acceptable"}) == "acceptable"
    assert e.parse_verdict({"verdict": "wrong"}) == "wrong" and e.parse_verdict({"verdict": "correct"}) == "correct"
    assert e.parse_verdict({"correct": True}) == "correct" and e.parse_verdict({"correct": False}) == "wrong"
    assert e.parse_verdict({"verdict": "maybe"}) is None and e.parse_verdict({"correct": "yes"}) is None
    assert e.parse_verdict("nope") is None


def test_judge_prompt_asks_for_meaning_first_and_tolerates_small_slips():
    item = dict(base.TRANS["items"][0], kind="translate")
    prompt = e.judge_prompt(item, "我需要一些材料。")
    for needle in ("Translate the learner's answer into English", '"acceptable"', "Do not mark an answer wrong just because",
                   "The answer must use the word 材料", "never explain in Chinese"):
        assert needle in prompt, needle


def test_acceptable_counts_as_correct_and_shows_a_better_sentence():
    item = dict(base.TRANS["items"][0], kind="translate")
    verdict = {"reading": "She got a scholarship", "verdict": "acceptable", "reason": "Missing 了 but clear.", "better": "我拿到了材料。"}
    g = e.grade(item, "我拿到材料", base.router(judge=verdict))
    assert g["correct"] and g["verdict"] == "acceptable" and g["how"] == "judge" and g["missed"] == []
    shown = []
    feed = iter(["我拿到材料"])
    with tempfile.TemporaryDirectory() as d:
        run = e.run_session({"items": [item], "warnings": []}, Path(d) / "l.json", "d", base.router(judge=verdict),
                            inp=lambda p: next(feed), out=shown.append)
    text = "\n".join(map(str, shown))
    assert "🟡 Accepted, with a small slip: Missing 了 but clear." in text and "More natural: 我拿到了材料。" in text
    assert run["items"][0]["judge"]["reading"] == "She got a scholarship"  # the judge's reading is logged


def test_wrong_verdict_is_not_correct_and_unusable_verdict_is_a_judge_failure():
    item = dict(base.TRANS["items"][0], kind="translate")
    g = e.grade(item, "我需要材料吗好", base.router(judge={"verdict": "wrong", "reason": "r", "better": "我需要材料。"}))
    assert not g["correct"] and g["verdict"] == "wrong" and g["how"] == "judge" and g["missed"] == ["材料"]
    g = e.grade(item, "我需要材料吗好", base.router(judge={"verdict": "maybe"}))
    assert not g["correct"] and g["how"] == "judge_failed"


def test_judge_prompt_calls_out_word_order_as_wrong():
    item = dict(base.TRANS["items"][0], kind="translate")
    prompt = e.judge_prompt(item, "他练习每天。")
    assert "unnatural but understandable word order" not in prompt
    for needle in ("the word order breaks Chinese grammar", "他练习每天", "厨房是大"):
        assert needle in prompt, needle


def test_real_judge_runs_at_low_temperature_but_fake_llms_are_used_as_given():
    item = dict(base.TRANS["items"][0], kind="translate")
    calls = []
    original = e.generate_json
    e.generate_json = lambda prompt, retries=2, temperature=None: calls.append(temperature) or {"verdict": "wrong", "reason": "x"}
    try:
        g = e.grade(item, "我要准备材料。", llm=e.generate_json)  # what the session passes in
        assert g["verdict"] == "wrong" and calls == [e.JUDGE_TEMPERATURE] and e.JUDGE_TEMPERATURE <= 0.2
        e.grade(item, "我要准备材料。")
        assert calls == [e.JUDGE_TEMPERATURE] * 2
    finally:
        e.generate_json = original
    own = []
    e.grade(item, "我要准备材料。", llm=lambda p: own.append(p) or {"verdict": "correct"})
    assert len(own) == 1  # a custom llm gets only the prompt


if __name__ == "__main__":
    names = [n for n in list(globals()) if n.startswith("test_")]
    for n in names:
        globals()[n]()
    print(f"{len(names)} passed")
