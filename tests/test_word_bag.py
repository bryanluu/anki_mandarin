"""Offline tests for the word bag. Run: python tests/test_word_bag.py"""
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts" / "study"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import exercises as e  # noqa: E402
import test_lesson_flow as tf  # noqa: E402
import test_warmup as tw  # noqa: E402


def words(section, *names):
    return {n: {"word": n, "pos": ["noun"], "section": section} for n in names}


LESSON = {**words("T1", "材料", "申请", "成绩", "压力", "证件", "宿舍"), **words("T2", "厨房", "练习", "房东", "房租", "小区", "安静")}


def test_bag_has_the_answer_and_others_from_the_same_text():
    bag = e.word_bag(tw.FILL, LESSON, ["房东"])
    assert len(bag) == 5 and "材料" in bag and set(bag) <= set(words("T1", "材料", "申请", "成绩", "压力", "证件", "宿舍"))
    assert bag == e.word_bag(dict(tw.FILL), LESSON, ["房东"])  # always in the same order


def test_cloze_bag_has_every_answer_plus_three():
    bag = e.word_bag(tw.CLOZE, LESSON)
    assert len(bag) == 5 and {"厨房", "练习"} <= set(bag)
    later = {**tw.CLOZE, "blanks": tw.CLOZE["blanks"][1:]}  # a warm-up that only asks 练习
    assert "厨房" not in e.word_bag(later, LESSON)  # it is in the text already


def test_todays_words_fill_up_the_bag_and_visible_words_stay_out():
    bag = e.word_bag(tw.FILL, None, ["材料", "厨房", "练习", "需要"])
    assert sorted(bag) == sorted(["材料", "厨房", "练习"])
    assert e.word_bag(tw.FILL) == ["材料"] and e.bag_line({"bag": ["材料"]}) == []


def test_order_does_not_give_the_cloze_away():
    items = [{**tw.CLOZE, "blanks": [{"answer": a}, {"answer": b}], "text": f"{a}{b}"} for a in LESSON for b in LESSON if a != b]
    same = sum(e.word_bag(i, LESSON).index(i["blanks"][0]["answer"]) < e.word_bag(i, LESSON).index(i["blanks"][1]["answer"]) for i in items)
    assert 0.3 < same / len(items) < 0.7


def test_which_questions_show_it():
    shown = {i["kind"]: e.prompt_lines(i) for i in e.with_bags([tw.FILL, tw.CLOZE, tw.TR, tw.FIX, tw.REARRANGE, tw.REPLY, tw.MCQ], LESSON)}
    for kind, (lines, hint) in shown.items():
        assert any(str(line).startswith("🎒") for line in lines) is (kind in ("fill", "cloze", "translate")), kind
    assert shown["translate"][1] == "Chinese sentence, using 材料" == e.prompt_lines(tw.TR)[1]   # the word it checks for
    assert e.prompt_lines({**tw.TR, "word": ""})[1] == "Chinese sentence"
    item = e.with_bags([tw.FILL], LESSON)[0]
    assert e.prompt_lines(item)[0][-1] == e.prompt_lines(item, pinyin=True)[0][-1]
    assert "bag" not in tw.FILL


def test_lesson_and_warm_up_questions_have_bags():
    warm = {"items": [{**tw.FILL, "warmup": "x"}], "waiting": 0, "warnings": []}
    with tempfile.TemporaryDirectory() as d:
        run, out, *_ = tf.run(d, [""] * 60, warmup=warm, lesson_words=LESSON)
    assert all(len(i["item"]["bag"]) > 1 for i in run["items"] if i["kind"] in e.BAG_KINDS)
    assert out.count("🎒") == sum(i["kind"] in e.BAG_KINDS for i in run["items"]) >= 4


if __name__ == "__main__":
    names = [n for n in list(globals()) if n.startswith("test_")]
    for n in names:
        globals()[n]()
    print(f"{len(names)} passed")
