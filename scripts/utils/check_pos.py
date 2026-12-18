#!/usr/bin/env python3
"""Read-only check: each card's tags, data-pos and header labels should agree."""
import html
import re

import requests

LABELS = {"noun": "noun", "verb": "verb", "adjective": "adj", "adverb": "adv", "measure-word": "mw",
          "expression": "expr", "phrase": "expr", "conjunction": "conj", "preposition": "prep",
          "pronoun": "pron", "number": "num", "grammar": "grammar", "interjection": "interj",
          "particle": "part", "modal-verb": "mod"}


def anki(action, **params):
    r = requests.post("http://localhost:8765", json={"action": action, "version": 6, "params": params}).json()
    if r["error"]:
        raise SystemExit(r["error"])
    return r["result"]


def labels_of(back, tags):
    pos = {x for p in re.findall(r'data-pos="([^"]*)"', back) for x in re.split(r"[;/]", p) if x}
    head = {x for h in re.findall(r'<span class="meaning">\[(.*?)\]</span>', back)
            for g in re.findall(r"(?:^|; )([a-z/]+): ", html.unescape(h)) for x in g.split("/")}
    return {LABELS[t.lower()] for t in tags if t.lower() in LABELS}, pos, head


def main():
    bad_head, bad_tags, total = [], [], 0
    for n in anki("notesInfo", notes=anki("findNotes", query='deck:"Keats Mandarin"')):
        f = n["fields"]
        word = (f.get("Chinese") or f.get("Front"))["value"].strip()
        tags, pos, head = labels_of(f["Back"]["value"], n["tags"])
        total += 1
        if head != pos:
            bad_head.append(f"{word} | header {sorted(head)} | data-pos {sorted(pos)}")
        if tags != pos:
            bad_tags.append(f"{word} | tags {sorted(tags)} | data-pos {sorted(pos)}")
    print(f"{total} cards | header != data-pos: {len(bad_head)} | tags != data-pos: {len(bad_tags)}")
    print("\n== HEADER vs DATA-POS ==", *bad_head, sep="\n")
    print("\n== TAGS vs DATA-POS ==", *bad_tags, sep="\n")


if __name__ == "__main__":
    main()
