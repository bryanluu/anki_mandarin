#!/usr/bin/env python3
# Migration-Date: 2026-12-17
"""
Show POS labels in card headers: pinyin [pos: meaning]. Adds data-pos.
Only the Back field is written. data-pinyin / data-meaning are never changed.

    python3 scripts/migrations/add_pos_prefix.py           # dry run
    python3 scripts/migrations/add_pos_prefix.py --apply   # write (backs up first)

Override format: "pos: gloss | pos: gloss". Lines marked CHECK need your review.
"""
import argparse
import html
import json
import re
import sys
from datetime import datetime
from pathlib import Path

import requests

ANKI_URL = "http://localhost:8765"
DATA_DIR = Path(__file__).resolve().parents[2] / "data"
QUERY = 'deck:"Keats Mandarin"'

LABELS = {
    "noun": "noun", "verb": "verb", "adjective": "adj", "adverb": "adv",
    "measure-word": "mw", "expression": "expr", "phrase": "expr",
    "conjunction": "conj", "preposition": "prep", "pronoun": "pron",
    "number": "num", "grammar": "grammar", "interjection": "interj",
}

# Single-sense cards, keyed by Front
OVERRIDES = {
    "门": "noun: door | mw: for courses",
    "运动": "noun: sports, exercise | verb: to exercise",
    "天": "noun: day; sky | mw: for days",
    "岁": "mw: years old (age)",  # CHECK: noun tag dropped
    "特别": "adj: special | adv: especially",
    "还是": "adv: still | conj: or",  # CHECK: tagged expression
    "里": "noun: inside | prep: in",
    "花": "noun: flower | verb: to spend",
    "树": "noun: tree | verb: to plant",  # CHECK: verb use is literary
    "木": "noun: wood | adj: wooden",
    "名": "noun: name | mw: for professionals",
    "刻": "mw: quarter hour | noun: moment",
    "家": "noun: home; family | mw: for businesses",
    "号": "noun: number; date | mw: for sizes",  # CHECK: mw gloss
    "半": "num: half",  # CHECK: better as number than adj/noun
    "帮助": "noun: help | verb: to help",
    "经常": "adv: often | adj: frequent",
    "部": "noun: part; department | mw: for movies, machines",
    "毛": "mw: 0.1 yuan | noun: hair",
    "分": "mw: fen (0.01 yuan) | noun: minute",
    "点": "noun: o'clock | mw: a little | verb: to order; to tap",
    "件": "mw: for clothes, matters",  # CHECK: noun tag dropped
    "就": "adv: then; just",
    "公斤": "mw: kilogram",
    "当然": "adv: of course | expr: of course",
    "给": "verb: to give | prep: for; to",
    "麻烦": "noun: trouble | adj: troublesome | verb: to bother",
    "包": "noun: bag | verb: to wrap",
    "之前": "prep: before | adv: previously",
    "渴": "adj: thirsty",  # CHECK: verb tag dropped
    "进步": "noun: improvement | verb: to make progress",
    "练习": "noun: practice | verb: to practice",
    "努力": "adj: hard-working | adv: hard | noun: effort | verb: to strive",
    "打算": "noun: plan | verb: to plan",
    "离": "prep: (distance) from | verb: to leave",
    "导航": "noun: navigation | verb: to navigate",
    "等": "verb: to wait | expr: etc.",
    "着急": "adj: anxious | verb: to worry",
    "比": "prep: compared with; than | verb: to compare",
    "才": "adv: only then; as late as",
    "游泳": "noun: swimming | verb: to swim",
    "理解": "noun: understanding | verb: to understand",
    "讨厌": "adj: annoying | verb: to dislike",
    "笔": "noun: pen; pencil | mw: for sums of money",
    "坏": "adj: bad; broken | verb: to break down",
    "顶": "mw: for hats | noun: top",  # CHECK: verb tag dropped
    "层": "noun: floor (of a building) | mw: for layers",
    "楼": "noun: building | mw: floor",
    "抱歉": "adj: sorry; apologetic | expr: sorry",  # CHECK: verb dropped
    "认真": "adj: serious; earnest | adv: conscientiously",
    "决定": "noun: decision | verb: to decide",
    "迷": "noun: fan; devotee | verb: to be a fan of",
    "规律": "noun: pattern; routine | adj: regular",
    "注意": "noun: attention | verb: to pay attention",
    "发现": "noun: discovery | verb: to discover; to find",
    "整": "adj: whole; complete | verb: to tidy",
    "开心": "adj: happy; glad",  # CHECK: verb tag dropped
    "耐心": "noun: patience | adj: patient",
    "剩": "verb: to remain; to be left over",  # CHECK: adj tag dropped
    "影响": "noun: influence | verb: to affect",
    "习惯": "noun: habit | verb: to be accustomed to",
    "健康": "noun: health | adj: healthy",
    "指": "noun: finger | verb: to point",
    "疼": "verb: to hurt; to ache | adj: sore",  # CHECK: tagged noun
    "赶紧": "adv: quickly; right away",
    "检查": "noun: check; examination | verb: to check; to examine",
    "片": "noun: slice; piece | mw: for thin flat things",
    "要求": "noun: requirement | verb: to request",
    "地道": "adj: authentic; genuine",  # CHECK: noun (dì dào, tunnel) dropped
    "极": "adv: extremely | noun: pole",
    "拍": "verb: to clap; to shoot (a photo) | mw: beat",
    "生气": "adj: angry | verb: to get angry",
    "正好": "adj: just right | adv: exactly; as it happens",
    "打折": "noun: discount | verb: to give a discount",
    "跳舞": "verb: to dance",  # CHECK: noun tag dropped
    "建议": "noun: suggestion | verb: to suggest",
    "圆": "noun: circle | adj: round",
    "联系": "noun: connection | verb: to contact",
    "预防": "noun: prevention | verb: to prevent",
    "标志": "noun: sign; mark | verb: to mark",
    "笑话": "noun: joke | verb: to laugh at",
    "选择": "noun: choice | verb: to choose",
    "发展": "noun: development | verb: to develop",
    "变化": "noun: change | verb: to change",
    "自由": "noun: freedom | adj: free",
    "翻译": "noun: translation; translator | verb: to translate",
    "表演": "noun: performance | verb: to perform",
    "考试": "noun: exam; test | verb: to take an exam",
    "回复": "noun: reply | verb: to reply; to respond",
    "根本": "adj: fundamental | adv: at all; fundamentally",
    "结果": "noun: result | conj: as a result",
    "临时": "adj: temporary; last-minute | adv: at the last minute",
    "经历": "noun: personal experience | verb: to undergo",
    "及时": "adj: timely | adv: in time",
    "恋": "noun: love | verb: to long for",
    "甚至": "adv: even | conj: so much so that",
    "接着": "verb: to continue | adv: then",
    "并": "conj: and; also | adv: actually (before a negative)",
    "成功": "noun: success | verb: to succeed",
    "任何": "pron: any",  # CHECK: usually classed as pronoun/determiner
    "失败": "noun: failure | verb: to fail",
    "困难": "noun: difficulty | adj: difficult",
    "阅读": "noun: reading | verb: to read",
    "通过": "prep: through; by means of | verb: to pass (an exam)",
    "广播": "noun: radio broadcast | verb: to broadcast",
    "安全": "noun: safety | adj: safe",
    "挤": "adj: crowded | verb: to squeeze; to push",
    "伤心": "adj: sad | verb: to be sad",
    "作为": "prep: as; in the capacity of | verb: to serve as",
    "泡": "noun: bubble | verb: to soak; to brew",
    "礼貌": "noun: politeness; manners | adj: polite",
    "传统": "noun: tradition | adj: traditional",
    "污染": "noun: pollution | verb: to pollute",
    "购物": "noun: shopping | verb: to shop",
    "塑料": "noun: plastic | adj: plastic",
    "节能": "verb: to save energy | adj: energy-saving",
    "批评": "noun: criticism | verb: to criticize",
    "暂时": "adj: temporary | adv: temporarily",
    "肯定": "adj: affirmative | adv: surely; definitely",
    "流行": "adj: popular | verb: to be in vogue",
    "重复": "adj: duplicate | verb: to repeat",
    "理智": "noun: reason; judgment | adj: rational",
    "最初": "noun: the beginning | adj: initial; at first",
    "危险": "noun: danger | adj: dangerous",
    "通知": "noun: notice | verb: to notify",
    "专业": "noun: major | adj: professional",
    "表现": "noun: performance | verb: to behave; to perform",
    "教育": "noun: education | verb: to educate",
    "连续": "adv: continuously | verb: to continue",
    "规定": "noun: rule | verb: to stipulate",
    "盆": "noun: basin; pot | mw: a potful, a basinful",
    "基本": "adj: basic | adv: basically",
    "理想": "noun: ideal | adj: ideal",
    "由于": "prep: due to | conj: because",
    "平常": "noun: usual days | adj: ordinary",
    "彻底": "adj: thorough; complete | adv: completely",
    "善": "noun: goodness | adj: good; kind",
    "未来": "noun: future | adj: future",
    "感动": "adj: touched; moved | verb: to move (emotionally)",
    "不仅……而且……": "conj: not only... but also...",
    "不仅……也……": "conj: not only... but also...",
    "而……": "conj: but; while",
    "烦恼": "noun: worry | adj: vexed",  # CHECK: tagged verb, adj fits
    "既……又……": "conj: both... and...",
    "连…都/也…": "grammar: even...",
    "面试": "noun: interview | verb: to interview",
    "内": "noun: inside; within | adj: inner",
    "且": "conj: and; moreover",
    "随意": "adj: casual | adv: as one wishes",
    "堆": "noun: pile | verb: to pile up",
    "一边…一边…": "grammar: doing one thing while doing another",
    "直接": "adj: direct | adv: directly",
    "光": "noun: light | adv: only; merely",
    "疼痛": "noun: pain; ache | adj: painful",
    "痛": "noun: pain; ache | adj: painful",
    "痒": "adj: itchy | verb: to itch",
    "预报": "noun: forecast | verb: to forecast",
    "自动": "adj: automatic | adv: automatically; voluntarily",
    "标准": "noun: standard | adj: standard",
    "不得不": "adv: have to; forced to",
    "当地": "adj: local",  # CHECK: noun tag dropped
    "谎": "noun: lie; falsehood",  # CHECK: verb tag dropped
    "幸福": "noun: happiness | adj: happy",
    "组织": "noun: organization | verb: to organize",
    "安慰": "noun: comfort | verb: to comfort",
    "关键": "noun: the key | adj: key; crucial",
    "满足": "adj: satisfied | verb: to satisfy",
    "米": "noun: rice | mw: meter",
    "生": "adj: raw | verb: to give birth",
    "瞎": "adj: blind | adv: groundlessly",
    "信任": "noun: trust | verb: to trust",
    "预期": "noun: expectation | verb: to expect",
    "集体": "noun: group | adj: collective",
    "即使": "conj: even if",
    "既然": "conj: since; now that",
    "区别": "noun: difference | verb: to distinguish",
    "示范": "noun: demonstration | verb: to demonstrate",
    "总结": "noun: summary | verb: to summarise",
    "不但……而且……": "conj: not only... but also...",
    "害怕": "adj: afraid | verb: to fear",
    "角": "noun: horn; corner | mw: 0.1 yuan",
    "经过": "verb: to pass by | prep: after",
    "元": "mw: yuan (currency)",  # CHECK: noun tag dropped
    "只有……才……": "conj: only if... then...",
    "最后": "noun: the end | adv: finally; last",
    # Untagged cards
    "身体": "noun: body; health",
    "绿茶": "noun: green tea",
    "上": "adj: previous; last (before a time unit)",
    "如果": "conj: if",
    "或者": "conj: or",
    "要是": "conj: if; suppose",
    "弟弟": "noun: younger brother",
    "轮": "noun: wheel",
    "警察": "noun: police",
    "赶时间": "expr: to rush against time",
    "剪头发": "expr: to cut hair",
    "坚持不懈": "expr: to persevere unremittingly",
}

# Polyphonic senses, keyed by (Front, data-pinyin)
SENSE_OVERRIDES = {
    ("行", "xíng"): "adj: to be okay", ("行", "háng"): "noun: row; line; business",
    ("差", "chā"): "verb: to lack; differ", ("差", "chà"): "verb: to be short of | adv: almost",
    ("只", "zhī"): "mw: for animals", ("只", "zhǐ"): "adv: only",
    ("还", "hái"): "adv: still; also", ("还", "huán"): "verb: to return",
    ("看", "kàn"): "verb: to look; to watch", ("看", "kān"): "verb: to guard",
    ("干", "gān"): "adj: dry", ("干", "gàn"): "verb: to do; to work",
    ("种", "zhǒng"): "noun/mw: kind; type", ("种", "zhòng"): "verb: to plant",
    ("教", "jiāo"): "verb: to teach", ("教", "jiào"): "noun: education | verb: to teach",
    ("长", "cháng"): "adj: long", ("长", "zhǎng"): "verb: to grow | noun: chief",
    ("发", "fā"): "verb: to send; to issue", ("发", "fà"): "noun: hair",
    ("得", "dé"): "verb: to get", ("得", "de"): "grammar: structural particle",
    ("得", "děi"): "verb: must",
    ("重", "zhòng"): "adj: heavy", ("重", "chóng"): "adv: again | verb: to repeat",
    ("调", "tiáo"): "verb: to adjust", ("调", "diào"): "verb: to transfer | noun: tone",
    ("着", "zhe"): "grammar: ongoing action particle", ("着", "zháo"): "verb: to touch; to catch",
    ("转", "zhuǎn"): "verb: to turn", ("转", "zhuàn"): "verb: to rotate",
}

# Mistagged cards: header uses this, and POS tags are changed to match
RETAG = {
    "这里": "pron: here", "那里": "pron: there", "哪里": "pron: where",
    "书法": "noun: calligraphy", "电": "noun: electricity | adj: electric",
    "没错": "expr: that's right; not wrong", "帮忙": "verb: to help | noun: assistance",
    "工作": "noun: work; job | verb: to work", "开始": "verb: to start | noun: beginning",
    "画": "verb: to draw | noun: picture", "信": "noun: letter | verb: to believe",
    "生活": "noun: life | verb: to live", "代表": "noun: representative | verb: to represent",
    "感觉": "noun: feeling | verb: to feel", "过去": "noun: the past | verb: to pass by",
    "健身": "noun: fitness | verb: to work out", "品": "noun: product; quality | verb: to taste",
    "自然": "noun: nature | adv: naturally", "完": "verb: to finish | adj: over",
    "错": "adj: wrong | noun: mistake", "对": "adj: correct | prep: towards",
    "容易": "adj: easy | adv: easily", "吵": "adj: noisy | verb: to quarrel",
    "饿": "adj: hungry", "最": "adv: most", "又": "adv: again", "每": "pron: every, each",
    "中间": "noun: middle", "恭喜": "expr: congratulations",
    "共享": "verb: to share | adj: shared", "社交": "verb: to socialize | adj: social",
    "共同": "adv: together | adj: common",
}
assert not RETAG.keys() & OVERRIDES.keys()
OVERRIDES.update(RETAG)
TAG_NAMES = {v: k for k, v in LABELS.items() if k != "phrase"}

# Added to the card's Note section
NOTES = {
    "树": "Verb use is literary (十年树木) or means to establish (树立). To plant a tree, say 种树.",
    "任何": "Usually classed as a pronoun or determiner. It goes before a noun: 任何人 (anyone).",
}

OPEN_TAG = re.compile(r'<div class="(card-single|sense)"[^>]*>\s*<div class="(?:card|sense)-header"[^>]*>.*?</div>', re.S)


def anki(action, **params):
    r = requests.post(ANKI_URL, json={"action": action, "version": 6, "params": params}, timeout=60).json()
    if r["error"]:
        raise RuntimeError(r["error"])
    return r["result"]


def attr(tag, name):
    m = re.search(name + r'="([^"]*)"', tag)
    return html.unescape(m.group(1)) if m else ""


def pos_list(spec):
    found = []
    for part in spec.split(" | "):
        for label in part.split(":", 1)[0].split("/"):
            if label not in found:
                found.append(label)
    return ";".join(found)


def convert(word, back, tags, problems):
    auto = []
    for t in tags:
        label = LABELS.get(t.lower())
        if label and label not in auto:
            auto.append(label)

    def rewrite(m):
        block, kind = m.group(0), m.group(1)
        head_at = block.index("<div", 1)
        container, header = block[:head_at], block[head_at:]
        pinyin, meaning = attr(container, "data-pinyin"), attr(container, "data-meaning")

        if kind == "sense":
            spec = SENSE_OVERRIDES.get((word, pinyin))
        else:
            spec = OVERRIDES.get(word)
            if not spec and auto:
                spec = f"{'/'.join(auto)}: {meaning}"
                if len(auto) > 1:
                    problems.append(f"{word}: no override, used fallback")
        if not spec:
            problems.append(f"{word} {pinyin}: skipped, no override or POS tag")
            return block

        shown = "; ".join(spec.split(" | "))
        container = re.sub(r'\s+data-pos="[^"]*"', "", container)
        container = re.sub(r">(\s*)$", lambda x: f' data-pos="{pos_list(spec)}">{x.group(1)}', container)
        start = header[:header.index(">") + 1]
        return (f'{container}{start}<span class="pinyin"><b>{html.escape(pinyin, quote=False)}</b></span> '
                f'<span class="meaning">[{html.escape(shown, quote=False)}]</span></div>')

    new, count = OPEN_TAG.subn(rewrite, back)
    if not count:
        problems.append(f"{word}: unrecognized HTML")
    return new


def add_note(word, back):
    text = NOTES.get(word)
    if not text or text in back:
        return back
    label = re.search(r'<div class="section note"[^>]*>\s*<b>Notes?:</b>(?:\s*<br\s*/?>)?', back)
    if label:
        return back[:label.end()] + text + "<br>" + back[label.end():]
    section = ('<div class="section note" style="text-align:left; font-size:18px; '
               f'margin-bottom:8px; margin-top:8px;"><b>Note:</b><br>{text}</div>')
    head, sep, tail = back.rpartition("</div></div>")
    return head + section + sep + tail if sep else back


def tag_changes(word, tags):
    """Return (tags to remove, tags to add)."""
    have = {t.lower(): t for t in tags}
    remove, add = set(), set()
    if word in RETAG:
        want = {TAG_NAMES[x] for x in pos_list(RETAG[word]).split(";")}
        remove = {t for low, t in have.items() if low in LABELS and low not in want}
        add = want - have.keys()
    elif "phrase" in have:
        remove = {have["phrase"]}
        add = {"expression"} - have.keys()
    return sorted(remove), sorted(add)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--apply", action="store_true")
    args = parser.parse_args()

    notes = anki("notesInfo", notes=anki("findNotes", query=QUERY))
    changes, retags, problems = [], [], []
    for n in notes:
        word = n["fields"]["Chinese"]["value"].strip()
        old = n["fields"]["Back"]["value"]
        new = add_note(word, convert(word, old, n["tags"], problems))
        if new != old:
            changes.append((n["noteId"], word, old, new))
        remove, add = tag_changes(word, n["tags"])
        if remove or add:
            retags.append((n["noteId"], word, n["tags"], remove, add))

    for _, word, _, new in changes:
        shown = re.findall(r'<span class="meaning">(.*?)</span>', new)
        print(word, " / ".join(html.unescape(s) for s in shown))

    print(f"\nTag changes: {len(retags)}")
    for _, word, _, remove, add in retags:
        print(word, "remove", remove, "add", add)

    if args.apply and (changes or retags):
        DATA_DIR.mkdir(exist_ok=True)
        backup = DATA_DIR / f"pos_backup_{datetime.now():%Y%m%d_%H%M%S}.json"
        saved = {"backs": {i: old for i, _, old, _ in changes}, "tags": {i: t for i, _, t, _, _ in retags}}
        backup.write_text(json.dumps(saved, ensure_ascii=False), encoding="utf-8")
        for note_id, _, _, new in changes:
            anki("updateNoteFields", note={"id": note_id, "fields": {"Back": new}})
        for note_id, _, _, remove, add in retags:
            if remove:
                anki("removeTags", notes=[note_id], tags=" ".join(remove))
            if add:
                anki("addTags", notes=[note_id], tags=" ".join(add))
        print(f"\nUpdated {len(changes)} notes. Backup: {backup}")
    else:
        print(f"\n{len(changes)} notes would change (dry run).")

    print(f"Problems: {len(problems)}", *problems, sep="\n")


if __name__ == "__main__":
    sys.exit(main())
