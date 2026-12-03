#!/usr/bin/env python3
import argparse
import math
import os
import sys

def split_file(filename, chunk_size, prefix):
    if not os.path.exists(filename):
        print(f"Error: The file '{filename}' was not found.")
        sys.exit(1)

    with open(filename, "r", encoding="utf-8") as f:
        lines = f.readlines()

    header = []
    data = []
    
    # Separate the header (# and ## lines) from the card data
    for line in lines:
        if line.startswith("#") or line.startswith("##"):
            header.append(line)
        elif line.strip():  # skip empty lines
            data.append(line)

    if not data:
        print("Error: No card data found in the file.")
        sys.exit(1)

    num_chunks = math.ceil(len(data) / chunk_size)
    print(f"Found {len(data)} cards. Splitting into {num_chunks} file(s) of max {chunk_size} lines...")
    
    for i in range(num_chunks):
        chunk_data = data[i*chunk_size : (i+1)*chunk_size]
        
        # Generate output filename (e.g., anki_chunk_1.txt)
        out_name = f"{prefix}{i+1}.txt"
        
        with open(out_name, "w", encoding="utf-8") as f:
            f.writelines(header)
            f.writelines(chunk_data)
            
        print(f"  -> Created {out_name} ({len(chunk_data)} cards)")

    print("Done!")

if __name__ == "__main__":
    parser = argparse.ArgumentParser(
        description="Split an Anki text export into smaller chunks for LLM processing.",
        formatter_class=argparse.ArgumentDefaultsHelpFormatter
    )
    
    parser.add_argument(
        "filename", 
        help="Path to the Anki export txt file (e.g., anki_words_20261202_2257.txt)"
    )
    parser.add_argument(
        "-c", "--chunk-size", 
        type=int, 
        default=300, 
        help="Number of cards per chunk"
    )
    parser.add_argument(
        "-p", "--prefix", 
        default="anki_chunk_", 
        help="Prefix for the output filenames"
    )

    args = parser.parse_args()
    
    split_file(args.filename, args.chunk_size, args.prefix)
