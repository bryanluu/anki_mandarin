#!/usr/bin/env python3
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

    # Search the whole deck, not just 'old' cards
    query = 'deck:"Keats Mandarin"'
    note_ids = invoke('findNotes', query=query)
    
    if not note_ids:
        print("No notes found in Keats Mandarin.")
        sys.exit(0)

    # We chunk this just in case there are thousands of notes
    chunk_size = 500
    notes_info = []
    for i in range(0, len(note_ids), chunk_size):
        notes_info.extend(invoke('notesInfo', notes=note_ids[i:i+chunk_size]))
    
    updated_count = 0
    matched_fronts = set()

    for note in notes_info:
        note_id = note['noteId']
        front_field = note['fields']['Front']['value'].strip()
        
        if front_field in updates:
            new_back = updates[front_field]
            
            # 1. Update the Back field
            invoke('updateNoteFields', note={'id': note_id, 'fields': {'Back': new_back}})
            
            # 2. Add the 'enhanced' tag
            invoke('addTags', notes=[note_id], tags='enhanced')
            
            # 3. Clean up the 'old' tag if they still have it
            if 'old' in note['tags']:
                invoke('removeTags', notes=[note_id], tags='old')
            
            updated_count += 1
            matched_fronts.add(front_field)
            print(f"✅ Updated & Tagged: {front_field}")

    print(f"\n--- Summary ---")
    print(f"Successfully updated and tagged {updated_count} cards with 'enhanced'.")
    
    unmatched_keys = set(updates.keys()) - matched_fronts
    if unmatched_keys:
        print(f"\n⚠️ Warning: The following {len(unmatched_keys)} words from your JSON did not match any cards in Anki:")
        for key in unmatched_keys:
            print(f"  - {key}")
            
    print("\nPlease open Anki to verify, then press 'Sync' to push to your iPad.")

if __name__ == '__main__':
    main()
