#!/usr/bin/env python3
"""
csv_to_anki_cards.py

Read a Mandarin vocabulary CSV (columns: Chinese, Pinyin, Meaning, Tags)
and print each word as an Anki card preview in the terminal.

Stage 2: consumes CSV, still terminal output.
"""

import argparse
import sys
import pandas as pd

def main():
    parser = argparse.ArgumentParser(
        description="Convert a Mandarin CSV word list to Anki card previews."
    )
    parser.add_argument("csv_file", help="Path to the .csv file")
    args = parser.parse_args()

    try:
        df = pd.read_csv(args.csv_file)
    except Exception as e:
        print(f"Error reading file: {e}", file=sys.stderr)
        sys.exit(1)

    # Check required columns
    required = {"Chinese", "Pinyin", "Meaning", "Tags"}
    if not required.issubset(df.columns):
        print(f"Error: CSV must contain columns: {', '.join(required)}", file=sys.stderr)
        sys.exit(1)

    # Drop rows with any missing critical data
    df = df.dropna(subset=["Chinese", "Pinyin", "Meaning", "Tags"])

    for _, row in df.iterrows():
        chinese = str(row["Chinese"]).strip()
        pinyin = str(row["Pinyin"]).strip()
        meaning = str(row["Meaning"]).strip()
        tags = str(row["Tags"]).strip()

        if not chinese or not pinyin:
            continue

        # Print in a readable card format
        print(f"Front: {chinese}")
        print(f"Back:  {pinyin} {meaning}")
        print(f"Tags:  {tags}")
        print("-" * 40)

if __name__ == "__main__":
    main()
