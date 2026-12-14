#!/usr/bin/env python3
"""
Script: cli_writing_practice.py
Purpose: A terminal-based writing practice app. Pulls 'written' tagged words 
         from Anki. If a local Ollama/Qwen4 instance is available, generates 
         HSK-style fill-in-the-blank sentences. Otherwise, falls back to a 
         simple pinyin + meaning prompt.
"""
import json
import requests
import random
import argparse
import sys
import re
import html

ANKI_URL = "http://localhost:8765"
OLLAMA_BASE = "http://localhost:11434"
OLLAMA_URL = f"{OLLAMA_BASE}/api/generate"
OLLAMA_MODEL = "qwen4"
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
        "stream": False,
        "options": {"temperature": 0.4}
    }
    response = requests.post(OLLAMA_URL, json=payload, timeout=180)
    response.raise_for_status()
    return response.json()['response'].strip()

def check_ollama():
    """Fast check: is Ollama up and is the model installed?
    Uses /api/tags so we don't trigger a slow cold-start model load.
    """
    try:
        r = requests.get(f"{OLLAMA_BASE}/api/tags", timeout=15)
        r.raise_for_status()
        models = [m.get("name", "") for m in r.json().get("models", [])]
        if any(m == OLLAMA_MODEL or m.startswith(f"{OLLAMA_MODEL}:") for m in models):
            return True, ""
        return False, f"Ollama is running, but model '{OLLAMA_MODEL}' not found. Installed: {', '.join(models) or '(none)'}"
    except requests.exceptions.RequestException as e:
        return False, f"Could not reach Ollama at {OLLAMA_BASE} ({e.__class__.__name__})"

def html_to_text(html_str):
    """Legacy fallback: convert Back HTML into plain text."""
    if not html_str:
        return ""
    s = re.sub(r'<hr[^>]*>', ' ||| ', html_str, flags=re.IGNORECASE)
    s = re.sub(r'<br\s*/?>', ' ', s, flags=re.IGNORECASE)
    s = re.sub(r'<[^>]+>', ' ', s)
    s = html.unescape(s)
    s = re.sub(r'\s+', ' ', s).strip()
    return s

def parse_back_legacy(plain_back):
    """Legacy fallback parser for unmigrated cards."""
    if '|||' in plain_back:
        header = plain_back.split('|||')[0].strip()
    else:
        marker_re = re.compile(r'(?i)\b(?:examples?|structure|notes?|usage)\s*[:：]')
        m = marker_re.search(plain_back)
        header = plain_back[:m.start()].strip() if m else plain_back.strip()

    if '(' in header and ')' in header:
        start = header.find('(')
        end = header.rfind(')')
        pinyin = header[:start].strip()
        meaning = header[start + 1:end].strip()
    else:
        pinyin = header
        meaning = ""

    return pinyin, meaning

def extract_senses(back_html):
    """Extract one or more (pinyin, meaning) senses from standardized HTML.
    Falls back to legacy parsing if the card hasn't been migrated yet.
    """
    back_html = back_html or ""

    # 1. Polyphonic schema: <div class="sense" data-pinyin="..." data-meaning="...">
    senses = []
    for tag in re.findall(r'<div[^>]*class="[^"]*\bsense\b[^"]*"[^>]*>', back_html):
        p_match = re.search(r'data-pinyin="([^"]*)"', tag)
        m_match = re.search(r'data-meaning="([^"]*)"', tag)
        if p_match and m_match:
            senses.append({
                "pinyin": html.unescape(p_match.group(1)).strip(),
                "meaning": html.unescape(m_match.group(1)).strip(),
            })
    if senses:
        return senses

    # 2. Single-sense schema: <div class="card-single" data-pinyin="..." data-meaning="...">
    single_tag = re.search(r'<div[^>]*class="[^"]*\bcard-single\b[^"]*"[^>]*>', back_html)
    if single_tag:
        tag = single_tag.group(0)
        p_match = re.search(r'data-pinyin="([^"]*)"', tag)
        m_match = re.search(r'data-meaning="([^"]*)"', tag)
        if p_match and m_match:
            return [{
                "pinyin": html.unescape(p_match.group(1)).strip(),
                "meaning": html.unescape(m_match.group(1)).strip(),
            }]

    # 3. Legacy fallback
    plain_back = html_to_text(back_html)
    pinyin, meaning = parse_back_legacy(plain_back)
    return [{"pinyin": pinyin, "meaning": meaning}]

def get_target_words(rated_days, limit, level):
    query = f'deck:"{DECK_NAME}" tag:written -is:suspended rated:{rated_days}'

    if level:
        clean_level = level.upper().replace("HSK", "").strip()
        query += f' tag:HSK{clean_level}'

    print(f"Querying Anki: {query}")

    note_ids = invoke_anki('findNotes', query=query)
    if not note_ids:
        print(f"No words found matching the criteria (Level: {level or 'Any'}, Rated {rated_days} days ago).")
        sys.exit(0)

    sampled_ids = random.sample(note_ids, min(limit, len(note_ids)))
    notes_info = invoke_anki('notesInfo', notes=sampled_ids)

    words = []
    for note in notes_info:
        fields = note['fields']
        front = fields.get('Front', {}).get('value', '').strip()
        back_html = fields.get('Back', {}).get('value', '')
        senses = extract_senses(back_html)
        words.append({
            "word": front,
            "senses": senses,
        })

    return words

def generate_question(word, pinyin, meaning):
    prompt = f"""You are a Chinese language teacher creating an HSK 4 fill-in-the-blank test.
Target word: {word} (pinyin: {pinyin}, meaning: {meaning}).
Generate a single, natural-sounding Chinese sentence using this word with this specific meaning.
Replace the target word with '______'.
Immediately after the blank, provide the pinyin of the target word in parentheses, like this: (pīnyīn).
Only output the Chinese sentence. Do not include English translations, explanations, or quotation marks."""

    print("\n⏳ Asking Qwen4 to generate a sentence...")
    sentence = query_ollama(prompt)
    sentence = sentence.replace('```', '').strip()
    return sentence

def main():
    parser = argparse.ArgumentParser(description="Terminal writing practice.")
    parser.add_argument("--rated", type=int, default=30, help="Filter by 'rated:X' (days ago). Default 30.")
    parser.add_argument("--count", type=int, default=5, help="Number of questions to generate.")
    parser.add_argument("--level", type=str, choices=["3", "4", "HSK3", "HSK4", "hsk3", "hsk4"], help="Filter by HSK level.")
    parser.add_argument("--no-llm", action="store_true", help="Skip Ollama entirely; use pinyin+meaning prompts.")
    args = parser.parse_args()

    # Normalize level display once
    if args.level:
        level_num = args.level.upper().replace("HSK", "").strip()
        level_display = f"HSK {level_num}"
    else:
        level_display = "HSK 3/4"

    print("--- HSK Writing Practice ---")
    print(f"Target Level: {level_display}")

    use_llm = not args.no_llm
    if use_llm:
        print("Checking Ollama...")
        ok, reason = check_ollama()
        if ok:
            print(f"✅ Ollama ({OLLAMA_MODEL}) is installed — using AI-generated sentences.")
            print("   (First sentence may take a while while the model loads into memory.)\n")
        else:
            print(f"⚠️  {reason} — falling back to simple pinyin+meaning prompts.\n")
            use_llm = False
    else:
        print("Mode: Simple pinyin+meaning prompts (--no-llm)\n")

    words = get_target_words(args.rated, args.count, args.level)
    print(f"Found {len(words)} target words for today.\n")

    score = 0
    total = len(words)

    try:
        for i, item in enumerate(words, 1):
            target_word = item['word']
            senses = item.get('senses') or [{"pinyin": "(no pinyin)", "meaning": "(no meaning parsed)"}]

            # For polyphonic cards, quiz a specific sense
            chosen = random.choice(senses)
            pinyin = chosen.get('pinyin') or "(no pinyin)"
            meaning = chosen.get('meaning') or "(no meaning parsed)"

            if len(senses) > 1:
                print(f"  (Sense: {pinyin} — {meaning})")

            if use_llm:
                try:
                    question = generate_question(target_word, pinyin, meaning)
                    print(f"[{i}/{total}] {question}")
                except Exception as e:
                    print(f"⚠️  Ollama failed mid-session ({e}). Switching to fallback mode.\n")
                    use_llm = False
                    print(f"[{i}/{total}] Pinyin: {pinyin}")
                    print(f"      Meaning: {meaning}")
            else:
                print(f"[{i}/{total}] Pinyin: {pinyin}")
                print(f"      Meaning: {meaning}")

            user_answer = input("Write the Chinese characters: ").strip()

            if user_answer == target_word:
                print("✅ Correct!\n")
                score += 1
            else:
                print(f"❌ Incorrect. The correct answer was: {target_word}\n")
    except KeyboardInterrupt:
        print("\n\nSession cancelled.")
        sys.exit(0)

    print("=== Session Complete ===")
    print(f"Score: {score}/{total}")

    if score == total:
        print(f"Perfect! You're ready for {level_display} writing.")
    elif score >= total * 0.6:
        print("Good job! Keep practicing those missed characters.")
    else:
        print("A bit rusty. Time to break out the handwriting grid paper.")

if __name__ == '__main__':
    main()
