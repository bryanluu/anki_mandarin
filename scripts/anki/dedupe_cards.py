#!/usr/bin/env python3
"""
Finds duplicate Front fields in the Keats Mandarin deck and keeps the
most-studied copy (highest reps, then highest interval).

Usage:
    python scripts/dedupe_cards.py          # dry run
    python scripts/dedupe_cards.py --apply  # actually delete duplicates
"""
import argparse
import collections
import json
import sys
import requests

ANKI_URL = "http://localhost:8765"
DECK_NAME = "Keats Mandarin"


def invoke(action, **params):
    payload = json.dumps({"action": action, "params": params, "version": 6})
    r = requests.post(ANKI_URL, payload).json()
    if r.get("error"):
        raise RuntimeError(r["error"])
    return r["result"]


def card_interval(c):
    # AnkiConnect uses "interval"; fall back just in case
    return c.get("interval", c.get("ivl", 0))


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--apply", action="store_true", help="Actually delete duplicate notes")
    args = parser.parse_args()

    note_ids = invoke("findNotes", query=f'deck:"{DECK_NAME}"')
    notes = invoke("notesInfo", notes=note_ids)

    by_front = collections.defaultdict(list)
    for n in notes:
        front = n["fields"]["Chinese"]["value"].strip()
        by_front[front].append(n)

    dups = {k: v for k, v in by_front.items() if len(v) > 1}
    print(f"Found {len(dups)} duplicate Front(s): {list(dups)}")

    to_delete = []
    for front, group in sorted(dups.items()):
        print(f"\n=== {front} ===")
        enriched = []
        for n in group:
            cards = invoke("cardsInfo", cards=n["cards"])
            reps = sum(c.get("reps", 0) for c in cards)
            ivl = max(card_interval(c) for c in cards)
            due = min(c.get("due", 0) for c in cards)
            enriched.append((reps, ivl, n["noteId"], n.get("tags", []), due))

        enriched.sort(key=lambda x: (x[0], x[1]), reverse=True)
        for reps, ivl, nid, tags, due in enriched:
            print(f"  noteId={nid} reps={reps} ivl={ivl} due={due} tags={tags}")

        for _, _, nid, _, _ in enriched[1:]:
            to_delete.append(nid)

    print("\nWould delete noteIds:", to_delete)

    if args.apply and to_delete:
        res = invoke("deleteNotes", notes=to_delete)
        print(f"Deleted {len(to_delete)} duplicate note(s).")
    else:
        print("Dry run only. Re-run with --apply to delete.")


if __name__ == "__main__":
    main()
