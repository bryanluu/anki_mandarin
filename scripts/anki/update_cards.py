#!/usr/bin/env python3
"""
Script: enrich_cards.py
Purpose: Updates existing Anki cards with rich HTML context (overwriting the 
         Back field). Used for migrating old plain-text cards to the new 
         HTML format, or for fixing polyphonic characters by overwriting 
         them with updated HTML.

Usage:
    python scripts/update_cards.py data/batch1.html.json

Input File Format (JSON):
    {
      "苹果": "<div>...rich HTML back...</div>",
      "得": "<div>...rich HTML back...</div>"
    }
"""
import json
import requests
import sys
import argparse

ANKI_URL = "http://localhost:8765"

def invoke(action, **params):
    request_payload = json.dumps({'action': action, 'params': params, 'version': 6})
    try:
        response = requests.post(ANKI_URL, request_payload).json()
        if len(response) > 2:
            print(f"Error in response: {response}")
        return response['result']
    except requests.exceptions.ConnectionError:
        print("Error: Could not connect to AnkiConnect. Is Anki running?")
        sys.exit(1)
    except Exception as e:
        print(f"Error: {e}")
        sys.exit(1)

def main():
    parser = argparse.ArgumentParser(description="Update Anki cards with rich HTML from a JSON file.")
    parser.add_argument("json_file", help="Path to the JSON file containing the updates")
    args = parser.parse_args()

    try:
        with open(args.json_file, 'r', encoding='utf-8') as f:
            updates = json.load(f)
    except FileNotFoundError:
        print(f"Error: Could not find '{args.json_file}'")
        sys.exit(1)

    print(f"Loaded {len(updates)} card updates from {args.json_file}.")

    query = 'deck:"Keats Mandarin"'
    note_ids = invoke('findNotes', query=query)
    
    if not note_ids:
        print("No notes found in Keats Mandarin.")
        sys.exit(0)

    chunk_size = 500
    notes_info = []
    for i in range(0, len(note_ids), chunk_size):
        notes_info.extend(invoke('notesInfo', notes=note_ids[i:i+chunk_size]))
    
    updated_count = 0
    matched_fronts = set()

    for note in notes_info:
        note_id = note['noteId']
        front_field = note['fields']['Chinese']['value'].strip()
        
        if front_field in updates:
            new_back = updates[front_field]
            
            invoke('updateNoteFields', note={'id': note_id, 'fields': {'Back': new_back}})
            updated_count += 1
            matched_fronts.add(front_field)
            print(f"✅ Updated: {front_field}")

    print(f"\n--- Summary ---")
    print(f"Successfully updated {updated_count} cards.")
    
    unmatched_keys = set(updates.keys()) - matched_fronts
    if unmatched_keys:
        print(f"\n⚠️ Warning: The following {len(unmatched_keys)} words from your JSON did not match any cards in Anki:")
        for key in unmatched_keys:
            print(f"  - {key}")
            
    print("\nPlease open Anki to verify, then press 'Sync' to push changes to your devices.")

if __name__ == '__main__':
    main()
