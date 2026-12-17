#!/usr/bin/env python3
# Migration-Date: 2026-12-14
import csv, re, html, requests, unicodedata

ANKI_URL = "http://localhost:8765"
CSV_PATH = "data/all_cards_export.csv"
WORDS = ["满","差","行","只","还","看","重","干","种","教","长","得","发","着","调","转"]

def norm(s): return unicodedata.normalize("NFC", s or "")

def invoke(action, **params):
    r = requests.post(ANKI_URL, json={"action": action, "params": params, "version": 6}).json()
    if r.get("error"): raise RuntimeError(r["error"])
    return r["result"]

with open(CSV_PATH, encoding="utf-8") as f:
    rows = list(csv.DictReader(f))
csv_by_front = {r["Front"].strip(): r for r in rows}

notes = invoke("notesInfo", notes=invoke("findNotes", query='deck:"Keats Mandarin"'))
anki_by_front = {n["fields"]["Chinese"]["value"].strip(): n for n in notes}

def csv_examples(csv_html):
    m = re.search(r'<b>Examples:</b>(.*?)(?:</div>|$)', csv_html or "", re.S)
    if not m: return []
    body = m.group(1)
    lines = re.split(r'<br\s*/?>', body)
    return [html.unescape(re.sub(r'<[^>]+>', '', ln)).strip() for ln in lines if ln.strip()]

def parse_senses(back_html):
    senses = []
    parts = re.split(r'(?=<div class="sense")', back_html or "")
    for part in parts:
        m = re.search(r'data-pinyin="([^"]*)"[^>]*data-meaning="([^"]*)"', part)
        if not m: continue
        senses.append({
            "pinyin": html.unescape(m.group(1)),
            "meaning": html.unescape(m.group(2)),
            "bullets": part.count("•"),
        })
    return senses

for w in WORDS:
    print("="*60)
    print(f"WORD: {w}")
    csv_html = csv_by_front.get(w, {}).get("HTML_Back", "")
    if "card-poly" in csv_html:
        print("  CSV already standardized (old HTML lost!)")
    else:
        lines = csv_examples(csv_html)
        print(f"  CSV old examples ({len(lines)}):")
        for ln in lines:
            # show matched pinyin markers after NFC
            matches = [p for p in [x[0] for x in []]] # placeholder
            print("    ", repr(ln))
    if w in anki_by_front:
        back = anki_by_front[w]["fields"]["Back"]["value"]
        if "card-poly" in back:
            senses = parse_senses(back)
            print("  Anki standardized senses:")
            for s in senses:
                print(f"    {s['pinyin']} — {s['meaning']} : {s['bullets']} examples")
        else:
            print("  Anki not standardized")
    else:
        print("  Missing in Anki")
