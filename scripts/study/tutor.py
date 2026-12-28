"""The tutor: questions about today's lesson, answered by Qwen.

In the app ^T (or a click on its tab) opens it, and `??question` at any prompt asks it straight away;
in plain mode `??question` works at every prompt. It knows today's texts, words and grammar, and what
is on the screen. Each question and answer goes into the run's study log under `tutor`.
"""
import re
import sys
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from utils.ollama_client import generate_json  # noqa: E402

ANSWERS = 30  # the most recent answers the tutor is told about
HISTORY = 4  # earlier questions and answers that go with a new question
PROMPT = """You are a friendly, patient Mandarin tutor. Your student is an English speaker preparing for the HSK 4 exam, in the middle of today's lesson.

Today's lesson:
{lesson}

The student's answers so far (numbered as on the screen):
{answers}

What is on the student's screen now:
{screen}
{history}
The student asks: {question}

Answer in English, clearly and briefly (at most about 120 words unless the student asks for more). Give Chinese examples
with pinyin in brackets and an English translation. If the student asks for the answer to a question, give it. When asked about
several questions, answer each one, by its number. Plain text
only: no Markdown, no tables; use "- " for a list.
Reply with ONLY a JSON object: {{"answer": "..."}}"""


def tidy(text):
    """Plain text for the terminal: no Markdown emphasis or headings."""
    text = re.sub(r"\*\*(.+?)\*\*|__(.+?)__", lambda m: m.group(1) or m.group(2), text)
    text = re.sub(r"(?m)^#+\s*", "", text)
    return text.strip()


class Tutor:
    def __init__(self, llm=generate_json):
        self.llm = llm
        self.day, self.texts, self.cards, self.run = None, None, {}, None
        self.record = []  # {"time", "section", "question", "answer"}, put in the run's log

    def lesson(self):
        """Today's lesson as a few lines of text for the prompt."""
        lines = []
        for s in getattr(self.day, "sections", []):
            g = s.grammar or {}
            lines.append(f"Text {s.id}: {s.scene or ''}".rstrip())
            if g:
                lines.append(f"  Grammar: {g.get('name')} ({g.get('pattern') or ''})")
            lines.append("  Words: " + ", ".join(f"{w['word']} {w.get('pinyin', '')} ({w.get('english', '')})" for w in s.words))
        for item in (self.texts or {}).get("items", []):
            lines.append(f"Dialogue for {item.get('section')}: " + " ".join(f"{t.get('speaker', '')}：{t.get('zh', '')}" for t in item.get("dialogue", [])))
        for word, card in (self.cards or {}).items():
            lines.append(f"Card {word}: " + "; ".join(m.get("gloss", "") for m in card.get("meanings", [])))
        return "\n".join(lines) or "(not known yet)"

    def answers(self):
        """Every question answered in this run, with the answer and how it was marked, numbered as the
        screen shows them, so a question that has scrolled off the screen can still be asked about."""
        from exercises import TITLES, prompt_lines  # noqa: PLC0415
        lines = []
        for r in (self.run or {}).get("items", [])[-ANSWERS:]:
            item, (n, total) = r.get("item") or {}, r.get("shown") or (r.get("n"), "?")
            try:
                asked = " / ".join(str(x) for x in prompt_lines(item)[0])
            except (KeyError, TypeError, IndexError):
                asked = ""
            part = "Warm-up" if r.get("warmup") else "Reading" if r.get("kind") in ("mcq", "cloze") else "Practice"
            verdict = {"flagged": "flagged as a bad item", "skipped": "skipped"}.get(r.get("how")) or (
                "nearly right" if r.get("verdict") == "acceptable" else "right" if r.get("correct") else "wrong")
            reason = (r.get("judge") or {}).get("reason") if isinstance(r.get("judge"), dict) else ""
            lines.append(f"{part} question {n} of {total} ({TITLES.get(r.get('kind'), r.get('kind'))}): {asked}\n"
                         f"  Student's answer: {r.get('response', '').strip() or '(none)'} | {verdict} | "
                         f"Solution: {r.get('expected', '')}" + (f" | Why: {reason}" if reason else "")
                         + (f" | Note: {item['why']}" if item.get("why") else ""))
        return "\n".join(lines) or "(none yet)"

    def ask(self, question, screen="", section=""):
        """The tutor's answer, as plain text. Never raises: a failure becomes the answer."""
        history = "".join(f"\nEarlier the student asked: {r['question']}\nYou answered: {r['answer']}\n" for r in self.record[-HISTORY:])
        prompt = PROMPT.format(lesson=self.lesson(), answers=self.answers(), screen=screen.strip() or "(nothing)", history=history, question=question)
        try:
            reply = self.llm(prompt)
            answer = tidy(str(reply.get("answer", ""))) if isinstance(reply, dict) else ""
        except Exception as e:  # noqa: BLE001  (Ollama down, bad JSON...)
            return f"Sorry, Qwen could not answer ({str(e)[:80]}). Try again in a moment."
        if not answer:
            return "Sorry, Qwen gave an empty answer. Try asking another way."
        self.record.append({"time": datetime.now().isoformat(timespec="seconds"), "section": section,
                            "question": question, "answer": answer})
        return answer


def question(text):
    """The question if this is one for the tutor (??question, also with full-width ？？), else None."""
    t = text.strip()
    return t[2:].strip() or None if t[:2] in ("??", "？？") else None


def with_tutor(inp, out, tutor):
    """Plain mode: an input function that answers ??questions with the tutor (and shows the help for
    :help), then asks again."""
    def ask(prompt=""):
        while True:
            answer = inp(prompt)
            if answer.strip() == ":help":
                import help as help_page  # noqa: PLC0415
                out("\n".join(help_page.lines()))
                continue
            asked = question(answer)
            if asked is None:
                return answer
            out("   🦉 " + tutor.ask(asked, str(prompt)).replace("\n", "\n      "))
    return ask
