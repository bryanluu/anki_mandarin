#!/usr/bin/env python3
"""
Script: export_cards.py
Purpose: Queries AnkiConnect for all cards in the "Keats Mandarin" deck 
         and exports them to a CSV file. Includes rich HTML, plain text, 
         and full learning statistics (interval, ease, lapses, etc.) 
         for deep analysis or passing to an LLM.

Usage:
    python scripts/export_cards.py
"""
import json
import requests
import csv
import re
from pathlib import Path

ANKI_URL = "http://localhost:8765"

# --- Robust Pathing ---
SCRIPT_DIR = Path(__file__).resolve().parent
REPO_ROOT = SCRIPT_DIR.parents[1]
DATA_DIR = REPO_ROOT / "data"
OUTPUT_FILE = DATA_DIR / "all_cards_export.csv"

def invoke(action, **params):
    return requests.post(ANKI_URL, json={'action': action, 'params': params, 'version': 6}).json()['result']

def strip_html(text):
    """Helper to extract clean text from HTML for analysis."""
    text = re.sub(r'<br\s*/?>', ' ', text) # Replace breaks with space
    text = re.sub(r'<[^>]+>', '', text)    # Strip all other tags
    return re.sub(r'\s+', ' ', text).strip()

def main():
    query = 'deck:"Keats Mandarin"'
    print(f"Searching Anki for: {query}")
    
    card_ids = invoke('findCards', query=query)
    if not card_ids:
        print("No cards found in Keats Mandarin.")
        return

    print(f"Found {len(card_ids)} cards. Fetching details...")
    
    # Fetch card stats (interval, ease, type)
    chunk_size = 500
    cards_info = []
    for i in range(0, len(card_ids), chunk_size):
        cards_info.extend(invoke('cardsInfo', cards=card_ids[i:i+chunk_size]))

    # Fetch note content (Front, Back, Tags)
    note_ids = list(set(card['note'] for card in cards_info))
    notes_info = []
    for i in range(0, len(note_ids), chunk_size):
        notes_info.extend(invoke('notesInfo', notes=note_ids[i:i+chunk_size]))
    
    # Map notes by ID for quick lookup
    notes_map = {n['noteId']: n for n in notes_info}

    # Ensure data directory exists
    DATA_DIR.mkdir(parents=True, exist_ok=True)

    # Card Type mapping from Anki API
    type_map = {0: "New", 1: "Learning", 2: "Review", 3: "Relearning"}

    with open(OUTPUT_FILE, 'w', encoding='utf-8', newline='') as f:
        writer = csv.writer(f)
        # Write Headers
        writer.writerow([
            "Front", "Tags", "HTML_Back", "Plain_Text_Back", 
            "Card_Type", "Interval_Days", "Ease_Percent", 
            "Lapses", "Total_Reviews", "Due_Date"
        ])

        for card in cards_info:
            note = notes_map.get(card['note'])
            if not note: continue

            front = note['fields']['Chinese']['value']
            html_back = note['fields']['Back']['value']
            tags = ", ".join(note.get('tags', []))
            
            plain_back = strip_html(html_back)
            
            # Anki stores ease as an integer (e.g., 2500 = 250%)
            ease_raw = card.get('factor', 0)
            ease_percent = round(ease_raw / 10) if ease_raw > 0 else 0
            
            writer.writerow([
                front,
                tags,
                html_back,
                plain_back,
                type_map.get(card['type'], "Unknown"),
                card['interval'],
                ease_percent,
                card['lapses'],
                card['reps'],
                card['due']
            ])

    print(f"Successfully exported {len(cards_info)} cards to '{OUTPUT_FILE}'!")
    print("You can open this in Excel or analyze it with pandas.")

if __name__ == '__main__':
    main()
