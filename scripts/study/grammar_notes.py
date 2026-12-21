"""English notes for the day's grammar points, written by Qwen and cached in the day's lesson file.

Each note says what the point means, its structure with slots, how to use it, and translates the
textbook examples; an example that uses the word another way (并没有: "not at all") gets a word too.
"""
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from utils.ollama_client import generate_json  # noqa: E402
from lesson_text import _load, _save, grammar_markers  # noqa: E402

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
 "other_uses": "if an example uses the same word in a different way (for example 并 before a negative means 'not at all'), say which example and what it means there; in at most 30 words; otherwise an empty string"}}"""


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
            "translations": [t.strip() for t in translations], "other_uses": other.strip() if isinstance(other, str) else ""}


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
    return sorted({alt for alts in grammar_markers(grammar) for alt in alts}, key=len, reverse=True)
