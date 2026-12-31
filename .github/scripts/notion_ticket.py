"""Update the Notion ticket of a pull request (run by .github/workflows/notion-ticket.yml).

Which ticket: the ID that starts the branch name (AM-174_words or feature/AM-170_words). If no ticket has that
ID, the ticket linked in the description. If that finds none, or several, nothing changes and the check fails.

Its status: the rules are the state machine in ticket_status.toml. This script works out which event applies and
makes the move. Closing without merging is no event, and neither are AM-170_main-into-words branches, which only
bring main into a feature.

Needing a rollout is marked by the "Needs rollout" checkbox on the ticket or the label on the pull request. Either
one sets the other; to unmark it, remove the label.

Two more labels on an open pull request follow from the rest: 👀 review while it waits for Bryan's review, and the
size, copied from the ticket's Attention. The merge method is still labelled by hand.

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
from pathlib import Path

TICKETS = "7a63e422-3bc6-49b1-b409-ccf5f99151fc"    # the Tickets data source
ROLLOUT = "Needs rollout"                          # the checkbox on a ticket; a missing one counts as unticked
ROLLOUT_LABEL = "🚀 Needs rollout"
LIVE_LABEL = "🧪 live"
REVIEW_LABEL = "👀 review"
SIZE_LABELS = {"XS": "🪶 XS", "S": "☕ S", "M": "🍱 M", "L": "🎬 L", "XL": "🧳 XL"}    # by the ticket's Attention
LINKS_HEADING = "Notes / Links"
EVENTS = tomllib.loads(Path(__file__).with_name("ticket_status.toml").read_text(encoding="utf-8"))["events"]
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


def awaits_review(pr, reviews):
    """Whether the next step is Bryan's review."""
    asked_again = {user["login"] for user in pr["requested_reviewers"]}
    return pr["state"] == "open" and not pr["draft"] and not changes_requested(reviews, asked_again)


def event_of(pr, reviews, needs_rollout):
    """The event in ticket_status.toml that the pull request's state amounts to, or None."""
    if "_main-into-" in pr["head"]["ref"]:
        return None
    if pr["merged"]:
        into_main = pr["base"]["ref"] == pr["base"]["repo"]["default_branch"]
        return "merged" if into_main and not needs_rollout else "merged_with_a_step_left"
    if pr["state"] == "closed":
        return None
    return "ready_for_review" if awaits_review(pr, reviews) else "being_worked_on"


def next_status(now, event):
    """The status the event moves the ticket to, or None to leave it alone."""
    return EVENTS[event]["to"] if event and now in EVENTS[event]["from"] else None


def label_changes(pr, wanted, group):
    """(labels to add, labels to remove) so that, of the labels in the group, an open pull request has only `wanted`."""
    if pr["state"] != "open":
        return set(), set()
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


def main():
    number = os.environ["PR_NUMBER"]
    pr = github(f"pulls/{number}")
    reviews = github(f"pulls/{number}/reviews?per_page=100")
    set_labels(pr, {REVIEW_LABEL} if awaits_review(pr, reviews) else set(), {REVIEW_LABEL})    # even without a ticket
    page = find_ticket(pr["head"]["ref"], pr["body"])
    action, label = os.environ.get("ACTION"), os.environ.get("LABEL")
    rollout = False
    if "_main-into-" not in pr["head"]["ref"]:
        rollout = sync_rollout(pr, page, label_removed=(action, label) == ("unlabeled", ROLLOUT_LABEL))
        if size_of(page):
            set_labels(pr, {size_of(page)}, SIZE_LABELS.values())
    status = next_status(status_of(page), event_of(pr, reviews, rollout))
    if status:
        set_status(page, status)
    else:
        print(f"{slug_of(page)}: stays {status_of(page)}")
    if pr["head"]["ref"].startswith("feature/"):
        merged_to_main = pr["merged"] and pr["base"]["ref"] == pr["base"]["repo"]["default_branch"]
        if merged_to_main or (action, label) == ("labeled", LIVE_LABEL):
            finish_sub_items(page)
    add_link(page, pr["html_url"])


if __name__ == "__main__":
    try:
        main()
    except Problem as problem:
        sys.exit(f"::error title=Notion ticket::{problem}")
