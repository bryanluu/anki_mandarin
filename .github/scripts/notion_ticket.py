"""Update the Notion ticket of a pull request (run by .github/workflows/notion-ticket.yml).

Which ticket: the ID that starts the branch name (AM-174_words or feature/AM-170_words). If no ticket has that
ID, the ticket linked in the description. If that finds none, or several, nothing changes and the check fails.

Its status: the rules are the state machine in ticket_status.toml. This script works out which event applies and
makes the move. Closing without merging is no event, and neither are AM-170_main-into-words branches, which only
bring main into a feature.

Needing a rollout is marked by the "Needs rollout" checkbox on the ticket or the label on the pull request. Either
one sets the other; to unmark it, remove the label.

Bryan adds 👀 Review Started while he reads a pull request, so agents hold their pushes. It comes off by itself once he
submits a review, or the pull request is merged or closed. An open one also gets a size label, copied from the
ticket's Attention.

In a chain, where a pull request goes into another one's branch, only the earliest can be ready. The others are made
drafts, which can't be merged. When the one before is merged, the next is made ready again, but only if it was this
script that made it a draft: one an agent left as a draft isn't finished.

Bryan is assigned to every open pull request, so they're all in one list. His review is requested when it's his turn:
once it's ready, and again once his last review is dealt with. GitHub takes the request off when he reviews.

A branch that has pull requests into it and goes into main is a feature, so it must be called feature/... or the
merge-commits-only rule on GitHub doesn't cover it. If it isn't, the check fails, after updating the ticket.

The ticket's milestone follows it: Doing, from today, once a ticket has started. When all its tickets are finished it
gets one more, for Bryan to check that the milestone's outcome works. Only Bryan sets a milestone to Done.

A feature merged into main is a release, named after its ticket. The squash leaves one commit on main, so AM-170-work
marks the last commit of the branch, which keeps its whole history after the branch is deleted. AM-170 marks the squash.

Every run reads the current state from GitHub and Notion, so running it twice is safe. The repo and its logs are
public: print ticket IDs and statuses only, never names, contents or the tokens. Standard library only.
"""
import json
import os
import re
import sys
import tomllib
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

TICKETS = "7a63e422-3bc6-49b1-b409-ccf5f99151fc"    # the Tickets data source
STARTED = ("In progress", "In review", "To roll out", "Done")
FINISHED = ("Done", "Won't do")
CHECK_TITLE = "Check that the milestone's outcome works"
ROLLOUT = "Needs rollout"                          # the checkbox on a ticket; a missing one counts as unticked
ROLLOUT_LABEL = "🚀 Needs Rollout"
LIVE_LABEL = "🧪 Currently Live"
REVIEWING_LABEL = "👀 Review Started"
BOT = "github-actions[bot]"    # who this script is on GitHub
AGENT = "🤖"    # starts everything agents post, as they use Bryan's account
SIZE_LABELS = {"XS": "🪶 XS", "S": "☕ S", "M": "🍱 M", "L": "🎬 L", "XL": "🧳 XL"}    # by the ticket's Attention
LINKS_HEADING = "Notes / Links"
EVENTS = tomllib.loads(Path(__file__).with_name("ticket_status.toml").read_text(encoding="utf-8"))["events"]
FEATURE_PREFIXES = ("feature/", "milestone/")    # the names GitHub's merge-commits-only rule covers
BRANCH = re.compile(r"(?:feature/)?([A-Z]{2,}-(\d+))_(.+)")
NOTION_LINK = re.compile(r"https://(?:app\.notion\.com|(?:www\.)?notion\.so)/[^\s)>\]?#]*?([0-9a-f]{32})(?![0-9a-f])")


class Problem(Exception):
    """Something to show on the check, in words Bryan can act on."""


def call(url, headers, method="GET", body=None):
    """One JSON request."""
    data = None if body is None else json.dumps(body).encode()
    request = urllib.request.Request(url, data, {**headers, "Content-Type": "application/json"}, method=method)
    with urllib.request.urlopen(request, timeout=30) as reply:
        return json.load(reply)


def github(path, method="GET", body=None):
    return call(f"https://api.github.com/repos/{os.environ['GITHUB_REPOSITORY']}/{path}",
                {"Authorization": f"Bearer {os.environ['GITHUB_TOKEN']}", "Accept": "application/vnd.github+json"},
                method, body)


def notion(method, path, body=None):
    headers = {"Authorization": f"Bearer {os.environ['NOTION_TOKEN']}", "Notion-Version": "2025-09-03"}
    try:
        return call(f"https://api.notion.com/v1/{path}", headers, method, body)
    except urllib.error.HTTPError as error:
        if error.code == 404:
            raise
        reason = {401: "the NOTION_TOKEN secret is missing or wrong",
                  403: "the integration isn't allowed to do this; check its capabilities"}.get(error.code, "try again")
        raise Problem(f"Notion refused {method} {path.split('/')[0]} (HTTP {error.code}): {reason}.") from None


# --- Deciding (no network, so the tests can cover it) ---

def branch_ticket(branch):
    """('AM-174', 174) from the branch name, or None."""
    match = BRANCH.fullmatch(branch)
    return (match[1], int(match[2])) if match else None


def linked_tickets(description):
    """The page IDs linked on the lines that start with "Ticket", or on any line if there are none."""
    lines = (description or "").splitlines()
    named = [line for line in lines if re.match(r"\W*tickets?\b", line, re.I)]
    for group in (named, lines):
        found = list(dict.fromkeys(NOTION_LINK.findall("\n".join(group))))
        if found:
            return found
    return []


def changes_requested(reviews, asked_again):
    """Whether a reviewer's latest verdict asks for changes, and they haven't been asked to look again."""
    verdicts = {}
    for review in reviews:    # oldest first
        if review["state"] in ("APPROVED", "CHANGES_REQUESTED", "DISMISSED"):
            verdicts[(review["user"] or {}).get("login")] = review["state"]
    return any(state == "CHANGES_REQUESTED" and who not in asked_again for who, state in verdicts.items())


def event_of(pr, reviews, needs_rollout, open_parts=False):
    """The event in ticket_status.toml that the pull request's state amounts to, or None.

    open_parts: whether other pull requests are open into its branch, as with a fix to a feature being tested."""
    if "_main-into-" in pr["head"]["ref"]:
        return None
    if pr["merged"]:
        into_main = pr["base"]["ref"] == pr["base"]["repo"]["default_branch"]
        return "merged" if into_main and not needs_rollout else "merged_with_a_step_left"
    if pr["state"] == "closed":
        return None
    asked_again = {user["login"] for user in pr["requested_reviewers"]}
    unfinished = pr["draft"] or open_parts or changes_requested(reviews, asked_again)
    return "being_worked_on" if unfinished else "ready_for_review"


def next_status(now, event):
    """The status the event moves the ticket to, or None to leave it alone."""
    return EVENTS[event]["to"] if event and now in EVENTS[event]["from"] else None


def by_bryan(review, comments, owner):
    """Whether Bryan wrote a review, and not an agent on his account."""
    texts = [review["body"] or ""] + [comment["body"] for comment in comments]
    return (review["user"] or {}).get("login") == owner and not any(text.startswith(AGENT) for text in texts)


def bryans_turn(pr, reviews, threads):
    """Whether a ready pull request needs Bryan's review: he hasn't given one, or his last one is dealt with.

    It is once no open thread ends with his words, and something was pushed or answered since. Approved is final."""
    owner = pr["base"]["repo"]["owner"]["login"]
    his = [review for review in reviews if review["state"] != "PENDING" and by_bryan(review, [], owner)]
    if not his:
        return True
    last, ends = his[-1], [(t["isResolved"], t["comments"]["nodes"][-1]) for t in threads if t["comments"]["nodes"]]

    def from_bryan(comment):
        return (comment["author"] or {}).get("login") == owner and not comment["body"].startswith(AGENT)

    if last["state"] == "APPROVED" or any(from_bryan(end) for resolved, end in ends if not resolved):
        return False
    answers = [end["createdAt"] for _, end in ends if not from_bryan(end)]
    # His summary has no thread to answer in, so the author answers it with a review
    answers += [r["submitted_at"] for r in reviews if r["state"] != "PENDING" and r not in his and r["body"]
                and (r["user"] or {}).get("login") in (pr["user"]["login"], owner)]
    answered = any(at > last["submitted_at"] for at in answers)
    return answered or last["commit_id"] != pr["head"]["sha"]


def label_changes(pr, wanted, group):
    """(labels to add, labels to remove) so that, of the labels in the group, the pull request has only `wanted`."""
    now = {label["name"] for label in pr["labels"]} & set(group)
    return wanted - now, now - wanted


# --- GitHub ---

def set_labels(pr, wanted, group):
    add, remove = label_changes(pr, wanted, group)
    if add:
        github(f"issues/{pr['number']}/labels", "POST", {"labels": sorted(add)})
    for label in sorted(remove):
        github(f"issues/{pr['number']}/labels/{urllib.parse.quote(label)}", "DELETE")
    if add or remove:
        print("Labels:", *[f"+{label}" for label in sorted(add)], *[f"-{label}" for label in sorted(remove)])


def events_of(pr):
    """What happened to the pull request, oldest first."""
    events, page = [], 1
    while len(events) == 100 * (page - 1):
        events += github(f"issues/{pr['number']}/events?per_page=100&page={page}")
        page += 1
    return events


def labelled_at(pr, label):
    """When the label was last added, or "" if that isn't known."""
    return max([""] + [e["created_at"] for e in events_of(pr) if e["event"] == "labeled" and e["label"]["name"] == label])


def finish_reviewing(pr, reviews):
    """Take 👀 Review Started off if the pull request is closed, or Bryan submitted a review after adding it."""
    if REVIEWING_LABEL not in [label["name"] for label in pr["labels"]]:
        return
    done = pr["state"] != "open"
    if not done:
        since, owner = labelled_at(pr, REVIEWING_LABEL), pr["base"]["repo"]["owner"]["login"]
        done = any(by_bryan(review, github(f"pulls/{pr['number']}/reviews/{review['id']}/comments?per_page=100"), owner)
                   for review in reviews if (review.get("submitted_at") or "") > since)
    if done:
        set_labels(pr, set(), {REVIEWING_LABEL})


def has_open_parts(pr):
    """Whether any pull request is open into this one's branch, if it is a feature."""
    branch = pr["head"]["ref"]
    return branch.startswith("feature/") and bool(github(f"pulls?state=open&base={urllib.parse.quote(branch)}"))


def feature_of(pr):
    """The open pull request of the feature that this one goes into, or None."""
    branch, owner = pr["base"]["ref"], pr["base"]["repo"]["owner"]["login"]
    if not branch.startswith("feature/"):
        return None
    found = github(f"pulls?state=open&head={owner}:{urllib.parse.quote(branch)}")
    return github(f"pulls/{found[0]['number']}") if found else None


def waits_its_turn(pr):
    """Whether it goes into the branch of another open pull request, rather than into main or a feature."""
    branch, owner = pr["base"]["ref"], pr["base"]["repo"]["owner"]["login"]
    if branch == pr["base"]["repo"]["default_branch"] or branch.startswith(FEATURE_PREFIXES):
        return False
    return bool(github(f"pulls?state=open&head={owner}:{urllib.parse.quote(branch)}"))


def held_by_us(pr):
    """Whether it is a draft because this script made it one."""
    if not pr["draft"]:
        return False
    drafted = [e for e in events_of(pr) if e["event"] == "convert_to_draft"]
    return bool(drafted) and (drafted[-1]["actor"] or {}).get("login") == BOT


def graphql(query, variables, doing):
    """For what only GitHub's GraphQL API can do. `doing` is for the message if it's refused."""
    reply = call("https://api.github.com/graphql", {"Authorization": f"Bearer {os.environ['GITHUB_TOKEN']}"},
                 "POST", {"query": query, "variables": variables})
    if reply.get("errors"):
        raise Problem(f"GitHub refused to {doing}: {reply['errors'][0]['message']}")
    return reply["data"]


def threads_of(pr):
    """The newest 100 review threads, each with its last comment."""
    query = """query($id: ID!) { node(id: $id) { ... on PullRequest { reviewThreads(last: 100) { nodes {
        isResolved comments(last: 1) { nodes { author { login } body createdAt } } } } } } }"""
    return graphql(query, {"id": pr["node_id"]}, f"show the threads of #{pr['number']}")["node"]["reviewThreads"]["nodes"]


def ask_bryan(pr, reviews):
    """Assign Bryan, and request his review if it's his turn. Returns the pull request with the request on it."""
    owner, number = pr["base"]["repo"]["owner"]["login"], pr["number"]
    if pr["state"] != "open":
        return pr
    if owner not in [user["login"] for user in pr["assignees"]]:
        github(f"issues/{number}/assignees", "POST", {"assignees": [owner]})
        print(f"#{number}: assigned Bryan")
    # GitHub refuses a review request to the author
    if pr["draft"] or pr["user"]["login"] == owner or owner in [user["login"] for user in pr["requested_reviewers"]]:
        return pr
    if has_open_parts(pr) or not bryans_turn(pr, reviews, threads_of(pr) if reviews else []):
        return pr
    github(f"pulls/{number}/requested_reviewers", "POST", {"reviewers": [owner]})
    print(f"#{number}: requested Bryan's review")
    return pr | {"requested_reviewers": [*pr["requested_reviewers"], {"login": owner}]}


def set_draft(pr, draft):
    """Make it a draft or ready, and return its new state."""
    change = "convertPullRequestToDraft" if draft else "markPullRequestReadyForReview"
    query = f"mutation($id: ID!) {{ {change}(input: {{pullRequestId: $id}}) {{ pullRequest {{ isDraft }} }} }}"
    graphql(query, {"id": pr["node_id"]}, f"make #{pr['number']} {'a draft' if draft else 'ready'}")
    print(f"#{pr['number']}: {'made a draft, as the one before it is open' if draft else 'ready, as it is its turn'}")
    return github(f"pulls/{pr['number']}")


def next_in_chain(pr):
    """The pull requests to make ready now that this one is merged. GitHub may or may not have moved them yet."""
    branches = (pr["head"]["ref"], pr["base"]["ref"])
    found = {p["number"]: p for b in branches for p in github(f"pulls?state=open&base={urllib.parse.quote(b)}")}
    return [p for p in found.values() if held_by_us(p) and not waits_its_turn(p)]


def check_feature_name(pr):
    """Raise Problem if this pull request shows that a branch is a feature without being named like one."""
    main_branch = pr["base"]["repo"]["default_branch"]
    into_main = pr["base"]["ref"] == main_branch
    branch = pr["head" if into_main else "base"]["ref"]    # the one that could be a feature
    if pr["state"] != "open" or branch.startswith(FEATURE_PREFIXES):
        return
    quoted, owner = urllib.parse.quote(branch), pr["base"]["repo"]["owner"]["login"]
    other_side = f"base={quoted}" if into_main else f"head={owner}:{quoted}&base={urllib.parse.quote(main_branch)}"
    if github(f"pulls?state=open&{other_side}"):
        raise Problem(f"{branch} goes into {main_branch} and has pull requests into it, so it's a feature. Call it "
                      f"feature/{branch}, or GitHub will allow squashes into it.")


def exists(path):
    try:
        github(path)
        return True
    except urllib.error.HTTPError as error:
        if error.code == 404:
            return False
        raise


def release(pr, slug):
    """Tag the merged feature's history and its squash, and make the release. What exists already is left alone."""
    history = f"{slug}-work"
    for tag, commit in ((history, pr["head"]["sha"]), (slug, pr["merge_commit_sha"])):
        if not exists(f"git/ref/tags/{tag}"):
            github("git/refs", "POST", {"ref": f"refs/tags/{tag}", "sha": commit})
            print(f"Tagged {tag}")
    if not exists(f"releases/tags/{slug}"):
        title = re.sub(r"^:\w+:\s*", "", pr["title"])
        link = f"[Every commit, from before the squash]({pr['base']['repo']['html_url']}/commits/{history})"
        github("releases", "POST", {"tag_name": slug, "name": f"{slug}: {title}",
                                    "body": f"{pr['body'] or ''}\n\n{link} · [Pull request]({pr['html_url']})".strip()})
        print(f"Released {slug}")


# --- Notion ---

def status_of(page):
    return (page["properties"]["Status"]["status"] or {}).get("name")


def needs_rollout(page):
    return page["properties"].get(ROLLOUT, {}).get("checkbox", False)


def size_of(page):
    """The label for the ticket's Attention, or None if it has none."""
    return SIZE_LABELS.get((page["properties"].get("Attention", {}).get("select") or {}).get("name"))


def slug_of(page):
    return page["properties"]["Slug"]["formula"].get("string") or "?"


def set_status(page, status):
    before = status_of(page)
    notion("PATCH", f"pages/{page['id']}", {"properties": {"Status": {"status": {"name": status}}}})
    print(f"{slug_of(page)}: {before} -> {status}")


def start_milestone(milestone):
    """To Do -> Doing, from today unless it already has a start date."""
    changes = {"Status": {"select": {"name": "Doing"}}}
    if not milestone["properties"]["Start date"]["date"]:
        changes["Start date"] = {"date": {"start": datetime.now(timezone.utc).date().isoformat()}}
    notion("PATCH", f"pages/{milestone['id']}", {"properties": changes})
    print(f"{slug_of(milestone)}: To Do -> Doing")


def ask_for_check(milestone):
    """If every ticket of the milestone is finished, give it one for Bryan to check the outcome, once.

    These are the only tickets this integration makes, so one it created is the check, whatever it's called now."""
    tickets, cursor = [], {}
    while cursor is not None:
        reply = notion("POST", f"data_sources/{TICKETS}/query",
                       {"filter": {"property": "Milestone", "relation": {"contains": milestone["id"]}}, **cursor})
        tickets += reply["results"]
        cursor = {"start_cursor": reply["next_cursor"]} if reply["has_more"] else None
    if any(status_of(t) not in FINISHED for t in tickets):
        return
    us = notion("GET", "users/me")["id"]
    if any(t["created_by"]["id"] == us for t in tickets):
        return
    steps = ["Every other ticket in this milestone is finished. Try its demoable outcome, on the milestone's page.",
             "If it works, set the milestone and this ticket to Done. If not, add a ticket for what's missing."]
    notion("POST", "pages", {
        "parent": {"type": "data_source_id", "data_source_id": TICKETS},
        "properties": {"Name": {"title": [{"text": {"content": CHECK_TITLE}}]},
                       "Status": {"status": {"name": "To-do"}}, "Lane": {"select": {"name": "🧑🏻‍💻 Bryan"}},
                       "Priority": {"select": {"name": "P1"}}, "Attention": {"select": {"name": "S"}},
                       "Milestone": {"relation": [{"id": milestone["id"]}]},
                       "Project": {"relation": [{"id": p["id"]} for p in milestone["properties"]["Project"]["relation"]]}},
        "children": [{"type": "paragraph", "paragraph": {"rich_text": [{"text": {"content": step}}]}} for step in steps]})
    print(f"{slug_of(milestone)}: every ticket is finished; added one to check the outcome")


def update_milestone(page):
    """Bring the milestone of a ticket up to date, after the ticket has moved."""
    for link in page["properties"].get("Milestone", {}).get("relation", []):
        try:
            milestone = notion("GET", f"pages/{link['id']}")
        except urllib.error.HTTPError:
            raise Problem("Notion can't show this check the Milestones database. On Milestones, open ••• → "
                          "Connections and add the integration.") from None
        status = status_of(notion("GET", f"pages/{page['id']}"))    # it may have moved since it was read
        now = (milestone["properties"]["Status"]["select"] or {}).get("name")
        if now in (None, "To Do") and status in STARTED:
            start_milestone(milestone)
        if now != "Done" and status in FINISHED:
            ask_for_check(milestone)


def sync_rollout(pr, page, label_removed):
    """Make the ticket's checkbox and the pull request's label agree. Returns whether a rollout is needed."""
    ticked = needs_rollout(page)
    labelled = ROLLOUT_LABEL in [label["name"] for label in pr["labels"]]
    if ticked == labelled:
        return ticked
    if ticked and not label_removed:
        github(f"issues/{pr['number']}/labels", "POST", {"labels": [ROLLOUT_LABEL]})
        print(f"{slug_of(page)}: needs a rollout; labelled the pull request")
        return True
    notion("PATCH", f"pages/{page['id']}", {"properties": {ROLLOUT: {"checkbox": labelled}}})
    print(f"{slug_of(page)}: {'ticked' if labelled else 'unticked'} {ROLLOUT}")
    return labelled


def find_ticket(branch, description):
    """The pull request's ticket. Raises Problem rather than guess."""
    named = branch_ticket(branch)
    if named:
        slug, number = named
        try:
            found = notion("POST", f"data_sources/{TICKETS}/query",
                           {"filter": {"property": "ID", "unique_id": {"equals": number}}})["results"]
        except urllib.error.HTTPError:
            raise Problem("Notion can't show this check the Tickets database. On Tickets, open ••• → Connections "
                          "and add the integration.") from None
        if found:
            if slug_of(found[0]) != slug:
                raise Problem(f"The branch says {slug}, but ticket {number} is {slug_of(found[0])}. Nothing was changed.")
            return found[0]
    missing = f"No ticket is called {named[0]}" if named else "The branch name doesn't start with a ticket ID"
    links = linked_tickets(description)
    if len(links) != 1:
        count = "links several Notion pages" if links else "has no ticket link"
        raise Problem(f"{missing}, and the description {count}. Nothing was changed. "
                      "Add one line to the description: Ticket: LINK")
    try:
        page = notion("GET", f"pages/{links[0]}")
    except urllib.error.HTTPError:
        page = None
    if not page or page.get("in_trash") or page["parent"].get("data_source_id") != TICKETS:
        raise Problem(f"{missing}, and the page linked in the description isn't a ticket this check can see. "
                      "Nothing was changed.")
    print(f"{missing}; using the ticket linked in the description, {slug_of(page)}.")
    return page


def pages_of(path):
    """Every result of a paginated GET."""
    cursor = ""
    while True:
        reply = notion("GET", f"{path}?page_size=100{cursor}")
        yield from reply["results"]
        if not reply["has_more"]:
            return
        cursor = f"&start_cursor={reply['next_cursor']}"


def text_of(block):
    return "".join(part["plain_text"] for part in block[block["type"]].get("rich_text", []))


def has_link(block, url):
    """Whether a block already links to the pull request (#5 must not match #55)."""
    parts = block[block["type"]].get("rich_text", [])
    targets = [part.get("href") or "" for part in parts] + [text_of(block), block[block["type"]].get("url") or ""]
    return any(re.search(re.escape(url) + r"(?!\d)", target) for target in targets)


def add_link(page, url):
    """List the pull request under the ticket's "Notes / Links", once."""
    blocks = list(pages_of(f"blocks/{page['id']}/children"))
    if any(has_link(block, url) for block in blocks):
        return
    new = [{"type": "bulleted_list_item",
            "bulleted_list_item": {"rich_text": [{"type": "text", "text": {"content": url, "link": {"url": url}}}]}}]
    body = {"children": new}
    headings = [i for i, b in enumerate(blocks) if b["type"].startswith("heading") and LINKS_HEADING in text_of(b)]
    if headings:
        last = headings[0]
        while last + 1 < len(blocks) and not blocks[last + 1]["type"].startswith("heading"):
            last += 1
        body["after"] = blocks[last]["id"]    # the end of that section
    else:
        new.insert(0, {"type": "heading_2",
                       "heading_2": {"rich_text": [{"type": "text", "text": {"content": LINKS_HEADING}}]}})
    notion("PATCH", f"blocks/{page['id']}/children", body)
    print(f"{slug_of(page)}: added the pull request's link")


def finish_sub_items(feature):
    """The feature is live, so its merged sub-items are Done, unless they need a step of their own."""
    prop = feature["properties"]["Sub-item"]["id"]
    for item in list(pages_of(f"pages/{feature['id']}/properties/{prop}")):
        page = notion("GET", f"pages/{item['relation']['id']}")
        status = next_status(status_of(page), None if needs_rollout(page) else "feature_live")
        if status:
            set_status(page, status)
        else:
            print(f"{slug_of(page)}: left as {status_of(page)}")
        update_milestone(page)


def move_ticket(pr, reviews, page, rollout):
    status = next_status(status_of(page), event_of(pr, reviews, rollout, has_open_parts(pr)))
    if status:
        set_status(page, status)
    else:
        print(f"{slug_of(page)}: stays {status_of(page)}")
    update_milestone(page)


def main():
    number = os.environ["PR_NUMBER"]
    pr = github(f"pulls/{number}")
    reviews = github(f"pulls/{number}/reviews?per_page=100")
    finish_reviewing(pr, reviews)    # what needs no ticket comes first
    if pr["state"] == "open" and not pr["draft"] and waits_its_turn(pr):
        pr = set_draft(pr, True)
    elif pr["state"] == "open" and pr["base"]["ref"].startswith(FEATURE_PREFIXES) and held_by_us(pr):
        pr = set_draft(pr, False)    # its base was changed by hand
    pr = ask_bryan(pr, reviews)
    page = find_ticket(pr["head"]["ref"], pr["body"])
    action, label = os.environ.get("ACTION"), os.environ.get("LABEL")
    rollout = False
    if "_main-into-" not in pr["head"]["ref"]:
        rollout = sync_rollout(pr, page, label_removed=(action, label) == ("unlabeled", ROLLOUT_LABEL))
        if pr["state"] == "open" and size_of(page):
            set_labels(pr, {size_of(page)}, SIZE_LABELS.values())
    move_ticket(pr, reviews, page, rollout)
    if pr["head"]["ref"].startswith("feature/"):
        merged_to_main = pr["merged"] and pr["base"]["ref"] == pr["base"]["repo"]["default_branch"]
        if merged_to_main or (action, label) == ("labeled", LIVE_LABEL):
            finish_sub_items(page)
        if merged_to_main:
            release(pr, slug_of(page))
    add_link(page, pr["html_url"])
    feature = feature_of(pr)    # a part that opens or closes can move its feature's ticket too
    if feature:
        feature_reviews = github(f"pulls/{feature['number']}/reviews?per_page=100")
        feature = ask_bryan(feature, feature_reviews)
        page = find_ticket(feature["head"]["ref"], feature["body"])
        move_ticket(feature, feature_reviews, page, needs_rollout(page))
    for following in next_in_chain(pr) if pr["merged"] else []:    # changes made here start no run of their own
        following_reviews = github(f"pulls/{following['number']}/reviews?per_page=100")
        following = ask_bryan(set_draft(following, False), following_reviews)
        page = find_ticket(following["head"]["ref"], following["body"])
        move_ticket(following, following_reviews, page, needs_rollout(page))
    check_feature_name(pr)


if __name__ == "__main__":
    try:
        main()
    except Problem as problem:
        sys.exit(f"::error title=Notion ticket::{problem}")
