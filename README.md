# Mandarin Anki Pipeline

A collection of Python scripts to manage, enrich, and analyze a Mandarin Anki deck using **AnkiConnect**, plus a full-screen terminal app for a daily AI-assisted HSK 4 lesson.

**Start today's lesson** ([guide](scripts/study/README.md)):
```bash
python scripts/study/ai_lesson.py
```

It also runs as a Telegram chat and as a web page ([demo](https://bryanluu.github.io/anki_mandarin/)).

This pipeline bypasses the standard `.apkg` import method, injecting rich HTML directly into Anki. This prevents duplicate cards, preserves study scheduling (intervals/ease), and allows for rich formatting (examples, grammar structures, and notes).

## 🗂️ Repository Structure
*   **`scripts/`**: All Python scripts grouped by purpose.
    *   `anki/`: Card CRUD, deduplication, tagging, and syncing.
    *   `export/`: CSV export and HSK progress analysis.
    *   `generate/`: Payload generators for tags, batches, and written-character data.
    *   `migrations/`: One-off content migrations, polyphonic fixes, header repairs, and diagnostics.
    *   `study/`: The daily HSK 4 lesson app and other terminal study tools ([guide](scripts/study/README.md)).
    *   `utils/`: Shared helpers (Ollama client, POS labels, file splitting).
    *   `_paths.py`: Shared `REPO_ROOT` / `DATA_DIR` constants.
*   **`data/`**: Dynamic JSON payloads, CSV exports, and text files. *(Ignored by Git, except `data/reference/`).*
    *   `data/reference/`: Static reference files (the textbook lessons, the HSK 3.0 list `HSK30_3_4_wordlist.xlsx`, and the old HSK 2.0 list `HSK_3_4_wordlist.xlsx`).
    *   `data/lessons/`, `data/study_logs/`: Written lessons and your answers.
    *   `data/chunks/`: Output directory for split files.
*   **`web/`**: The lesson as a web page (React + TypeScript), and its demo on GitHub Pages ([guide](web/README.md)).
*   **`tests/`**: Offline tests for the study app. Run one with `python tests/<name>.py`.

## 🔁 Rebuilding on a new computer

The `Makefile` sets everything up for wherever the repo is cloned (`make` lists the targets):

```bash
git clone https://github.com/bryanluu/anki_mandarin.git && cd anki_mandarin
```
```bash
make install
```
```bash
make tailnet
```
```bash
make check
```

`make install` installs the Python packages, builds the web page, and writes and starts the bot and web services
for this clone. `make tailnet` puts the web app on your tailnet (separate, as it changes Tailscale's settings).
`make check` lists what is still missing. These live outside the repo and must come back on their own:

*   **`data/`** (study logs, progress, written lessons, the textbook PDFs) is not in Git. `make backup` saves it to
    `~/Backups/anki_mandarin/data-DATE.tar.gz`; to bring one back, in the new clone:
    ```bash
    tar -xzf ~/Backups/anki_mandarin/data-DATE.tar.gz
    ```
*   **The Telegram token**, in `~/.config/anki_mandarin/telegram.json` (never committed): see the
    [guide](scripts/study/README.md#from-your-phone-telegram), or copy the file over.
*   **Anki** (Flatpak `net.ankiweb.Anki`) with AnkiConnect, and **Ollama** with the `qwen4` model.

## ⚙️ Prerequisites
1.  **Anki Desktop** must be open and running.
2.  **AnkiConnect** add-on installed (Code: `2055492159`).
3.  Python 3 with required dependencies:
    ```bash
    pip install -r requirements.txt pandas
    ```
4.  For the daily lesson: **[Ollama](https://ollama.com)** running on `localhost:11434` with the model `qwen4`.

## 🛠️ Script Overview

### 🗃️ `scripts/anki/` — Deck CRUD & Maintenance
*   **`add_new_cards.py`**: Injects new cards with rich HTML and tags.
    ```bash
    python scripts/anki/add_new_cards.py data/new_words.json
    ```
*   **`update_cards.py`**: Overwrites the `Back` field of existing cards with new HTML.
    ```bash
    python scripts/anki/update_cards.py data/updates_standardized.json
    ```
*   **`tag_cards.py`**: Adds or removes tags. Prefix a tag with `-` to remove it (e.g. `"-HSK3"`).
    ```bash
    python scripts/anki/tag_cards.py data/updates_tags.json
    ```
*   **`delete_cards.py`**: Safely deletes specific cards by exact `Front`.
    ```bash
    python scripts/anki/delete_cards.py data/delete_cards.json
    ```
*   **`dedupe_cards.py`**: Finds duplicate `Front` notes and keeps the most-studied copy. Dry-run by default.
    ```bash
    python scripts/anki/dedupe_cards.py
    python scripts/anki/dedupe_cards.py --apply
    ```
*   **`sync_anki.py`**: Triggers an AnkiWeb sync from the terminal.
    ```bash
    python scripts/anki/sync_anki.py
    ```

### 📊 `scripts/export/` — Export & Analysis
*   **`export_cards.py`**: Exports the entire deck (Front, Tags, HTML, study stats) to CSV.
    ```bash
    python scripts/export/export_cards.py
    ```
*   **`analyze_hsk.py`**: Compares Anki progress against the official HSK 3.0 wordlist (levels 3 and 4). Words in `data/reference/covered_words.json` count under a related card, or need none.
    ```bash
    python scripts/export/analyze_hsk.py
    ```

### 🧪 `scripts/generate/` — Payload Generators
*   **`build_batch.py`**: Converts simplified LLM-generated JSON into escaped HTML JSON.
    ```bash
    python scripts/generate/build_batch.py data/batch1_src.json data/batch1.html.json
    ```
*   **`build_hsk_wordlist.py`**: Builds the HSK 3.0 master list from the official vocabulary, adding English meanings.
    ```bash
    python scripts/generate/build_hsk_wordlist.py
    ```
*   **`extract_hsk4_lessons_vision.py`**: Reads the 4A textbook with Qwen's vision, one lesson at a time. This is how the 4A lessons were made. Needs the PDF in `data/` and Ollama.
    ```bash
    python scripts/generate/extract_hsk4_lessons_vision.py data/新HSK教程4上.pdf --start-page 11 --end-page 21 --out data/lesson1.json
    ```
*   **`extract_hsk4b_lessons.py`**: Reads the scanned HSK 4B textbook (2014 edition) with Qwen's vision and checks the result against the book's word list. Needs the PDF in `data/` and Ollama.
    ```bash
    python scripts/generate/extract_hsk4b_lessons.py
    ```
*   **`build_hsk4b_lessons.py`**: Turns that book's 50 texts into lessons for the study app, adding the HSK 3.0 words it lacks.
    ```bash
    python scripts/generate/build_hsk4b_lessons.py
    ```
*   **`generate_tag_payload.py`**: Compares the HSK tags in the deck (through AnkiConnect) with the official HSK 3.0 levels, backs up all tags and writes the changes for `tag_cards.py`.
    ```bash
    python scripts/generate/generate_tag_payload.py
    ```
*   **`generate_written_tags.py`**: Generates `written` tag payloads from HSK 3.0 handwritten character lists.
    ```bash
    python scripts/generate/generate_written_tags.py
    ```

### 🚚 `scripts/migrations/` — One-off Migrations & Diagnostics
*   **`standardize_cards.py`**: Converts legacy card HTML into the standardized schema (`card-single`, `card-poly`, `sense`, `data-pinyin`, `data-meaning`).
    ```bash
    python scripts/migrations/standardize_cards.py
    ```
*   **`repair_card_headers.py`**: Repairs `card-single` cards where dash-separated headers left `data-meaning` empty.
    ```bash
    python scripts/migrations/repair_card_headers.py
    ```
*   **`fix_dash_meanings.py`**: Restores parentheses flattened into em-dashes in meanings and rewrites card headers for 82 affected cards.
    ```bash
    python scripts/migrations/fix_dash_meanings.py
    ```
*   **`fix_polyphonic_cards.py`**: Restores polyphonic cards with 2 examples per sense and notes.
    ```bash
    python scripts/migrations/fix_polyphonic_cards.py
    ```
*   **`diagnose_polyphonic.py`**: Verifies senses and example counts for polyphonic cards.
    ```bash
    python scripts/migrations/diagnose_polyphonic.py
    ```
*   **`add_pos_prefix.py`**: Adds POS labels to card headers and a `data-pos` attribute, and fixes mistagged cards. Dry run by default (Migration-Date: 2026-12-17).
    ```bash
    python scripts/migrations/add_pos_prefix.py
    python scripts/migrations/add_pos_prefix.py --apply
    ```
*   **`annotate_hsk.py`**: Legacy analyzer kept for reference.
*   Migration scripts run on **2026-12-14** and **2026-12-15** are tagged with `# Migration-Date: 2026-12-14` / `# Migration-Date: 2026-12-15`.

### 🎓 `scripts/study/` — Interactive Study Tools
*   **`ai_lesson.py`**: Guided daily HSK 4 lesson in a full-screen app: warm-up of missed items, readings, new words, grammar and practice, graded by a local Qwen model. Adds the new cards to Anki at the end. See the [guide](scripts/study/README.md) for keys and options.
    ```bash
    python scripts/study/ai_lesson.py
    python scripts/study/ai_lesson.py --plan-only
    ```
*   **`cli_writing_practice.py`**: Terminal writing quiz for `written` cards. Parses standardized HTML attributes, with fallback for dash-separated headers and optional Qwen4/Ollama sentence generation.
    ```bash
    python scripts/study/cli_writing_practice.py --rated 14 --count 5 --level 4
    python scripts/study/cli_writing_practice.py --rated 14 --count 5 --level 4 --no-llm
    ```

### 🔧 `scripts/utils/` — Utilities
*   **`split_files.py`**: Splits large TXT/CSV files into smaller chunks.
    ```bash
    python scripts/utils/split_files.py data/all_cards_export.csv -c 300
    ```

## 🏷️ Tagging Standards
*   **Parts of Speech:** `noun`, `verb`, `adjective`, `measure-word`, `grammar`, etc.
*   **Context:** `spoken` (colloquial), `written` (formal/literary or handwriting practice), `formal`.
*   **Proficiency:** the official HSK 3.0 level, `HSK1` to `HSK6` or `HSK7-9`.
*   **Extraneous:** `extraneous` (proper nouns or words not worth studying, like 佛陀).

## 💡 Technical Notes
*   **Pinyin:** Always use standard ASCII `g` (U+0067) in JSON files, never `ɡ` (U+0261).
*   **HTML Escaping:** Ensure inner HTML quotes are escaped in JSON payloads.
*   **Analyzer Normalization:** `norm_cn` strips punctuation/spaces so variants like `一边…一边…` map correctly.
*   **Standardized HTML:**
    *   Single-sense cards: `<div class="card-single" data-word="..." data-pinyin="..." data-meaning="...">`.
    *   Polyphonic cards: `<div class="card-poly">` containing `.sense` blocks with `data-pinyin` and `data-meaning`.

### 🃏 Back Template

Single-sense card:
```html
<div class="card-single" data-word="顶" data-pinyin="dǐng" data-meaning="..." data-pos="mw;noun">
  <div class="card-header" style="text-align:center; font-size:24px; margin-bottom:10px;">
    <span class="pinyin"><b>dǐng</b></span> <span class="meaning">[mw: for hats; noun: top]</span>
  </div>
  <hr>
  <div class="card-body" style="text-align:left; font-size:18px;">
    <!-- Structure / Examples / Note sections -->
  </div>
</div>
```

Polyphonic card (each sense has its own header and `data-pos`):
```html
<div class="card-poly" data-word="种">
  <div class="sense" data-pinyin="zhǒng" data-meaning="kind; type" data-pos="noun;mw">
    <div class="sense-header" style="text-align:center; font-size:24px; margin-bottom:10px;">
      <span class="pinyin"><b>zhǒng</b></span> <span class="meaning">[noun/mw: kind; type]</span>
    </div>
    <div class="section examples"><!-- examples --></div>
  </div>
  <hr>
  <div class="sense" data-pinyin="zhòng" data-meaning="to plant" data-pos="verb">
    <!-- same layout -->
  </div>
</div>
```

*   **Labels:** `noun`, `verb`, `adj`, `adv`, `mw`, `expr`, `conj`, `prep`, `pron`, `num`, `grammar`, `interj`, `part`, `mod`.
*   **`data-meaning`:** plain meaning text with no POS labels; the writing CLI reads it.
