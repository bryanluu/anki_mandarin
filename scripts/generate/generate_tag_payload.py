#!/usr/bin/env python3
"""
Script: generate_tag_payload.py
Purpose: Compare the HSK tags in the deck with the official HSK 3.0 levels and write the changes
         for tag_cards.py. Reads Anki (AnkiConnect) but changes nothing there.

Each card gets one tag with its level (HSK1 to HSK6, HSK7-9). A card covering a listed word
(爬山 for 爬), or a form of one (照相机 of 相机), gets that word's level. Words that are not on the list lose their HSK tag. All tags
as they are now are saved to data/tags_backup_DATE.json first.

Usage:
    python scripts/generate/generate_tag_payload.py
    python scripts/anki/tag_cards.py data/tag_cards_payload.json      # apply
"""
import json
import sys
from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path

import requests

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from _paths import DATA_DIR  # noqa: E402
from utils.hsk_level import level_tag  # noqa: E402

OUTPUT = DATA_DIR / "tag_cards_payload.json"
DECK = "Keats Mandarin"
EXTRANEOUS = {"佛陀", "道教", "汉语大字典"}


def anki(action, **params):
    reply = requests.post("http://localhost:8765", json={"action": action, "version": 6, "params": params}, timeout=60).json()
    if reply["error"]:
        sys.exit(f"AnkiConnect error: {reply['error']}")
    return reply["result"]


def changes(word, tags):
    """The tags to add, and to remove with a minus in front."""
    target = level_tag(word)
    edits = [target] if target and target not in tags else []
    edits += [f"-{t}" for t in sorted(tags) if t.startswith("HSK") and t != target]
    if word in EXTRANEOUS and "extraneous" not in tags:
        edits.append("extraneous")
    return edits


def summary(cards):
    """Lines that say how many cards move from which tags to which, with examples."""
    moves = defaultdict(list)
    for word, tags in cards:
        old = "+".join(sorted(t for t in tags if t.startswith("HSK"))) or "none"
        new = level_tag(word) or "none"
        if old != new:
            moves[old, new].append(word)
    return [f"{old:>10} -> {new:<7} {len(words):>4}   {' '.join(words[:12])}" for (old, new), words in sorted(moves.items())]


def main():
    try:
        notes = anki("notesInfo", notes=anki("findNotes", query=f'deck:"{DECK}"'))
    except requests.exceptions.ConnectionError:
        sys.exit("Error: could not connect to AnkiConnect. Is Anki running?")
    cards = [(n["fields"]["Chinese"]["value"].strip(), n["tags"]) for n in notes]
    backup = DATA_DIR / f"tags_backup_{datetime.now():%Y%m%d_%H%M%S}.json"
    backup.write_text(json.dumps([{"noteId": n["noteId"], "word": w, "tags": t} for n, (w, t) in zip(notes, cards)],
                                 ensure_ascii=False, indent=1), encoding="utf-8")
    payload = {}
    for word, tags in cards:
        for edit in changes(word, tags):
            if edit not in payload.setdefault(word, []):
                payload[word].append(edit)
    payload = {w: e for w, e in payload.items() if e}
    OUTPUT.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    print("\n".join(summary(cards)))
    print("\nAfter:", dict(sorted(Counter(level_tag(w) or "none" for w, _ in cards).items())))
    print(f"{len(payload)} of {len(cards)} cards change. Nothing was changed in Anki yet.\nChanges: {OUTPUT}\nBackup:  {backup}")


if __name__ == "__main__":
    main()
