"""Offline tests for writing the lesson in the background. Run: python tests/test_generation.py"""
import json
import sys
import tempfile
import threading
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts" / "study"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import lesson_flow as f  # noqa: E402
import lesson_text as lt  # noqa: E402
import test_lesson_flow as tf  # noqa: E402
from generation import Generation  # noqa: E402
from utils import ollama_client as oc  # noqa: E402


def gen(**jobs):
    """A started Generation with one step per job. Values are make functions."""
    material = Generation()
    for key, make in jobs.items():
        material.add(key, "x", key.title(), make, 1)
    return material.start()


# ------------------------------------------------------------------ the queue

def test_jobs_run_in_order_one_at_a_time_and_failures_do_not_stop_the_rest():
    order = []

    def ok(name):
        return lambda out: (order.append(name) or name, [])

    def bad(out):
        order.append("bad")
        raise SystemExit("Qwen is gone")
    material = gen(a=ok("a"), b=bad, c=ok("c")).wait_all()
    assert order == ["a", "bad", "c"] and material.jobs["c"].result == "c"
    assert material.jobs["b"].state == "trouble" and "Qwen is gone" in material.jobs["b"].problems[0]


def test_retry_goes_first_and_clears_the_problem():
    tries, order, hold = [], [], threading.Event()

    def flaky(out):
        tries.append(1)
        order.append("flaky")
        return ("fine", []) if len(tries) > 1 else (None, ["no luck"])
    material = gen(a=flaky, b=lambda out: (hold.wait(5), []), c=lambda out: (order.append("c"), []))
    assert material.wait("a").problems == ["no luck"]
    material.retry("a")
    assert not material.jobs["a"].finished.is_set() and material.wait("a", stopped=lambda: True) is None
    hold.set()
    material.wait_all()
    assert material.jobs["a"].result == "fine" and not material.jobs["a"].problems and order == ["flaky", "flaky", "c"]


def test_progress_counts_finished_steps():
    hold, material = threading.Event(), Generation()

    def cards(out):
        for n, how in enumerate(("(cached)", "...", "..."), 1):
            out(f"[{n}/4] 词 {how}")
        out("just a remark")
        hold.wait(5)
        return {}, []
    material.add("words", "🆕", "New words", cards, 4)
    material.add("practice", "✏️", "Practice", lambda out: (None, []), 4)
    assert material.progress() == (0, 8)
    material.start()
    while len(material.log) < 4:
        time.sleep(0.01)
    assert material.progress() == (2, 8) and material.busy()  # the third is still being written
    shown = "\n".join(material.describe())
    assert "⏳ New words     2/4" in shown and "·  Practice      0/4   waiting" in shown and "[3/4] 词 ..." in shown
    hold.set()
    material.wait_all()
    assert material.progress() == (8, 8) and not material.busy() and "✅ New words     4/4" in "\n".join(material.describe())


# ------------------------------------------------------------ giving way to you

class Reply:
    """A streamed Ollama reply of `n` parts; `at` is called before part number 2."""

    def __init__(self, n, at=lambda: None):
        self.n, self.at = n, at

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.closed = True

    def raise_for_status(self):
        pass

    def json(self):
        return {"response": "short"}

    def iter_lines(self):
        for i in range(self.n):
            if i == 2:
                self.at()
            yield json.dumps({"response": str(i), "done": i == self.n - 1}).encode()


def with_post(post, run):
    old, oc.requests.post = oc.requests.post, post
    try:
        return run()
    finally:
        oc.requests.post = old


def test_background_request_is_dropped_for_a_normal_one_and_sent_again():
    sent = []

    def check_an_answer():
        oc._foreground += 1
        threading.Timer(0.05, leave).start()

    def leave():
        with oc._turn:
            oc._foreground -= 1
            oc._turn.notify_all()

    def post(url, json, timeout, stream=False):
        sent.append(json["stream"])
        return Reply(4, check_an_answer)  # interrupted every time

    def run():
        with oc.background():
            return oc.generate("p")
    assert with_post(post, run) == "0123" and oc._foreground in (0, 1)
    assert sent == [True] * 3  # two interruptions, then it may finish
    time.sleep(0.1)
    assert oc._foreground == 0


def test_normal_requests_are_not_streamed_and_always_give_the_turn_back():
    assert with_post(lambda url, json, timeout: Reply(1), lambda: oc.generate("p")) == "short" and oc._foreground == 0

    def broken(url, json, timeout):
        raise oc.requests.exceptions.ConnectionError("down")
    try:
        with_post(broken, lambda: oc.generate("p"))
        raise AssertionError("should have failed")
    except oc.requests.exceptions.ConnectionError:
        assert oc._foreground == 0


def test_a_cut_off_or_failed_reply_is_an_error():
    class Cut(Reply):
        def iter_lines(self):
            yield b'{"response": "a", "done": false}'

    class Failed(Reply):
        def iter_lines(self):
            yield b'{"error": "out of memory"}'
    for reply in (Cut(1), Failed(1)):
        def run():
            with oc.background():
                oc.generate("p")
        try:
            with_post(lambda *a, **k: reply, run)
            raise AssertionError("should have failed")
        except oc.requests.exceptions.RequestException:
            pass


def test_files_are_replaced_whole():
    with tempfile.TemporaryDirectory() as d:
        path = Path(d) / "sub" / "x.json"
        lt.write_json(path, {"好": 1})
        try:
            lt.write_json(path, {"bad": object()})
        except TypeError:
            pass
        assert json.loads(path.read_text(encoding="utf-8")) == {"好": 1}


# ------------------------------------------------------------------ the lesson

def lesson(answers, **change):
    """run_lesson with its material from a Generation. Returns (run, output, prompts, anki, days done)."""
    with tempfile.TemporaryDirectory() as d:
        day, text, ex = tf.setup(d)
        makes = {"reading": lambda out: (text, []), "words": lambda out: ((tf.cards(), True), []),
                 "practice": lambda out: (ex, []), **change}
        return tf.run(d, answers, material=gen(**makes), warmup_items=0)


def test_the_grammar_section_is_timed_after_its_notes_arrive():
    """The grammar section begins, then fetches its notes: its clock must go on after the wait."""
    import dataclasses
    setup = tf.setup

    def with_grammar(tmp, **kw):
        day, text, ex = setup(tmp, **kw)
        point = {"name": "并", "pattern": "并 + 不/没", "examples": ["我并不知道。"]}
        day.sections[:] = [dataclasses.replace(day.sections[0], grammar=point), *day.sections[1:]]
        return day, text, ex
    tf.setup = with_grammar
    try:
        run, *_ = lesson([""] * 60, grammar=lambda out: ({}, []))
    finally:
        tf.setup = setup
    # the test clock moves a minute per reading: one before the notes are fetched, more while they are read
    assert run["timing"]["seconds"]["grammar"] >= 120


def test_lesson_from_background_material_is_the_same_as_before():
    with tempfile.TemporaryDirectory() as d:
        before = tf.run(d, [""] * 60)
    after = lesson([""] * 60)
    assert after[1] == before[1] and after[4] == before[4] == ["4A-L01-T1"]
    assert [i["kind"] for i in after[0]["items"]] == [i["kind"] for i in before[0]["items"]]


def test_missing_parts_offer_another_try():
    tries = []

    def cards(out):
        tries.append(1)
        return ((tf.cards(), True), []) if len(tries) > 1 else (({}, False), ["card for 材料 could not be generated: x"])
    run, out, prompts, fake, done = lesson([""] * 60, words=cards)
    assert len(tries) == 2 and "card for 材料" in out and any("try again" in p for p in prompts) and done == ["4A-L01-T1"]


def test_going_on_without_the_cards_adds_nothing():
    def cards(out):
        return ({}, False), ["no cards"]
    with tempfile.TemporaryDirectory() as d:
        day, text, ex = tf.setup(d)
        material = gen(words=cards)
        prompts = []

        def inp(p=""):
            prompts.append(p)
            return "s" if "try again" in p else ""
        fake, lines, done = tf.ta.FakeAnki(), [], []
        f.run_lesson(day, 1, "2026-12-18", None, {}, None, anki=fake, deck_words=lambda: [], mark_done=done.extend,
                     log_path=Path(d) / "l.json", llm=None, inp=inp, out=lines.append, clock=tf.Clock(), material=material, warmup_items=0)
    assert "addNote" not in fake.calls and done == [] and "incomplete" in "\n".join(lines)


def test_stopping_before_the_cards_are_written_waits_only_if_you_want_them():
    for answer, added in (("n", False), ("y", True)):
        go = threading.Event()

        def cards(out):
            go.wait(5)
            return (tf.cards(), True), []
        threading.Timer(0.3, go.set).start()
        run, out, prompts, fake, done = lesson([":q", answer] + [""] * 9, words=cards)
        assert ("addNote" in fake.calls) is added and bool(done) is added and "incomplete" not in out
        go.set()


if __name__ == "__main__":
    names = [n for n in list(globals()) if n.startswith("test_")]
    for n in names:
        globals()[n]()
    print(f"{len(names)} passed")
