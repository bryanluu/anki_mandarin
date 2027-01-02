"""Offline tests for step 5h: 'nothing to fix' answers and the Anki limits. Run: python tests/test_fix_limits.py"""
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts" / "study"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import anki_inject as k  # noqa: E402
import exercises as e  # noqa: E402
import test_anki_inject as ta  # noqa: E402

FIX = {"kind": "fix", "word": "适应", "wrong": "我花了两个月才适应到这里的生活。", "right": "我花了两个月才适应这里的生活。",
       "why": "适应 takes its object directly, without 到."}


def no_judge(prompt):
    raise AssertionError("Qwen must not be asked")


def ask(item, answer, llm=no_judge):
    run, out = e.new_run(), []
    with tempfile.TemporaryDirectory() as d:
        e.ask_items([item], run, Path(d) / "l.json", "d", llm, lambda p="": answer, out.append)
    return run["items"][0], "\n".join(out)


def test_with_clean_is_deterministic_and_marks_only_some_fix_items():
    items = [dict(FIX) for _ in range(30)] + [{"kind": "mcq"}]
    flags = [i["clean"] for i in e.with_clean(items, "2026-12-19") if i["kind"] == "fix"]
    assert flags == [i["clean"] for i in e.with_clean(items, "2026-12-19") if i["kind"] == "fix"]
    assert 3 <= sum(flags) <= 20 and "clean" not in items[-1]


def test_a_clean_sentence_shows_the_right_version_and_the_same_instructions():
    wrong_lines, hint = e.prompt_lines(dict(FIX, clean=False))
    clean_lines, hint2 = e.prompt_lines(dict(FIX, clean=True))
    assert wrong_lines[0] == FIX["wrong"] and clean_lines[0] == FIX["right"]
    assert wrong_lines[1] == clean_lines[1] and "type ok if it is already correct" in clean_lines[1] and hint == hint2


def test_ok_on_a_clean_sentence_is_correct_and_enter_skips():
    got, _ = ask(dict(FIX, clean=True), "")
    assert got["how"] == "skipped" and not got["correct"]
    for answer in ("ok", "对", "没问题", "  OK "):
        got, text = ask(dict(FIX, clean=True), answer)
        assert got["correct"] and got["claimed_clean"] and "nothing needed fixing" in text, answer


def test_retyping_a_clean_sentence_is_right_without_qwen():
    got, _ = ask(dict(FIX, clean=True), FIX["right"])
    assert got["correct"] and got["how"] == "exact"


def test_changing_a_clean_sentence_is_judged_on_its_meaning():
    prompts = []
    def judge(verdict, reason):
        def llm(prompt):
            prompts.append(prompt)
            return {"reading": "x", "verdict": verdict, "reason": reason, "better": ""}
        return llm
    better = "我花了两个月才适应了这里的生活。"       # changed, still right (Bryan's 更好 for 比较好, 2026-12-28)
    got, text = ask(dict(FIX, clean=True), better, judge("correct", "Same meaning, natural."))
    assert got["correct"] and got["how"] == "judge" and "It was already correct" in text and "Same meaning" in text
    assert "already correct, with nothing to fix" in prompts[0] and FIX["right"] in prompts[0]   # the judge is told
    got, text = ask(dict(FIX, clean=True), better, judge("acceptable", "A redundant 了."))
    assert got["correct"] and "🟡" in text
    got, text = ask(dict(FIX, clean=True), FIX["wrong"], judge("wrong", "适应 takes no 到."))
    assert not got["correct"] and "already correct" in text and "适应 takes no 到" in text and got["missed"] == ["适应"]
    assert e.result_data(dict(FIX, clean=True), FIX["wrong"], got)["verdict"] == "bad"


def test_ok_on_a_sentence_with_a_mistake_is_wrong_and_explained():
    got, text = ask(dict(FIX, clean=False), "ok")
    assert not got["correct"] and got["claimed_clean"] and "There was a mistake" in text
    assert FIX["right"] in text and FIX["why"] in text and got["missed"] == ["适应"]


def test_ok_keeps_the_shown_sentence_as_your_answer_not_the_word_ok():
    # AM-268: answering a correction with "ok" keeps the sentence shown as your answer, so the
    # web page can diff it against the solution; the log still records that you said "ok".
    for clean, shown in ((True, FIX["right"]), (False, FIX["wrong"])):
        item = dict(FIX, clean=clean)
        got, _ = ask(item, "ok")
        assert got["response"] == "ok"                        # the log keeps what you said
        rd = e.result_data(item, "ok", got)
        assert rd["claimed_clean"] and rd["yours"] == shown     # your answer is the sentence, not "ok"
        assert rd["answer"] == FIX["right"]


def test_a_real_correction_still_works_and_other_kinds_still_skip_on_enter():
    got, text = ask(dict(FIX, clean=False), FIX["right"])
    assert got["correct"] and got["how"] == "exact"
    fill = {"kind": "fill", "word": "材料", "zh": "材料", "en": "x", "pinyin": "p"}
    got, _ = ask(fill, "")
    assert got["how"] == "skipped"


def test_dry_run_says_when_nothing_needs_fixing():
    out = []
    e.show_exercises({"items": [dict(FIX, clean=True)], "warnings": []}, out.append)
    assert "already correct, nothing to fix" in "\n".join(out)


def test_new_limit_covers_older_unseen_cards_and_their_time():
    stats = {"new": 0, "learn": 0, "review": 0, "due": 50, "unseen": 15}
    secs = (9, 8, 3000)
    assert k.plan_limits(stats, 9, secs, 36, 10, 100, older_unseen=0)[0] == 10
    assert k.plan_limits(stats, 9, secs, 36, 10, 100, older_unseen=6)[0] == 15   # the real run: 6 older + 9 today
    with_older = k.plan_limits(dict(stats, due=400), 9, secs, 36, 10, 400, older_unseen=6)
    without = k.plan_limits(dict(stats, due=400), 9, secs, 36, 10, 400, older_unseen=0)
    assert with_older[1] < without[1]                                             # their time comes off the reviews


def test_review_limit_is_capped_and_the_rest_carries_over():
    stats = {"new": 0, "learn": 0, "review": 0, "due": 204, "unseen": 9}
    secs = (9, 8, 3000)
    assert k.plan_limits(stats, 9, secs, 36, 10, 100) [1] == 204             # no cap: old behaviour
    assert k.plan_limits(stats, 9, secs, 36, 10, 100, cap=100) == (10, 100, 104)
    assert k.plan_limits(stats, 9, secs, 36, 10, 100, cap=300)[1] == 204


def test_plan_anki_never_proposes_more_than_the_current_review_limit_by_default():
    fake = ta.FakeAnki(due=204, unseen=15, stats=(10, 0, 100), cfg=(10, 100))
    asked, out = [], []
    k.plan_anki(9, fake, 36, 6, True, lambda p: asked.append(p) or "n", out.append)
    assert asked and "new 10 -> 15" in asked[0] and "reviews 100 -> 100" in asked[0] and "204" not in asked[0]
    asked.clear()
    k.plan_anki(9, fake, 36, 6, True, lambda p: asked.append(p) or "n", out.append, max_reviews=250)
    assert "reviews 100 -> 202" in asked[0]   # raised only because --max-reviews allows it


def test_declining_the_limits_warns_that_todays_cards_will_not_all_show():
    fake = ta.FakeAnki(due=30, unseen=15, stats=(10, 0, 30), cfg=(10, 100))
    out = []
    k.plan_anki(9, fake, 36, 6, True, lambda p: "n", out.append)
    text = "\n".join(out)
    assert "only shows 10 new cards a day" in text and "at least 15" in text
    out.clear()
    k.plan_anki(9, fake, 36, 0, True, lambda p: "n", out.append)       # nothing older: 9 <= 10, no warning
    assert "only shows" not in "\n".join(out)


def test_the_limits_question_carries_its_numbers_for_the_page():
    fake = ta.FakeAnki(due=30, unseen=15, stats=(10, 0, 30), cfg=(10, 100))
    asked = []
    k.plan_anki(9, fake, 36, 6, True, lambda p: asked.append(p) or "n", lambda *_: None)
    limits = asked[0].data["limits"]
    assert limits["new"] == [10, 15] and limits["reviews"][0] == 100 and isinstance(limits["copy"], bool)

if __name__ == "__main__":
    names = [n for n in dir() if n.startswith("test_")]
    for n in names:
        globals()[n]()
    print(f"{len(names)} passed")
