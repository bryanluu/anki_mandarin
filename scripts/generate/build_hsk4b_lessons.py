#!/usr/bin/env python3
"""
Script: build_hsk4b_lessons.py
Purpose: Make lessons for ai_lesson.py from the old HSK 4B book and the HSK 3.0 words it lacks.

The book (hsk4b_lessons_enriched.json, see extract_hsk4b_lessons.py) gives 50 texts with a topic and
a grammar point. hsk4b_additions.json says which words of the HSK 3.0 list join each text by topic,
which book words to drop (no longer in HSK 4), and where an official grammar point replaces one that
4A already teaches.

Usage: python scripts/generate/build_hsk4b_lessons.py
"""
import csv
import json
import re
import sys
from pathlib import Path

from openpyxl import load_workbook

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from _paths import DATA_DIR  # noqa: E402
from utils.pos_labels import LABELS  # noqa: E402

REFERENCE = DATA_DIR / "reference"
OUTPUT = REFERENCE / "hsk4b_hsk30_lessons.json"
POS = {"名": "noun", "动": "verb", "形": "adjective", "副": "adverb", "量": "measure-word", "代": "pronoun", "介": "preposition",
       "连": "conjunction", "助": "particle", "叹": "interjection", "数": "number"}


def pos_tags(label):
    """"名、（动）" -> ["noun"]: a part of speech in brackets belongs to a higher level."""
    label = re.sub(r"（[^）]*）?", "", label or "")
    if label == "数量":
        return ["number", "measure-word"]
    return [POS[p] for p in label.split("、") if p in POS] or ["expression"]


def read_words():
    """{word: entry} from the master list, joining the parts of speech of words listed twice with one reading."""
    words = {}
    for sheet in load_workbook(REFERENCE / "HSK30_3_4_wordlist.xlsx", read_only=True):
        for _, word, pinyin, english, pos in sheet.iter_rows(min_row=2, values_only=True):
            entry = words.setdefault(word, {"word": word, "pinyin": pinyin, "pos": [], "english": english})
            if entry["pinyin"] == pinyin:
                entry["pos"] += [p for p in pos_tags(pos) if p not in entry["pos"]]
    return words


def read_grammar():
    """{point: (kind, examples)} for level 4."""
    with (REFERENCE / "hsk30_grammar.csv").open(encoding="utf-8-sig") as f:
        return {r["语法内容"].strip(): (r["细目"] or r["类别名称"] or r["类别"], r["例句"].split("\n")) for r in csv.DictReader(f)
                if r["级别"].startswith("四")}


def find_point(grammar, name):
    """The official point with this name, also if it is one of several in an entry (却 in "却、倒")."""
    if name in grammar:
        return grammar[name]
    return next(v for k, v in grammar.items() if name in re.split(r"[、：]", k) or name in k)


def build(book, additions, words, grammar):
    lessons = []
    for lesson in book:
        sections = []
        for s in lesson["sections"]:
            key = f"{lesson['lesson']}.{s['text_index']}"
            point = dict(s["grammar"])
            if key in additions["official_grammar"]:
                name = additions["official_grammar"][key]
                kind, examples = find_point(grammar, name)
                point = {"name": name, "type": kind, "pattern": name, "examples": examples[:3]}
            if key in additions["official_examples"]:
                entry, part = additions["official_examples"][key]
                point["examples"] = [e for e in find_point(grammar, entry)[1] if part in e][:3]
            point["pattern"] = additions["grammar_patterns"].get(key, point["pattern"])
            kept = [{**w, "pos": [p for p in w["pos"] if p in LABELS] or ["expression"]} for w in s["words"] if w["word"] not in additions["drop"]]
            added = [{**words[w], "beyond_syllabus": False} for w in additions["words"].get(key, [])]
            sections.append({**s, "scene": additions["scene"].get(key, s["scene"]), "grammar": point, "words": kept + added})
        lessons.append({"lesson": lesson["lesson"], "sections": sections})
    return lessons


def main():
    def load(name):
        return json.loads((REFERENCE / name).read_text(encoding="utf-8"))
    lessons = build(load("hsk4b_lessons_enriched.json"), load("hsk4b_additions.json"), read_words(), read_grammar())
    OUTPUT.write_text(json.dumps(lessons, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"Saved {OUTPUT}: {sum(len(x['sections']) for x in lessons)} texts, "
          f"{sum(len(s['words']) for x in lessons for s in x['sections'])} words")


if __name__ == "__main__":
    main()
