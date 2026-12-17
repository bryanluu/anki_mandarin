#!/usr/bin/env python3
"""
Script: add_new_cards.py
Purpose: Adds brand new vocabulary directly to Anki via AnkiConnect.
         Bypasses the .apkg import method, injecting rich HTML and tags
         while checking for duplicates to prevent overwriting existing cards.

Usage:
    python scripts/add_new_cards.py data/new_words.json

Input File Format (JSON):
    [
      {
        "w": "苹果",
        "html": "<div>...rich HTML back...</div>",
        "tags": ["noun", "HSK1"]
      }
    ]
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
            print(f"Error in response: {response['error']}")
            return None
        return response['result']
    except requests.exceptions.ConnectionError:
        print("Error: Could not connect to AnkiConnect. Is Anki running?")
        sys.exit(1)

def main():
    parser = argparse.ArgumentParser(description="Add new enriched cards to Anki.")
    parser.add_argument("json_file", help="Path to the JSON file containing the new cards")
    args = parser.parse_args()

    try:
        with open(args.json_file, 'r', encoding='utf-8') as f:
            cards = json.load(f)
    except FileNotFoundError:
        print(f"Error: Could not find '{args.json_file}'")
        sys.exit(1)

    print(f"Loaded {len(cards)} cards to add.")

    added_count = 0
    skipped_count = 0

    for card in cards:
        front = card["w"]
        back = card["html"]
        # Default to empty list instead of ['enhanced']
        tags = card.get("tags", [])

        # Check if the card already exists to prevent duplicates
        query = f'deck:"Keats Mandarin" "Chinese:{front}"'
        existing_notes = invoke('findNotes', query=query)
        
        if existing_notes:
            print(f"⏭️ Skipped (already exists): {front}")
            skipped_count += 1
            continue

        # Create the new note
        note = {
            "deckName": "Keats Mandarin",
            "modelName": "Mandarin Vocabulary",
            "fields": {
                "Chinese": front,
                "Back": back
            },
            "tags": tags,
            "options": {
                "allowDuplicate": False
            }
        }
        
        result = invoke('addNote', note=note)
        if result:
            print(f"✅ Added: {front}")
            added_count += 1
        else:
            print(f"❌ Failed to add: {front}")

    print(f"\n--- Summary ---")
    print(f"Added: {added_count} | Skipped: {skipped_count}")
    print("Please open Anki to verify, then press 'Sync' to push changes to your devices.")

if __name__ == '__main__':
    main()
