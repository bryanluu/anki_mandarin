#!/usr/bin/env python3
"""
Script: analyze_hsk.py
Purpose: Compares your Anki study progress (exported as a CSV via export_cards.py)
         against the official HSK 3.0 wordlist, levels 3 and 4. Outputs a beautifully 
         formatted and color-coded Excel file summarizing your progress.

Usage:
    python scripts/export/analyze_hsk.py
    python scripts/export/analyze_hsk.py -m data/reference/HSK_3_4_wordlist.xlsx   # the old HSK 2.0 list
    python scripts/export/analyze_hsk.py -i data/custom_export.csv
"""
import argparse
import csv
import glob
import re
import sys
from collections import defaultdict
from pathlib import Path
from openpyxl import Workbook, load_workbook
from openpyxl.styles import PatternFill, Font, Alignment
from openpyxl.utils import get_column_letter

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from utils.word_cover import load as load_covered  # noqa: E402

SCRIPT_DIR = Path(__file__).resolve().parent
REPO_ROOT = SCRIPT_DIR.parents[1]
DATA_DIR = REPO_ROOT / "data"

COLORS = {"green": "C6EFCE", "yellow": "FFEB9C", "red": "FFC7CE", "white": "FFFFFF", "grey": "D9D9D9"}
LABELS = {"green": "Mature/solid", "yellow": "Review/consolidating", "red": "Needs review", "white": "Not yet learned / not in export", "grey": "No card needed"}
ACTIONS = {"green": "Keep; no action needed", "yellow": "Review soon", "red": "Prioritise review; consider rewriting card", "white": "Add to Anki if unknown", "grey": "Too easy for a card, or not worth studying"}

# Words counted under a related card, and words that need no card
VARIANT_MAP, NO_CARD_NEEDED = load_covered()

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

def parse_txt(filepath):
    entries = defaultdict(list)
    with open(filepath, encoding="utf-8") as f:
        for line in f:
            m = line_re.match(line.strip())
            if not m: continue
            entries[m.group("word").strip()].append({
                "word": m.group("word").strip(),
                "maturity": m.group("maturity"),
                "ivl": int(m.group("ivl")) if m.group("ivl") else 0,
                "ease": int(m.group("ease")) if m.group("ease") else 0,
            })
    return entries

def pick_representative(cards):
    if not cards: return None
    return sorted(
        cards,
        key=lambda c: (RANK.get(c["maturity"], 0), c["ease"], c["ivl"]),
        reverse=True,
    )[0]

def classify(card, flags):
    if card is None: return "white", "absent from this Anki export", flags
    mat, ease, ivl = card["maturity"], card["ease"], card["ivl"]

    if mat == "new": return "white", "new card in Anki", flags
    if mat == "mature":
        if ease is not None and ease < 180:
            flags.append("mature-but-shaky")
            return "yellow", "mature but low ease", flags
        return "green", "mature and solid", flags
    if mat in ("young", "learning", "relearning"):
        if ease is not None and ease < 180:
            return "red", "low ease", flags
        return "yellow", "young/consolidating", flags
    return "yellow", "review", flags

def main(anki_files, master_xlsx, out_xlsx):
    anki_by_word = defaultdict(list)
    
    for filepath in anki_files:
        filepath = Path(filepath)
        print(f"Loading data from: {filepath.name}")
        if filepath.suffix.lower() == '.csv':
            data = parse_csv(filepath)
        else:
            data = parse_txt(filepath)
            
        for w, cards in data.items():
            anki_by_word[w].extend(cards)

    anki_by_norm = defaultdict(list)
    for w, cards in anki_by_word.items():
        anki_by_norm[norm_cn(w)].extend(cards)

    print(f"Loading Master list: {master_xlsx}")
    try:
        src = load_workbook(master_xlsx, data_only=True)
    except FileNotFoundError:
        print(f"Error: Could not find master file '{master_xlsx}'.")
        sys.exit(1)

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
            
            if chinese in NO_CARD_NEEDED and not anki_by_norm.get(norm_cn(chinese)):
                summary[sheet_name]["grey"] += 1
                ws_out.append([no, chinese, pinyin, english, "", LABELS["grey"], "", "", "", "in covered_words.json", ACTIONS["grey"]])
                fill = PatternFill(start_color=COLORS["grey"], end_color=COLORS["grey"], fill_type="solid")
                for cell in ws_out[ws_out.max_row]: cell.fill = fill
                continue

            flags = []
            key = norm_cn(chinese)
            cards = anki_by_norm.get(key, [])

            if not cards and chinese in VARIANT_MAP:
                mapped_list = VARIANT_MAP[chinese]
                for mapped in mapped_list:
                    cards = anki_by_norm.get(norm_cn(mapped), [])
                    if cards:
                        flags.append(f"variant mapped to {mapped}")
                        break
                if not cards:
                    flags.append(f"variant attempted: {', '.join(mapped_list)}")

            if len(cards) > 1: flags.append(f"duplicate: {len(cards)} cards")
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
        ws_out.freeze_panes = "A2"
        for i, w in enumerate([6, 16, 18, 28, 16, 25, 10, 8, 9, 40, 45], start=1):
            ws_out.column_dimensions[get_column_letter(i)].width = w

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

    out.save(out_xlsx)
    print(f"Successfully generated {out_xlsx}")

if __name__ == "__main__":
    parser = argparse.ArgumentParser(
        description="Annotate HSK 3/4 wordlists with Anki progress.",
        formatter_class=argparse.ArgumentDefaultsHelpFormatter
    )
    parser.add_argument("files", nargs="*", help="Specific Anki export file(s) (CSV or TXT)")
    parser.add_argument("-i", "--input", help="Path to a specific Anki export file (CSV or TXT)")
    parser.add_argument("-p", "--prefix", help="Legacy prefix to search for TXT files in data/")
    parser.add_argument("-m", "--master", default=str(DATA_DIR / "reference" / "HSK30_3_4_wordlist.xlsx"), help="Path to master HSK Excel")
    parser.add_argument("-o", "--output", default=str(DATA_DIR / "hsk_anki_annotated_colored.xlsx"), help="Output Excel path")

    args = parser.parse_args()

    input_files = []
    if args.input: input_files.append(args.input)
    if args.files: input_files.extend(args.files)
    
    if args.prefix:
        input_files.extend(glob.glob(f"{args.prefix}*.txt"))
        input_files.extend(glob.glob(str(DATA_DIR / f"{args.prefix}*.txt")))

    if not input_files:
        default_csv = DATA_DIR / "all_cards_export.csv"
        if default_csv.exists():
            input_files.append(default_csv)
        else:
            input_files.extend(glob.glob(str(DATA_DIR / "anki_part*.txt")))
            input_files.extend(glob.glob(str(DATA_DIR / "anki_chunk*.txt")))

    if not input_files:
        parser.error("No Anki files found. Please provide a file, use --prefix, or run export_cards.py first.")

    main(input_files, args.master, args.output)
