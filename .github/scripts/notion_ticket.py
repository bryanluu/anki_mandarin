"""Update the Notion ticket of a pull request (run by .github/workflows/notion-ticket.yml).

Which ticket: the ID that starts the branch name (AM-174_words or feature/AM-170_words). If no ticket has that
ID, the ticket linked in the description. If that finds none, or several, nothing changes and the check fails.

Its status:
  draft, or changes requested              In progress
  ready for review                         In review
  merged into main                         Done, or To roll out if it needs a rollout
  merged into a feature branch             To roll out, until the feature is live
  feature merged into main, or 🧪 live     its sub-items that are To roll out become Done, unless they need one
  closed without merging                   no change

Needing a rollout is marked by the "Needs rollout" checkbox on the ticket or the label on the pull request. Either
one sets the other; to unmark it, remove the label.

A ticket that is To roll out, Done or Won't do is never moved by its own pull request, and a Blocked one only
by merging. AM-170_main-into-words branches only bring main into a feature, so they change no status.

Every run reads the current state from GitHub and Notion, so running it twice is safe. The repo and its logs are
public: print ticket IDs and statuses only, never names, contents or the tokens. Standard library only.
"""
import json
import os
import re
import sys
import urllib.error
import urllib.request

TICKETS = "7a63e422-3bc6-49b1-b409-ccf5f99151fc"    # the Tickets data source
ROLLOUT = "Needs rollout"                          # the checkbox on a ticket; a missing one counts as unticked
ROLLOUT_LABEL = "🚀 Needs rollout"
LIVE_LABEL = "🧪 live"
LINKS_HEADING = "Notes / Links"
FINISHED = {"To roll out", "Done", "Won't do"}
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


def wanted_status(pr, reviews, needs_rollout):
    """The status the pull request calls for, or None for no change."""
    if "_main-into-" in pr["head"]["ref"]:
        return None
    if pr["merged"]:
        into_main = pr["base"]["ref"] == pr["base"]["repo"]["default_branch"]
        return "Done" if into_main and not needs_rollout else "To roll out"
    if pr["state"] == "closed":
        return None
    asked_again = {user["login"] for user in pr["requested_reviewers"]}
    return "In progress" if pr["draft"] or changes_requested(reviews, asked_again) else "In review"


def next_status(now, wanted):
    """The status to set, or None to leave the ticket alone."""
    if wanted in (None, now) or now in FINISHED:
        return None
    if now == "Blocked" and wanted not in FINISHED:
        return None
    return wanted


# --- Notion ---

def status_of(page):
    return (page["properties"]["Status"]["status"] or {}).get("name")


def needs_rollout(page):
    return page["properties"].get(ROLLOUT, {}).get("checkbox", False)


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
        if status_of(page) == "To roll out" and not needs_rollout(page):
            set_status(page, "Done")
        elif status_of(page) not in ("Done", "Won't do"):
            print(f"{slug_of(page)}: left as {status_of(page)}")


def main():
    number = os.environ["PR_NUMBER"]
    pr = github(f"pulls/{number}")
    reviews = github(f"pulls/{number}/reviews?per_page=100")
    page = find_ticket(pr["head"]["ref"], pr["body"])
    action, label = os.environ.get("ACTION"), os.environ.get("LABEL")
    rollout = False
    if "_main-into-" not in pr["head"]["ref"]:
        rollout = sync_rollout(pr, page, label_removed=(action, label) == ("unlabeled", ROLLOUT_LABEL))
    status = next_status(status_of(page), wanted_status(pr, reviews, rollout))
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
