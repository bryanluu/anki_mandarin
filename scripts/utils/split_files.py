#!/usr/bin/env python3
"""
Script: split_files.py
Purpose: Splits large data files (TXT or CSV) into smaller chunks so they can 
         be uploaded to LLMs (which often truncate around 400-500 lines).
         Automatically empties and recreates a 'data/chunks/' directory 
         to prevent mixing old chunks with new ones.

Usage:
    python scripts/split_files.py data/all_cards_export.csv -c 300 -p anki_chunk_
"""
import argparse
import math
import csv
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent
REPO_ROOT = SCRIPT_DIR.parents[1]
DATA_DIR = REPO_ROOT / "data"
CHUNKS_DIR = DATA_DIR / "chunks"

def split_file(filepath, chunk_size, prefix):
    filepath = Path(filepath)
    if not filepath.exists():
        print(f"Error: The file '{filepath}' was not found.")
        return

    # Clean up previous chunks to avoid confusion
    if CHUNKS_DIR.exists():
        for item in CHUNKS_DIR.iterdir():
            if item.is_file():
                item.unlink()
        print(f"🧹 Cleaned up previous chunks in {CHUNKS_DIR.name}/")
    else:
        CHUNKS_DIR.mkdir(parents=True, exist_ok=True)
    
    is_csv = filepath.suffix.lower() == '.csv'
    
    if is_csv:
        with open(filepath, "r", encoding="utf-8", newline='') as f:
            reader = list(csv.reader(f))
        header = reader[0]
        data = reader[1:]
    else:
        with open(filepath, "r", encoding="utf-8") as f:
            lines = f.readlines()
        header = []
        data = []
        for line in lines:
            if line.startswith("#") or line.startswith("##"):
                header.append(line)
            elif line.strip():
                data.append(line)

    if not data:
        print("Error: No data found in the file.")
        return

    num_chunks = math.ceil(len(data) / chunk_size)
    print(f"Found {len(data)} lines/cards. Splitting into {num_chunks} file(s) of max {chunk_size}...")
    
    for i in range(num_chunks):
        chunk_data = data[i*chunk_size : (i+1)*chunk_size]
        out_name = CHUNKS_DIR / f"{prefix}{i+1}{filepath.suffix}"
        
        if is_csv:
            with open(out_name, "w", encoding="utf-8", newline='') as f:
                writer = csv.writer(f)
                writer.writerow(header)
                writer.writerows(chunk_data)
        else:
            with open(out_name, "w", encoding="utf-8") as f:
                f.writelines(header)
                f.writelines(chunk_data)
                
        print(f"  -> Created {out_name} ({len(chunk_data)} items)")

    print(f"Done! Files saved to {CHUNKS_DIR}")

if __name__ == "__main__":
    parser = argparse.ArgumentParser(
        description="Split an Anki export (TXT or CSV) into smaller chunks for LLM processing.",
        formatter_class=argparse.ArgumentDefaultsHelpFormatter
    )
    
    parser.add_argument(
        "filename", 
        help="Path to the export file (e.g., data/all_cards_export.csv)"
    )
    parser.add_argument(
        "-c", "--chunk-size", 
        type=int, 
        default=300, 
        help="Number of lines/cards per chunk"
    )
    parser.add_argument(
        "-p", "--prefix", 
        default="anki_chunk_", 
        help="Prefix for the output filenames"
    )

    args = parser.parse_args()
    
    split_file(args.filename, args.chunk_size, args.prefix)
