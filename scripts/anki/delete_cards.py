#!/usr/bin/env python3
"""
Script: delete_cards.py
Purpose: Deletes specific cards from Anki based on their Front field.
         Useful for removing standalone grammar halves that are now
         covered by full structural cards.

Usage:
    python scripts/delete_cards.py data/delete_cards.json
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
        if len(response) > 2 and 'error' in response:
            print(f"Error: {response['error']}")
            return None
        return response['result']
    except requests.exceptions.ConnectionError:
        print("Error: Could not connect to AnkiConnect. Is Anki running?")
        sys.exit(1)

def main():
    parser = argparse.ArgumentParser(description="Delete specific cards by Front field.")
    parser.add_argument("json_file", help="Path to JSON array of exact Front fields to delete")
    args = parser.parse_args()

    try:
        with open(args.json_file, 'r', encoding='utf-8') as f:
            words_to_delete = json.load(f)
    except FileNotFoundError:
        print(f"Error: Could not find '{args.json_file}'")
        sys.exit(1)

    print(f"Loaded {len(words_to_delete)} words to delete.")

    deleted_count = 0

    for word in words_to_delete:
        # Find the note ID by exact match on the Front field
        query = f'deck:"Keats Mandarin" "Chinese:{word}"'
        note_ids = invoke('findNotes', query=query)
        
        if not note_ids:
            print(f"⏭️ Skipped (not found): {word}")
            continue
            
        # Delete the notes
        result = invoke('deleteNotes', notes=note_ids)
        if result is None: # deleteNotes returns null on success
            print(f"🗑️ Deleted: {word} ({len(note_ids)} note(s))")
            deleted_count += 1

    print(f"\n--- Summary ---")
    print(f"Successfully deleted {deleted_count} standalone cards.")
    print("Please open Anki to verify, then press 'Sync'.")

if __name__ == '__main__':
    main()
