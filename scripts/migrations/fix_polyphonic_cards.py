#!/usr/bin/env python3
# Migration-Date: 2026-12-14
"""
Restores all 16 polyphonic cards with 2 examples per sense in the
standardized card-poly schema, then writes data/updates_polyphonic_fix.json
for update_cards.py.

Usage:
    python scripts/fix_polyphonic_cards.py
    python scripts/update_cards.py data/updates_polyphonic_fix.json
"""
import html
import json
from pathlib import Path

import sys as _sys
_sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from _paths import REPO_ROOT as ROOT
OUT_PATH = ROOT / "data" / "updates_polyphonic_fix.json"

POLY_DATA = {
    "满": {
        "senses": [
            ("mǎn", "full", [
                "• 水满了。 (The water is full.)",
                "• 杯子里满都是水。 (The cup is full of water.)",
            ]),
            ("màn", "to overflow", [
                "• 水满出来了。 (The water overflowed.)",
                "• 锅里的水满出来了。 (The water in the pot overflowed.)",
            ]),
        ],
        "note": "mǎn means full or filled. màn means to overflow.",
    },
    "差": {
        "senses": [
            ("chā", "to lack; differ", [
                "• 这两个词的差别很大。 (The difference between these two words is great.)",
                "• 请说说这两个方案的差别。 (Please explain the difference between these two plans.)",
            ]),
            ("chà", "to be short of; almost", [
                "• 差五分钟八点。 (Almost 8 o'clock.)",
                "• 我们还差一个人。 (We are still short one person.)",
            ]),
        ],
        "note": "chā is used in 差别 (difference). chà is used in 差不多 (almost).",
    },
    "行": {
        "senses": [
            ("xíng", "to be okay", [
                "• 行，没问题。 (Okay, no problem.)",
                "• 这样行吗？ (Is this okay?)",
            ]),
            ("háng", "row; line; business", [
                "• 我在银行工作。 (I work at a bank.)",
                "• 请排成一行。 (Please line up in one row.)",
            ]),
        ],
        "note": None,
    },
    "只": {
        "senses": [
            ("zhī", "measure word for animals", [
                "• 一只猫。 (One cat.)",
                "• 树上有两只小鸟。 (There are two little birds in the tree.)",
            ]),
            ("zhǐ", "only", [
                "• 我只有一个。 (I only have one.)",
                "• 他只会说汉语。 (He can only speak Chinese.)",
            ]),
        ],
        "note": "zhī is a measure word. zhǐ is an adverb meaning only.",
    },
    "还": {
        "senses": [
            ("hái", "still; also", [
                "• 他还在睡觉。 (He is still sleeping.)",
                "• 我还想再喝一杯。 (I still want another cup.)",
            ]),
            ("huán", "to return", [
                "• 我明天还给你。 (I will return it to you tomorrow.)",
                "• 请把书还给我。 (Please return the book to me.)",
            ]),
        ],
        "note": "hái is an adverb. huán is a verb meaning to return an object.",
    },
    "看": {
        "senses": [
            ("kàn", "to look; to watch", [
                "• 我在看电视。 (I am watching TV.)",
                "• 请看这张照片。 (Please look at this photo.)",
            ]),
            ("kān", "to guard", [
                "• 他在看门。 (He is guarding the door.)",
                "• 请帮忙看一会儿孩子。 (Please watch the child for a while.)",
            ]),
        ],
        "note": None,
    },
    "重": {
        "senses": [
            ("zhòng", "heavy", [
                "• 这个箱子很重。 (This box is very heavy.)",
                "• 这块石头很重。 (This stone is very heavy.)",
            ]),
            ("chóng", "again; repeat", [
                "• 请重新写一遍。 (Please write it again.)",
                "• 我重说一遍。 (I will say it again.)",
            ]),
        ],
        "note": "zhòng means heavy or important. chóng means again or to repeat.",
    },
    "干": {
        "senses": [
            ("gān", "dry", [
                "• 衣服干了。 (The clothes are dry.)",
                "• 今天天气很干。 (The weather is very dry today.)",
            ]),
            ("gàn", "to do; to work", [
                "• 你在干什么？ (What are you doing?)",
                "• 我想干这件事。 (I want to do this.)",
            ]),
        ],
        "note": None,
    },
    "种": {
        "senses": [
            ("zhǒng", "kind; type", [
                "• 这种茶很好喝。 (This kind of tea is good.)",
                "• 这里有很多种水果。 (There are many kinds of fruit here.)",
            ]),
            ("zhòng", "to plant", [
                "• 农民在种树。 (The farmer is planting trees.)",
                "• 我们在花园里种花。 (We plant flowers in the garden.)",
            ]),
        ],
        "note": "zhǒng is a noun/measure word. zhòng is a verb.",
    },
    "教": {
        "senses": [
            ("jiāo", "to teach", [
                "• 老师教我们汉语。 (The teacher teaches us Chinese.)",
                "• 他教我开车。 (He teaches me to drive.)",
            ]),
            ("jiào", "education; to teach", [
                "• 教育对国家很重要。 (Education is very important to a country.)",
                "• 他在教育行业工作。 (He works in education.)",
            ]),
        ],
        "note": None,
    },
    "长": {
        "senses": [
            ("cháng", "long", [
                "• 这条路很长。 (This road is very long.)",
                "• 他的头发很长。 (His hair is very long.)",
            ]),
            ("zhǎng", "to grow; chief", [
                "• 孩子长大了。 (The child grew up.)",
                "• 他当了校长。 (He became the principal.)",
            ]),
        ],
        "note": None,
    },
    "得": {
        "senses": [
            ("dé", "to get", [
                "• 我得到了礼物。 (I got a gift.)",
                "• 他得到了大家的帮助。 (He received everyone's help.)",
            ]),
            ("de", "structural particle", [
                "• 他跑得很快。 (He runs very fast.)",
                "• 你说得很好。 (You speak very well.)",
            ]),
            ("děi", "must", [
                "• 我得走了。 (I must go.)",
                "• 明天我得早点起床。 (Tomorrow I must get up early.)",
            ]),
        ],
        "note": "dé is a verb meaning to get. de connects a verb to a complement. děi means must.",
    },
    "发": {
        "senses": [
            ("fā", "to send; to issue", [
                "• 我给你发信息。 (I am sending you a message.)",
                "• 公司发了通知。 (The company issued a notice.)",
            ]),
            ("fà", "hair", [
                "• 她的头发很长。 (Her hair is very long.)",
                "• 他理发了吗？ (Did he get a haircut?)",
            ]),
        ],
        "note": "fā is a verb. fà is a noun meaning hair.",
    },
    "着": {
        "senses": [
            ("zhe", "ongoing action particle", [
                "• 门开着。 (The door is open.)",
                "• 我坐着看书。 (I am sitting and reading.)",
            ]),
            ("zháo", "to touch; to catch", [
                "• 我睡不着。 (I cannot fall asleep.)",
                "• 别着急。 (Don't worry.)",
            ]),
        ],
        "note": None,
    },
    "调": {
        "senses": [
            ("tiáo", "to adjust", [
                "• 请调一下温度。 (Please adjust the temperature.)",
                "• 请把音量调小一点。 (Please turn the volume down a bit.)",
            ]),
            ("diào", "to transfer; tone", [
                "• 他的声调很准。 (His tone is very accurate.)",
                "• 他被调到北京工作。 (He was transferred to work in Beijing.)",
            ]),
        ],
        "note": None,
    },
    "转": {
        "senses": [
            ("zhuǎn", "to turn", [
                "• 请向左转。 (Please turn left.)",
                "• 请把身体转过来。 (Please turn your body around.)",
            ]),
            ("zhuàn", "to rotate", [
                "• 地球在自转。 (The earth is rotating.)",
                "• 风扇在转。 (The fan is spinning.)",
            ]),
        ],
        "note": "zhuǎn means to change direction. zhuàn means to spin or rotate.",
    },
}


def esc(s: str) -> str:
    return html.escape(s or "", quote=True)


def build_poly(front: str, data: dict) -> str:
    out = [f'<div class="card-poly" data-word="{esc(front)}">']
    senses = data["senses"]

    for i, (pinyin, meaning, examples) in enumerate(senses):
        out.append(
            f'<div class="sense" data-pinyin="{esc(pinyin)}" data-meaning="{esc(meaning)}">'
        )
        out.append(
            '<div class="sense-header" style="text-align:center; font-size:24px; margin-bottom:10px;">'
            f'<span class="pinyin"><b>{html.escape(pinyin)}</b></span> '
            '<span class="sep">—</span> '
            f'<span class="meaning">{html.escape(meaning)}</span>'
            '</div>'
        )
        if examples:
            out.append(
                '<div class="section examples" style="text-align:left; font-size:18px; '
                'margin-bottom:8px;"><b>Examples:</b><br>'
                + "<br>".join(html.escape(ex, quote=False) for ex in examples)
                + "</div>"
            )
        out.append("</div>")
        if i < len(senses) - 1:
            out.append("<hr>")

    note = data.get("note")
    if note:
        out.append(
            '<div class="section note" style="text-align:left; font-size:18px; '
            'margin-top:8px; margin-bottom:8px;"><b>Note:</b><br>'
            + html.escape(note, quote=False)
            + "</div>"
        )

    out.append("</div>")
    return "".join(out)


def main():
    payload = {front: build_poly(front, data) for front, data in POLY_DATA.items()}
    OUT_PATH.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    print(f"Wrote {len(payload)} polyphonic card fixes to {OUT_PATH}")


if __name__ == "__main__":
    main()
