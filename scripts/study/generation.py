"""Writes the lesson in the background while you study, one part at a time, in the order it is needed.

Each part (warm-up, reading, new words, practice) is a Job. One thread works through them, since
Ollama answers one request at a time anyway and the parts share a cache file. The lesson asks for a
part with `wait`, which returns at once when it is ready. A part that failed can be tried again.
"""
import re
import sys
import threading
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from utils.ollama_client import background  # noqa: E402

STEP = re.compile(r"(\.\.\.|\(cached\))$")  # the lines the builders print as they start a step
LATEST = 12  # lines of the log shown in the overview


class Job:
    """One part of the lesson. `make(out)` returns (result, problems) and `steps` is how many it takes."""

    def __init__(self, key, emoji, title, make, steps):
        self.key, self.emoji, self.title, self.make, self.steps = key, emoji, title, make, max(1, steps)
        self.state = "waiting"          # then "writing", and "ready" or "trouble"
        self.result, self.problems = None, []
        self.begun, self.began, self.seconds = 0, None, 0.0
        self.accepted = False           # the problems were seen and the lesson goes on without
        self.finished = threading.Event()

    def done(self):
        """Steps finished so far. The step that was last announced is still being written."""
        return self.steps if self.finished.is_set() else min(self.steps, max(0, self.begun - 1))


class Generation:
    def __init__(self, out=None, clock=time.monotonic):
        self.jobs, self.log = {}, []
        self.out, self.clock = out, clock
        self.on_change = lambda: None
        self._todo, self._change = [], threading.Condition()

    def add(self, key, emoji, title, make, steps):
        self.jobs[key] = Job(key, emoji, title, make, steps)
        self._todo.append(key)

    def __contains__(self, key):
        return key in self.jobs

    def start(self):
        threading.Thread(target=self._work, daemon=True).start()
        return self

    def _work(self):
        with background():
            while True:
                with self._change:
                    self._change.wait_for(lambda: self._todo)
                    job = self.jobs[self._todo.pop(0)]
                self._write(job)

    def _write(self, job):
        def say(line=""):
            if STEP.search(str(line)):
                job.begun += 1
            self.log.append(str(line))
            if self.out:
                self.out(line)
            self.on_change()
        job.state, job.begun, job.began = "writing", 0, self.clock()
        self.on_change()
        try:
            job.result, job.problems = job.make(say)
        except (Exception, SystemExit) as e:  # it must not end the thread: the lesson offers another try
            job.result, job.problems = None, [f"{job.title}: {type(e).__name__}: {e}"]
        job.seconds += self.clock() - job.began
        job.state = "trouble" if job.problems else "ready"
        for problem in job.problems:
            say(f"⚠️ {problem}")
        job.finished.set()
        self.on_change()

    def wait(self, key, stopped=lambda: False):
        """The job once it is finished, or None if `stopped()` turns true first."""
        job = self.jobs[key]
        while not job.finished.wait(0.1):
            if stopped():
                return None
        return job

    def wait_all(self):
        for key in self.jobs:
            self.wait(key)
        return self

    def retry(self, key):
        """Write this part again, before anything else that is still waiting."""
        job = self.jobs[key]
        job.finished.clear()
        job.state, job.accepted = "waiting", False
        with self._change:
            self._todo.insert(0, key)
            self._change.notify()
        self.on_change()

    # -- for the screen
    def busy(self):
        return any(not job.finished.is_set() for job in self.jobs.values())

    def progress(self):
        return sum(job.done() for job in self.jobs.values()), sum(job.steps for job in self.jobs.values())

    def seconds(self, job):
        return job.seconds + (self.clock() - job.began if job.state == "writing" else 0)

    def describe(self):
        """The overview, as lines of text."""
        done, total = self.progress()
        lines = []
        for job in self.jobs.values():
            mark = {"waiting": "·", "writing": "⏳", "ready": "✅", "trouble": "❌"}[job.state]
            time_used = "waiting" if job.state == "waiting" else f"{self.seconds(job):.0f} s"
            lines.append(f"   {mark}{' ' if mark == '·' else ''} {job.title:<12}{job.done():>3}/{job.steps:<4}{time_used}")
            lines += [f"      ⚠️ {problem}" for problem in job.problems]
        width = 30
        full = round(width * done / total) if total else width
        lines += ["", f"   {'█' * full}{'░' * (width - full)} {done}/{total}", "", "📜 Latest"]
        lines += [f"   {line}" for line in self.log[-LATEST:]] or ["   Nothing yet."]
        if self.busy():
            lines += ["", "   💡 Qwen pauses this whenever it checks an answer or looks up a word."]
        return lines
