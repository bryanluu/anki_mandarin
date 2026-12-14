#!/usr/bin/env python3
"""
Generates data/updates_polyphonic.json for update_cards.py.

It reads data/all_cards_export.csv, finds the polyphonic cards listed below,
and replaces ONLY the top header div with a version where each pronunciation
is paired with its own meaning:

  old: <b>tiáo / diào</b> (to adjust / to transfer; tone)
  new: <b>tiáo</b> (to adjust) / <b>diào</b> (to transfer; tone)

Usage:
    python scripts/export_cards.py            # refresh CSV first if needed
    python scripts/generate_polyphonic_payload.py
    python scripts/update_cards.py data/updates_polyphonic.json
"""
import csv
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CSV_PATH = ROOT / "data" / "all_cards_export.csv"
OUT_PATH = ROOT / "data" / "updates_polyphonic.json"

# Front -> replacement header <div>
HEADERS = {
    "满": '<div style="text-align: center; font-size: 24px; margin-bottom: 10px;"><b>mǎn</b> (full) / <b>màn</b> (to overflow)</div>',
    "差": '<div style="text-align: center; font-size: 24px; margin-bottom: 10px;"><b>chā</b> (to lack; differ) / <b>chà</b> (to be short of; almost)</div>',
    "行": '<div style="text-align: center; font-size: 24px; margin-bottom: 10px;"><b>xíng</b> (to be okay) / <b>háng</b> (row; line; business)</div>',
    "只": '<div style="text-align: center; font-size: 24px; margin-bottom: 10px;"><b>zhī</b> (measure word for animals) / <b>zhǐ</b> (only)</div>',
    "还": '<div style="text-align: center; font-size: 24px; margin-bottom: 10px;"><b>hái</b> (still; also) / <b>huán</b> (to return)</div>',
    "看": '<div style="text-align: center; font-size: 24px; margin-bottom: 10px;"><b>kàn</b> (to look; to watch) / <b>kān</b> (to guard)</div>',
    "重": '<div style="text-align: center; font-size: 24px; margin-bottom: 10px;"><b>zhòng</b> (heavy) / <b>chóng</b> (again; repeat)</div>',
    "干": '<div style="text-align: center; font-size: 24px; margin-bottom: 10px;"><b>gān</b> (dry) / <b>gàn</b> (to do; to work)</div>',
    "种": '<div style="text-align: center; font-size: 24px; margin-bottom: 10px;"><b>zhǒng</b> (kind; type) / <b>zhòng</b> (to plant)</div>',
    "教": '<div style="text-align: center; font-size: 24px; margin-bottom: 10px;"><b>jiāo</b> (to teach) / <b>jiào</b> (education; to teach)</div>',
    "长": '<div style="text-align: center; font-size: 24px; margin-bottom: 10px;"><b>cháng</b> (long) / <b>zhǎng</b> (to grow; chief)</div>',
    "得": '<div style="text-align: center; font-size: 24px; margin-bottom: 10px;"><b>dé</b> (to get) / <b>de</b> (structural particle) / <b>děi</b> (must)</div>',
    "发": '<div style="text-align: center; font-size: 24px; margin-bottom: 10px;"><b>fā</b> (to send; to issue) / <b>fà</b> (hair)</div>',
    "着": '<div style="text-align: center; font-size: 24px; margin-bottom: 10px;"><b>zhe</b> (ongoing action particle) / <b>zháo</b> (to touch; to catch)</div>',
    "调": '<div style="text-align: center; font-size: 24px; margin-bottom: 10px;"><b>tiáo</b> (to adjust) / <b>diào</b> (to transfer; tone)</div>',
    "转": '<div style="text-align: center; font-size: 24px; margin-bottom: 10px;"><b>zhuǎn</b> (to turn) / <b>zhuàn</b> (to rotate)</div>',
}

HEADER_RE = re.compile(
    r'<div style="text-align: center; font-size: 24px; margin-bottom: 10px;">.*?</div>',
    re.DOTALL,
)

def main():
    if not CSV_PATH.exists():
        raise SystemExit(f"CSV not found: {CSV_PATH}. Run scripts/export_cards.py first.")

    updates = {}
    with open(CSV_PATH, newline="", encoding="utf-8") as f:
        for row in csv.DictReader(f):
            front = row.get("Front", "").strip()
            if front not in HEADERS:
                continue

            old_html = row.get("HTML_Back", "")
            new_html, n = HEADER_RE.subn(HEADERS[front], old_html, count=1)

            if n == 0:
                print(f"WARNING: header div not found for {front!r}")
                continue

            updates[front] = new_html

    OUT_PATH.write_text(
        json.dumps(updates, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    print(f"Wrote {len(updates)} updates to {OUT_PATH}")
    print("Cards updated:", ", ".join(sorted(updates)))

if __name__ == "__main__":
    main()
