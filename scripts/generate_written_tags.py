#!/usr/bin/env python3
"""
generate_written_tags.py
Reads the HSK 3/4 handwritten character files (space-separated)
and outputs a JSON file mapping each character to the tag 'written'.
"""
import json
from pathlib import Path

DATA_DIR = Path("data")
OUTPUT = DATA_DIR / "written_tags.json"

def read_chars(filepath):
    chars = set()
    with open(filepath, encoding="utf-8") as f:
        for line in f:
            # Split by spaces and filter out empty strings
            for ch in line.strip().split():
                if len(ch) == 1:  # only single characters
                    chars.add(ch)
    return chars

def main():
    hsk3 = read_chars(DATA_DIR / "hsk3_handwritten.txt")
    hsk4 = read_chars(DATA_DIR / "hsk4_handwritten.txt")
    all_chars = hsk3 | hsk4

    mapping = {ch: ["written"] for ch in sorted(all_chars)}
    with open(OUTPUT, "w", encoding="utf-8") as f:
        json.dump(mapping, f, ensure_ascii=False, indent=2)

    print(f"Wrote {len(mapping)} characters to {OUTPUT}")
    print(f"  HSK 3: {len(hsk3)} chars")
    print(f"  HSK 4: {len(hsk4)} chars")

if __name__ == "__main__":
    main()
