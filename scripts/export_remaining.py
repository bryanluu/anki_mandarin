#!/usr/bin/env python3
"""
Script: export_remaining.py
Purpose: Queries AnkiConnect for all cards in the "Keats Mandarin" deck 
         that do NOT have the 'enhanced' tag. Exports them to a text file 
         in the data/ directory so they can be passed to an LLM for 
         enrichment.

Usage:
    python scripts/export_remaining.py
"""
import json
import requests
from pathlib import Path

ANKI_URL = "http://localhost:8765"

# --- Robust Pathing ---
SCRIPT_DIR = Path(__file__).resolve().parent
REPO_ROOT = SCRIPT_DIR.parent
DATA_DIR = REPO_ROOT / "data"
OUTPUT_FILE = DATA_DIR / "remaining_words.txt"

def invoke(action, **params):
    return requests.post(ANKI_URL, json={'action': action, 'params': params, 'version': 6}).json()['result']

def main():
    # Find all notes in the deck that DO NOT have the enhanced tag
    query = 'deck:"Keats Mandarin" -tag:enhanced'
    print(f"Searching Anki for: {query}")
    
    note_ids = invoke('findNotes', query=query)
    if not note_ids:
        print("No remaining notes found!")
        return

    print(f"Found {len(note_ids)} words to export. Fetching details...")
    
    chunk_size = 500
    notes_info = []
    for i in range(0, len(note_ids), chunk_size):
        notes_info.extend(invoke('notesInfo', notes=note_ids[i:i+chunk_size]))

    # Ensure data directory exists
    DATA_DIR.mkdir(parents=True, exist_ok=True)

    with open(OUTPUT_FILE, 'w', encoding='utf-8') as f:
        f.write("Here is the list of remaining vocabulary words. Format is: Chinese | Current Back (Pinyin + Meaning)\n\n")
        for note in notes_info:
            front = note['fields']['Front']['value'].strip()
            back = note['fields']['Back']['value'].strip()
            back = back.replace('<br>', ' ').replace('<div>', '').replace('</div>', '')
            f.write(f"{front} | {back}\n")

    print(f"Successfully exported {len(notes_info)} words to '{OUTPUT_FILE}'!")

if __name__ == '__main__':
    main()
