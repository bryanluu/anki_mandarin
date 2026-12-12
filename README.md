# Mandarin Anki Pipeline

A collection of Python scripts to manage, enrich, and analyze a Mandarin Anki deck using **AnkiConnect**.

This pipeline bypasses the standard `.apkg` import method, injecting rich HTML directly into Anki. This prevents duplicate cards, preserves study scheduling (intervals/ease), and allows for rich formatting (examples, grammar structures, and notes).

## 🗂️ Repository Structure

* **`scripts/`**: All Python scripts for managing the deck.
* **`data/`**: Stores dynamic JSON payloads, CSV exports, and text files. *(Ignored by Git).*
  * `data/reference/`: Stores static reference files (like `HSK_3_4_wordlist.xlsx`).
  * `data/chunks/`: Output directory for split files.

## ⚙️ Prerequisites

1. **Anki Desktop** must be open and running.
2. **AnkiConnect** add-on installed (Code: `2055492159`).
3. Python 3 installed with required dependencies:

    ```bash
    pip install requests openpyxl pandas
    ```

## 🛠️ Script Overview

### 📥 Card Creation & Modification

* **`add_new_cards.py`**: Injects new cards directly into Anki with rich HTML and tags. Checks for duplicates first.

    ```bash
    python scripts/add_new_cards.py data/new_words.json
    ```

* **`update_cards.py`**: Overwrites the `Back` field of existing cards with new HTML. Useful for fixing polyphonic characters (e.g., adding multiple pronunciations for `得`).

    ```bash
    python scripts/update_cards.py data/updates_polyphonic.json
    ```

* **`delete_cards.py`**: Safely deletes specific cards by their exact Front field.

    ```bash
    python scripts/delete_cards.py data/delete_cards.json
    ```

* **`build_batch.py`**: Validates and converts simplified LLM-generated JSON into properly escaped HTML JSON.

    ```bash
    python scripts/build_batch.py data/batch1_src.json data/batch1.html.json
    ```

### 🏷️ Tagging

* **`tag_cards.py`**: Adds or removes tags on existing cards without modifying the HTML content or resetting study progress. Use a minus prefix (e.g., `"-HSK3"`) in the JSON payload to remove tags.

    ```bash
    python scripts/tag_cards.py data/updates_tags.json
    ```

* **`generate_tag_payload.py`**: Automatically compares your Anki deck against the official HSK 3/4 Excel wordlist to identify missing tags, resolve HSK level conflicts, and flag extraneous words.

    ```bash
    python scripts/generate_tag_payload.py
    ```

* **`generate_written_tags.py`**: Reads the official HSK 3.0 handwritten character text files (in `data/`) and generates a JSON file mapping each character to the `written` tag for handwriting practice.

    ```bash
    python scripts/generate_written_tags.py
    ```

### 📊 Export & Analysis

* **`export_cards.py`**: Exports the entire deck (Front, Tags, Raw HTML, Plain Text, and study stats like Interval/Ease/Lapses) to a CSV file.

    ```bash
    python scripts/export_cards.py
    ```

* **`analyze_hsk.py`**: Compares your Anki progress (from the CSV export) against the official HSK 3.0 master wordlist. Generates a color-coded Excel report highlighting what needs review.

    ```bash
    python scripts/analyze_hsk.py
    ```

### 🔧 Utilities

* **`split_files.py`**: Splits large TXT or CSV files into smaller chunks (saved to `data/chunks/`) for uploading to LLMs with token limits.

    ```bash
    python scripts/split_files.py data/all_cards_export.csv -c 300
    ```

* **`sync_anki.py`**: Triggers an AnkiWeb sync directly from the terminal, so you don't have to click the Anki UI.

    ```bash
    python scripts/sync_anki.py
    ```

## 🚀 The Workflow for Adding Daily Vocab

1. **Check:** Compare the new list against existing cards to remove duplicates and redundancies.
2. **Enrich (AI):** Generate a simplified JSON payload, then use `build_batch.py` to convert it into the escaped HTML JSON format.
3. **Inject:** Run `add_new_cards.py` to push the new cards directly into Anki.
4. **Sync:** Run `sync_anki.py` (or hit Sync in Anki) to push to your iPad.

## 🏷️ Tagging Standards

* **Parts of Speech:** `noun`, `verb`, `adjective`, `measure-word`, `grammar`, etc.
* **Context:** `spoken` (colloquial), `written` (formal/literary or handwriting practice), `formal`.
* **Proficiency:** `HSK3` / `HSK4`.
* **Extraneous:** `extraneous` (for proper nouns or words not worth studying, like 佛陀).

## 💡 Technical Notes

* **Pinyin:** Always use standard ASCII `g` (U+0067) in JSON files, never the phonetic script `ɡ` (U+0261). Anki search relies on exact string matching.
* **HTML Escaping:** When generating JSON for AnkiConnect, ensure inner HTML quotes are escaped (e.g., `\"text-align: center\"`).
* **Analyzer Normalization:** The analyzer scripts use a `norm_cn` function that strips all punctuation and spaces. This ensures that variants like `一边…一边…` and `一边……一边……` correctly map to each other without breaking the progress tracking.

## 🗺️ Future Roadmap

* **CLI Writing App:** A terminal-based script that pulls 5 random `written` tagged words and prompts the user to type them using an OS-level handwriting input.
* **Qwen4 (Ollama) Integration:** Local LLM scripts for error-checking, translation grading, and contextual storytelling based on Anki leeches.
