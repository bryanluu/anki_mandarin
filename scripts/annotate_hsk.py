#!/usr/bin/env python3
"""
Script: annotate_hsk.py
Purpose: A legacy alternative to analyze_hsk.py. Uses hardcoded defaults 
         but now supports both the new CSV export and the old TXT exports.
"""
import csv
import re
import sys
from collections import defaultdict
from pathlib import Path
from openpyxl import Workbook, load_workbook
from openpyxl.styles import PatternFill, Font, Alignment
from openpyxl.utils import get_column_letter

SCRIPT_DIR = Path(__file__).resolve().parent
REPO_ROOT = SCRIPT_DIR.parent
DATA_DIR = REPO_ROOT / "data"

MASTER_XLSX = DATA_DIR / "reference" / "HSK_3_4_wordlist.xlsx"
OUT_XLSX = DATA_DIR / "hsk_anki_annotated_colored.xlsx"

COLORS = {"green": "C6EFCE", "yellow": "FFEB9C", "red": "FFC7CE", "white": "FFFFFF", "grey": "D9D9D9"}
LABELS = {"green": "Mature/solid", "yellow": "Review/consolidating", "red": "Needs review", "white": "Not yet learned / not in export", "grey": "Ignored"}
ACTIONS = {"green": "Keep; no action needed", "yellow": "Review soon", "red": "Prioritise review; consider rewriting card", "white": "Add to Anki if unknown", "grey": "Manually skipped"}

VARIANT_MAP = {
    "聊天": ["聊天儿"], "春": ["春天"], "冬": ["冬天"], "秋": ["秋天"], "夏": ["夏天"],
    "蓝": ["蓝色"], "绿": ["绿色"], "伞": ["雨伞"], "地": ["地，的， 得"],
    "不但": ["不但……而且……"], "虽然": ["虽然……但是……"], "但是": ["虽然……但是……"],
    "一边": ["一边…一边…"], "越": ["越来越"]
}

IGNORE_WORDS = {"黄河"}

MANUAL_FLAGS = {
    "差": "reading mismatch: HSK chà vs Anki chā", "长（动词）": "reading mismatch: HSK zhǎng vs Anki cháng",
    "地": "Anki card combines 地/的/得", "只（量词）": "Anki card combines 只 readings", "只（副词）": "Anki card combines 只 readings",
}
RANK = {"mature": 3, "young": 2, "learning": 2, "relearning": 2, "new": 1}

line_re = re.compile(
    r"^(?P<word>.+?)\s+▸\s+(?P<rest>.*?)\s+"
    r"\[(?P<maturity>mature|young|new|learning|relearning)\]"
    r"(?:\s+\[ivl=(?P<ivl>\d+)d\])?"
    r"(?:\s+\[ease=(?P<ease>\d+)%\])?"
)

def norm_cn(s):
    if s is None: return ""
    s = re.sub(r"[（(][^）)]*[）)]", "", str(s))
    return re.sub(r"[^\w\u4e00-\u9fa5]", "", s)

def parse_csv(filepath):
    entries = defaultdict(list)
    with open(filepath, 'r', encoding='utf-8', newline='') as f:
        reader = csv.DictReader(f)
        for row in reader:
            word = row['Front'].strip()
            if not word: continue
            card_type = row['Card_Type']
            ivl = int(row['Interval_Days']) if row['Interval_Days'] else 0
            ease = int(row['Ease_Percent']) if row['Ease_Percent'] else 0
            if card_type == "New": maturity = "new"
            elif card_type in ("Learning", "Relearning"): maturity = "learning"
            elif card_type == "Review": maturity = "mature" if ivl >= 21 else "young"
            else: maturity = "new"
            entries[word].append({"word": word, "maturity": maturity, "ivl": ivl, "ease": ease})
    return entries

def parse_txt(paths):
    entries = defaultdict(list)
    for path in paths:
        with open(path, encoding="utf-8") as f:
            for line in f:
                m = line_re.match(line.strip())
                if not m: continue
                entries[m.group("word").strip()].append({
                    "word": m.group("word").strip(), "maturity": m.group("maturity"),
                    "ivl": int(m.group("ivl")) if m.group("ivl") else 0,
                    "ease": int(m.group("ease")) if m.group("ease") else 0,
                })
    return entries

def pick_representative(cards):
    if not cards: return None
    return sorted(cards, key=lambda c: (RANK.get(c["maturity"], 0), c["ease"], c["ivl"]), reverse=True)[0]

def classify(card, flags):
    if card is None: return "white", "absent from this Anki export", flags
    mat, ease, ivl = card["maturity"], card["ease"], card["ivl"]
    if mat == "new": return "white", "new card in Anki", flags
    if mat == "mature":
        if ease is not None and ease < 180:
            flags.append("mature-but-shaky")
            return "yellow", "mature but low ease; review soon", flags
        return "green", "mature and solid", flags
    if mat in ("young", "learning", "relearning"):
        if ease is not None and ease < 180: return "red", "low ease; needs review", flags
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
        mapped_list = VARIANT_MAP[master_word]
        for mapped in mapped_list:
            cards = anki_by_norm.get(norm_cn(mapped), [])
            if cards:
                flags.append(f"variant mapped to {mapped}")
                return cards, flags
        flags.append(f"variant attempted: {', '.join(mapped_list)}")

    if master_word in anki_by_word: 
        return anki_by_word[master_word], flags
        
    return [], flags

def main():
    if len(sys.argv) > 1:
        input_path = Path(sys.argv[1])
    else:
        input_path = DATA_DIR / "all_cards_export.csv"

    if input_path.exists():
        print(f"Loading: {input_path.name}")
        anki_by_word = parse_csv(input_path) if input_path.suffix.lower() == '.csv' else parse_txt([input_path])
    else:
        legacy_files = list(DATA_DIR.glob("anki_part*.txt")) + list(DATA_DIR.glob("anki_chunk*.txt"))
        if not legacy_files:
            print(f"Error: Could not find '{input_path.name}' or any legacy TXT files.")
            sys.exit(1)
        print(f"Loading legacy TXT files: {len(legacy_files)} found.")
        anki_by_word = parse_txt(legacy_files)

    anki_by_norm = defaultdict(list)
    for w, cards in anki_by_word.items():
        anki_by_norm[norm_cn(w)].extend(cards)

    src = load_workbook(MASTER_XLSX, data_only=True)
    out = Workbook()
    out.remove(out.active)

    summary = defaultdict(lambda: defaultdict(int))
    headers = ["No", "Chinese", "Pinyin", "English", "Anki match", "Category", "Maturity", "ivl (d)", "ease (%)", "Flags", "Suggested action"]

    for sheet_name in ["HSK3", "HSK4"]:
        if sheet_name not in src.sheetnames: continue
        ws_in = src[sheet_name]
        ws_out = out.create_sheet(sheet_name)
        ws_out.append(headers)

        for row in ws_in.iter_rows(min_row=2, values_only=True):
            if not row or row[1] is None: continue
            no, chinese, pinyin, english = row[0], row[1], row[2], row[3]
            
            if chinese in IGNORE_WORDS:
                ws_out.append([no, chinese, pinyin, english, "", LABELS["grey"], "", "", "", "Manually skipped", ACTIONS["grey"]])
                fill = PatternFill(start_color=COLORS["grey"], end_color=COLORS["grey"], fill_type="solid")
                for cell in ws_out[ws_out.max_row]: cell.fill = fill
                continue

            cards, flags = lookup(chinese, anki_by_norm, anki_by_word)

            if len(cards) > 1: flags.append(f"duplicate: {len(cards)} Anki cards")
            if chinese in MANUAL_FLAGS: flags.append(MANUAL_FLAGS[chinese])

            rep = pick_representative(cards)
            category, reason, flags = classify(rep, flags)
            summary[sheet_name][category] += 1

            ws_out.append([
                no, chinese, pinyin, english, rep["word"] if rep else "", LABELS[category],
                rep["maturity"] if rep else "", rep["ivl"] if rep else "", rep["ease"] if rep else "",
                "; ".join(flags), f"{ACTIONS[category]} — {reason}",
            ])

            fill = PatternFill(start_color=COLORS[category], end_color=COLORS[category], fill_type="solid")
            for cell in ws_out[ws_out.max_row]:
                cell.fill = fill
                cell.alignment = Alignment(wrap_text=True, vertical="top")

        for cell in ws_out[1]:
            cell.font = Font(bold=True)
            cell.fill = PatternFill("solid", fgColor="D9E1F2")
            cell.alignment = Alignment(wrap_text=True, vertical="center")
        widths = [6, 16, 18, 28, 16, 30, 10, 8, 9, 40, 50]
        for i, w in enumerate(widths, start=1):
            ws_out.column_dimensions[get_column_letter(i)].width = w
        ws_out.freeze_panes = "A2"

    ws_sum = out.create_sheet("Summary", 0)
    ws_sum.append(["Level", "Green", "Yellow", "Light red", "White", "Grey", "Total"])
    for level in ["HSK3", "HSK4"]:
        c = summary[level]
        ws_sum.append([level, c.get("green", 0), c.get("yellow", 0), c.get("red", 0), c.get("white", 0), c.get("grey", 0), sum(c.values())])
    for cell in ws_sum[1]:
        cell.font = Font(bold=True)
        cell.fill = PatternFill("solid", fgColor="D9E1F2")
    for col, w in zip("ABCDEFG", [12, 10, 10, 12, 10, 10, 10]):
        ws_sum.column_dimensions[col].width = w

    out.save(OUT_XLSX)
    print(f"Wrote {OUT_XLSX}")

if __name__ == "__main__":
    main()
