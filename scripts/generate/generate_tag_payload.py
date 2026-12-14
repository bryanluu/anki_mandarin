import json
import re
from pathlib import Path

import pandas as pd

import sys as _sys
_sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from _paths import REPO_ROOT as ROOT
CSV_PATH = ROOT / "data" / "all_cards_export.csv"
XLSX_PATH = ROOT / "data" / "reference" / "HSK_3_4_wordlist.xlsx"
OUT_PATH = ROOT / "data" / "tag_cards_payload.json"

EXTRANEOUS = {"佛陀", "道教", "汉语大字典"}

WORD_COL_CANDIDATES = ["chinese", "word", "front", "词语", "词汇", "汉字", "词"]
LEVEL_COL_CANDIDATES = ["level", "hsk", "等级", "级别"]


def normalize_level(value):
    if value is None:
        return None
    s = str(value).strip().upper().replace(" ", "").replace("_", "").replace("-", "")
    if not s or s == "NAN":
        return None
    if "HSK3" in s or s in {"3", "三级"}:
        return "HSK3"
    if "HSK4" in s or s in {"4", "四级"}:
        return "HSK4"
    return None


def infer_level_from_sheet_name(name):
    s = str(name).upper().replace("_", "").replace("-", "").replace(" ", "")
    if re.search(r"HSK3|LEVEL3|三级|^3$", s):
        return "HSK3"
    if re.search(r"HSK4|LEVEL4|四级|^4$", s):
        return "HSK4"
    return None


def find_col(df, candidates):
    cols_lower = {str(c).strip().lower(): c for c in df.columns}
    for cand in candidates:
        if cand in cols_lower:
            return cols_lower[cand]
    for cand in candidates:
        for cl, orig in cols_lower.items():
            if cand in cl:
                return orig
    return None


def load_hsk_map():
    sheets = pd.read_excel(XLSX_PATH, sheet_name=None)
    hsk_map = {}
    
    for sheet_name, df in sheets.items():
        level = infer_level_from_sheet_name(sheet_name)
        word_col = find_col(df, WORD_COL_CANDIDATES)
        
        if not level or not word_col:
            continue

        for _, row in df.iterrows():
            if pd.isna(row[word_col]):
                continue
            word = str(row[word_col]).strip()
            if word:
                hsk_map[word] = level
                
    print(f"Loaded {len(hsk_map)} words from official wordlist.")
    return hsk_map


def load_existing_tags():
    cards = pd.read_csv(CSV_PATH)
    front_col = find_col(cards, ["front", "word", "词语", "汉字"])
    tags_col = find_col(cards, ["tags", "tag"])
    
    out = {}
    for _, row in cards.iterrows():
        if pd.isna(row[front_col]):
            continue
        word = str(row[front_col]).strip()
        tags = set()
        if tags_col and not pd.isna(row[tags_col]):
            tags = set(str(row[tags_col]).split())
        out[word] = tags
    return out


def main():
    hsk_map = load_hsk_map()
    existing = load_existing_tags()

    payload = {}
    stats = {"extraneous": 0, "hsk_added": 0, "hsk_fixed": 0}

    for word, tags in existing.items():
        add = []

        # Handle Extraneous
        if word in EXTRANEOUS and "extraneous" not in tags:
            add.append("extraneous")
            stats["extraneous"] += 1

        # Handle HSK levels
        target = hsk_map.get(word)
        if target:
            current_hsk = {"HSK3", "HSK4"} & tags
            
            if not current_hsk:
                # Missing entirely
                add.append(target)
                stats["hsk_added"] += 1
            elif target not in current_hsk:
                # Conflict! Remove wrong tags, add correct tag
                wrong_tags = current_hsk - {target}
                for wt in wrong_tags:
                    add.append(f"-{wt}") # Minus sign indicates removal
                add.append(target)
                print(f"FIXED: {word!r} (Removing {list(wrong_tags)}, Adding {target})")
                stats["hsk_fixed"] += 1

        if add:
            payload[word] = list(dict.fromkeys(add))

    OUT_PATH.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )

    print(f"\nWrote {len(payload)} entries to {OUT_PATH}")
    print(f"Stats: {stats}")


if __name__ == "__main__":
    main()
