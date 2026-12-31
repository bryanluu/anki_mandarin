#!/usr/bin/env python3
"""
Extract HSK4 lesson vocabulary using Qwen4 vision via Ollama.

Renders a page range from the textbook PDF to PNG, base64-encodes the images,
and sends them to Ollama with the vision extraction prompt.

This is how the 4A lessons (data/reference/hsk4_lessons_enriched.json) were made, with the prompt below
(written with DeepSeek).

Usage:
    python scripts/generate/extract_hsk4_lessons_vision.py \
        data/新HSK教程4上.pdf \
        --start-page 11 --end-page 21 \
        --out data/reference/lesson1_enriched.json
"""
import argparse
import base64
import json
import re
import subprocess
import sys
from pathlib import Path

import requests

OLLAMA_URL = "http://localhost:11434/api/generate"
OLLAMA_MODEL = "qwen4"
DPI = "150"
PROMPT = """You are parsing page images from the textbook 新HSK教程4上 (New HSK Course 4A, HSK 3.0, 10 lessons).

The images show all pages of ONE lesson. Each lesson contains exactly four texts (课文1 to 课文4).
Extract the new words (生词) block and the grammar point (小语讲堂) for each text.

Return ONLY one valid JSON object. No markdown fences, no comments, no prose.

Schema:
{
  "lesson": 10,
  "sections": [
    {
      "text_index": 1,
      "text_type": "dialogue",
      "scene": "在家里，刘明和王一雪说他在网上看到的一条信息。",
      "grammar": {
        "name": "有的是",
        "type": "Set Phrase",
        "pattern": "有的是",
        "examples": ["...", "...", "..."]
      },
      "words": [
        {
          "word": "暖和",
          "pinyin": "nuǎnhuo",
          "pos": ["adjective", "verb"],
          "english": "nice and warm; warm (up)",
          "beyond_syllabus": false
        }
      ],
      "warnings": []
    }
  ]
}

Rules:
- Always output 4 sections, in order, with text_index 1 to 4.
- text_type is either "dialogue" or "narrative".
- scene is the printed sentence that introduces the text, copied exactly but in Chinese only: drop any English translation printed after it. If there is none (most narratives have none), use null.
- grammar: name and examples copied as printed (normally 3 examples). type is a short English label. pattern is the fixed pattern. If no grammar block is present for a text, use null.
- words: every word in the 生词 list, in printed order, with tone marks in the pinyin.
- pos is a list using ONLY these values: noun, verb, adjective, adverb, conjunction, measure-word, preposition, pronoun, interjection, particle, suffix, number, modal-verb. Use [] if the book prints none.
- beyond_syllabus is true only if the book marks the word as outside the syllabus (e.g. with an asterisk *); otherwise false.
- Copy only what is printed. Never guess, invent, or add words. Put anything unreadable or uncertain in warnings as a short English note.
- Ignore exercises, warm-up, culture pages, and page numbers."""


def render_pages(pdf_path: str, start: int, end: int, out_dir: Path):
    out_dir.mkdir(parents=True, exist_ok=True)
    prefix = out_dir / "page"
    subprocess.run(
        ["pdftoppm", "-png", "-r", DPI, "-f", str(start), "-l", str(end), pdf_path, str(prefix)],
        check=True,
    )
    pages = sorted(out_dir.glob("page-*.png"))
    # Only keep files for requested range (in case dir had old ones)
    wanted = []
    for p in pages:
        m = re.search(r"page-(\d+)\.png$", p.name)
        if m and start <= int(m.group(1)) <= end:
            wanted.append(p)
    return wanted


def encode_images(paths):
    return [base64.b64encode(p.read_bytes()).decode("ascii") for p in paths]


def call_ollama(prompt: str, images: list[str]) -> dict:
    payload = {
        "model": OLLAMA_MODEL,
        "prompt": prompt,
        "images": images,
        "stream": False,
        "options": {"temperature": 0.1},
    }
    r = requests.post(OLLAMA_URL, json=payload, timeout=600)
    r.raise_for_status()
    raw = r.json()["response"].strip()
    raw = re.sub(r"^```(?:json)?\s*", "", raw)
    raw = re.sub(r"\s*```$", "", raw)
    try:
        return json.loads(raw)
    except json.JSONDecodeError:
        m = re.search(r"(\{.*\}|\[.*\])", raw, re.S)
        if not m:
            raise
        return json.loads(m.group(1))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("pdf")
    ap.add_argument("--start-page", type=int, required=True, help="1-based PDF page")
    ap.add_argument("--end-page", type=int, required=True)
    ap.add_argument("--prompt", help="a file with another prompt to use instead")
    ap.add_argument("--out", default="data/reference/hsk4_lessons_enriched.json")
    ap.add_argument("--tmp-dir", default="data/tmp_pages")
    args = ap.parse_args()

    prompt = Path(args.prompt).read_text(encoding="utf-8") if args.prompt else PROMPT
    pages = render_pages(args.pdf, args.start_page, args.end_page, Path(args.tmp_dir))
    print(f"Rendered {len(pages)} page image(s): {[p.name for p in pages]}")
    if not pages:
        sys.exit("No pages rendered.")

    images = encode_images(pages)
    print(f"Sending {len(images)} image(s) to Ollama ({OLLAMA_MODEL})...")
    try:
        result = call_ollama(prompt, images)
    except Exception as e:
        sys.exit(f"Ollama call failed: {e}")

    Path(args.out).write_text(
        json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print(f"Wrote result to {args.out}")

    # quick summary
    if isinstance(result, dict):
        secs = result.get("sections", [])
        words = sum(len(s.get("words", [])) for s in secs)
        print(f"Lesson {result.get('lesson')}: {len(secs)} section(s), {words} words")
    elif isinstance(result, list):
        print(f"Returned {len(result)} lesson object(s)")


if __name__ == "__main__":
    main()
