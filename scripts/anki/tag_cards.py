#!/usr/bin/env python3
"""
Script: tag_cards.py
Purpose: Adds or removes arbitrary tags on existing Anki cards without touching the 
         card content or study progress. 
         Tags prefixed with a minus sign (-) will be removed.
         Useful for backfilling tags like 'spoken', 'written', or fixing 'HSK3'/'HSK4' conflicts.

Usage:
    python scripts/tag_cards.py data/updates_tags.json

Input File Format (JSON):
    {
      "苹果": ["HSK1", "noun"],
      "聊天儿": ["spoken"],
      "干": ["-HSK3", "HSK4"]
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

def main():
    parser = argparse.ArgumentParser(description="Add or remove tags from Anki cards via JSON.")
    parser.add_argument("json_file", help="Path to the JSON file containing the tag updates")
    args = parser.parse_args()

    try:
        with open(args.json_file, 'r', encoding='utf-8') as f:
            tag_updates = json.load(f)
    except FileNotFoundError:
        print(f"Error: Could not find '{args.json_file}'")
        sys.exit(1)

    print(f"Loaded tag updates for {len(tag_updates)} words.")

    note_ids = invoke('findNotes', query='deck:"Keats Mandarin"')
    if not note_ids:
        print("No notes found in Keats Mandarin.")
        sys.exit(0)

    notes_info = []
    chunk_size = 500
    for i in range(0, len(note_ids), chunk_size):
        notes_info.extend(invoke('notesInfo', notes=note_ids[i:i+chunk_size]))
    
    updated_count = 0

    for note in notes_info:
        note_id = note['noteId']
        front_field = note['fields']['Chinese']['value'].strip()
        
        if front_field in tag_updates:
            tags_list = tag_updates[front_field]
            
            # Split tags into additions and removals
            tags_to_add = [t for t in tags_list if not t.startswith("-")]
            tags_to_remove = [t[1:] for t in tags_list if t.startswith("-")]

            # Apply additions
            if tags_to_add:
                invoke('addTags', notes=[note_id], tags=" ".join(tags_to_add))
                print(f"✅ Tagged {front_field} with: {', '.join(tags_to_add)}")

            # Apply removals
            if tags_to_remove:
                invoke('removeTags', notes=[note_id], tags=" ".join(tags_to_remove))
                print(f"🗑️ Removed tags from {front_field}: {', '.join(tags_to_remove)}")

            updated_count += 1

    print(f"\nSuccessfully processed tags for {updated_count} cards.")

if __name__ == '__main__':
    main()
