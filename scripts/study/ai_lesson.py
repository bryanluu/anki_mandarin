#!/usr/bin/env python3
"""
Script: ai_lesson.py
Purpose: AI-assisted daily HSK 4 study session (Framework only, needs Ollama).

Build status: step 1 of 6. Loads the textbook lessons, reads your deck, and picks
today's texts and new words. Read-only: nothing is written to Anki or to disk yet.

Usage:
    python scripts/study/ai_lesson.py --dry-run
    python scripts/study/ai_lesson.py --section 4A-L03-T2 --min-new 5 --max-new 8

Lesson sources are listed in data/reference/lesson_sources.json, in order:
    [{"id": "4A", "path": "hsk4_lessons_enriched.json"}]
Add 4B later with one more line. Each file is a list of lessons:
    {"lesson": 1, "sections": [{"text_index": 1, "text_type": "dialogue", "scene": "...",
      "grammar": {...}, "words": [{"word": "...", "pinyin": "...", "pos": [...], "english": "..."}]}]}
"""
import argparse
import json
import math
import sys
import unicodedata
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path

import requests

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from _paths import DATA_DIR  # noqa: E402

ANKI_URL = "http://localhost:8765"
DECK_NAME = "Keats Mandarin"
REFERENCE_DIR = DATA_DIR / "reference"
SOURCES_FILE = REFERENCE_DIR / "lesson_sources.json"
PROGRESS_FILE = DATA_DIR / "progress.json"
DEFAULT_SOURCES = [{"id": "4A", "path": "hsk4_lessons_enriched.json"}]


# ---------------------------------------------------------------- lesson data

@dataclass
class Section:
    id: str
    lesson: int
    text: int
    text_type: str
    scene: str
    grammar: dict
    words: list = field(default_factory=list)


def normalize(text):
    """Key used to compare words: NFKC, no whitespace."""
    return "".join(unicodedata.normalize("NFKC", text).split())


def load_sources(reference_dir=REFERENCE_DIR, sources_file=SOURCES_FILE):
    """Return all sections from every lesson source, in manifest order."""
    if Path(sources_file).exists():
        manifest = json.loads(Path(sources_file).read_text(encoding="utf-8"))
    else:
        manifest = DEFAULT_SOURCES
    sections = []
    for source in manifest:
        path = Path(reference_dir) / source["path"]
        if not path.exists():
            raise ValueError(f"Lesson file for {source['id']} not found: {path}")
        sections += parse_lessons(source["id"], json.loads(path.read_text(encoding="utf-8")), path)
    ids = [s.id for s in sections]
    if len(ids) != len(set(ids)):
        raise ValueError("Duplicate section ids across lesson sources")
    return sections


def parse_lessons(source_id, lessons, path="<memory>"):
    if not isinstance(lessons, list):
        raise ValueError(f"{path}: expected a list of lessons")
    sections = []
    for lesson in lessons:
        for key in ("lesson", "sections"):
            if key not in lesson:
                raise ValueError(f"{path}: lesson is missing '{key}'")
        for sec in lesson["sections"]:
            for key in ("text_index", "words"):
                if key not in sec:
                    raise ValueError(f"{path}: lesson {lesson['lesson']} section is missing '{key}'")
            for w in sec["words"]:
                for key in ("word", "pinyin", "pos"):
                    if key not in w:
                        raise ValueError(f"{path}: word {w.get('word', '?')} is missing '{key}'")
            sections.append(Section(
                id=f"{source_id}-L{int(lesson['lesson']):02d}-T{sec['text_index']}",
                lesson=int(lesson["lesson"]), text=sec["text_index"],
                text_type=sec.get("text_type", ""), scene=sec.get("scene", ""),
                grammar=sec.get("grammar") or {}, words=sec["words"]))
    return sections


# ------------------------------------------------------------------- progress

def load_progress(path=PROGRESS_FILE):
    if not Path(path).exists():
        return set()
    return set(json.loads(Path(path).read_text(encoding="utf-8")).get("completed", []))


def mark_done(section_ids, path=PROGRESS_FILE):
    """Record sections as completed (called after a lesson's cards are added)."""
    done = load_progress(path) | set(section_ids)
    Path(path).parent.mkdir(exist_ok=True)
    Path(path).write_text(json.dumps({"completed": sorted(done)}, ensure_ascii=False, indent=2), encoding="utf-8")


# ------------------------------------------------------------------ selection

@dataclass
class Day:
    sections: list
    new_words: list
    known_words: list
    warnings: list


def _fresh(section, taken):
    """Words of this section worth a card: has a POS and is not known or already taken."""
    out, keys = [], set()
    for w in section.words:
        key = normalize(w["word"])
        if w["pos"] and key not in taken and key not in keys:
            out.append(w)
            keys.add(key)
    return out


def select_day(sections, completed, known, min_new=5, max_new=8, max_sections=3, start=None):
    """Take consecutive texts until the day has min_new new words.

    Texts are never split. A text is added only while the day is under min_new, the
    day has fewer than max_sections texts, and the total stays within max_new + 2.
    The first text is always taken, with a warning if it alone is over max_new.
    """
    ids = [s.id for s in sections]
    if start:
        if start not in ids:
            raise ValueError(f"Unknown section {start}")
        pool = sections[ids.index(start):]
    else:
        pool = [s for s in sections if s.id not in completed]
    taken = {normalize(k) for k in known}
    day, new, warnings = [], [], []
    for sec in pool:
        fresh = _fresh(sec, taken)
        if day:
            if len(day) >= max_sections or len(new) >= min_new:
                break
            if len(new) + len(fresh) > max_new + 2:
                break
        day.append(sec)
        new += fresh
        taken |= {normalize(w["word"]) for w in fresh}
    if len(new) > max_new + 2:
        warnings.append(f"{len(new)} new words from {day[0].id} alone (over {max_new})")
    if day and len(new) < min_new:
        warnings.append(f"only {len(new)} new words today (under {min_new})")
    known_keys = {normalize(k) for k in known}
    seen, known_words = set(), []
    for sec in day:
        for w in sec.words:
            key = normalize(w["word"])
            if w["pos"] and key in known_keys and key not in seen:
                seen.add(key)
                known_words.append(w)
    return Day(day, new, known_words, warnings)


def remaining_new(sections, completed, known, after):
    """Count unique new words in all texts after `after` (a Day's last section)."""
    ids = [s.id for s in sections]
    pool = sections[ids.index(after) + 1:] if after in ids else []
    pool = [s for s in pool if s.id not in completed]
    taken = {normalize(k) for k in known}
    count = 0
    for sec in pool:
        fresh = _fresh(sec, taken)
        count += len(fresh)
        taken |= {normalize(w["word"]) for w in fresh}
    return count


# ----------------------------------------------------------------------- Anki

def anki(action, **params):
    try:
        r = requests.post(ANKI_URL, json={"action": action, "version": 6, "params": params}, timeout=60).json()
    except requests.exceptions.ConnectionError:
        sys.exit("Error: could not connect to AnkiConnect. Is Anki running?")
    if r["error"]:
        sys.exit(f"AnkiConnect error: {r['error']}")
    return r["result"]


def deck_words():
    """Front/Chinese field of every note in the deck."""
    notes = anki("notesInfo", notes=anki("findNotes", query=f'deck:"{DECK_NAME}"'))
    return [(n["fields"].get("Chinese") or n["fields"]["Front"])["value"].strip() for n in notes]


# ------------------------------------------------------------------------ CLI

def show_plan(day, left, target_date):
    print(f"HSK 4 lesson plan for {target_date}")
    print("Texts:", ", ".join(s.id for s in day.sections))
    for s in day.sections:
        g = s.grammar
        print(f"  {s.id} ({s.text_type}): {s.scene}")
        if g:
            print(f"    grammar: {g.get('name')}  {g.get('pattern', '')}")
    print(f"\nNew words ({len(day.new_words)}):")
    for w in day.new_words:
        print(f"  {w['word']}  {w['pinyin']}  {'/'.join(w['pos'])}  {w.get('english', '')}")
    if day.known_words:
        print(f"\nAlready in your deck ({len(day.known_words)}): " + " ".join(w["word"] for w in day.known_words))
    for warning in day.warnings:
        print(f"Warning: {warning}")
    mid = 6.5
    print(f"\nAfter today: about {left} new words left in the lesson sources, "
          f"roughly {math.ceil(left / mid)} more days.")


def main():
    parser = argparse.ArgumentParser(description="AI-assisted daily HSK 4 lesson")
    parser.add_argument("--dry-run", action="store_true", help="plan only (currently the only mode)")
    parser.add_argument("--section", help="start from this section id, e.g. 4A-L03-T2")
    parser.add_argument("--date", default=date.today().isoformat(), help="YYYY-MM-DD (default today)")
    parser.add_argument("--min-new", type=int, default=5)
    parser.add_argument("--max-new", type=int, default=8)
    args = parser.parse_args()

    try:
        sections = load_sources()
    except ValueError as e:
        sys.exit(f"Lesson data error: {e}")
    known = deck_words()
    completed = load_progress()
    day = select_day(sections, completed, known, args.min_new, args.max_new, start=args.section)
    if not day.sections:
        sys.exit("All lesson sources are finished. Add the next book to lesson_sources.json.")
    left = remaining_new(sections, completed, known, day.sections[-1].id)
    show_plan(day, left, args.date)


if __name__ == "__main__":
    main()
