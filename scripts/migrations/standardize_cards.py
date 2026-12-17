#!/usr/bin/env python3
# Migration-Date: 2026-12-14
import csv, html, json, re, sys, unicodedata
from pathlib import Path

import sys as _sys
_sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from _paths import REPO_ROOT as ROOT
CSV_PATH = ROOT / "data" / "all_cards_export.csv"
OUT_PATH = ROOT / "data" / "updates_standardized.json"

POLYPHONIC = {
    "满": [("mǎn", "full"), ("màn", "to overflow")],
    "差": [("chā", "to lack; differ"), ("chà", "to be short of; almost")],
    "行": [("xíng", "to be okay"), ("háng", "row; line; business")],
    "只": [("zhī", "measure word for animals"), ("zhǐ", "only")],
    "还": [("hái", "still; also"), ("huán", "to return")],
    "看": [("kàn", "to look; to watch"), ("kān", "to guard")],
    "重": [("zhòng", "heavy"), ("chóng", "again; repeat")],
    "干": [("gān", "dry"), ("gàn", "to do; to work")],
    "种": [("zhǒng", "kind; type"), ("zhòng", "to plant")],
    "教": [("jiāo", "to teach"), ("jiào", "education; to teach")],
    "长": [("cháng", "long"), ("zhǎng", "to grow; chief")],
    "得": [("dé", "to get"), ("de", "structural particle"), ("děi", "must")],
    "发": [("fā", "to send; to issue"), ("fà", "hair")],
    "着": [("zhe", "ongoing action particle"), ("zháo", "to touch; to catch")],
    "调": [("tiáo", "to adjust"), ("diào", "to transfer; tone")],
    "转": [("zhuǎn", "to turn"), ("zhuàn", "to rotate")],
}

def norm(s): return unicodedata.normalize("NFC", s or "")
def esc(s): return html.escape(s or "", quote=True)

def strip_tags(s):
    s = re.sub(r'<br\s*/?>', ' ', s or '', flags=re.I)
    s = re.sub(r'<[^>]+>', '', s)
    return html.unescape(s).strip()

def split_header_body(html_back):
    m = re.search(r'<hr[^>]*>', html_back or '', flags=re.I)
    return (html_back[:m.start()], html_back[m.end():]) if m else (html_back or '', '')

def parse_header(header_html):
    text = strip_tags(header_html)
    # 1. Parentheses format: pinyin (meaning)
    if '(' in text and ')' in text:
        i, j = text.find('('), text.rfind(')')
        return text[:i].strip(), text[i+1:j].strip()
    # 2. Dash format: pinyin — meaning or pinyin - meaning
    for sep in ('—', '–', ' - '):
        if sep in text:
            left, right = text.split(sep, 1)
            return left.strip(), right.strip()
    return text, ''

def parse_sections(body_html):
    body = re.sub(r'^\s*<div[^>]*>', '', body_html or '', flags=re.I)
    body = re.sub(r'</div>\s*$', '', body, flags=re.I)
    parts = re.split(r'<b>\s*(Structure|Examples?|Notes?|Usage)\s*[:：]\s*</b>', body, flags=re.I)
    sections = []
    for i in range(1, len(parts), 2):
        label = parts[i].lower()
        if label.startswith("example"): label = "examples"
        elif label.startswith("note"): label = "note"
        elif label.startswith("usage"): label = "usage"
        content = parts[i+1] if i+1 < len(parts) else ""
        content = re.sub(r'^(?:\s|<br\s*/?>)+', '', content, flags=re.I)
        content = re.sub(r'(?:\s|<br\s*/?>)+$', '', content, flags=re.I).strip()
        if content: sections.append((label, content))
    if not sections and body.strip():
        sections.append(("examples", re.sub(r'(?:\s|<br\s*/?>)+$', '', body.strip(), flags=re.I)))
    return sections

def section_html(label, content, extra_style=""):
    pretty = {"structure":"Structure","examples":"Examples","note":"Note","usage":"Usage"}.get(label, label.title())
    return (f'<div class="section {label}" style="text-align:left; font-size:18px; '
            f'margin-bottom:8px; {extra_style}"><b>{pretty}:</b><br>{content}</div>')

def build_single(front, pinyin, meaning, sections):
    out = [f'<div class="card-single" data-word="{esc(front)}" data-pinyin="{esc(pinyin)}" data-meaning="{esc(meaning)}">',
           '<div class="card-header" style="text-align:center; font-size:24px; margin-bottom:10px;">',
           f'<span class="pinyin"><b>{html.escape(pinyin)}</b></span>']
    if meaning:
        out.append(' <span class="sep">—</span> ')
        out.append(f'<span class="meaning">{html.escape(meaning)}</span>')
    out.append('</div><hr><div class="card-body" style="text-align:left; font-size:18px;">')
    for label, content in sections:
        out.append(section_html(label, content))
    out.append('</div></div>')
    return ''.join(out)

def split_examples(examples_html):
    txt = re.sub(r'<br\s*/?>', '\n', examples_html or '', flags=re.I)
    # Fallback: if no newlines and multiple bullets, split on bullet
    if '\n' not in txt and txt.count('•') > 1:
        txt = txt.replace('•', '\n•')
    return [ln.strip() for ln in txt.split('\n') if ln.strip()]

def strip_reading_marker(line, pinyin):
    return re.sub(r'\s*-\s*' + re.escape(norm(pinyin)) + r'\s*\)', ')', norm(line))

def build_poly(front, senses, sections):
    examples_html = ""
    other_sections = []
    for label, content in sections:
        if label == "examples": examples_html += content
        else: other_sections.append((label, content))

    lines = split_examples(examples_html)
    assigned = {i: [] for i in range(len(senses))}
    unassigned = []

    for line in lines:
        ln = norm(line)
        matched = False
        for i, (pinyin, _) in enumerate(senses):
            pn = norm(pinyin)
            if re.search(r'-\s*' + re.escape(pn) + r'\s*\)', ln):
                assigned[i].append(strip_reading_marker(ln, pn))
                matched = True
                break
        if not matched:
            unassigned.append(ln)

    if unassigned:
        print(f"WARN: {front}: {len(unassigned)} unassigned example(s) -> first sense")
        assigned[0].extend(unassigned)

    for i, (pinyin, _) in enumerate(senses):
        if not assigned[i] and lines:
            print(f"WARN: {front}: sense {pinyin} has 0 examples")

    out = [f'<div class="card-poly" data-word="{esc(front)}">']
    for i, (pinyin, meaning) in enumerate(senses):
        out.append(f'<div class="sense" data-pinyin="{esc(pinyin)}" data-meaning="{esc(meaning)}">')
        out.append('<div class="sense-header" style="text-align:center; font-size:24px; margin-bottom:10px;">')
        out.append(f'<span class="pinyin"><b>{html.escape(pinyin)}</b></span> <span class="sep">—</span> '
                   f'<span class="meaning">{html.escape(meaning)}</span></div>')
        if assigned[i]:
            out.append('<div class="section examples" style="text-align:left; font-size:18px; margin-bottom:8px;">'
                       '<b>Examples:</b><br>' + '<br>'.join(assigned[i]) + '</div>')
        out.append('</div>')
        if i < len(senses) - 1: out.append('<hr>')
    for label, content in other_sections:
        out.append(section_html(label, content, extra_style="margin-top:8px;"))
    out.append('</div>')
    return ''.join(out)

def main():
    if not CSV_PATH.exists(): sys.exit(f"CSV not found: {CSV_PATH}")
    updates = {}
    poly_count = 0
    with open(CSV_PATH, newline="", encoding="utf-8") as f:
        for row in csv.DictReader(f):
            front = (row.get("Front") or "").strip()
            old_html = row.get("HTML_Back") or ""
            if not front or not old_html: continue
            if "card-poly" in old_html or "card-single" in old_html:
                # Already standardized; skip to avoid re-parsing
                continue
            header_html, body_html = split_header_body(old_html)
            sections = parse_sections(body_html)
            if front in POLYPHONIC:
                new_html = build_poly(front, POLYPHONIC[front], sections)
                poly_count += 1
            else:
                pinyin, meaning = parse_header(header_html)
                new_html = build_single(front, pinyin, meaning, sections)
            if new_html != old_html:
                updates[front] = new_html
    OUT_PATH.write_text(json.dumps(updates, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Wrote {len(updates)} updates to {OUT_PATH}")
    print(f"Polyphonic cards migrated: {poly_count}")

if __name__ == "__main__": main()
