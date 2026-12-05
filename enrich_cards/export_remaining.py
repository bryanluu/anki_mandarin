#!/usr/bin/env python3
import json
import requests

ANKI_URL = "http://localhost:8765"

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
    
    # Fetch the details (chunked to avoid overwhelming the API)
    chunk_size = 500
    notes_info = []
    for i in range(0, len(note_ids), chunk_size):
        notes_info.extend(invoke('notesInfo', notes=note_ids[i:i+chunk_size]))

    # Write to a text file
    with open('remaining_words.txt', 'w', encoding='utf-8') as f:
        f.write("Here is the list of remaining vocabulary words. Format is: Chinese | Current Back (Pinyin + Meaning)\n\n")
        for note in notes_info:
            front = note['fields']['Front']['value'].strip()
            back = note['fields']['Back']['value'].strip()
            # Remove HTML tags if any exist from old cards (just in case)
            back = back.replace('<br>', ' ').replace('<div>', '').replace('</div>', '')
            f.write(f"{front} | {back}\n")

    print(f"Successfully exported {len(notes_info)} words to 'remaining_words.txt'!")
    print("You can now open this file and copy its contents to your LLM.")

if __name__ == '__main__':
    main()
