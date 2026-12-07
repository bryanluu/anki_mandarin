#!/usr/bin/env python3
"""
Script: export_cards.py
Purpose: Queries AnkiConnect for all cards in the "Keats Mandarin" deck 
         and exports them to a text file in the data/ directory. Useful 
         for passing your entire deck to an LLM for bulk analysis or 
         generating reports.

Usage:
    python scripts/export_cards.py
"""
import json
import requests
from pathlib import Path

ANKI_URL = "http://localhost:8765"

# --- Robust Pathing ---
SCRIPT_DIR = Path(__file__).resolve().parent
REPO_ROOT = SCRIPT_DIR.parent
DATA_DIR = REPO_ROOT / "data"
OUTPUT_FILE = DATA_DIR / "all_cards_export.txt"

def invoke(action, **params):
    return requests.post(ANKI_URL, json={'action': action, 'params': params, 'version': 6}).json()['result']

def main():
    query = 'deck:"Keats Mandarin"'
    print(f"Searching Anki for: {query}")
    
    note_ids = invoke('findNotes', query=query)
    if not note_ids:
        print("No notes found in Keats Mandarin.")
        return

    print(f"Found {len(note_ids)} words to export. Fetching details...")
    
    chunk_size = 500
    notes_info = []
    for i in range(0, len(note_ids), chunk_size):
        notes_info.extend(invoke('notesInfo', notes=note_ids[i:i+chunk_size]))

    # Ensure data directory exists
    DATA_DIR.mkdir(parents=True, exist_ok=True)

    with open(OUTPUT_FILE, 'w', encoding='utf-8') as f:
        f.write("Here is the list of all cards in the deck. Format is: Chinese | Tags | Current Back\n\n")
        for note in notes_info:
            front = note['fields']['Front']['value'].strip()
            back = note['fields']['Back']['value'].strip()
            # Strip HTML for clean text export
            back = back.replace('<br>', ' ').replace('<div>', '').replace('</div>', '')
            tags = ", ".join(note.get('tags', []))
            f.write(f"{front} | {tags} | {back}\n")

    print(f"Successfully exported {len(notes_info)} words to '{OUTPUT_FILE}'!")

if __name__ == '__main__':
    main()
