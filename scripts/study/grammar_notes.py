"""English notes for the day's grammar points, written by Qwen and cached in the day's lesson file.

Each note says what the point means, its structure with slots, how to use it, and translates the
textbook examples; an example that uses the word another way (并没有: "not at all") gets a word too.
"""
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from utils.ollama_client import generate_json  # noqa: E402
from lesson_text import _load, _save, grammar_forms, grammar_markers  # noqa: E402

KEY = "grammar_notes"
LATIN = re.compile(r"[A-Za-z]{3}")

PROMPT = """You explain a Chinese grammar point to an English-speaking learner at HSK 4 level.

Grammar point: {name}
Pattern: {pattern}
Kind: {kind}
Textbook examples:
{examples}

Reply with ONLY a JSON object, all in English except the Chinese you quote:
{{"meaning": "what the pattern means or does, in one sentence of at most 25 words",
 "structure": "the pattern with its slots, e.g. Subject + verb phrase 1，并 + verb phrase 2",
 "usage": ["2 or 3 tips of at most 20 words each: where it goes in the sentence, spoken or written, what it often goes with, a common mistake"],
 "translations": ["a natural English translation of each example, in order"],
 "other_uses": "if an example uses the same word in a different way (for example 并 before a negative means 'not at all'), say which example and what it means there; in at most 30 words; otherwise an empty string",
 "pinyin": {{"each Chinese word of the pattern, e.g. 于是": "its pinyin with tone marks, one space between syllables, e.g. yú shì"}},
 "example_pinyin": ["the pinyin of each example, in order, with tone marks: exactly one syllable per Chinese character, separated by spaces"]}}"""

PINYIN_PROMPT = """Give the pinyin of a Chinese grammar pattern's words and of its example sentences.

Words: {words}
Examples:
{examples}

Reply with ONLY a JSON object. Tone marks; exactly one syllable per Chinese character, separated by spaces, leaving
nothing out; punctuation as in the text:
{{"pinyin": {{"each word": "its pinyin"}}, "example_pinyin": ["the pinyin of each example, in order"]}}"""
TONED = re.compile(r"[āáǎàēéěèīíǐìōóǒòūúǔùǖǘǚǜ]")
HANZI = re.compile(r"[\u4e00-\u9fff]")
LATIN_WORD = re.compile(r"[A-Za-züÜāáǎàēéěèīíǐìōóǒòūúǔùǖǘǚǜĀÁǍÀĒÉĚÈĪÍǏÌŌÓǑÒŪÚǓÙ]+")


def fits(chinese, pinyin):
    """True when the pinyin has one syllable per character: nothing left out, and syllables apart.
    Latin words already in the sentence, such as (sùdù, speed), are counted on both sides."""
    return bool(TONED.search(pinyin)) and \
        len(LATIN_WORD.findall(pinyin)) == len(HANZI.findall(chinese)) + len(LATIN_WORD.findall(chinese))


class NoteError(Exception):
    pass


def check(note, examples):
    """The note if it is usable, else NoteError."""
    if not isinstance(note, dict):
        raise NoteError("not a JSON object")
    for key in ("meaning", "structure"):
        if not isinstance(note.get(key), str) or not LATIN.search(note[key]):
            raise NoteError(f"{key} must be an English sentence")
    usage = note.get("usage")
    if not isinstance(usage, list) or not 1 <= len(usage) <= 4 or not all(isinstance(u, str) and u.strip() for u in usage):
        raise NoteError("usage must be 1 to 4 short tips")
    translations = note.get("translations")
    if not isinstance(translations, list) or len(translations) != len(examples) or not all(isinstance(t, str) and LATIN.search(t) for t in translations):
        raise NoteError(f"translations must be {len(examples)} English sentences")
    other = note.get("other_uses") or ""
    return {"meaning": note["meaning"].strip(), "structure": note["structure"].strip(), "usage": [u.strip() for u in usage],
            "translations": [t.strip() for t in translations], "other_uses": other.strip() if isinstance(other, str) else "",
            **check_pinyin(note, examples)}


def check_pinyin(reply, examples):
    """The usable pinyin in a reply: {"pinyin": {word: pinyin}, "example_pinyin": [...]}. Pinyin is a
    help, so a bad part is left out instead of failing the note."""
    words = reply.get("pinyin") if isinstance(reply, dict) else None
    words = {w: p.strip() for w, p in (words or {}).items() if isinstance(w, str) and isinstance(p, str) and TONED.search(p)} \
        if isinstance(words, dict) else {}
    lines = reply.get("example_pinyin") if isinstance(reply, dict) else None
    if not (isinstance(lines, list) and len(lines) == len(examples)):
        return {"pinyin": words, "example_pinyin": []}
    # one that leaves something out is not shown ("" in its place): wrong pinyin is worse than none
    return {"pinyin": words, "example_pinyin": [x.strip() if isinstance(x, str) and fits(e, x) else "" for e, x in zip(examples, lines)]}


def write_pinyin(grammar, llm=generate_json):
    """Pinyin for a note written before notes had it."""
    examples = list(grammar.get("examples") or [])
    prompt = PINYIN_PROMPT.format(words="、".join(fragments(grammar)) or grammar.get("name"),
                                  examples="\n".join(f"{n}. {e}" for n, e in enumerate(examples, 1)))
    best = {"pinyin": {}, "example_pinyin": []}
    for again in ("", "\n\nIn your last reply some pinyin left out syllables or joined them. Give exactly one "
                      "syllable per Chinese character, separated by spaces, leaving nothing out."):
        try:
            found = check_pinyin(llm(prompt + again), examples)
        except Exception:  # noqa: BLE001 (pinyin is a help: without it the note still works)
            continue
        if sum(map(bool, found["example_pinyin"])) >= sum(map(bool, best["example_pinyin"])):
            best = {"pinyin": found["pinyin"] or best["pinyin"], "example_pinyin": found["example_pinyin"]}
        if len(best["example_pinyin"]) == len(examples) and all(best["example_pinyin"]):
            break
    return best


def write_note(grammar, llm=generate_json):
    examples = list(grammar.get("examples") or [])
    pattern = grammar.get("pattern")
    prompt = PROMPT.format(name=grammar.get("name"), pattern=pattern if pattern and pattern != "None" else grammar.get("name"),
                           kind=grammar.get("type") or "", examples="\n".join(f"{n}. {e}" for n, e in enumerate(examples, 1)))
    problem = None
    for _ in range(2):
        try:
            return check(llm(prompt + (f"\n\nYour last reply was not usable: {problem}. Follow the format exactly." if problem else "")), examples)
        except NoteError as e:
            problem = str(e)
        except Exception as e:  # noqa: BLE001  (a reply that is not JSON at all)
            problem = str(e)[:200]
    raise NoteError(problem)


def build_grammar_notes(day, cache_path, llm=generate_json, regenerate=False, out=print):
    """{section id: note} for each text with a grammar point; (notes, {section id: problem})."""
    cached = {} if regenerate else _load(cache_path).get(KEY, {})
    notes, failed = {}, {}
    for s in day.sections:
        g = s.grammar
        if not g:
            continue
        old = cached.get(s.id)
        if old and old.get("name") == g.get("name"):
            out(f"[{s.id}] {g.get('name')} (cached)")
            if "pinyin" not in old:  # written before notes had pinyin: added once
                old = {**old, **write_pinyin(g, llm)}
                cached[s.id] = old
                _save(cache_path, KEY, {**cached, **notes, s.id: old})
            notes[s.id] = old
            continue
        out(f"[{s.id}] {g.get('name')} ...")
        try:
            notes[s.id] = {"name": g.get("name"), **write_note(g, llm)}
        except NoteError as e:
            failed[s.id] = str(e)
            continue
        _save(cache_path, KEY, {**cached, **notes})
    return notes, failed


def fragments(grammar):
    """The Chinese of the pattern, to pick out in the examples: 不是……，而是…… -> 不是, 而是."""
    every = range(len(grammar_forms(grammar)))
    return sorted({alt for n in every for alts in grammar_markers(grammar, n) for alt in alts}, key=len, reverse=True)
