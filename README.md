# Mandarin Anki Pipeline

A collection of Python scripts to manage, enrich, and analyze a Mandarin Anki deck using **AnkiConnect**. 

This pipeline bypasses the standard `.apkg` import method, injecting rich HTML directly into Anki. This prevents duplicate cards, preserves study scheduling (intervals/ease), and allows for rich formatting (examples, grammar structures, and notes).

## 🗂️ Repository Structure
*   **`scripts/`**: All Python scripts for managing the deck.
*   **`data/`**: Stores JSON payloads, text exports, and the HSK master Excel file. *(Note: Temporary data files are ignored by Git via `.gitignore`).*

## ⚙️ Prerequisites
1.  **Anki Desktop** must be open and running.
2.  **AnkiConnect** add-on installed (Code: `2055492159`).
3.  Python 3 installed with required dependencies:
    ```bash
    pip install requests openpyxl
    ```

## 🚀 The Workflow for Adding Daily Vocab
1.  **Check:** Compare the new list against existing cards to remove duplicates and redundancies.
2.  **Enrich (AI):** Generate a simplified JSON payload, then use `build_batch.py` to convert it into the escaped HTML JSON format.
3.  **Inject:** Run `add_new_cards.py` to push the new cards directly into Anki.
4.  **Sync:** Open Anki Desktop and press Sync to push the new cards to your iPad.

## 🛠️ Script Overview

### `add_new_cards.py`
The standard script for adding new vocabulary. It checks if the Chinese character already exists to prevent duplicates, then creates the card with the rich HTML back and tags.
```bash
python scripts/add_new_cards.py data/new_words.json
```

### `update_cards.py`
Updates existing cards by overwriting the `Back` field with new HTML JSON. Useful for fixing polyphonic characters (e.g., adding multiple pronunciations for `得`) or updating old card definitions.
```bash
python scripts/update_cards.py data/updates_polyphonic.json
```

### `tag_cards.py`
Adds arbitrary tags to existing cards without modifying the HTML content or resetting study progress. Great for backfilling tags like `spoken`, `written`, or `HSK3`.
```bash
python scripts/tag_cards.py data/updates_tags.json
```

### `build_batch.py`
A validation script that takes simplified LLM-generated JSON and converts it into properly escaped HTML JSON. It checks for invalid quotes, missing examples, and ensures no phonetic `ɡ` (U+0261) is used.
```bash
python scripts/build_batch.py data/batch1_src.json data/batch1.html.json
```

### `export_cards.py`
Exports the entire "Keats Mandarin" deck (Front, Tags, and plain-text Back) to a `.txt` file. Useful for passing your whole deck to an LLM for analysis or creating backups.
```bash
python scripts/export_cards.py
```

### `analyze_hsk.py` & `annotate_hsk.py`
Analyzes your Anki study progress (maturity, interval, ease) against the official HSK 3.0 master wordlist. Generates a color-coded Excel report (Green, Yellow, Red, White) to highlight which HSK words you need to review.
```bash
python scripts/analyze_hsk.py -p anki_chunk_
```

## 🏷️ Tagging Standards
*   **Parts of Speech:** `noun`, `verb`, `adjective`, `measure-word`, `grammar`, etc.
*   **Context:** `spoken` (colloquial), `written` / `formal` (literary or formal contexts).
*   **Proficiency:** `HSK3` / `HSK4` based on the official HSK 3.0 word list.

## 💡 Notes
*   **Pinyin:** Always use standard ASCII `g` (U+0067) in JSON files, never the phonetic script `ɡ` (U+0261), as Anki search relies on exact string matching.
*   **HTML Escaping:** When generating JSON for AnkiConnect, ensure inner HTML quotes are escaped (e.g., `\"text-align: center\"`).
