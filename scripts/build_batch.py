#!/usr/bin/env python3
"""Usage: build_batch.py src.json out.json
src.json: list of {"w": key, "p": pinyin, "m": meaning, "s": structure?, "e": [[zh, en], ...], "n": note?}
"""
import json, sys, re
from pathlib import Path

# --- Robust Pathing ---
SCRIPT_DIR = Path(__file__).resolve().parent
REPO_ROOT = SCRIPT_DIR.parent
DATA_DIR = REPO_ROOT / "data"
SRC_WORDS = DATA_DIR / "remaining_words.txt"

HEAD = ('<div style="text-align: center; font-size: 24px; margin-bottom: 10px;">'
        '<b>{p}</b> ({m})</div><hr>'
        '<div style="text-align: left; font-size: 18px;">')

def build(item):
    blocks = []
    if item.get("s"):
        blocks.append("<b>Structure:</b><br>" + item["s"])
    ex = "<br>".join(f"• {zh} ({en})" for zh, en in item["e"])
    blocks.append("<b>Examples:</b><br>" + ex)
    if item.get("n"):
        blocks.append("<b>Note:</b><br>" + item["n"])
    return HEAD.format(p=item["p"], m=item["m"]) + "<br><br>".join(blocks) + "</div>"

def main(src, out):
    items = json.load(open(src, encoding="utf-8"))
    result = {}
    for it in items:
        assert it["w"] not in result, f"duplicate key {it['w']}"
        assert 1 <= len(it["e"]) <= 3, f"{it['w']}: need 1-3 examples"
        html = build(it)
        assert "ɡ" not in html, f"{it['w']}: non-ASCII g"
        assert '"' not in re.sub(r'<div style="[^"]*">', '', html).replace('<hr>', ''), f"{it['w']}: stray straight quote"
        result[it["w"]] = html

    # Verify keys exist exactly in the source list
    known = set()
    if SRC_WORDS.exists():
        for line in open(SRC_WORDS, encoding="utf-8"):
            if " | " in line:
                known.add(line.split(" | ", 1)[0].strip())
        missing = [k for k in result if k not in known]
        if missing:
            print("WARNING keys not found in remaining_words.txt:", missing)
    else:
        print(f"WARNING: Could not find {SRC_WORDS} to verify keys.")

    with open(out, "w", encoding="utf-8") as f:
        json.dump(result, f, ensure_ascii=False, indent=2)
    json.load(open(out, encoding="utf-8"))  # round-trip check
    print(f"Wrote {len(result)} entries to {out}")

if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
