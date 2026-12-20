#!/usr/bin/env python3
"""
Script: build_hsk_wordlist.py
Purpose: Build the HSK 3.0 master list (levels 3 and 4) for analyze_hsk.py.

Words, pinyin and parts of speech come from data/reference/hsk30_vocabulary.csv, the official
list (syllabus of November 2025, in force from July 2026) as mirrored by
https://github.com/ofou/HSK3.0 (MIT). That list has no English, so this downloads meanings from
https://github.com/drkameleon/complete-hsk-vocabulary (MIT, from CC-CEDICT).

Usage: python scripts/generate/build_hsk_wordlist.py
"""
import csv
import re
import sys
from pathlib import Path

import requests
from openpyxl import Workbook
from openpyxl.styles import Font

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from _paths import DATA_DIR  # noqa: E402

SOURCE = DATA_DIR / "reference" / "hsk30_vocabulary.csv"
OUTPUT = DATA_DIR / "reference" / "HSK30_3_4_wordlist.xlsx"
MEANINGS = "https://raw.githubusercontent.com/drkameleon/complete-hsk-vocabulary/main/wordlists/exclusive/newest/{}.min.json"
LEVELS = {"三": ("HSK3", 3), "四": ("HSK4", 4)}
SKIP = re.compile(r"surname|variant of|abbr\. for|\(archaic\)|\(old\)|^see ")
# Missing from the dictionary list, or listed there under another sense
ENGLISH = {
    ("冰激凌", "bīngjīlíng"): "ice cream", ("得", "de"): "structural particle linking a verb to its result or degree",
    ("得", "děi"): "must; to have to", ("得", "dé"): "to get; to obtain", ("初中", "chūzhōng"): "junior high school",
    ("干", "gān"): "dry", ("为", "wéi"): "to be; to act as", ("种", "zhòng"): "to plant; to grow", ("地", "dì"): "ground; land; place", ("地", "de"): "structural particle used before a verb, -ly",
    ("电子书", "diànzǐshū"): "e-book", ("过去", "guòqù"): "the past", ("红绿灯", "hóng-lǜdēng"): "traffic light",
    ("还", "huán"): "to return; to give back", ("还", "hái"): "still; also", ("会", "huì"): "meeting; conference",
    ("检票", "jiǎnpiào"): "to check tickets", ("站", "zhàn"): "to stand", ("长", "zhǎng"): "to grow; to develop",
    ("长", "cháng"): "long", ("只", "zhī"): "measure word for animals and one of a pair", ("只", "zhǐ"): "only; just",
    ("啊", "ā"): "ah; oh (surprise or admiration)", ("窗", "chuāng"): "window", ("袋子", "dàizi"): "bag",
    ("等", "děng"): "and so on; etc.", ("动车", "dòngchē"): "high-speed train; bullet train", ("换乘", "huànchéng"): "to change (trains, buses)",
    ("聚餐", "jùcān"): "to have a meal together", ("两", "liǎng"): "unit of weight, 50 grams", ("入住", "rùzhù"): "to move in; to check in",
    ("扫码", "sǎomǎ"): "to scan a QR code", ("身", "shēn"): "body", ("使馆", "shǐguǎn"): "embassy", ("售票员", "shòupiàoyuán"): "ticket seller",
    ("头痛", "tóutòng"): "to have a headache", ("网购", "wǎnggòu"): "to shop online", ("味", "wèi"): "taste; smell",
    ("线上", "xiànshàng"): "online", ("线下", "xiànxià"): "offline; in person", ("着", "zhe"): "particle for a continuing action or state",
    ("着", "zháo"): "to touch; to catch (fire, cold)", ("纸巾", "zhǐjīn"): "paper tissue", ("转发", "zhuǎnfā"): "to forward; to repost",
    ("自习", "zìxí"): "to study on one's own", ("高考", "gāokǎo"): "college entrance exam", ("体检", "tǐjiǎn"): "physical check-up",
    ("交警", "jiāojǐng"): "traffic police", ("亚洲", "Yàzhōu"): "Asia", ("克", "kè"): "gram", ("乘", "chéng"): "to ride; to travel by",
    ("城", "chéng"): "city; town", ("空", "kōng"): "empty", ("困", "kùn"): "sleepy", ("帅", "shuài"): "handsome", ("闻", "wén"): "to smell",
    ("土", "tǔ"): "soil; earth; dust", ("项", "xiàng"): "measure word for items, tasks and projects", ("响", "xiǎng"): "to make a sound; loud",
    ("幅", "fú"): "measure word for pictures and paintings", ("牌", "pái"): "brand; sign; playing card", ("末", "mò"): "end",
    ("由", "yóu"): "by; from (who does something)", ("巧", "qiǎo"): "coincidental; skilful", ("背", "bēi"): "to carry on one's back",
    ("背", "bèi"): "back of the body; to learn by heart", ("千万", "qiānwàn"): "be sure to; must (in warnings)",
    ("究竟", "jiūjìng"): "after all; actually (in questions)", ("卫生", "wèishēng"): "hygiene; hygienic", ("弹", "tán"): "to play (piano, guitar)",
    ("转机", "zhuǎnjī"): "to change planes", ("推出", "tuīchū"): "to launch; to release", ("上门", "shàngmén"): "to come to someone's home",
    ("作用", "zuòyòng"): "effect; function; role", ("解释", "jiěshì"): "to explain; explanation", ("不断", "búduàn"): "continuously; constantly",
    ("不光", "bùguāng"): "not only", ("不论", "búlùn"): "no matter; regardless of", ("点名", "diǎnmíng"): "to call the roll",
    ("赶上", "gǎnshàng"): "to catch up with; to be in time for", ("单位", "dānwèi"): "workplace; unit", ("院长", "yuànzhǎng"): "head of a hospital or college",
    ("家长", "jiāzhǎng"): "parent of a child", ("江", "jiāng"): "river", ("琴", "qín"): "stringed or keyboard instrument", ("树林", "shùlín"): "woods; grove",
    ("等到", "děngdào"): "to wait until; by the time", ("感", "gǎn"): "sense of; feeling", ("说法", "shuōfǎ"): "way of saying; statement",
    ("演", "yǎn"): "to act; to perform", ("按", "àn"): "to press; according to", ("起到", "qǐdào"): "to have (an effect); to play (a role)",
    ("大赛", "dàsài"): "big competition", ("粗", "cū"): "thick; coarse", ("仅", "jǐn"): "only; merely", ("期中", "qīzhōng"): "midterm",
    ("爱人", "àiren"): "husband or wife; spouse", ("难道", "nándào"): "could it be that...? (rhetorical question)", ("最好", "zuìhǎo"): "had better; it would be best to",
    ("值", "zhí"): "to be worth", ("应聘", "yìngpìn"): "to apply for an advertised job", ("组", "zǔ"): "group; team", ("以上", "yǐshàng"): "or more; above (a number or level)",
    ("以下", "yǐxià"): "or less; below (a number or level)", ("晚点", "wǎndiǎn"): "(of trains and planes) to be late", ("演唱", "yǎnchàng"): "to sing in a performance",
    ("缺少", "quēshǎo"): "to lack; to be short of", ("首先", "shǒuxiān"): "first of all; firstly", ("待", "dāi"): "to stay (in a place)",
}


def key(pinyin):
    return re.sub(r"[\s'’·-]", "", pinyin).lower()


def meaning(word, pinyin, forms):
    if (word, pinyin) in ENGLISH:
        return ENGLISH[word, pinyin]
    matching = [f for f in forms if key(f["i"]["y"]) == key(pinyin)] or forms
    found = [m for f in matching for m in f["m"] if not SKIP.search(m)]
    return "; ".join(dict.fromkeys(found[:3]))


def main():
    book = Workbook()
    book.remove(book.active)
    rows = list(csv.DictReader(SOURCE.open(encoding="utf-8-sig")))
    for first, (sheet, number) in LEVELS.items():
        reply = requests.get(MEANINGS.format(number), timeout=(3, 60))  # short: a broken IPv6 route is tried first
        reply.raise_for_status()
        forms = {}
        for entry in reply.json():
            forms.setdefault(entry["s"], []).extend(entry["f"])
        ws = book.create_sheet(sheet)
        ws.append(["No", "Chinese", "Pinyin", "English", "POS"])
        level, blank = [r for r in rows if r["级别"].startswith(first)], []
        for n, r in enumerate(level, 1):
            word = re.sub(r"\d+$", "", r["词语"])  # 过去2 is the second 过去 in the list
            english = meaning(word, r["拼音"], forms.get(word, []))
            blank += [] if english else [f"{word} ({r['拼音']})"]
            ws.append([n, word, r["拼音"], english, r["词性"]])
        for cell in ws[1]:
            cell.font = Font(bold=True)
        for column, width in zip("ABCDE", (6, 16, 18, 60, 14)):
            ws.column_dimensions[column].width = width
        ws.freeze_panes = "A2"
        print(f"{sheet}: {len(level)} words" + (f", no English for {', '.join(blank)}" if blank else ""))
    book.save(OUTPUT)
    print(f"Saved {OUTPUT}")


if __name__ == "__main__":
    main()
