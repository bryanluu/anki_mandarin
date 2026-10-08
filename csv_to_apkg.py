#!/usr/bin/env python3
"""
csv_to_apkg.py

Read a Mandarin vocabulary CSV (columns: Chinese, Pinyin, Meaning, Tags)
and produce both:
  1. Terminal preview of each card (debug)
  2. An .apkg file importable into Anki

Card format:
  Front: Chinese characters
  Back:  Pinyin (Meaning)
  Tags:  part-of-speech or function

Deck name is hardcoded to "Keats Mandarin".
Output filename defaults to the input CSV base name with .apkg extension.
Uses the standard "Basic" Note Type to match existing Anki cards.
"""

import argparse
import sys
import os
import hashlib
import pandas as pd
import genanki

DECK_NAME = "Keats Mandarin"


def make_deck_id(deck_name: str) -> int:
    """Generate a stable numeric deck ID from the deck name."""
    return int(hashlib.md5(deck_name.encode()).hexdigest()[:8], 16)


def build_model() -> genanki.Model:
    """Define the standard Anki 'Basic' note type."""
    return genanki.Model(
        model_id=1555674328991,  # Standard Anki Basic model ID
        name="Basic",
        fields=[
            {"name": "Front"},
            {"name": "Back"},
        ],
        templates=[
            {
                "name": "Card 1",
                "qfmt": "{{Front}}",
                "afmt": "{{FrontSide}}<hr id=answer>{{Back}}",
            },
        ],
        css="""
        .card {
            font-family: arial;
            font-size: 20px;
            text-align: center;
            color: black;
            background-color: white;
        }
        """,
    )


def main():
    parser = argparse.ArgumentParser(
        description="Convert a Mandarin CSV to Anki .apkg (with terminal preview)."
    )
    parser.add_argument("csv_file", help="Path to the .csv file")
    parser.add_argument(
        "--output-dir",
        default=".",
        help="Directory to write the .apkg file (default: current directory)",
    )
    args = parser.parse_args()

    # ── Read CSV ──────────────────────────────────────────
    try:
        df = pd.read_csv(args.csv_file)
    except Exception as e:
        print(f"Error reading file: {e}", file=sys.stderr)
        sys.exit(1)

    required = {"Chinese", "Pinyin", "Meaning", "Tags"}
    if not required.issubset(df.columns):
        print(f"Error: CSV must contain columns: {', '.join(required)}", file=sys.stderr)
        sys.exit(1)

    df = df.dropna(subset=["Chinese", "Pinyin", "Meaning", "Tags"])

    # ── Build deck & model ────────────────────────────────
    deck = genanki.Deck(
        deck_id=make_deck_id(DECK_NAME),
        name=DECK_NAME,
    )
    model = build_model()

    count = 0
    for _, row in df.iterrows():
        chinese = str(row["Chinese"]).strip()
        pinyin = str(row["Pinyin"]).strip()
        meaning = str(row["Meaning"]).strip()
        tags = str(row["Tags"]).strip()

        if not chinese or not pinyin:
            continue

        # Back field: pinyin + (meaning)
        back = f"{pinyin} {meaning}"

        # ── Terminal preview (debug) ──────────────────────
        print(f"Front: {chinese}")
        print(f"Back:  {back}")
        print(f"Tags:  {tags}")
        print("-" * 40)

        # ── Create Anki note ──────────────────────────────
        note = genanki.Note(
            model=model,
            fields=[chinese, back],
            tags=[tags],
        )
        deck.add_note(note)
        count += 1

    # ── Determine output path ─────────────────────────────
    base = os.path.splitext(os.path.basename(args.csv_file))[0] + ".apkg"
    output_path = os.path.join(args.output_dir, base)

    # ── Write .apkg ───────────────────────────────────────
    if count == 0:
        print("No valid cards found — nothing written.", file=sys.stderr)
        sys.exit(1)

    package = genanki.Package(deck)
    package.write_to_file(output_path)

    print(f"\nWrote {count} cards to {output_path}")
    print(f"Deck name: {DECK_NAME}")


if __name__ == "__main__":
    main()
