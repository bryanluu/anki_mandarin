#!/usr/bin/env python3
"""
Script: annotate_hsk.py
Purpose: A legacy/alternative script to analyze_hsk.py. Uses hardcoded 
         filenames (which are now mapped to the data/ directory) to 
         generate the HSK annotated Excel file.

Usage:
    python scripts/annotate_hsk.py
"""
import re
from collections import defaultdict
from pathlib import Path
from openpyxl import Workbook, load_workbook
from openpyxl.styles import PatternFill, Font, Alignment
from openpyxl.utils import get_column_letter

# --- Robust Pathing ---
SCRIPT_DIR = Path(__file__).resolve().parent
REPO_ROOT = SCRIPT_DIR.parent
DATA_DIR = REPO_ROOT / "data"

# Hardcoded files now point to the data directory
ANKI_FILES = [
    str(DATA_DIR / "anki_words_20261124_0121_pt1.txt"),
    str(DATA_DIR / "anki_words_20261124_0121_pt2.txt"),
]
MASTER_XLSX = str(DATA_DIR / "HSK_3_4_wordlist.xlsx")
OUT_XLSX = str(DATA_DIR / "hsk_anki_annotated_colored.xlsx")

COLORS = {
    "green": "C6EFCE",
    "yellow": "FFEB9C",
    "red": "FFC7CE",
    "white": "FFFFFF",
}

LABELS = {
    "green": "Green — mature/solid",
    "yellow": "Yellow — review/consolidating",
    "red": "Light red — needs review",
    "white": "White — not yet learned / not in export",
}

ACTIONS = {
    "green": "Keep; no action needed",
    "yellow": "Review soon",
    "red": "Prioritise review; consider rewriting card",
    "white": "Add to Anki if unknown; otherwise ignore",
}

VARIANT_MAP = {
    "聊天": "聊天儿", "春": "春天", "冬": "冬天", "秋": "秋天", "夏": "夏天",
    "蓝": "蓝色", "绿": "绿色", "伞": "雨伞", "地": "地，的， 得",
}

MANUAL_FLAGS = {
    "差": "reading mismatch: HSK chà vs Anki chā",
    "长（动词）": "reading mismatch: HSK zhǎng vs Anki cháng",
    "地": "Anki card combines 地/的/得",
    "只（量词）": "Anki card combines 只 readings",
    "只（副词）": "Anki card combines 只 readings",
}

RANK = {"mature": 3, "young": 2, "learning": 2, "relearning": 2, "new": 1}

line_re = re.compile(
    r"^(?P<word>.+?)\s+▸\s+(?P<rest>.*?)\s+"
    r"\[(?P<maturity>mature|young|new|learning|relearning)\]"
    r"(?:\s+\[ivl=(?P<ivl>\d+)d\])?"
    r"(?:\s+\[ease=(?P<ease>\d+)%\])?"
)

def norm_cn(s):
    if s is None:
        return ""
    s = str(s)
    s = re.sub(r"[（(][^）)]*[）)]", "", s)  # remove parenthetical annotations
    s = re.sub(r"\s+", "", s)
    return s.strip("。.,，;；")

def parse_anki(paths):
    entries = defaultdict(list)
    for path in paths:
        with open(path, encoding="utf-8") as f:
            for line in f:
                m = line_re.match(line.strip())
                if not m:
                    continue
                entries[m.group("word").strip()].append({
                    "word": m.group("word").strip(),
                    "maturity": m.group("maturity"),
                    "ivl": int(m.group("ivl")) if m.group("ivl") else None,
                    "ease": int(m.group("ease")) if m.group("ease") else None,
                })
    return entries

def pick_representative(cards):
    if not cards:
        return None
    return sorted(
        cards,
        key=lambda c: (
            RANK.get(c["maturity"], 0),
            c["ease"] if c["ease"] is not None else -1,
            c["ivl"] if c["ivl"] is not None else -1,
        ),
        reverse=True,
    )[0]

def classify(card, flags):
    if card is None:
        return "white", "absent from this Anki export", flags

    mat, ease, ivl = card["maturity"], card["ease"], card["ivl"]

    if mat == "new":
        return "white", "new card in Anki", flags

    if mat == "mature":
        if ease is not None and ease < 180:
            flags.append("mature-but-shaky")
            return "yellow", "mature but low ease; review soon", flags
        return "green", "mature and solid", flags

    if mat in ("young", "learning", "relearning"):
        if ease is not None and ease < 180:
            return "red", "low ease; needs review", flags
        return "yellow", "young/consolidating", flags

    return "yellow", "review", flags

def lookup(master_word, anki_by_norm, anki_by_word):
    flags = []
    key = norm_cn(master_word)

    if key in anki_by_norm:
        cards = anki_by_norm[key]
        if norm_cn(master_word) != str(master_word).strip():
            flags.append("annotation/parenthetical stripped for matching")
        return cards, flags

    if master_word in VARIANT_MAP:
        mapped = VARIANT_MAP[master_word]
        flags.append(f"variant/derived match: mapped to {mapped}")
        return anki_by_norm.get(norm_cn(mapped), []), flags

    if master_word in anki_by_word:
        return anki_by_word[master_word], flags

    return [], flags

def main():
    anki_by_word = parse_anki(ANKI_FILES)
    anki_by_norm = defaultdict(list)
    for w, cards in anki_by_word.items():
        anki_by_norm[norm_cn(w)].extend(cards)

    src = load_workbook(MASTER_XLSX, data_only=True)
    out = Workbook()
    out.remove(out.active)

    summary = defaultdict(lambda: defaultdict(int))
    headers = [
        "No", "Chinese", "Pinyin", "English",
        "Anki match", "Category", "Maturity", "ivl (d)", "ease (%)",
        "Flags", "Suggested action",
    ]

    for sheet_name in ["HSK3", "HSK4"]:
        if sheet_name not in src.sheetnames:
            continue

        ws_in = src[sheet_name]
        ws_out = out.create_sheet(sheet_name)
        ws_out.append(headers)

        for row in ws_in.iter_rows(min_row=2, values_only=True):
            if not row or row[1] is None:
                continue

            no, chinese, pinyin, english = row[0], row[1], row[2], row[3]
            cards, flags = lookup(chinese, anki_by_norm, anki_by_word)

            if len(cards) > 1:
                flags.append(f"duplicate: {len(cards)} Anki cards")

            if chinese in MANUAL_FLAGS:
                flags.append(MANUAL_FLAGS[chinese])

            rep = pick_representative(cards)
            category, reason, flags = classify(rep, flags)
            summary[sheet_name][category] += 1

            ws_out.append([
                no,
                chinese,
                pinyin,
                english,
                rep["word"] if rep else "",
                LABELS[category],
                rep["maturity"] if rep else "",
                rep["ivl"] if rep and rep["ivl"] is not None else "",
                rep["ease"] if rep and rep["ease"] is not None else "",
                "; ".join(flags),
                f"{ACTIONS[category]} — {reason}",
            ])

            fill = PatternFill(
                start_color=COLORS[category],
                end_color=COLORS[category],
                fill_type="solid",
            )
            for cell in ws_out[ws_out.max_row]:
                cell.fill = fill
                cell.alignment = Alignment(wrap_text=True, vertical="top")

        # Header styling
        for cell in ws_out[1]:
            cell.font = Font(bold=True)
            cell.fill = PatternFill("solid", fgColor="D9E1F2")
            cell.alignment = Alignment(wrap_text=True, vertical="center")

        widths = [6, 16, 18, 28, 16, 30, 10, 8, 9, 40, 50]
        for i, w in enumerate(widths, start=1):
            ws_out.column_dimensions[get_column_letter(i)].width = w
        ws_out.freeze_panes = "A2"

    # Summary sheet
    ws_sum = out.create_sheet("Summary", 0)
    ws_sum.append(["Level", "Green", "Yellow", "Light red", "White", "Total"])
    for level in ["HSK3", "HSK4"]:
        c = summary[level]
        total = sum(c.values())
        ws_sum.append([
            level,
            c.get("green", 0),
            c.get("yellow", 0),
            c.get("red", 0),
            c.get("white", 0),
            total,
        ])
    for cell in ws_sum[1]:
        cell.font = Font(bold=True)
        cell.fill = PatternFill("solid", fgColor="D9E1F2")
    for col, w in zip("ABCDEF", [12, 10, 10, 12, 10, 10]):
        ws_sum.column_dimensions[col].width = w

    out.save(OUT_XLSX)
    print(f"Wrote {OUT_XLSX}")

if __name__ == "__main__":
    main()
