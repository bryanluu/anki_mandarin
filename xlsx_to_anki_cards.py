#!/usr/bin/env python3
"""
xlsx_to_anki_cards.py

Read a Mandarin vocabulary XLSX file (with columns '生词' and '拼音')
and print each word as an Anki card in the terminal.

Stage 1: plain terminal output.
"""

import argparse
import sys
import pandas as pd

def main():
    parser = argparse.ArgumentParser(
        description="Convert a Mandarin XLSX word list to Anki card previews."
    )
    parser.add_argument("xlsx_file", help="Path to the .xlsx file")
    args = parser.parse_args()

    try:
        # Skip the first 5 rows (metadata/instructions) and use row 6 as header
        df = pd.read_excel(args.xlsx_file, skiprows=5)
    except Exception as e:
        print(f"Error reading file: {e}", file=sys.stderr)
        sys.exit(1)

    # Check that required columns exist
    if "生词" not in df.columns or "拼音" not in df.columns:
        print("Error: The file must contain columns '生词' and '拼音'.", file=sys.stderr)
        sys.exit(1)

    # Drop rows where both columns are empty
    df = df.dropna(subset=["生词", "拼音"], how="all")

    for _, row in df.iterrows():
        chinese = str(row["生词"]).strip()
        pinyin = str(row["拼音"]).strip()
        if not chinese or not pinyin:
            continue

        # Placeholders for meaning and tags – to be filled in later stages
        meaning = "(meaning)"
        tags = "tags"

        # Print in a readable card format
        print(f"Front: {chinese}")
        print(f"Back:  {pinyin} {meaning}")
        print(f"Tags:  {tags}")
        print("-" * 40)

if __name__ == "__main__":
    main()
