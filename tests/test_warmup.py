"""Offline tests for warmup.py. Run: python tests/test_warmup.py"""
import json
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts" / "study"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import exercises as e  # noqa: E402
import test_lesson_flow as tf  # noqa: E402
import warmup as wu  # noqa: E402

TR = {"kind": "translate", "word": "材料", "zh": "我需要材料。", "en": "I need materials."}
FILL = {"kind": "fill", "word": "材料", "pinyin": "cáiliào", "zh": "我需要很多材料。", "en": "I need many materials."}
FIX = {"kind": "fix", "word": "材料", "wrong": "我需要一位材料。", "right": "我需要一份材料。", "why": "份"}
REARRANGE = {"kind": "rearrange", "chunks": ["我", "明天", "在家", "看", "电影"], "zh": "我明天在家看电影", "en": "x",
             "shuffled": ["看", "我", "明天", "在家", "电影"]}
REPLY = {"kind": "reply", "lines": [{"speaker": "A", "zh": "你好"}, {"speaker": "B", "zh": "我有材料。"}], "blank": 1,
         "zh": "我有材料。", "en": "x", "words": ["材料"]}
CLOZE = {"kind": "cloze", "text": "他在厨房练习。", "cloze": "他在____（chúfáng）____（liànxí）。",
         "blanks": [{"answer": "厨房", "pinyin": "chúfáng"}, {"answer": "练习", "pinyin": "liànxí"}]}
MCQ = {"kind": "mcq", "q": "?", "options": ["a", "b", "c", "d"], "answer": "A", "answer_text": "a"}
NEW = {"items": [{"word": "材料", "zh": "这些材料很重要。", "en": "These materials are important."}]}


def rec(item, correct=False, how="exact", missed=(), warmup=None):
    out = {"kind": item["kind"], "correct": correct, "how": how, "missed": list(missed), "item": item}
    return {**out, "warmup": warmup, "item": {**item, "warmup": warmup}} if warmup else out


def log(day, *records):
    return {"date": day, "runs": [{"started": day, "items": list(records)}]}


def queue(*logs):
    return wu.build_queue(logs)


def save(folder, *logs):
    for entry in logs:
        (Path(folder) / f"{entry['date']}.json").write_text(json.dumps(entry, ensure_ascii=False), encoding="utf-8")


def quiet(*_):
    pass


def no_llm(prompt):
    raise AssertionError("Qwen must not be called")


def broken_llm(prompt):
    raise ValueError("bad reply")


TID = wu.item_id(TR)


def test_what_enters():
    q = queue(log("2026-12-18", rec(TR, how="judge"), rec(FILL, how="skipped"), rec(FIX, how="judge_failed"),
                  rec(REARRANGE, correct=True), rec(REPLY, how="flagged"), rec(MCQ)))
    assert [x["item"]["kind"] for x in q] == ["translate", "fill", "fix"]
    assert {x["due"] for x in q} == {"2026-12-19"}


def test_same_miss_twice_is_one_entry():
    assert len(queue(log("2026-12-18", rec(TR), rec(TR)), log("2026-12-20", rec(TR)))) == 1


def test_schedule():
    miss = log("2026-12-18", rec(TR))
    one = queue(miss, log("2026-12-19", rec(TR, True, warmup=TID)))[0]
    assert (one["due"], one["corrects"], one["fresh"]) == ("2026-12-22", 1, True)
    assert queue(miss, log("2026-12-19", rec(TR, True, warmup=TID)), log("2026-12-22", rec(TR, True, warmup=TID))) == []


def test_a_miss_in_between_keeps_the_first_correct_and_asks_the_missed_item():
    fresh = {**TR, "zh": "材料在这儿。", "fresh": True}
    logs = [log("2026-12-30", rec(TR)), log("2026-12-31", rec(TR, True, warmup=TID)), log("2027-01-03", rec(fresh, warmup=TID))]
    entry = queue(*logs)[0]
    assert (entry["due"], entry["corrects"], entry["fresh"]) == ("2027-01-04", 1, False)
    assert entry["item"]["zh"] == "材料在这儿。" and "warmup" not in entry["item"]
    assert queue(*logs, log("2027-01-04", rec(fresh, True, warmup=TID))) == []


def test_flagging():
    miss = log("2026-12-18", rec(TR))
    assert queue(miss, log("2026-12-19", rec(TR, how="flagged", warmup=TID)), log("2026-12-20", rec(TR))) == []  # for good
    bad = {**TR, "zh": "材料坏了。", "fresh": True}
    right = log("2026-12-19", rec(TR, True, warmup=TID))
    entry = queue(miss, right, log("2026-12-22", rec(bad, how="flagged", warmup=TID)))[0]
    assert (entry["due"], entry["corrects"], entry["fresh"], entry["item"]["zh"]) == ("2026-12-23", 1, True, TR["zh"])
    entry = queue(miss, right, log("2026-12-22", rec(bad, warmup=TID)), log("2026-12-23", rec(bad, how="flagged", warmup=TID)))[0]
    assert entry["fresh"] and entry["item"]["zh"] == TR["zh"]  # missed first, flagged later


def test_limit_order_and_waiting():
    items = [{**TR, "zh": f"材料{c}。"} for c in "一二三四五六七八"]
    q = queue(log("2026-12-18", *map(rec, items[1:])), log("2026-12-17", rec(items[0])))
    chosen, waiting = wu.due_items(q, "2026-12-19")
    assert [x["item"]["zh"] for x in chosen] == [i["zh"] for i in items[:6]] and waiting == 2
    assert wu.due_items(q, "2026-12-17") == ([], 0)


def test_reading_items_never_come_back():
    """Comprehension and the retell cloze need the reading, which is forgotten by the next day."""
    assert queue(log("2026-12-18", rec(CLOZE, missed=["练习"]), rec(MCQ))) == []


def test_logs_are_read_up_to_the_date_and_a_broken_one_is_skipped():
    with tempfile.TemporaryDirectory() as d:
        save(d, log("2026-12-18", rec(TR)), log("2026-12-25", rec(FILL)))
        (Path(d) / "2026-12-19.json").write_text("{broken")
        (Path(d) / "2026-12-20.json").write_text("[]")
        said = []
        assert [x["date"] for x in wu.load_logs(d, "2026-12-20", said.append)] == ["2026-12-18"]
        assert len(said) == 2 and "2026-12-19.json" in said[0]
        assert wu.load_logs(Path(d) / "none", "2026-12-20") == []


def build(logs, date, llm, words=None, cache=None, **kw):
    with tempfile.TemporaryDirectory() as d:
        save(d, *logs)
        before = {p.name: p.read_bytes() for p in Path(d).iterdir()}
        got = wu.build_warmup(d, cache or Path(d) / "sub" / "c.json", date, words, llm, out=quiet, **kw)
        assert {p.name: p.read_bytes() for p in Path(d).glob("*.json")} == before  # the logs never change
        return got


def test_first_review_is_the_same_item_without_qwen_and_rearrange_is_shuffled():
    got = build([log("2026-12-18", rec(TR), rec(REARRANGE))], "2026-12-19", no_llm)["items"]
    assert got[0] == {**TR, "warmup": TID}
    assert got[1]["shuffled"] != REARRANGE["chunks"] and sorted(got[1]["shuffled"]) == sorted(REARRANGE["chunks"])


def after_one_correct(item, **kw):
    key = wu.item_id(item)
    return [log("2026-12-18", rec(item, **kw)), log("2026-12-19", rec(item, True, warmup=key))]


def test_fresh_items_per_kind():
    for item, kind in ((TR, "translate"), (FILL, "fill"), (REPLY, "translate")):
        got = build(after_one_correct(item), "2026-12-22", lambda p: NEW)["items"][0]
        assert got["kind"] == kind and got["fresh"] and got["zh"] == "这些材料很重要。" and got["warmup"] == wu.item_id(item)
    fix = {"items": [{"word": "材料", "wrong": "他有三位材料。", "right": "他有三份材料。", "en": "He has three documents.", "why": "w"}]}
    got = build(after_one_correct(FIX), "2026-12-22", lambda p: fix)["items"][0]
    assert got["right"] == "他有三份材料。" and isinstance(got["clean"], bool)


def test_kinds_without_one_word_stay_the_same():
    for item, kw in ((REARRANGE, {}), ({**REPLY, "words": []}, {})):
        got = build(after_one_correct(item, **kw), "2026-12-22", no_llm)
        assert got["items"][0]["kind"] == item["kind"] and not got["warnings"]


def test_fallback_to_the_same_item():
    same = {"items": [{"word": "材料", "zh": TR["zh"], "en": TR["en"]}]}
    for llm in (broken_llm, lambda p: same):
        got = build(after_one_correct(TR), "2026-12-22", llm)
        assert got["items"][0]["zh"] == TR["zh"] and "asked again" in got["warnings"][0]


def test_fresh_items_are_cached_next_to_the_rest():
    with tempfile.TemporaryDirectory() as d:
        cache = Path(d) / "c.json"
        cache.write_text('{"cards": {"x": 1}}')
        first = build(after_one_correct(TR), "2026-12-22", lambda p: NEW, cache=cache)
        assert build(after_one_correct(TR), "2026-12-22", no_llm, cache=cache) == first
        assert json.loads(cache.read_text(encoding="utf-8"))["cards"] == {"x": 1}
        build(after_one_correct(TR), "2026-12-22", lambda p: NEW, cache=cache, regenerate=True)


def test_lesson_asks_it_before_the_reading_and_scores_it_apart():
    old = {**TR, "zh": "这些材料是他的。"}  # not a sentence of the test lesson, which would be missed again later
    key = wu.item_id(old)
    warm = {"items": [{**old, "warmup": key}], "waiting": 2, "warnings": []}
    with tempfile.TemporaryDirectory() as d:
        result, out, *_ = tf.run(d, ["", "这些材料是他的"] + [""] * 60, warmup=warm)
        assert (out.index("HSK 4 lesson") < out.index("🔥  Warm-up   1 missed earlier · 2 more waiting") < out.index("📖  Reading 1/1"))
        assert "🔥 Warm-up  1 min" in out and "🔥 Warm-up: 1/1 correct" in out and "(plan 1, " in out
        done = [i for i in result["items"] if not i.get("warmup")]
        assert f"🎯 Result: 0/{len(done)} correct" in out
        assert result["items"][0]["warmup"] == key and result["timing"]["plan_minutes"]["anki"] == 27
        # the saved log feeds the next warm-up: one correct answer, next due in three days
        saved = json.loads((Path(d) / "log.json").read_text(encoding="utf-8"))
        entry = [x for x in queue(log("2026-12-17", rec(old)), saved) if x["id"] == key][0]
        assert (entry["corrects"], entry["due"]) == (1, "2026-12-21")
        assert result["passed"][0] == "warmup"  # a lesson continued later today skips it


def test_the_warm_up_is_once_a_day():
    def day(*runs):
        with tempfile.TemporaryDirectory() as d:
            (Path(d) / "2026-12-26.json").write_text(json.dumps({"runs": list(runs)}), encoding="utf-8")
            return wu.warmup_today(d, "2026-12-26")
    with tempfile.TemporaryDirectory() as d:
        assert wu.warmup_today(d, "2026-12-26") == (False, 0)  # no lesson yet today
    two = [{"item": TR, "warmup": "a"}, {"item": TR, "warmup": "b"}, {"item": TR}]
    assert day({"items": two, "passed": []}) == (False, 2)  # stopped during it: the rest is still asked
    assert day({"items": two, "passed": ["warmup"]}) == (True, 2)
    assert day({"items": two, "passed": ["reading:4A-L04-T4"]}, {"items": [], "passed": []}) == (True, 2)  # an older log


def test_a_warm_up_stopped_part_way_asks_only_the_rest_of_the_day():
    entries = [{"id": str(i), "due": "2026-12-26", "item": TR} for i in range(8)]
    assert len(wu.due_items(entries, "2026-12-26", wu.MAX_ITEMS - 2)[0]) == 4


def test_stopping_the_warm_up_stops_the_lesson_and_logs_only_what_was_asked():
    warm = {"items": [{**TR, "warmup": TID}], "waiting": 0, "warnings": []}
    with tempfile.TemporaryDirectory() as d:
        result, out, *_ = tf.run(d, ["", ":q", "n"], warmup=warm)
    assert "Lesson stopped" in out and result["items"] == [] and "Reading 1/1" not in out


def test_nothing_due_shows_nothing():
    for warm in (None, {"items": [], "waiting": 0, "warnings": []}):
        with tempfile.TemporaryDirectory() as d:
            result, out, *_ = tf.run(d, [""] * 60, warmup=warm)
        assert "Warm-up" not in out and result["timing"]["plan_minutes"]["anki"] == 28


def test_an_old_correction_without_its_meaning_gets_one_once():
    asked = []
    def llm(prompt):
        asked.append(prompt)
        return {"en": "I need a document."}
    with tempfile.TemporaryDirectory() as d:
        cache = Path(d) / "c.json"
        got = build([log("2026-12-18", rec(FIX))], "2026-12-19", llm, cache=cache)["items"][0]
        assert got["en"] == "I need a document." and FIX["right"] in asked[0]
        again = build([log("2026-12-18", rec(FIX))], "2026-12-19", no_llm, cache=cache)["items"][0]
        assert again["en"] == "I need a document." and len(asked) == 1        # kept with the day's warm-up
    with_meaning = {**FIX, "en": "I need a document."}
    assert build([log("2026-12-18", rec(with_meaning))], "2026-12-19", no_llm)["items"][0]["en"] == "I need a document."
    assert build([log("2026-12-18", rec(FIX))], "2026-12-19", broken_llm)["items"][0]["en"] == ""   # still asked

if __name__ == "__main__":
    names = [n for n in list(globals()) if n.startswith("test_")]
    for n in names:
        globals()[n]()
    print(f"{len(names)} passed")
