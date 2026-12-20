#!/usr/bin/env python3
"""
Script: extract_hsk4b_lessons.py
Purpose: Read HSK标准教程4下 (the old HSK 4B book, lessons 11-20) with Qwen's vision, through Ollama.

Each page is sent by itself, which is more reliable than a whole lesson at once, and the replies are
kept in data/hsk4b_pages/, so a stopped run goes on where it was. The pages are then merged into
lessons with five texts each, in the same format as hsk4_lessons_enriched.json, and checked against
the vocabulary list at the back of the book.

Usage:
    python scripts/generate/extract_hsk4b_lessons.py                # all lessons
    python scripts/generate/extract_hsk4b_lessons.py --lesson 11
    python scripts/generate/extract_hsk4b_lessons.py --redo 13 47   # read these PDF pages again
"""
import argparse
import base64
import csv
import json
import re
import subprocess
import sys
import tempfile
import time
import unicodedata
from pathlib import Path

import requests

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from _paths import DATA_DIR, REPO_ROOT  # noqa: E402

PDF = DATA_DIR / "HSK标准教程4下.pdf"
PROMPT = REPO_ROOT / "prompts" / "hsk4b_vision_extraction.txt"
PAGES = DATA_DIR / "hsk4b_pages"
OUTPUT = DATA_DIR / "reference" / "hsk4b_lessons_enriched.json"
OFFSET = 10  # PDF page = book page + 10
STARTS = {11: 2, 12: 15, 13: 28, 14: 42, 15: 56, 16: 72, 17: 86, 18: 100, 19: 114, 20: 127, 21: 141}
INDEX_PAGES = range(151, 165)
INDEX_PROMPT = """This is a page of the vocabulary list at the back of a Chinese textbook. Each table row has: word, pinyin, part of speech (may be empty), English meaning, lesson number (11 to 20). Some tables have an extra last column; ignore it.
Copy every row, in order, exactly as printed. Do not skip or invent rows. Ignore letter headings, the table of abbreviations, and tables without lesson numbers.
Reply with ONLY a JSON object: {"table": "title of the table if printed on this page, else empty", "rows": [["word","pinyin","pos","meaning",11]]}"""
POS = {"n": "noun", "v": "verb", "adj": "adjective", "adv": "adverb", "prep": "preposition", "conj": "conjunction", "part": "particle",
       "m": "measure-word", "num": "number", "pron": "pronoun", "int": "interjection", "onom": "onomatopoeia", "mod": "modal-verb",
       "pref": "prefix", "suf": "suffix"}


def norm(word):
    word = unicodedata.normalize("NFKC", str(word)).replace("*", "")
    return re.sub(r"\s|\(([^)]*)\)", r"\1", word)


def ask(prompt, page):
    with tempfile.TemporaryDirectory() as d:
        subprocess.run(["pdftoppm", "-png", "-r", "150", "-f", str(page), "-l", str(page), str(PDF), f"{d}/p"], check=True)
        image = base64.b64encode(next(Path(d).glob("*.png")).read_bytes()).decode("ascii")
    payload = {"model": "qwen4", "prompt": prompt, "images": [image], "stream": False, "format": "json",
               "options": {"temperature": 0, "num_predict": 6000}}
    reply = requests.post("http://localhost:11434/api/generate", json=payload, timeout=600)
    reply.raise_for_status()
    return json.loads(reply.json()["response"])


def read_page(page, prompt, redo=()):
    path = PAGES / f"{page:03d}.json"
    if path.exists() and page not in redo:
        return json.loads(path.read_text(encoding="utf-8"))
    for attempt in (1, 2):
        started = time.time()
        try:
            data = ask(prompt, page)
            break
        except (ValueError, KeyError) as e:
            print(f"  page {page}: unreadable reply ({e})")
            data = None
    if data is None:
        return {}
    PAGES.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"  page {page}: {len(data.get('texts') or [])} texts, {len(data.get('notes') or [])} notes, "
          f"{len(data.get('rows') or [])} rows ({time.time() - started:.0f} s)", flush=True)
    return data


def pos_tags(label):
    return [POS[p] for p in re.split(r"[^a-z]+", str(label).lower()) if p in POS]


def merge(lesson, pages):
    """One lesson from its pages: text n goes with note n."""
    texts, notes = {}, {}
    for page in pages:
        for t in page.get("texts") or []:
            if t.get("words") and t.get("number") in range(1, 6):
                have = texts.setdefault(t["number"], {**t, "words": []})
                have["words"] += [w for w in t["words"] if norm(w["word"]) not in {norm(x["word"]) for x in have["words"]}]
        for n in page.get("notes") or []:
            if n.get("number") in range(1, 6) and n.get("name"):
                have = notes.setdefault(n["number"], {**n, "examples": []})
                have["examples"] += [e for e in n.get("examples") or [] if e not in have["examples"]]
    sections = []
    for number, t in sorted(texts.items()):
        note = notes.get(number)
        sections.append({
            "text_index": number, "text_type": "dialogue" if t.get("dialogue") else "narrative",
            "scene": t.get("title") or t.get("summary") or None,
            "grammar": {"name": note["name"], "type": note.get("use") or "", "pattern": note.get("pattern") or note["name"],
                        "examples": note["examples"][:3]} if note else None,
            "words": [{"word": norm(w["word"]), "pinyin": re.sub(r"\s*\((\w+)\)", r"\1", w["pinyin"]), "pos": pos_tags(w.get("pos")), "english": w["english"],
                       "beyond_syllabus": bool(w.get("star")) or "*" in w["word"]} for w in t["words"]],
            "warnings": []})
    return {"lesson": lesson, "sections": sections}


def plain(pinyin):
    return re.sub(r"[\s'’·-]", "", str(pinyin)).lower()


def official_pinyin():
    """{word: {pinyin}} from the official HSK 3.0 list."""
    known = {}
    with (DATA_DIR / "reference" / "hsk30_vocabulary.csv").open(encoding="utf-8-sig") as f:
        for r in csv.DictReader(f):
            known.setdefault(re.sub(r"\d+$", "", r["词语"]), set()).add(plain(r["拼音"]))
    return known


def correct_pinyin(lessons, index, official):
    """The book prints each pinyin twice. Where the two readings differ, take the one HSK confirms."""
    for w in (w for lesson in lessons for s in lesson["sections"] for w in s["words"]):
        listed = index.get(w["word"])
        if listed and plain(w["pinyin"]) != plain(listed[1]) and plain(w["pinyin"]) not in official.get(w["word"], ()) \
                and plain(listed[1]) in official.get(w["word"], ()):
            print(f"  corrected {w['word']}: {w['pinyin']} -> {listed[1]}")
            w["pinyin"] = listed[1]


def check(lessons, index):
    """Compare the words with the list at the back of the book (proper nouns left out)."""
    problems = 0
    for lesson in lessons:
        n, found = lesson["lesson"], {}
        for s in lesson["sections"]:
            for w in s["words"]:
                found.setdefault(w["word"], w)
        listed = {w: r for w, r in index.items() if r[4] == n}
        notes = []
        if [s["text_index"] for s in lesson["sections"]] != [1, 2, 3, 4, 5]:
            notes.append(f"texts {[s['text_index'] for s in lesson['sections']]}")
        notes += [f"no grammar in text {s['text_index']}" for s in lesson["sections"] if not s["grammar"]]
        notes += [f"few examples in text {s['text_index']}" for s in lesson["sections"] if s["grammar"] and len(s["grammar"]["examples"]) < 2]
        if set(listed) - set(found):
            notes.append("missing: " + " ".join(sorted(set(listed) - set(found))))
        if set(found) - set(listed):
            notes.append("not in the list: " + " ".join(sorted(set(found) - set(listed))))
        notes += [f"{w}: {found[w]['pinyin']} / {r[1]}" for w, r in listed.items() if w in found and plain(found[w]["pinyin"]) != plain(r[1])]
        notes += [f"{w}: {found[w]['pos']} / {r[2]}" for w, r in listed.items() if w in found and found[w]["pos"] != pos_tags(r[2])]
        problems += len(notes)
        print(f"L{n}: {len(lesson['sections'])} texts, {len(found)} words, {len(listed)} listed" + "".join(f"\n   ⚠️ {x}" for x in notes))
    return problems


def main():
    parser = argparse.ArgumentParser(description="Read the HSK 4B textbook with Qwen's vision")
    parser.add_argument("--lesson", type=int, choices=range(11, 21), help="only this lesson (nothing is saved as the result)")
    parser.add_argument("--redo", type=int, nargs="*", default=[], help="PDF pages to read again")
    args = parser.parse_args()
    prompt, index = PROMPT.read_text(encoding="utf-8"), {}
    print("Vocabulary list")
    for page in INDEX_PAGES:
        data = read_page(page, INDEX_PROMPT, args.redo)
        if page not in (161, 163, 164):  # proper nouns, and compounds of known characters that no text lists
            index.update({norm(r[0]): r for r in data.get("rows", [])})
    lessons = []
    for n in [args.lesson] if args.lesson else range(11, 21):
        print(f"Lesson {n}")
        first, last = STARTS[n] + OFFSET + 1, STARTS[n + 1] + OFFSET - 3  # without the warm-up, application and culture
        lessons.append(merge(n, [read_page(p, prompt, args.redo) for p in range(first, last + 1)]))
    print("\nCheck")
    correct_pinyin(lessons, index, official_pinyin())
    problems = check(lessons, index)
    if not args.lesson:
        OUTPUT.write_text(json.dumps(lessons, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print(f"\nSaved {OUTPUT}, {problems} things to look at")


if __name__ == "__main__":
    main()
