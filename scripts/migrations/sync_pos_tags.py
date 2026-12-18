#!/usr/bin/env python3
# Migration-Date: 2026-12-18
"""
Make each card's POS tags match its data-pos (the header is the source of truth).
Existing `grammar` tags are kept. Only tags change; card fields are never touched.

    python3 scripts/migrations/sync_pos_tags.py           # dry run
    python3 scripts/migrations/sync_pos_tags.py --apply   # write (backs up tags first)
"""
import argparse
import json
import sys
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts" / "utils"))
import check_pos as c  # noqa: E402

TAG = {label: tag for tag, label in c.LABELS.items() if tag != "phrase"}


def plan(notes):
    changes, skipped = [], 0
    for n in notes:
        f = n["fields"]
        word = (f.get("Chinese") or f.get("Front"))["value"].strip()
        _, pos, _ = c.labels_of(f["Back"]["value"], n["tags"])
        if not pos:
            skipped += 1
            continue
        have = [t for t in n["tags"] if t.lower() in c.LABELS]
        target = {TAG[x] for x in pos}
        if any(t.lower() == "grammar" for t in have):
            target.add("grammar")
        remove = [t for t in have if t.lower() not in target]
        add = sorted(target - {t.lower() for t in have})
        if remove or add:
            changes.append({"id": n["noteId"], "word": word, "old_tags": n["tags"], "remove": remove, "add": add})
    return changes, skipped


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--apply", action="store_true")
    args = parser.parse_args()

    notes = c.anki("notesInfo", notes=c.anki("findNotes", query='deck:"Keats Mandarin"'))
    changes, skipped = plan(notes)
    for ch in changes:
        print(f'{ch["word"]} | remove {ch["remove"]} add {ch["add"]}')
    print(f"\n{len(changes)} notes would change; {skipped} cards without data-pos skipped.")

    if args.apply and changes:
        backup = ROOT / "data" / f"pos_tags_backup_{datetime.now():%Y%m%d_%H%M%S}.json"
        backup.parent.mkdir(exist_ok=True)
        backup.write_text(json.dumps({ch["id"]: ch["old_tags"] for ch in changes}, ensure_ascii=False), encoding="utf-8")
        for ch in changes:
            if ch["remove"]:
                c.anki("removeTags", notes=[ch["id"]], tags=" ".join(ch["remove"]))
            if ch["add"]:
                c.anki("addTags", notes=[ch["id"]], tags=" ".join(ch["add"]))
        print(f"Updated {len(changes)} notes. Backup: {backup}")
    elif not args.apply:
        print("Dry run, nothing written.")


if __name__ == "__main__":
    sys.exit(main())
