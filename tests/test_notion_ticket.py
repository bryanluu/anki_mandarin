"""The Notion ticket automation: which ticket a pull request belongs to, and the status it gets."""
import os
import sys
import tomllib
import urllib.error
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / ".github" / "scripts"))
import notion_ticket as nt    # noqa: E402

A, B = "a" * 32, "b" * 32
LINK = "https://app.notion.com/p/"

# The ticket in the branch name
assert nt.branch_ticket("AM-174_compound-words") == ("AM-174", 174)
assert nt.branch_ticket("feature/AM-170_page-per-item") == ("AM-170", 170)
for other in ("milestone/AM-M11-web-lesson-redesign", "feat/lesson-page", "AM-174", "am-174_words", "x/AM-174_words"):
    assert nt.branch_ticket(other) is None, other

# The ticket in the description: the "Ticket" line wins over other links
assert nt.linked_tickets(f"Ticket: [AM-226]({LINK}{A})\n\nAlso see {LINK}{B}") == [A]
assert nt.linked_tickets(f"- Ticket DF-1: {LINK}{A}?pvs=204") == [A]
assert nt.linked_tickets(f"See https://www.notion.so/me/Some-title-{A}") == [A]
assert nt.linked_tickets(f"{LINK}{A} and again {LINK}{A}") == [A]
assert nt.linked_tickets(f"{LINK}{A} and {LINK}{B}") == [A, B]
assert nt.linked_tickets(None) == []


def pr(ref="AM-1_x", base="main", state="open", merged=False, draft=False, asked=()):
    return {"head": {"ref": ref}, "base": {"ref": base, "repo": {"default_branch": "main"}}, "state": state,
            "merged": merged, "draft": draft, "requested_reviewers": [{"login": who} for who in asked]}


def review(state, who="bryan"):
    return {"state": state, "user": {"login": who}}


# The event it amounts to
CHANGES = [review("CHANGES_REQUESTED")]
assert nt.event_of(pr(draft=True), [], False) == "being_worked_on"
assert nt.event_of(pr(), [], False) == "ready_for_review"
assert nt.event_of(pr(), CHANGES, False) == "being_worked_on"
assert nt.event_of(pr(), CHANGES + [review("COMMENTED")], False) == "being_worked_on"
assert nt.event_of(pr(), CHANGES + [review("APPROVED")], False) == "ready_for_review"
assert nt.event_of(pr(asked=["bryan"]), CHANGES, False) == "ready_for_review"
assert nt.event_of(pr(state="closed"), [], False) is None
assert nt.event_of(pr(), [], False, open_parts=True) == "being_worked_on"
assert nt.event_of(pr(**{"state": "closed", "merged": True}), [], False, open_parts=True) == "merged"
MERGED = {"state": "closed", "merged": True}
assert nt.event_of(pr(**MERGED), [], False) == "merged"
assert nt.event_of(pr(**MERGED), [], True) == "merged_with_a_step_left"
assert nt.event_of(pr(base="feature/AM-2_y", **MERGED), [], False) == "merged_with_a_step_left"
assert nt.event_of(pr(ref="AM-1_main-into-redesign", **MERGED), [], False) is None

# Its size label
SIZES = nt.SIZE_LABELS.values()
for has, wanted, changes in (([], {"🍱 M"}, ({"🍱 M"}, set())), (["🍱 M", "🔖 Squash"], {"🍱 M"}, (set(), set())),
                             (["☕ S", "🔖 Squash"], {"🍱 M"}, ({"🍱 M"}, {"☕ S"}))):
    assert nt.label_changes({"labels": [{"name": name} for name in has]}, wanted, SIZES) == changes
for attention, label in (({"name": "XS"}, "🪶 XS"), (None, None)):
    assert nt.size_of({"properties": {"Attention": {"select": attention}}}) == label
assert nt.size_of({"properties": {}}) is None

# 👀 Review Started comes off when Bryan submits a review, or the pull request closes, but not when an agent posts
BRYAN, BOT = {"login": "bryanluu"}, {"login": "agent"}
ADDED, BEFORE, AFTER = "2026-12-31T02:00:00Z", "2026-12-31T01:00:00Z", "2026-12-31T03:00:00Z"
for state, labelled, when, user, body, comments, removed in (
        ("open", True, AFTER, BRYAN, "Great work", [], True), ("open", True, AFTER, BRYAN, "", ["Why?"], True),
        ("open", True, BEFORE, BRYAN, "Great work", [], False), ("open", True, AFTER, BOT, "Fine", [], False),
        ("open", True, AFTER, BRYAN, "", ["🤖 **Claude Code:** Done"], False),
        ("open", True, AFTER, BRYAN, "🤖 Notes", ["🤖 One"], False),
        ("closed", True, BEFORE, BRYAN, "", [], True), ("open", False, AFTER, BRYAN, "Great work", [], False)):
    deleted = []

    def github(path, method="GET", sent=None):
        if method == "DELETE":
            deleted.append(path)
        elif "/events" in path:
            return [{"event": "labeled", "label": {"name": nt.REVIEWING_LABEL}, "created_at": ADDED},
                    {"event": "labeled", "label": {"name": "🍱 M"}, "created_at": AFTER},
                    {"event": "closed", "created_at": AFTER}]
        return [{"body": text} for text in comments]

    nt.github = github
    labels = [{"name": nt.REVIEWING_LABEL}] if labelled else []
    nt.finish_reviewing({"number": 5, "state": state, "labels": labels, "base": {"repo": {"owner": BRYAN}}},
                        [{"id": 7, "submitted_at": when, "user": user, "body": body}])
    assert deleted == (["issues/5/labels/%F0%9F%91%80%20Review%20Started"] if removed else []), (state, when, body, comments)

# Bryan's turn: no review of his yet, or his last one is dealt with
def thread(who, when, body="Why?", resolved=False):
    return {"isResolved": resolved, "comments": {"nodes": [{"author": who, "body": body, "createdAt": when}]}}


def his(state="CHANGES_REQUESTED", commit="old", who=BRYAN):
    return {"state": state, "user": who, "body": "", "submitted_at": ADDED, "commit_id": commit}


def answer(when, body="🤖 **Claude Code (Opus 5.6):** yes", who=BOT):
    return his("COMMENTED", "new", who) | {"body": body, "submitted_at": when}


OPEN = {"number": 5, "node_id": "n", "state": "open", "draft": False, "user": BOT, "assignees": [BRYAN],
        "requested_reviewers": [], "head": {"ref": "AM-1_x", "sha": "new"}, "base": {"repo": {"owner": BRYAN}}}
for reviews, threads, turn in (
        ([], [], True), ([his("COMMENTED", who=BOT)], [thread(BOT, AFTER)], True),    # only 📘 notes so far
        ([his()], [], True), ([his(commit="new")], [], False),    # pushed since, or not
        ([his()], [thread(BRYAN, ADDED)], False),    # pushed, but a comment has no reply
        ([his()], [thread(BRYAN, ADDED, resolved=True)], True),
        ([his()], [thread(BOT, AFTER), thread(BRYAN, ADDED)], False), ([his()], [thread(BOT, AFTER)], True),
        ([his("COMMENTED", "new")], [thread(BOT, AFTER)], True),    # a question, answered without a push
        ([his("COMMENTED", "new")], [thread(BOT, BEFORE)], False),    # only the notes from before his review
        ([his(), his("PENDING", "new")], [], True), ([his("APPROVED")], [thread(BOT, AFTER)], False),
        ([his("APPROVED"), his("COMMENTED")], [thread(BOT, AFTER)], True),
        # An answer to his summary is a review with a text. Replies in threads come as reviews without one
        ([his(commit="new"), answer(AFTER)], [], True), ([his(commit="new"), answer(AFTER, body="")], [], False),
        ([answer(BEFORE), his(commit="new")], [], False), ([his("APPROVED", "new"), answer(AFTER)], [], False),
        ([his(commit="new"), answer(AFTER, who={"login": "stranger"})], [], False),
        ([his(commit="new"), answer(AFTER, who=BRYAN)], [], True),    # an agent on his account
        ([his(commit="new"), answer(AFTER)], [thread(BRYAN, AFTER)], False)):
    assert nt.bryans_turn(OPEN, reviews, threads) == turn, (reviews, threads)

# Every open one gets him as assignee, and a ready one his review request, unless he opened it
ASSIGN, ASK = "issues/5/assignees", "pulls/5/requested_reviewers"
for changes, sent in (({}, [ASK]), ({"assignees": []}, [ASSIGN, ASK]), ({"draft": True, "assignees": []}, [ASSIGN]),
                      ({"user": BRYAN, "assignees": []}, [ASSIGN]), ({"requested_reviewers": [BRYAN]}, []),
                      ({"state": "closed", "assignees": []}, [])):
    posts = []
    nt.github = lambda path, method="GET", body=None: posts.append(path)
    after = nt.ask_bryan(OPEN | changes, [])
    assert posts == sent, changes
    assert (BRYAN in after["requested_reviewers"]) == (ASK in sent or "requested_reviewers" in changes), changes

# The state machine: only known statuses, and every move it makes
RULES = tomllib.loads((Path(nt.__file__).parent / "ticket_status.toml").read_text(encoding="utf-8"))
for name, event in RULES["events"].items():
    assert {event["to"], *event["from"]} <= set(RULES["statuses"]), name
    assert event["to"] not in event["from"], name
MOVES = {    # being_worked_on, ready_for_review, merged, merged_with_a_step_left, feature_live
    "Backlog": ("In progress", "In review", "Done", "To roll out", None),
    "To-do": ("In progress", "In review", "Done", "To roll out", None),
    "Blocked": (None, None, "Done", "To roll out", None),
    "In progress": (None, "In review", "Done", "To roll out", None),
    "In review": ("In progress", None, "Done", "To roll out", None),
    "To roll out": (None, None, None, None, "Done"),
    "Done": (None,) * 5,
    "Won't do": (None,) * 5,
}
assert set(MOVES) == set(RULES["statuses"])
for now, expected in MOVES.items():
    assert tuple(nt.next_status(now, event) for event in RULES["events"]) == expected, now
    assert nt.next_status(now, None) is None


# A pretend Notion, to run the rest
def ticket(page_id, number, status, rollout=False, subs=()):
    return {"id": page_id, "parent": {"data_source_id": nt.TICKETS}, "subs": subs, "number": number, "properties": {
        "Status": {"status": {"name": status}}, "Slug": {"formula": {"string": f"AM-{number}"}},
        "Needs rollout": {"checkbox": rollout}, "Sub-item": {"id": "sub"}}}


def block(kind, text, block_id):
    return {"id": block_id, "type": kind, kind: {"rich_text": [{"plain_text": text, "href": None}]}}


class Notion:
    def __init__(self, *tickets, blocks=()):
        self.tickets, self.blocks, self.writes = {t["id"]: t for t in tickets}, list(blocks), []

    def __call__(self, method, path, body=None):
        kind, page_id, *rest = path.split("?")[0].split("/")
        if method == "POST":
            wanted = body["filter"]["unique_id"]["equals"]
            return {"results": [t for t in self.tickets.values() if t["number"] == wanted]}
        if method == "PATCH":
            self.writes.append((page_id, body))
            if kind == "pages":
                self.tickets[page_id]["properties"]["Status"] = body["properties"]["Status"]
            else:
                self.blocks += [block(c["type"], c[c["type"]]["rich_text"][0]["text"]["content"], "new")
                                for c in body["children"]]
            return {}
        if kind == "blocks":
            return {"results": self.blocks, "has_more": False}
        if page_id not in self.tickets:
            raise urllib.error.HTTPError(path, 404, "not found", None, None)
        if rest:
            return {"results": [{"relation": {"id": s}} for s in self.tickets[page_id]["subs"]], "has_more": False}
        return self.tickets[page_id]


def problem(*args):
    try:
        nt.find_ticket(*args)
    except nt.Problem as error:
        return str(error)
    raise AssertionError(f"found a ticket for {args}")


# Finding it: the branch first, then the link, never a guess
nt.notion = Notion(ticket(A, 239, "To-do"), ticket(B, 5, "To-do"))
assert nt.find_ticket("AM-5_x", f"Ticket: {LINK}{A}")["id"] == B
assert nt.find_ticket("AM-226_small-ui-fixes", f"Ticket: [AM-226]({LINK}{A})")["id"] == A    # PR #55
assert "No ticket is called AM-226" in problem("AM-226_x", "")
assert "several" in problem("fix/typo", f"{LINK}{A} {LINK}{B}")
assert "isn't a ticket" in problem("fix/typo", f"Ticket: {LINK}{'c' * 32}")
assert "the branch says sb-5" in problem("SB-5_x", "").lower()
nt.notion.tickets[A]["parent"] = {"data_source_id": "another"}
assert "isn't a ticket" in problem("fix/typo", f"Ticket: {LINK}{A}")
assert nt.notion.writes == []

# The link goes at the end of its section, once
URL = "https://github.com/bryanluu/anki_mandarin/pull/5"
nt.notion = Notion(blocks=[block("heading_2", "Notes / Links", "h"), block("paragraph", URL + "5", "p"),
                           block("heading_2", "Later", "l")])
page = ticket(A, 1, "In review")
nt.add_link(page, URL)
nt.add_link(page, URL)
assert len(nt.notion.writes) == 1 and nt.notion.writes[0][1]["after"] == "p"
nt.notion = Notion()
nt.add_link(page, URL)
assert [c["type"] for c in nt.notion.writes[0][1]["children"]] == ["heading_2", "bulleted_list_item"]

# A live feature finishes its merged sub-items only
nt.notion = Notion(ticket("1", 1, "Done", subs="2345"), ticket("2", 2, "To roll out"), ticket("3", 3, "In review"),
                   ticket("4", 4, "To roll out", rollout=True), ticket("5", 5, "Won't do"))
nt.finish_sub_items(nt.notion.tickets["1"])
assert [nt.status_of(nt.notion.tickets[i]) for i in "2345"] == ["Done", "In review", "To roll out", "Won't do"]

# The checkbox and the label set each other; only removing the label unmarks it
for ticked, labelled, removed, needed, ticket_write, label_write in (
        (False, False, False, False, 0, 0), (True, True, False, True, 0, 0), (False, True, False, True, 1, 0),
        (True, False, False, True, 0, 1), (True, False, True, False, 1, 0)):
    writes, sent = [], []
    nt.notion = lambda *args: writes.append(args)
    nt.github = lambda *args: sent.append(args)
    labels = [{"name": nt.ROLLOUT_LABEL}] if labelled else []
    page = ticket(A, 1, "In review", rollout=ticked)
    assert nt.sync_rollout({"number": 5, "labels": labels}, page, removed) is needed
    assert (len(writes), len(sent)) == (ticket_write, label_write)

# A fix opened into a feature that is in review: the feature is In progress until the fix is merged
def whole_pr(number, ref, base, state="open", merged=False):
    return pr(ref, base, state, merged) | {"number": number, "labels": [], "body": "", "html_url": f"{URL}{number}",
                                           "user": BOT, "assignees": [BRYAN],
                                           "base": {"ref": base, "repo": {"default_branch": "main", "owner": BRYAN}}}


FEATURE = "feature/AM-1_redesign"
nt.notion = Notion(ticket("1", 1, "In review", subs="2"), ticket("2", 2, "To-do"))
for state, merged, statuses in (("open", False, ["In progress", "In review"]),
                                ("closed", True, ["In review", "To roll out"])):
    prs = {60: whole_pr(60, FEATURE, "main"), 61: whole_pr(61, "AM-2_fix", FEATURE, state, merged)}

    def github(path, method="GET", sent=None):
        path = path.split("?")
        if path[0] == "pulls":
            side, branch = path[1].split("&")[1].split("=")
            return [p for p in prs.values() if p["state"] == "open" and p[side]["ref"] == branch.split(":")[-1]]
        return [] if path[0].endswith("/reviews") else prs[int(path[0].split("/")[1])]

    nt.github = github
    for number in (61, 60):    # the feature's own events agree with the fix's
        os.environ["PR_NUMBER"] = str(number)
        nt.main()
        assert [nt.status_of(nt.notion.tickets[i]) for i in "12"] == statuses, (state, number)


# Milestones: Doing once a ticket starts, and one ticket to check the outcome once all are finished
class Milestones(Notion):
    """A pretend Notion with one milestone, "m", that all the tickets are in."""

    def __init__(self, status, start, *tickets):
        super().__init__(*[self.joined(t, "bryan") for t in tickets])
        self.milestone = {"id": "m", "properties": {
            "Status": {"select": status and {"name": status}}, "Start date": {"date": start},
            "Slug": {"formula": {"string": "AM-M1"}}, "Project": {"relation": [{"id": "p"}]}}}

    @staticmethod
    def joined(page, creator):
        page["properties"]["Milestone"] = {"relation": [{"id": "m"}]}
        return page | {"created_by": {"id": creator}}

    def __call__(self, method, path, body=None):
        if path == "pages/m":
            if method == "PATCH":
                self.milestone["properties"] |= body["properties"]
            return self.milestone
        if path == "users/me":
            return {"id": "integration"}
        if path == "pages":
            made = body["properties"]
            assert made["Milestone"] == {"relation": [{"id": "m"}]} and made["Project"] == {"relation": [{"id": "p"}]}
            new = ticket(f"n{len(self.tickets)}", 90, made["Status"]["status"]["name"])
            self.tickets[new["id"]] = self.joined(new, "integration")
            return new
        if "relation" in (body or {}).get("filter", {}):    # two pages of results, to test paging
            found, second = list(self.tickets.values()), "start_cursor" in body
            return {"results": found[1:] if second else found[:1], "has_more": not second, "next_cursor": "2"}
        return super().__call__(method, path, body)


STARTED_ON = {"start": "2026-12-01"}
for before, start, statuses, after, checks in (
        ("To Do", None, ("In progress", "To-do"), "Doing", 0), (None, None, ("In review", "To-do"), "Doing", 0),
        ("To Do", STARTED_ON, ("In progress", "To-do"), "Doing", 0), ("To Do", None, ("To-do", "To-do"), "To Do", 0),
        ("To Do", None, ("Won't do", "To-do"), "To Do", 0), ("Doing", STARTED_ON, ("Done", "To roll out"), "Doing", 0),
        ("Doing", STARTED_ON, ("Done", "Won't do"), "Doing", 1), ("To Do", None, ("Done", "Done"), "Doing", 1),
        ("Done", STARTED_ON, ("Done", "Done"), "Done", 0), ("Done", STARTED_ON, ("In progress", "Done"), "Done", 0)):
    nt.notion = Milestones(before, start, ticket("1", 1, statuses[0]), ticket("2", 2, statuses[1]))
    for _ in range(2):    # the second time changes nothing
        nt.update_milestone(nt.notion.tickets["1"])
    now = nt.notion.milestone["properties"]
    assert (now["Status"]["select"] or {}).get("name") == after, (before, statuses)
    assert bool(now["Start date"]["date"]) == (after != "To Do") and (not start or now["Start date"]["date"] == start)
    made = [t for t in nt.notion.tickets.values() if t["created_by"]["id"] == "integration"]
    assert len(made) == checks, (before, statuses)
    if made:    # and once Bryan has finished the check, there isn't another
        made[0]["properties"]["Status"] = {"status": {"name": "Done"}}
        nt.update_milestone(nt.notion.tickets["1"])
        assert len(nt.notion.tickets) == 3

# A feature must be named like one. Each case: its pull requests (head, base), the one checked, and whether it fails
for branches, checked, fails in (
        ([("AM-9_round-2", "main"), ("AM-10_x", "AM-9_round-2")], 0, True),    # AM-189: seen from the feature
        ([("AM-9_round-2", "main"), ("AM-10_x", "AM-9_round-2")], 1, True),    # and from the one into it
        ([("feature/AM-9_y", "main"), ("AM-10_x", "feature/AM-9_y")], 0, False),
        ([("feature/AM-9_y", "main"), ("AM-10_x", "feature/AM-9_y")], 1, False),
        ([("AM-10_x", "feature/AM-9_y"), ("AM-11_z", "AM-10_x")], 1, False),    # a chain inside a feature
        ([("AM-10_x", "main")], 0, False)):
    prs = [whole_pr(70 + i, head, base) for i, (head, base) in enumerate(branches)]

    def github(path):
        wanted = dict(part.split("=") for part in path.split("?")[1].split("&"))
        return [p for p in prs if p["base"]["ref"] == wanted.get("base", p["base"]["ref"])
                and p["head"]["ref"] == wanted.get("head", p["head"]["ref"]).split(":")[-1]]

    nt.github = github
    try:
        nt.check_feature_name(prs[checked])
        failed = False
    except nt.Problem as error:
        failed = "Call it feature/AM-9_round-2" in str(error)
    assert failed == fails, (branches, checked)


# A chain: #81 goes into #80's branch, which goes into a feature
class GitHub:
    """A pretend GitHub that keeps pull requests and their draft changes."""

    def __init__(self, *prs):
        self.prs, self.events = {p["number"]: p | {"node_id": p["number"]} for p in prs}, {p["number"]: [] for p in prs}

    def __call__(self, path, method="GET", sent=None):
        path, _, query = path.partition("?")
        kind, *rest = path.split("/")
        if kind == "issues":
            return self.events[int(rest[0])] if "page=1" in query else []
        if rest:
            return [] if rest[1:] else self.prs[int(rest[0])]
        wanted = dict(part.split("=") for part in query.split("&"))
        return [p for p in self.prs.values() if p["state"] == "open"
                and p["base"]["ref"] == wanted.get("base", p["base"]["ref"])
                and p["head"]["ref"] == wanted.get("head", p["head"]["ref"]).split(":")[-1]]

    def change(self, number, draft, who):
        self.prs[number] = self.prs[number] | {"draft": draft}
        self.events[number].append({"event": "convert_to_draft" if draft else "ready_for_review", "actor": {"login": who}})

    def graphql(self, url, headers, method, body):
        self.change(body["variables"]["id"], "convertPullRequestToDraft" in body["query"], nt.BOT)
        return {"data": {}}


def run(number):
    os.environ["PR_NUMBER"] = str(number)
    nt.main()


os.environ["GITHUB_TOKEN"] = "pretend"
for moved, by_agent in ((False, False), (True, False), (False, True)):    # has GitHub moved #81 yet; did an agent draft it
    hub = GitHub(whole_pr(80, "AM-2_first", "feature/AM-1_f"), whole_pr(81, "AM-3_second", "AM-2_first"),
                 whole_pr(82, "AM-4_third", "AM-3_second"))
    nt.github, nt.call = hub, hub.graphql
    nt.notion = Notion(ticket("2", 2, "To-do"), ticket("3", 3, "To-do"), ticket("4", 4, "To-do"))
    for number in (80, 81, 82):
        run(number)
    assert [hub.prs[n]["draft"] for n in (80, 81, 82)] == [False, True, True]
    assert [nt.status_of(nt.notion.tickets[i]) for i in "234"] == ["In review", "In progress", "In progress"]
    hub.change(81, False, "bryanluu")    # marked ready too early: back to a draft
    run(81)
    assert hub.prs[81]["draft"]
    if by_agent:
        hub.change(81, False, "bryanluu")
        hub.change(81, True, "bryanluu")
    hub.prs[80] |= {"state": "closed", "merged": True}
    if moved:
        hub.prs[81]["base"] = hub.prs[80]["base"]
    run(80)
    assert [hub.prs[n]["draft"] for n in (81, 82)] == [by_agent, True]
    assert nt.status_of(nt.notion.tickets["3"]) == ("In progress" if by_agent else "In review")

# Closed without merging: the next one still holds its changes, so it stays a draft
hub = GitHub(whole_pr(80, "AM-2_first", "feature/AM-1_f"), whole_pr(81, "AM-3_second", "AM-2_first"))
nt.github, nt.call = hub, hub.graphql
nt.notion = Notion(ticket("2", 2, "To-do"), ticket("3", 3, "To-do"))
run(81)
hub.prs[80] |= {"state": "closed"}
run(80)
assert hub.prs[81]["draft"]


# A feature merged into main is tagged and released, once
class Releases(GitHub):
    def __init__(self, *prs):
        super().__init__(*prs)
        self.tags, self.releases = {}, {}

    def __call__(self, path, method="GET", sent=None):
        if path == "git/refs":
            assert sent["ref"] not in self.tags
            self.tags[sent["ref"]] = sent["sha"]
        elif path == "releases":
            assert f"refs/tags/{sent['tag_name']}" in self.tags    # or GitHub would tag the tip of main
            self.releases[sent["tag_name"]] = sent
        elif path.startswith(("git/ref/tags/", "releases/tags/")):
            if path.replace("git/ref/", "refs/") not in self.tags and path.split("/")[-1] not in self.releases:
                raise urllib.error.HTTPError(path, 404, "not found", None, None)
        else:
            return super().__call__(path, method, sent)


def merged_pr(ref, base, merged=True):
    made = whole_pr(90, ref, base, "closed", merged)
    made["base"]["repo"]["html_url"] = "https://github.com/bryanluu/anki_mandarin"
    return made | {"title": ":sparkles: Redesign", "body": "- One", "merge_commit_sha": "squash",
                   "head": {"ref": ref, "sha": "tip"}}


BOTH = {"refs/tags/AM-1-work": "tip", "refs/tags/AM-1": "squash"}
for made, before, tags in (
        (merged_pr(FEATURE, "main"), {}, BOTH), (merged_pr("AM-1_fix", "main"), {}, {}),
        (merged_pr("AM-1_fix", "feature/AM-2_y"), {}, {}), (merged_pr(FEATURE, "main", False), {}, {}),
        (merged_pr(FEATURE, "main"), {"refs/tags/AM-1-work": "older"}, BOTH | {"refs/tags/AM-1-work": "older"})):
    nt.github = hub = Releases(made)
    hub.tags = dict(before)
    nt.notion = Notion(ticket("1", 1, "In review"))
    for _ in range(2):    # the second time changes nothing
        run(90)
    assert hub.tags == tags, made["head"]["ref"]
    assert list(hub.releases) == (["AM-1"] if tags else [])
    if tags:
        assert hub.releases["AM-1"]["name"] == "AM-1: Redesign"
        assert "/commits/AM-1-work" in hub.releases["AM-1"]["body"]

print("ok")
