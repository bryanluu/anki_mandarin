#!/usr/bin/env python3
# Migration-Date: 2026-12-15
"""
Fixes card-single meanings where inner parentheses were flattened into dashes
(e.g. 'to think — mistakenly') and HTML entities leaked into headers.

1. Uses an exact TARGETED map for all known affected cards.
2. Falls back to converting 'A — B' -> 'A (B)' for any remaining suspicious cards.
3. Rewrites data-pinyin, data-meaning, and header spans cleanly.
4. Reports any cards still suspicious after the pass.
"""
import html
import re
import requests

ANKI_URL = "http://localhost:8765"
DECK_NAME = "Keats Mandarin"

TARGETED = {
    # --- First diagnostic batch (60 cards) ---
    "踢": ("tī", "to kick; to play (soccer)"),
    "打": ("dǎ", "to play (ball games); to hit"),
    "上": ("shàng", "previous; last (before a time unit)"),
    "岁": ("suì", "age (years old)"),
    "请客": ("qǐng kè", "to treat (pay for someone)"),
    "春天": ("chūn tiān", "spring (season)"),
    "薄": ("báo", "thin; light (of fabric)"),
    "见面": ("jiàn miàn", "to meet (each other)"),
    "爬山": ("pá shān", "to climb (a mountain)"),
    "你": ("nǐ", "you (singular)"),
    "您": ("nín", "you (polite)"),
    "贵姓": ("guì xìng", "your surname (polite)"),
    "你们": ("nǐ men", "you (plural)"),
    "位": ("wèi", "measure word for people (polite)"),
    "听说": ("tīng shuō", "to hear (that); to be told"),
    "到": ("dào", "to arrive; to (a place)"),
    "号码": ("hào mǎ", "number (phone, etc.)"),
    "打工": ("dǎ gōng", "to work (part-time, for money)"),
    "节": ("jié", "measure word for segments (class, section)"),
    "斤": ("jīn", "jin (500 grams)"),
    "分": ("fēn", "fen (0.01 yuan); minute"),
    "它": ("tā", "it (inanimate things, animals)"),
    "坐": ("zuò", "to sit; to ride (a vehicle)"),
    "到时候": ("dào shí hou", "at that time (future)"),
    "过": ("guò", "to spend (time); to pass"),
    "呢": ("ne", "what about?; (particle)"),
    "离": ("lí", "to leave; (distance) away from"),
    "声调": ("shēng diào", "tone (in Mandarin)"),
    "别": ("bié", "don't (colloquial)"),
    "嗯": ("èn", "mhmm (interjection)"),
    "以为": ("yǐ wéi", "to think (mistakenly); to assume"),
    "地址": ("dì zhǐ", "address (location)"),
    "交": ("jiāo", "to hand over; to pay; to make (friends)"),
    "噢": ("ō", "oh (interjection)"),
    "啊": ("a", "ah (interjection)"),
    "暖气": ("nuǎn qì", "heating (system)"),
    "戴": ("dài", "to wear (accessories); to put on"),
    "副": ("fù", "measure word (glasses, etc.)"),
    "层": ("céng", "floor (of a building)"),
    "复习": ("fù xí", "to review (study)"),
    "热": ("rè", "hot (temperature)"),
    "正在…呢": ("zhèng zài…ne", "in the process of (doing something)"),
    "光临": ("guāng lín", "to be present (formal)"),
    "堵": ("dǔ", "to be stuck (in traffic)"),
    "那么": ("nà me", "so; that (much)"),
    "V来V去": ("V lái V qù", "doing V around (repeatedly)"),
    "打包": ("dǎ bāo", "to pack; to take away (food)"),
    "清淡": ("qīng dàn", "light; mild (of flavor)"),
    "拍": ("pāi", "to clap; to shoot (a photo)"),
    "V了V": ("V le V", "do V around (a bit / for a while)"),
    "举行": ("jǔ xíng", "to hold (an event); to conduct"),
    "刮": ("guā", "to scrape; to blow (wind)"),
    "敬": ("jìng", "to respect; to offer (a toast)"),
    "奶奶": ("nǎi nai", "grandmother (father's side)"),
    "被": ("bèi", "by (passive marker)"),
    "扫码": ("sǎo mǎ", "to scan a (QR) code"),
    "红包": ("hóng bāo", "red envelope (with money)"),
    "好久没看见（好久不见）": ("hǎo jiǔ méi kàn jiàn", "haven't seen (for a long time)"),
    "喂": ("wèi", "hello (on the phone); hey"),
    "断舍离": ("duàn shě lí", "minimalism (decluttering)"),

    # --- Second diagnostic batch (20 visible; 2 more will be reported) ---
    "学到老活到老": ("xué dào lǎo huó dào lǎo", "live and learn (proverb)"),
    "通过": ("tōng guò", "through; by means of; to pass (an exam)"),
    "跳": ("tiào", "to jump; to skip (a line or class)"),
    "身份证": ("shēn fèn zhèng", "ID card (national ID)"),
    "眼睛": ("yǎn jing", "eye(s)"),
    "招手": ("zhāo shǒu", "to wave (one's hand)"),
    "分手": ("fēn shǒu", "to break up (a romantic relationship)"),
    "笑了笑": ("xiào le xiào", "smiled (a little)"),
    "摇摇": ("yáo yao", "to shake (a little)"),
    "招待": ("zhāo dài", "to entertain; to receive (guests)"),
    "免费": ("miǎn fèi", "free (of charge)"),
    "盲盒": ("máng hé", "blind box (surprise toy box)"),
    "却": ("què", "but; yet (contrast)"),
    "本科": ("běn kē", "undergraduate (program); bachelor's degree"),
    "错过": ("cuò guò", "to miss (a bus, a chance, etc.)"),
    "浅": ("qiǎn", "shallow / light (color)"),
    "内存": ("nèi cún", "memory (of a device)"),
    "提": ("tí", "to carry (in hand) / to lift"),
    "挂号": ("guà hào", "to register (at a hospital)"),
    "体温": ("tǐ wēn", "(body) temperature"),
    "久": ("jiǔ", "long (time)"),
    "元": ("yuán", "yuan (currency)"),
}


def invoke(action, **params):
    r = requests.post(ANKI_URL, json={"action": action, "params": params, "version": 6}).json()
    if r.get("error"):
        raise RuntimeError(r["error"])
    return r["result"]


def is_suspicious(pinyin: str, meaning: str) -> bool:
    m = html.unescape(meaning)
    p = html.unescape(pinyin)
    return (
        any(sep in m for sep in ("—", "–", " - "))
        or any(sep in p for sep in ("—", "–", " - "))
        or "&#x27;" in meaning
        or "&quot;" in meaning
        or m.count("(") != m.count(")")
    )


def fallback_fix(pinyin: str, meaning: str):
    pinyin = html.unescape(pinyin).strip()
    meaning = html.unescape(meaning).strip()

    if not meaning and any(sep in pinyin for sep in ("—", "–", " - ")):
        for sep in ("—", "–", " - "):
            if sep in pinyin:
                pinyin, meaning = [x.strip() for x in pinyin.split(sep, 1)]
                break

    meaning = meaning.strip(" —–-")
    if any(sep in meaning for sep in ("—", "–", " - ")):
        for sep in ("—", "–", " - "):
            if sep in meaning:
                left, right = meaning.split(sep, 1)
                left = left.rstrip()
                right = right.strip().lstrip("—–-").strip()
                meaning = f"{left} ({right})" if left else f"({right})"
                break

    return pinyin, meaning


def build_header_html(pinyin: str, meaning: str) -> str:
    return (
        '<div class="card-header" style="text-align:center; font-size:24px; margin-bottom:10px;">'
        f'<span class="pinyin"><b>{html.escape(pinyin, quote=False)}</b></span>'
        + (
            f' <span class="sep">—</span> <span class="meaning">{html.escape(meaning, quote=False)}</span>'
            if meaning
            else ""
        )
        + "</div>"
    )


def repair_card(back: str, front: str):
    m = re.search(
        r'(<div class="card-single"[^>]*data-pinyin=")([^"]*)("[^>]*data-meaning=")([^"]*)(")',
        back,
        re.S,
    )
    if not m:
        return back, False

    raw_pinyin = html.unescape(m.group(2))
    raw_meaning = html.unescape(m.group(4))

    if not is_suspicious(raw_pinyin, raw_meaning) and front not in TARGETED:
        return back, False

    if front in TARGETED:
        pinyin, meaning = TARGETED[front]
    else:
        pinyin, meaning = fallback_fix(raw_pinyin, raw_meaning)

    esc_p = html.escape(pinyin, quote=True)
    esc_m = html.escape(meaning, quote=True)

    new_back = (
        back[:m.start()]
        + f'{m.group(1)}{esc_p}{m.group(3)}{esc_m}{m.group(5)}'
        + back[m.end():]
    )

    header_pattern = re.compile(r'<div class="card-header"[^>]*>.*?</div>', re.S)
    new_header = build_header_html(pinyin, meaning)
    new_back, count = header_pattern.subn(new_header, new_back, count=1)
    if count == 0:
        end_tag = new_back.find(">")
        if end_tag != -1:
            new_back = new_back[:end_tag + 1] + new_header + new_back[end_tag + 1:]

    return new_back, True


def find_suspicious(notes):
    bad = []
    for n in notes:
        front = n["fields"]["Chinese"]["value"].strip()
        back = n["fields"]["Back"]["value"]
        for m in re.finditer(
            r'class="[^"]*(?:card-single|sense)[^"]*"[^>]*data-pinyin="([^"]*)"[^>]*data-meaning="([^"]*)"',
            back,
        ):
            pinyin, meaning = html.unescape(m.group(1)), html.unescape(m.group(2))
            if is_suspicious(pinyin, meaning):
                bad.append((front, pinyin, meaning))
                break
    return bad


def main():
    nids = invoke("findNotes", query=f'deck:"{DECK_NAME}"')
    notes = invoke("notesInfo", notes=nids)

    updated = 0
    for n in notes:
        nid = n["noteId"]
        front = n["fields"]["Chinese"]["value"].strip()
        back = n["fields"]["Back"]["value"]

        new_back, changed = repair_card(back, front)
        if changed and new_back != back:
            invoke("updateNoteFields", note={"id": nid, "fields": {"Back": new_back}})
            print(f"✅ Fixed: {front}")
            updated += 1

    print(f"\nUpdated {updated} cards.")

    # Re-scan after updates
    notes = invoke("notesInfo", notes=invoke("findNotes", query=f'deck:"{DECK_NAME}"'))
    bad = find_suspicious(notes)
    print(f"\nSuspicious cards remaining: {len(bad)}")
    for row in bad:
        print(" ", row)


if __name__ == "__main__":
    main()
