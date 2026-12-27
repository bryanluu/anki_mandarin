#!/usr/bin/env python3
"""
Script: ai_lesson.py
Purpose: AI-assisted daily HSK 4 study session (Framework only, needs Ollama).

Picks today's texts and new words, has Qwen write the cards, readings and exercises, then runs the
guided lesson (with a warm-up of items missed earlier) and adds the cards to Anki.

Usage:
    python scripts/study/ai_lesson.py --dry-run
    python scripts/study/ai_lesson.py --dry-run --limit 3      # quick test
    python scripts/study/ai_lesson.py --plan-only              # no Ollama needed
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
import os
import sys
import unicodedata
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path

import requests

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from _paths import DATA_DIR  # noqa: E402
from utils.ollama_client import generate_json, require_ollama  # noqa: E402
from utils.pos_labels import LABELS  # noqa: E402
from utils.word_cover import with_covered  # noqa: E402
from lesson_text import build_lesson_text, show_grammar, show_reading, write_json  # noqa: E402
from exercises import COUNTS, GENERATORS, build_exercises, show_exercises  # noqa: E402
from anki_inject import limits_only, preview  # noqa: E402
from lesson_flow import run_lesson  # noqa: E402
from grammar_notes import build_grammar_notes  # noqa: E402
import names  # noqa: E402
from lesson_guard import Busy, only_lesson  # noqa: E402
from resume import DAY, Place, ask_how, find_place, ignore_parts  # noqa: E402
from generation import Generation  # noqa: E402
from tutor import Tutor, with_tutor  # noqa: E402
from warmup import MAX_ITEMS, build_queue, build_warmup, due_items, fresh_target, load_logs, warmup_today  # noqa: E402

ANKI_URL = "http://localhost:8765"
DECK_NAME = "Keats Mandarin"
REFERENCE_DIR = DATA_DIR / "reference"
SOURCES_FILE = REFERENCE_DIR / "lesson_sources.json"
PROGRESS_FILE = DATA_DIR / "progress.json"
LESSONS_DIR = DATA_DIR / "lessons"
NAMES_FILE = DATA_DIR / "names.json"  # proper nouns Qwen used, shown in grey
STUDY_LOGS_DIR = DATA_DIR / "study_logs"
CONTEXT_TAGS = {"spoken", "written", "formal"}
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
                text_type=sec.get("text_type") or "", scene=sec.get("scene") or "",
                grammar=sec.get("grammar") or {},
                words=[{**w, "pos": [x for x in w["pos"] if x in LABELS]} for w in sec["words"]]))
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


def select_day(sections, completed, known, min_new=5, max_new=8, max_sections=2, start=None, slack=4):
    """Take consecutive texts until the day has min_new new words.

    Texts are never split. A text is added only while the day is under min_new, the
    day has fewer than max_sections texts, and the total stays within max_new + slack.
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
            if len(new) + len(fresh) > max_new + slack:
                break
        day.append(sec)
        new += fresh
        taken |= {normalize(w["word"]) for w in fresh}
    if len(day) == 1 and len(new) > max_new + slack:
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


# ------------------------------------------------------------- card generation

class CardError(Exception):
    pass


def pinyin_key(text):
    """Pinyin without tones, spaces or case, for comparing spellings."""
    decomposed = unicodedata.normalize("NFD", text.lower())
    return "".join(c for c in decomposed if c.isalpha() and not unicodedata.combining(c))


def _has_cjk(text):
    return any("\u4e00" <= c <= "\u9fff" for c in text)


def word_prompt(w, feedback=None):
    pos = ", ".join(w["pos"])
    prompt = f"""You are writing a flashcard for an HSK 4 Mandarin learner.
Word: {w['word']} ({w['pinyin']}). Part(s) of speech: {pos}. Textbook gloss: "{w.get('english', '')}".

Reply with ONLY a JSON object shaped like this:
{{"pinyin": "zhèng jiàn",
 "meanings": [{{"pos": "noun", "gloss": "papers; documents"}}],
 "structure": null,
 "examples": [{{"zh": "...", "en": "..."}}, {{"zh": "...", "en": "..."}}],
 "note": null,
 "context": []}}

Rules:
- pinyin: tone marks, one space between syllables.
- meanings: exactly one entry per part of speech listed above, in that order, using these exact pos names. Each gloss is plain English, at most 6 words.
- structure: a short grammar pattern if the word has a typical one (e.g. "V + 得 + adj"), otherwise null.
- examples: exactly two natural sentences in different situations. Each must contain {w['word']} exactly as written, use simple HSK 3-4 vocabulary, and be at most 20 characters.
- note: one short usage tip, or null.
- context: any of "spoken", "written", "formal" only if clearly true, otherwise []."""
    if feedback:
        prompt += "\n\nYour previous attempt had these problems, fix them:\n- " + "\n- ".join(feedback)
    return prompt


def validate_card(card, w):
    """Return a list of problems (empty if the card is acceptable)."""
    problems = []
    if not isinstance(card, dict):
        return ["reply is not a JSON object"]
    if pinyin_key(str(card.get("pinyin", ""))) != pinyin_key(w["pinyin"]):
        problems.append(f"pinyin must be {w['pinyin']}")
    meanings = card.get("meanings")
    if not isinstance(meanings, list) or {m.get("pos") for m in meanings if isinstance(m, dict)} != set(w["pos"]):
        problems.append(f"meanings must cover exactly these pos: {', '.join(w['pos'])}")
    else:
        for m in meanings:
            gloss = str(m.get("gloss", "")).strip()
            if not gloss or len(gloss) > 60:
                problems.append(f"gloss for {m.get('pos')} is empty or too long")
    examples = card.get("examples")
    if not isinstance(examples, list) or len(examples) != 2:
        problems.append("examples must have exactly two items")
    else:
        for e in examples:
            zh, en = str(e.get("zh", "")), str(e.get("en", "")).strip()
            if w["word"] not in zh:
                problems.append(f"example does not contain {w['word']}: {zh}")
            elif not _has_cjk(zh) or len(zh) > 30:
                problems.append(f"example is not a short Chinese sentence: {zh}")
            if not en:
                problems.append("example is missing its English translation")
    for key in ("structure", "note"):
        if card.get(key) is not None and (not isinstance(card[key], str) or len(card[key]) > 200):
            problems.append(f"{key} must be null or a short string")
    if not set(card.get("context") or []) <= CONTEXT_TAGS:
        problems.append("context may only contain spoken, written, formal")
    return problems


def normalize_card(card, w):
    """Clean, textbook-ordered version of a validated card."""
    by_pos = {m["pos"]: m["gloss"].strip() for m in card["meanings"]}
    return {
        "word": w["word"], "pinyin": " ".join(card["pinyin"].split()), "pos": list(w["pos"]),
        "meanings": [{"pos": p, "gloss": by_pos[p]} for p in w["pos"]],
        "structure": (card.get("structure") or "").strip() or None,
        "examples": [{"zh": e["zh"].strip(), "en": e["en"].strip()} for e in card["examples"]],
        "note": (card.get("note") or "").strip() or None,
        "context": [c for c in (card.get("context") or [])],
    }


def generate_card(w, llm=generate_json, attempts=3):
    """Ask Qwen for a card; retry with the problems listed. Raises CardError if it never passes."""
    feedback, problems = None, []
    for _ in range(attempts):
        try:
            card = llm(word_prompt(w, feedback))
        except ValueError as e:
            problems = [str(e)]
            feedback = None
            continue
        problems = validate_card(card, w)
        if not problems:
            return normalize_card(card, w)
        feedback = problems
    raise CardError("; ".join(problems))


def data_meaning(card):
    """Clean meaning text for data-meaning (no POS labels)."""
    return "; ".join(m["gloss"] for m in card["meanings"])


def header_text(card):
    meanings = "; ".join(f"{LABELS[m['pos']]}: {m['gloss']}" for m in card["meanings"])
    return f"{card['pinyin']} [{meanings}]"


def read_json(path):
    """The file's contents, or {} if it is missing or unreadable."""
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def load_cache(path):
    if Path(path).exists():
        return json.loads(Path(path).read_text(encoding="utf-8")).get("cards", {})
    return {}


def save_cache(path, sections, cards):
    """Save the cards, keeping anything else in the day's file (such as the reading texts)."""
    path = Path(path)
    data = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
    data.update({"sections": sections, "cards": cards})
    write_json(path, data)


def build_cards(day, cache_path, llm=generate_json, limit=None, regenerate=False, out=print):
    """Generate a card for each new word. Cached words are reused; progress is saved per word."""
    cards = {} if regenerate else load_cache(cache_path)
    failed = {}
    words = day.new_words[:limit] if limit else day.new_words
    for i, w in enumerate(words, 1):
        if w["word"] in cards:
            out(f"[{i}/{len(words)}] {w['word']} (cached)")
            continue
        out(f"[{i}/{len(words)}] {w['word']} ...")
        try:
            cards[w["word"]] = generate_card(w, llm)
        except CardError as e:
            failed[w["word"]] = str(e)
            continue
        save_cache(cache_path, [s.id for s in day.sections], cards)
    return cards, failed


def show_card(card):
    print(f"\n{card['word']}  {header_text(card)}")
    if card["structure"]:
        print(f"  structure: {card['structure']}")
    for n, e in enumerate(card["examples"], 1):
        print(f"  {n}. {e['zh']} ({e['en']})")
    if card["note"]:
        print(f"  note: {card['note']}")
    if card["context"]:
        print(f"  context: {', '.join(card['context'])}")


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


def logged_anki_minutes(path):
    """The Anki minutes the day's last lesson planned (from its study log), or None."""
    try:
        runs = json.loads(Path(path).read_text(encoding="utf-8")).get("runs", [])
    except (OSError, ValueError):
        return None
    for run in reversed(runs):
        if run.get("anki_minutes_planned"):
            return run["anki_minutes_planned"]
    return None


def full_screen(plain=False, material=None, tutor=None):
    """The full-screen app, or None when it was not asked for or cannot run here."""
    if plain or not (sys.stdin.isatty() and sys.stdout.isatty()) or os.environ.get("TERM", "dumb") == "dumb":
        return None
    try:
        from tui import StudyApp  # noqa: PLC0415 (prompt_toolkit is only needed here)
    except ImportError as e:
        print(f"⚠️ No full-screen app ({e}). Install it with: pip install --user prompt_toolkit")
        return None
    return StudyApp(material=material, tutor=tutor)


def main(argv=None, screen=None, where="the terminal"):
    """`screen(material, tutor)` gives another screen for the lesson, such as the Telegram chat."""
    parser = argparse.ArgumentParser(description="AI-assisted daily HSK 4 lesson")
    parser.add_argument("--dry-run", action="store_true", help="print everything with answers instead of running the lesson")
    parser.add_argument("--section", help="start from this section id, e.g. 4A-L03-T2")
    parser.add_argument("--date", default=date.today().isoformat(), help="YYYY-MM-DD (default today)")
    parser.add_argument("--min-new", type=int, default=5)
    parser.add_argument("--max-new", type=int, default=8)
    parser.add_argument("--limit", type=int, help="only generate cards for the first N new words (testing; nothing is added to Anki)")
    parser.add_argument("--regenerate", action="store_true", help="ignore cached material for this date")
    parser.add_argument("--restart", action="store_true", help="begin an unfinished lesson again instead of continuing it")
    parser.add_argument("--plan-only", action="store_true", help="skip all generation (no Ollama needed)")
    parser.add_argument("--no-dialogue", action="store_true", help="skip the dialogue, questions and retell")
    parser.add_argument("--slack", type=int, default=4, help="extra new words allowed to keep two texts together")
    parser.add_argument("--skip-exercises", action="store_true", help="material only, no exercises and no warm-up")
    parser.add_argument("--no-warmup", action="store_true", help="skip the warm-up of items missed in earlier lessons")
    parser.add_argument("--no-sync", action="store_true", help="do not sync with AnkiWeb after adding the cards")
    parser.add_argument("--session-minutes", type=int, default=55, help="whole session length; Anki gets what the lesson leaves")
    parser.add_argument("--anki-minutes", type=int, help="fixed Anki time instead of what the lesson leaves")
    parser.add_argument("--no-limits", action="store_true", help="do not offer to set the deck's daily limits")
    parser.add_argument("--max-reviews", type=int, help="highest daily review limit to propose (default: your current setting)")
    parser.add_argument("--no-pause", action="store_true", help="no Enter-to-continue pauses")
    parser.add_argument("--plain", action="store_true", help="print line by line instead of the full-screen app")
    parser.add_argument("--limits-only", action="store_true",
                        help="only size and offer the deck's daily limits for the cards now in the deck, then sync")
    parser.add_argument("--ignore", nargs="*", metavar="DATE PART",
                        help="leave a part of a lesson out of the timing: optional YYYY-MM-DD (default: the most recent) "
                             "and part (e.g. anki); without a part, asks which")
    args = parser.parse_args(argv)
    if args.ignore is not None:  # only the log changes: no lesson, no Ollama, no Anki
        day = next((x for x in args.ignore if DAY.match(x)), None)
        part = next((x for x in args.ignore if not DAY.match(x)), None)
        ignore_parts(STUDY_LOGS_DIR, part=part, day=day)
        return
    if args.limits_only:  # no lesson, no Ollama
        minutes = args.anki_minutes or logged_anki_minutes(STUDY_LOGS_DIR / f"{args.date}.json") or 30
        print(f"Using {minutes} min for Anki" + ("" if args.anki_minutes else " (from this day's lesson; --anki-minutes sets it)"))
        limits_only(anki, minutes, max_reviews=args.max_reviews, sync=not args.no_sync)
        return
    if not args.plan_only:
        require_ollama()

    try:
        sections = load_sources()
    except ValueError as e:
        sys.exit(f"Lesson data error: {e}")
    known = with_covered(deck_words())  # also the words that need no card of their own
    completed = load_progress()
    day = select_day(sections, completed, known, args.min_new, args.max_new, start=args.section, slack=args.slack)
    if not day.sections:
        sys.exit("All lesson sources are finished. Add the next book to lesson_sources.json.")
    left = remaining_new(sections, completed, known, day.sections[-1].id)
    if args.dry_run or args.plan_only:
        show_plan(day, left, args.date)
    ids = [s.id for s in day.sections]
    place = find_place(STUDY_LOGS_DIR, ids, completed, args.date,
                       lambda lesson_date: read_json(LESSONS_DIR / f"{lesson_date}.json").get("sections"))
    restarted, rewrite = args.restart or args.regenerate, args.regenerate
    if restarted:  # --restart keeps the saved material, --regenerate has it written again
        place = Place(args.date if args.regenerate else place.lesson_date)
    # The warm-up is once a day: a lesson continued (or begun again) later the same day doesn't write a new one.
    warmed, warm_answers = warmup_today(STUDY_LOGS_DIR, args.date)
    warm_limit = 0 if warmed else max(0, MAX_ITEMS - warm_answers)
    with_warmup = not (args.no_warmup or args.skip_exercises) and warm_limit > 0
    if args.plan_only:
        if place:
            print(f"Continues the lesson begun on {place.lesson_date}: {len(place.records)} questions answered")
        if with_warmup:
            chosen, waiting = due_items(build_queue(load_logs(STUDY_LOGS_DIR, args.date)), args.date, warm_limit)
            print(f"Warm-up: {len(chosen)} missed items due" + (f" ({waiting} more waiting)" if waiting else ""))
        return

    lesson_words = {}
    for s in sections:
        for w in s.words:
            lesson_words.setdefault(w["word"], {"word": w["word"], "pinyin": w["pinyin"], "pos": list(w["pos"]),
                                                "english": w.get("english", ""), "section": s.id})
    def cache():
        return LESSONS_DIR / f"{place.lesson_date}.json"    # a continued lesson keeps its own material
    warmup_cache = LESSONS_DIR / f"{args.date}.json"        # the warm-up is always today's

    chosen = due_items(build_queue(load_logs(STUDY_LOGS_DIR, args.date)), args.date, warm_limit)[0] if with_warmup else []
    material = Generation()
    writer = names.asking(generate_json, NAMES_FILE, lesson_words)

    def write_warmup(out):
        return build_warmup(STUDY_LOGS_DIR, warmup_cache, args.date, lesson_words, writer, regenerate=args.regenerate, out=out,
                            limit=warm_limit), []

    def write_reading(out):
        result = build_lesson_text(day, cache(), place.lesson_date, writer, regenerate=rewrite, out=out)
        return result, [f"{key} could not be generated: {why}" for key, why in (result.get("failed") or {}).items()]

    def write_cards(out):
        cards, failed = build_cards(day, cache(), writer, limit=args.limit, regenerate=rewrite, out=out)
        return (cards, not failed and args.limit is None), [f"card for {w} could not be generated: {why}" for w, why in failed.items()]

    def write_grammar(out):
        notes, failed = build_grammar_notes(day, cache(), writer, regenerate=rewrite, out=out)
        return notes, [f"notes on {s} could not be written: {why}" for s, why in failed.items()]

    def write_practice(out):
        text_result = material.jobs["reading"].result if "reading" in material else None
        return build_exercises(day, text_result, cache(), place.lesson_date, writer, regenerate=rewrite, out=out), []

    if chosen:
        material.add("warmup", "🔥", "Warm-up", write_warmup, sum(bool(e["fresh"] and fresh_target(e["original"])) for e in chosen))
    if not args.no_dialogue:
        material.add("reading", "📖", "Reading", write_reading, len(day.sections) + 1)
    material.add("words", "🆕", "New words", write_cards, len(day.new_words[:args.limit]))
    material.add("grammar", "📐", "Grammar", write_grammar, sum(1 for s in day.sections if s.grammar))
    if not args.skip_exercises:
        material.add("practice", "✏️", "Practice", write_practice, sum(1 for n in (COUNTS[k] for k in GENERATORS) if n))

    def write_everything():
        """Dry run and plain mode: nothing is shown until all of it is there."""
        print("\n⏳ Generating today's lesson with Qwen. This takes a few minutes the first time; "
              "everything is saved, so a rerun is quick.\n")
        material.out = print
        material.start().wait_all()
        print("\n✅ Lesson ready.")

    if args.dry_run:
        write_everything()
        text_result, exercises, warmup = (material.jobs[k].result if k in material else None for k in ("reading", "practice", "warmup"))
        cards, complete = material.jobs["words"].result or ({}, False)
        if warmup and warmup["items"]:
            waiting = f", {warmup['waiting']} more waiting" if warmup["waiting"] else ""
            show_exercises({"items": warmup["items"], "warnings": []}, title=f"Warm-up: {len(warmup['items'])} items{waiting}")
        if text_result:
            show_reading(text_result, answers=True)
        for w in day.new_words:
            if w["word"] in cards:
                show_card(cards[w["word"]])
        show_grammar(day.sections, material.jobs["grammar"].result)
        if exercises:
            show_exercises(exercises)
        if complete:
            preview(day, cards, args.date, anki, deck_words(), args.anki_minutes or 25, max_reviews=args.max_reviews)
        else:
            print("\nAnki preview skipped: some cards are missing (failed or --limit).")
        return

    def choose():
        """On a new day, ask what to do with an unfinished lesson. Returns False to leave."""
        nonlocal place, restarted, rewrite
        if not place or place.last_day == args.date:
            return True
        how = ask_how(place, day, app.inp if app else input, app.out if app else print)
        if how == "redo":
            place, restarted, rewrite = Place(args.date), True, True
        return how != "stop"

    def lesson(app=None):
        if not choose():
            return None
        if app:
            material.start()  # in the background: each section waits for its own part
        else:
            write_everything()
        ui = {"inp": app.inp, "out": app.out, "screen": app} if app else {"inp": with_tutor(input, print, tutor)}
        return run_lesson(day, left, args.date, None, {}, None, anki=anki, deck_words=deck_words,
                          lesson_words=lesson_words, make_card=generate_card, max_reviews=args.max_reviews,
                          mark_done=mark_done, log_path=STUDY_LOGS_DIR / f"{args.date}.json", llm=generate_json,
                          session_minutes=args.session_minutes, anki_minutes=args.anki_minutes,
                          offer_limits=not args.no_limits, sync=not args.no_sync, material=material,
                          pause=not args.no_pause, warmup_items=len(chosen),
                          place=place, restarted=restarted, tutor=tutor, **ui)
    try:
        with only_lesson(where):  # one lesson at a time, whichever screen it runs on
            names.load(STUDY_LOGS_DIR, NAMES_FILE)
            tutor = Tutor()
            app = screen(material, tutor) if screen else full_screen(args.plain, material, tutor)
            if app is not None and hasattr(app, "on_ignore"):  # :ignore at the app's last screen
                app.on_ignore = lambda inp, out: ignore_parts(STUDY_LOGS_DIR, inp, out)
            app.run(lesson) if app else lesson()
    except Busy as e:
        sys.exit(f"A lesson is already running in {e}. Finish or stop it there first.")
    except KeyboardInterrupt:
        sys.exit("\nStopped. The answers so far are in the study log.")


if __name__ == "__main__":
    main()
