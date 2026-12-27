"""Offline tests for the dictation-slip check. Run: python tests/test_dictation.py"""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts" / "study"))
import dictation as d  # noqa: E402


def chars(found):
    return [(s["typed"], sorted(c for c, _ in s["choices"])) for s in found]


def test_sounds_come_from_the_hsk_list():
    assert d.toneless("kuǎn") == "kuan" and d.toneless("nǚ") == "nv"
    assert d.sounds_of("宽") == {"kuan": "kuān"} and d.sounds_of("爸") == {"ba": "bà"}
    assert d.syllables("xī'ān", 2, {"xi", "an"}) == ["xī", "ān"] and d.syllables("bàba", 2, {"ba"}) == ["bà", "ba"]
    assert d.close("kuan", "kuan") and d.close("kuan", "guan") and d.close("kuan", "kuai") and not d.close("da", "kuan")


def test_a_character_that_sounds_like_the_solutions_is_a_slip():
    """Bryan's answer, dictated: 款 for 宽 (both kuan)."""
    found = d.slips("这个路很款，所以汽车的速度很快。", "这条路很宽，所以汽车的速度很快。")
    assert [s["at"] for s in found] == [4] and found[0]["typed"] == "款"
    picks = [c for c, _ in found[0]["choices"]]
    assert len(picks) == d.CHOICES and {"款", "宽"} <= set(picks)
    assert ["宽", "kuān"] in found[0]["choices"]


def test_a_real_mistake_is_not_a_slip():
    assert d.slips("这个路很大。", "这条路很宽。") == []    # 大 is a different word, not a mishearing
    assert d.slips("这条路很宽。", "这条路很宽。") == []


def test_without_a_solution_an_unknown_word_with_a_known_sound_alike():
    assert chars(d.slips("我想去鞋校学习")) == [("鞋", sorted(c for c, _ in d.choices("鞋", "学")))]
    assert [s["typed"] for s in d.slips("他门是学生")] == ["门"]
    for fine in ("今天天气很好", "我们一起去吃饭吧", "我觉得这个办法不错", "他在厨房练习做饭"):
        assert d.slips(fine) == [], fine


def test_choices_are_the_same_every_time():
    assert d.choices("款", "宽") == d.choices("款", "宽")



def test_an_answer_that_matches_the_solution_has_no_slips():
    for sentence in ["三天充一次电", "他说话的速度太快了", "这条路很宽", "天气很好"]:
        assert d.slips(sentence, sentence) == [], sentence
    assert [s["typed"] for s in d.slips("这条路很款", "这条路很宽")] == ["款"]


if __name__ == "__main__":
    tests = [v for k, v in sorted(globals().items()) if k.startswith("test_")]
    for t in tests:
        t()
    print(f"{len(tests)} passed")
