"""Scene lines in the reference lesson data are Chinese only. Run: python tests/test_scene_language.py"""
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
REFERENCE = ROOT / "data" / "reference"
LATIN = re.compile(r"[A-Za-z]")
CJK = re.compile(r"[\u4e00-\u9fff]")


def scenes():
    """(source id, lesson, text index, scene) for every section of every lesson source."""
    manifest = json.loads((REFERENCE / "lesson_sources.json").read_text(encoding="utf-8"))
    for source in manifest:
        path = REFERENCE / source["path"]
        assert path.exists(), f"missing lesson file for source {source['id']}: {path}"
        lessons = json.loads(path.read_text(encoding="utf-8"))
        for lesson in lessons:
            for sec in lesson["sections"]:
                yield source["id"], lesson["lesson"], sec["text_index"], sec.get("scene") or ""


def test_scenes_have_no_english():
    """The book prints some scene lines bilingually ("中文。English."); only the Chinese
    belongs in the data. English mixed into a scene line showed up in the reading's
    scene line (AM-234), so guard every lesson source against it."""
    bad = [(src, les, idx, s) for src, les, idx, s in scenes() if LATIN.search(s)]
    assert not bad, f"scenes with latin letters: {bad}"


def test_scenes_are_chinese_when_present():
    for src, les, idx, s in scenes():
        assert s == "" or CJK.search(s), f"scene without chinese: {src} L{les:02d} T{idx}: {s!r}"


if __name__ == "__main__":
    test_scenes_have_no_english()
    test_scenes_are_chinese_when_present()
    print("ok")
