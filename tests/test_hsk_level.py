"""Offline tests for HSK 3.0 level tags. Run: python tests/test_hsk_level.py"""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from generate.generate_tag_payload import changes, summary  # noqa: E402
from utils.hsk_level import level_tag, levels  # noqa: E402
from utils.word_cover import PATH, key  # noqa: E402


def test_levels():
    assert level_tag("饺子") == "HSK1" and level_tag("父母") == "HSK4" and level_tag("锋利") == "HSK7-9"
    assert level_tag("还") == "HSK1"            # listed at several levels: the lowest
    assert level_tag("一大早") is None


def test_related_cards_get_the_level_of_the_listed_word():
    assert level_tag("爬山") == level_tag("爬") == "HSK3"
    assert level_tag("照相机") == level_tag("相机") == "HSK3"
    assert level_tag("地区") == "HSK5"          # covers 区, but is listed itself


def test_every_form_points_to_a_listed_word():
    forms = json.loads(PATH.read_text(encoding="utf-8"))["forms"]
    assert forms and all(key(word) in levels() for word in forms.values())


def test_changes():
    assert changes("父母", ["HSK4", "noun"]) == []
    assert changes("饺子", ["HSK4", "noun"]) == ["HSK1", "-HSK4"]
    assert changes("米", ["HSK3", "HSK4"]) == ["-HSK4"]
    assert changes("一大早", ["HSK5", "lookup"]) == ["-HSK5"]
    assert "饺子" in summary([("饺子", ["HSK4"]), ("父母", ["HSK4"])])[0]


if __name__ == "__main__":
    tests = [t for t in list(globals()) if t.startswith("test_")]
    for t in tests:
        globals()[t]()
    print(f"{len(tests)} passed")
