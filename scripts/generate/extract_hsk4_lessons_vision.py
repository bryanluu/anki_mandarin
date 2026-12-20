#!/usr/bin/env python3
"""
Extract HSK4 lesson vocabulary using Qwen4 vision via Ollama.

Renders a page range from the textbook PDF to PNG, base64-encodes the images,
and sends them to Ollama with the vision extraction prompt.

Kept as a record of how the 4A lessons (data/reference/hsk4_lessons_enriched.json) were made.
The original prompt file was not saved: pass your own with --prompt to run this again.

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
    ap.add_argument("--prompt", default="prompts/hsk4_vision_extraction.txt")
    ap.add_argument("--out", default="data/reference/hsk4_lessons_enriched.json")
    ap.add_argument("--tmp-dir", default="data/tmp_pages")
    args = ap.parse_args()

    prompt = Path(args.prompt).read_text(encoding="utf-8")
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
