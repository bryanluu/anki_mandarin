#!/usr/bin/env python3
"""
Script: cli_writing_practice.py
Purpose: A terminal-based writing practice app. Pulls 'written' tagged words 
         from Anki, asks local Qwen4 (via Ollama) to generate an HSK-style 
         fill-in-the-blank sentence, and grades the user's input.
"""
import json
import requests
import random
import argparse
import sys

ANKI_URL = "http://localhost:8765"
OLLAMA_URL = "http://localhost:11434/api/generate"
OLLAMA_MODEL = "qwen4" # Change this to "qwen4" or "qwen2" if that's your exact Ollama tag
DECK_NAME = "Keats Mandarin"

def invoke_anki(action, **params):
    request_payload = json.dumps({'action': action, 'params': params, 'version': 6})
    try:
        response = requests.post(ANKI_URL, request_payload).json()
        return response['result']
    except requests.exceptions.ConnectionError:
        print("Error: Could not connect to AnkiConnect. Is Anki running?")
        sys.exit(1)

def query_ollama(prompt):
    payload = {
        "model": OLLAMA_MODEL,
        "prompt": prompt,
        "stream": False
    }
    try:
        response = requests.post(OLLAMA_URL, json=payload)
        response.raise_for_status()
        return response.json()['response'].strip()
    except requests.exceptions.ConnectionError:
        print("Error: Could not connect to Ollama. Is it running?")
        sys.exit(1)
    except Exception as e:
        print(f"Ollama API Error: {e}")
        sys.exit(1)

def get_target_words(rated_days, limit, level):
    # Base query
    query = f'deck:"{DECK_NAME}" tag:written -is:suspended rated:{rated_days}'
    
    # Append HSK level if specified
    if level:
        # Normalize the input (e.g., "hsk3" or "3" becomes "HSK3")
        clean_level = level.upper().replace("HSK", "").strip()
        query += f' tag:HSK{clean_level}'
        
    print(f"Querying Anki: {query}")
    
    note_ids = invoke_anki('findNotes', query=query)
    if not note_ids:
        print(f"No words found matching the criteria (Level: {level or 'Any'}, Rated {rated_days} days ago).")
        print("Try increasing the --rated days or removing the --level filter.")
        sys.exit(0)
        
    # Sample the notes
    sampled_ids = random.sample(note_ids, min(limit, len(note_ids)))
    notes_info = invoke_anki('notesInfo', notes=sampled_ids)
    
    words = []
    for note in notes_info:
        front = note['fields']['Front']['value'].strip()
        plain_back = note['fields'].get('Plain_Text_Back', {}).get('value', '')
        
        meaning = plain_back.split('Examples:')[0].strip() if 'Examples:' in plain_back else plain_back[:50]
        
        words.append({"word": front, "meaning": meaning})
        
    return words

def generate_question(word, meaning):
    prompt = f"""You are a Chinese language teacher creating an HSK 4 fill-in-the-blank test.
Target word: {word} (meaning: {meaning}).
Generate a single, natural-sounding Chinese sentence using this word. 
Replace the target word with '______'.
Immediately after the blank, provide the pinyin of the target word in parentheses, like this: (pīnyīn).
Only output the Chinese sentence. Do not include English translations, explanations, or quotation marks."""
    
    print("\n⏳ Asking Qwen4 to generate a sentence...")
    sentence = query_ollama(prompt)
    
    # Clean up any accidental markdown or extra text Qwen might output
    sentence = sentence.replace('```', '').strip()
    return sentence

def main():
    parser = argparse.ArgumentParser(description="Terminal writing practice.")
    parser.add_argument("--rated", type=int, default=30, help="Filter by 'rated:X' (days ago). Default 30.")
    parser.add_argument("--count", type=int, default=5, help="Number of questions to generate.")
    parser.add_argument("--level", type=str, choices=["3", "4", "HSK3", "HSK4", "hsk3", "hsk4"], help="Filter by specific HSK level.")
    args = parser.parse_args()

    print(f"--- HSK Writing Practice ---")
    if args.level:
        print(f"Target Level: {args.level.upper().replace('HSK', 'HSK ')}")
        
    words = get_target_words(args.rated, args.count, args.level)
    print(f"Found {len(words)} target words for today.\n")

    score = 0
    total = len(words)

    for i, item in enumerate(words, 1):
        target_word = item['word']
        meaning = item['meaning']
        
        question = generate_question(target_word, meaning)
        
        print(f"[{i}/{total}] {question}")
        user_answer = input("Your answer: ").strip()
        
        if user_answer == target_word:
            print("✅ Correct!\n")
            score += 1
        else:
            print(f"❌ Incorrect. The correct answer was: {target_word}\n")

    print(f"=== Session Complete ===")
    print(f"Score: {score}/{total}")
    
    if score == total:
        print("Perfect! You're ready for HSK 4 writing.")
    elif score >= total * 0.6:
        print("Good job! Keep practicing those missed characters.")
    else:
        print("A bit rusty. Time to break out the handwriting grid paper.")

if __name__ == '__main__':
    main()
