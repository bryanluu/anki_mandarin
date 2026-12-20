"""Offline tests for the lessons made from the old 4B book. Run: python tests/test_hsk4b_lessons.py"""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT / "scripts" / "study"))
import ai_lesson as a  # noqa: E402
import lesson_text as lt  # noqa: E402
from generate import build_hsk4b_lessons as b  # noqa: E402
from generate import extract_hsk4b_lessons as x  # noqa: E402

REFERENCE = ROOT / "data" / "reference"
ADDITIONS = json.loads((REFERENCE / "hsk4b_additions.json").read_text(encoding="utf-8"))


def sections():
    return a.parse_lessons("4B", json.loads(b.OUTPUT.read_text(encoding="utf-8")))


def test_merge_joins_pages_and_pairs_text_with_note():
    word = {"word": "勺(子)", "pinyin": "sháo (zi)", "pos": "n.", "english": "spoon"}
    pages = [{"texts": [{"number": 2, "title": "T", "dialogue": True, "words": [word]}], "notes": []},
             {"texts": [], "notes": [{"number": 2, "name": "够", "examples": ["a"]}]},
             {"texts": [], "notes": [{"number": 2, "name": "", "examples": ["x"]}, {"number": 2, "name": "够", "examples": ["a", "b"]}]}]
    (section,) = x.merge(14, pages)["sections"]
    assert section["words"][0]["word"] == "勺子" and section["words"][0]["pinyin"] == "sháozi" and section["words"][0]["pos"] == ["noun"]
    assert section["grammar"]["examples"] == ["a", "b"] and section["text_index"] == 2


def test_pos_tags():
    assert b.pos_tags("名、（动）") == ["noun"] and b.pos_tags("副、（动、形）") == ["adverb"]
    assert b.pos_tags("数量") == ["number", "measure-word"] and b.pos_tags("") == ["expression"]
    assert x.pos_tags("num.-m.") == ["number", "measure-word"]


def test_every_text_is_usable():
    found = sections()
    assert len(found) == 50 and len({s.id for s in found}) == 50
    for s in found:
        assert s.scene and s.grammar["name"] and len(s.grammar["examples"]) >= 2, s.id
        assert all(w["pos"] and w["pinyin"] and w["english"] for w in s.words), s.id
        good = [e for e in s.grammar["examples"] if not lt.missing_markers(e, lt.grammar_markers(s.grammar))]
        assert len(good) >= 2, (s.id, s.grammar)


def test_every_word_is_placed_once_and_dropped_words_are_gone():
    words = [w["word"] for s in sections() for w in s.words]
    added = [w for group in ADDITIONS["words"].values() for w in group]
    assert len(added) == len(set(added)) == 191 and all(words.count(w) == 1 for w in added)
    assert not set(words) & set(ADDITIONS["drop"])


def test_the_file_is_up_to_date():
    book = json.loads(x.OUTPUT.read_text(encoding="utf-8"))
    built = b.build(book, ADDITIONS, b.read_words(), b.read_grammar())
    assert built == json.loads(b.OUTPUT.read_text(encoding="utf-8"))


if __name__ == "__main__":
    tests = [t for t in list(globals()) if t.startswith("test_")]
    for t in tests:
        globals()[t]()
    print(f"{len(tests)} passed")
