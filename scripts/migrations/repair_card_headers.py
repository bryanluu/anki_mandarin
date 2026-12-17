#!/usr/bin/env python3
# Migration-Date: 2026-12-14
import html
import json
import re
import requests
import sys

ANKI_URL = "http://localhost:8765"
DECK_NAME = "Keats Mandarin"

def invoke(action, **params):
    r = requests.post(ANKI_URL, json={"action": action, "params": params, "version": 6}).json()
    if r.get("error"):
        raise RuntimeError(r["error"])
    return r["result"]

def repair_html(back: str):
    m = re.search(
        r'(<div class="card-single"[^>]*data-pinyin=")([^"]*)("[^>]*data-meaning=")([^"]*)(")',
        back,
        re.S,
    )
    if not m:
        return None

    raw_pinyin = html.unescape(m.group(2))
    raw_meaning = html.unescape(m.group(4))

    # Only repair when meaning is empty and pinyin has a dash separator
    if raw_meaning.strip() or not any(sep in raw_pinyin for sep in ("—", "–", " - ")):
        return None

    pinyin, meaning = raw_pinyin, ""
    for sep in ("—", "–", " - "):
        if sep in raw_pinyin:
            pinyin, meaning = [x.strip() for x in raw_pinyin.split(sep, 1)]
            break

    esc_p = html.escape(pinyin, quote=True)
    esc_m = html.escape(meaning, quote=True)

    # Replace data-pinyin / data-meaning attributes
    new_back = (
        back[:m.start()]
        + f'{m.group(1)}{esc_p}{m.group(3)}{esc_m}{m.group(5)}'
        + back[m.end():]
    )

    # Replace the header span content
    header_re = re.compile(
        r'(<div class="card-header"[^>]*>)(.*?)(</div>)', re.S
    )
    def header_repl(hm):
        inner = (
            f'<span class="pinyin"><b>{html.escape(pinyin)}</b></span> '
            f'<span class="sep">—</span> '
            f'<span class="meaning">{html.escape(meaning)}</span>'
        )
        return hm.group(1) + inner + hm.group(3)

    new_back = header_re.sub(header_repl, new_back, count=1)
    return new_back

def main():
    nids = invoke("findNotes", query=f'deck:"{DECK_NAME}"')
    notes = invoke("notesInfo", notes=nids)

    to_update = {}
    for n in notes:
        nid = n["noteId"]
        front = n["fields"]["Chinese"]["value"].strip()
        back = n["fields"]["Back"]["value"]
        fixed = repair_html(back)
        if fixed and fixed != back:
            to_update[nid] = (front, fixed)

    print(f"Repairable cards found: {len(to_update)}")
    for nid, (front, fixed) in to_update.items():
        invoke("updateNoteFields", note={"id": nid, "fields": {"Back": fixed}})
        print(f"✅ Repaired: {front}")

    print(f"\nDone. Updated {len(to_update)} cards.")

if __name__ == "__main__":
    main()
