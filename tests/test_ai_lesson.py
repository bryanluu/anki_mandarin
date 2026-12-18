"""Plain-assert tests for the pure logic in ai_lesson.py. Run: python tests/test_ai_lesson.py"""
import json
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts" / "study"))
import ai_lesson as a  # noqa: E402


def w(word, pos=("noun",)):
    return {"word": word, "pinyin": "x", "pos": list(pos), "english": "e"}


def lessons(*texts):
    return [{"lesson": 1, "sections": [{"text_index": i + 1, "text_type": "dialogue", "scene": f"s{i + 1}",
             "grammar": {"name": f"g{i + 1}"}, "words": t} for i, t in enumerate(texts)]}]


def sections(*texts):
    return a.parse_lessons("4A", lessons(*texts))


def test_ids_and_normalize():
    s = sections([w("甲")])
    assert s[0].id == "4A-L01-T1"
    assert a.normalize(" 不 仅 ") == "不仅"
    assert a.normalize("ＡＡ制") == "AA制"


def test_known_and_pos_less_words_are_skipped():
    s = sections([w("甲"), w("乙"), w("丙", pos=()), w("甲")])
    day = a.select_day(s, set(), known=["乙"])
    assert [x["word"] for x in day.new_words] == ["甲"]
    assert [x["word"] for x in day.known_words] == ["乙"]


def test_takes_texts_until_min_new_without_splitting():
    s = sections([w("a1"), w("a2"), w("a3")], [w("b1"), w("b2")], [w("c1"), w("c2")])
    day = a.select_day(s, set(), [], min_new=5, max_new=8)
    assert [x.id for x in day.sections] == ["4A-L01-T1", "4A-L01-T2"]  # 5 new reached
    assert len(day.new_words) == 5


def test_stops_before_overshooting_max():
    s = sections([w("a1"), w("a2")], [w(f"b{i}") for i in range(11)])
    day = a.select_day(s, set(), [], min_new=5, max_new=8)
    assert [x.id for x in day.sections] == ["4A-L01-T1"]
    assert any("under 5" in x for x in day.warnings)


def test_first_text_over_max_warns_but_is_taken():
    s = sections([w(f"a{i}") for i in range(14)])
    day = a.select_day(s, set(), [], max_new=8)
    assert len(day.new_words) == 14 and any("over 8" in x for x in day.warnings)


def test_two_texts_may_run_over_max_by_slack_only():
    s = sections([w(f"a{i}") for i in range(4)], [w(f"b{i}") for i in range(8)], [w("c")])
    assert len(a.select_day(s, set(), [], min_new=5, max_new=8).sections) == 2  # 12 = 8 + 4
    s = sections([w(f"a{i}") for i in range(4)], [w(f"b{i}") for i in range(9)])
    assert len(a.select_day(s, set(), [], min_new=5, max_new=8).sections) == 1  # 13 > 12
    s = sections([w("a")], [w("b")], [w("c")])
    assert len(a.select_day(s, set(), [], min_new=9).sections) == 2  # max 2 texts


def test_completed_and_start_section():
    s = sections([w("a1")], [w("b1")], [w("c1")])
    assert a.select_day(s, {"4A-L01-T1"}, [], min_new=1).sections[0].id == "4A-L01-T2"
    assert a.select_day(s, {"4A-L01-T1"}, [], min_new=1, start="4A-L01-T1").sections[0].id == "4A-L01-T1"


def test_duplicate_word_counts_once():
    s = sections([w("a1"), w("dup")], [w("dup"), w("b1")])
    day = a.select_day(s, set(), [], min_new=9)
    assert [x["word"] for x in day.new_words] == ["a1", "dup", "b1"]


def test_remaining_new():
    s = sections([w("a1")], [w("b1"), w("b2")], [w("b1"), w("c1")])
    assert a.remaining_new(s, set(), [], "4A-L01-T1") == 3


def test_progress_roundtrip():
    with tempfile.TemporaryDirectory() as d:
        p = Path(d) / "progress.json"
        assert a.load_progress(p) == set()
        a.mark_done(["x"], p)
        a.mark_done(["y", "x"], p)
        assert a.load_progress(p) == {"x", "y"}


def test_bad_data_gives_clear_error():
    try:
        a.parse_lessons("4A", [{"lesson": 1, "sections": [{"text_index": 1, "words": [{"word": "x"}]}]}])
    except ValueError as e:
        assert "pinyin" in str(e)
    else:
        raise AssertionError("expected ValueError")


def test_manifest_adds_a_second_book():
    with tempfile.TemporaryDirectory() as d:
        d = Path(d)
        (d / "a.json").write_text(json.dumps(lessons([w("x")])), encoding="utf-8")
        (d / "b.json").write_text(json.dumps(lessons([w("y")])), encoding="utf-8")
        (d / "m.json").write_text(json.dumps([{"id": "4A", "path": "a.json"}, {"id": "4B", "path": "b.json"}]))
        s = a.load_sources(d, d / "m.json")
        assert [x.id for x in s] == ["4A-L01-T1", "4B-L01-T1"]


if __name__ == "__main__":
    names = [n for n in dir() if n.startswith("test_")]
    for n in names:
        globals()[n]()
    print(f"{len(names)} tests passed")
