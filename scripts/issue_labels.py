#!/usr/bin/env python3
"""Keep the kind and size labels of lina-system issues in line.

  issue_labels.py sync   [--repo OWNER/NAME] [--labels-file PATH] [--dry-run]
  issue_labels.py issues [--repo OWNER/NAME] [--labels-file PATH] [--issue N] [--dry-run]

The repository comes from --repo or GITHUB_REPOSITORY, the token from GITHUB_TOKEN.
This file is the only copy of the rules; lina and lina-os call it through
.github/workflows/issue-labels.yml in lina-system/.github.

Rules for an open issue:
  1. Kind: an issue without a kind label gets one from its Conventional Commit title type.
  2. Size: a `Size: S|M|L` line in the body sets the size label. Without that line the size
     label stays as it was set by hand.
  3. A label marked `retired: true` in labels.yml is removed and never added.
Closed issues are left as they are.

Size: S is 1-2 files, about 100 lines, one area; M is 3-8 files or a few hundred lines,
one area; L is larger, several areas, or a new subsystem or scaffold.
"""

import argparse
import json
import os
import re
import sys
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from pathlib import Path

API = "https://api.github.com"
LABELS_FILE = Path(__file__).resolve().parent.parent / "labels.yml"
SIZES = ("S", "M", "L")
SIZE_LABELS = {size: f"size/{size}" for size in SIZES}
KIND_BY_TYPE = {
    "feat": "enhancement",
    "fix": "bug",
    "docs": "documentation",
    "research": "research",
    "chore": "maintenance",
    "refactor": "maintenance",
    "test": "maintenance",
    "ci": "maintenance",
    "build": "maintenance",
}
KINDS = set(KIND_BY_TYPE.values())

TITLE_RE = re.compile(r"^\s*([a-z]+)(?:\(([^)]*)\))?!?:", re.IGNORECASE)
SIZE_RE = re.compile(r"\bSize:[ \t]*([SML])\b")


@dataclass
class Plan:
    add: set = field(default_factory=set)
    remove: set = field(default_factory=set)


def title_type(title):
    match = TITLE_RE.match(title or "")
    return match.group(1).lower() if match else None


def size_line(body):
    match = SIZE_RE.search(body or "")
    return match.group(1) if match else None


def plan_issue(issue, retired=frozenset()):
    labels = {label["name"] for label in issue.get("labels", [])}
    plan = Plan()
    if issue.get("state") == "closed":
        return plan
    plan.remove |= labels & set(retired)
    kind = KIND_BY_TYPE.get(title_type(issue.get("title")) or "")
    if kind and not labels & KINDS:
        plan.add.add(kind)
    size = size_line(issue.get("body"))
    if size:
        plan.add.add(SIZE_LABELS[size])
        plan.remove |= labels & (set(SIZE_LABELS.values()) - {SIZE_LABELS[size]})
    plan.add -= labels
    return plan


def plan_definitions(wanted, current):
    """Return (create, update, extra) from the labels.yml entries and the repository's labels.

    A retired entry is corrected where the label still exists and is never created.
    """
    by_name = {label["name"].lower(): label for label in current}
    create, update = [], []
    for label in wanted:
        color = str(label["color"]).lower().lstrip("#")
        desc = label.get("description") or ""
        have = by_name.get(label["name"].lower())
        if have is None:
            if not label.get("retired"):
                create.append({"name": label["name"], "color": color, "description": desc})
        elif have["name"] != label["name"] or have["color"].lower() != color or (have.get("description") or "") != desc:
            update.append({"old": have["name"], "name": label["name"], "color": color, "description": desc})
    names = {label["name"].lower() for label in wanted}
    extra = sorted(label["name"] for label in current if label["name"].lower() not in names)
    return create, update, extra


def load_labels(labels_file):
    import yaml

    return yaml.safe_load(Path(labels_file).read_text(encoding="utf-8"))


class GitHub:
    def __init__(self, token, dry_run):
        self.token = token
        self.dry_run = dry_run

    def request(self, method, path, data=None):
        url = path if path.startswith("http") else API + path
        req = urllib.request.Request(url, method=method, data=json.dumps(data).encode() if data else None)
        req.add_header("Accept", "application/vnd.github+json")
        req.add_header("X-GitHub-Api-Version", "2022-11-28")
        if self.token:
            req.add_header("Authorization", f"Bearer {self.token}")
        with urllib.request.urlopen(req) as resp:
            text = resp.read().decode()
            link = resp.headers.get("Link", "")
        nxt = re.search(r'<([^>]+)>;\s*rel="next"', link)
        return (json.loads(text) if text else None), (nxt.group(1) if nxt else None)

    def get_all(self, path):
        items, url = [], path
        while url:
            page, url = self.request("GET", url)
            items.extend(page)
        return items

    def write(self, method, path, data=None):
        if not self.dry_run:
            self.request(method, path, data)


def quote(name):
    return urllib.request.quote(name, safe="")


def summary(text):
    path = os.environ.get("GITHUB_STEP_SUMMARY")
    if path:
        with open(path, "a", encoding="utf-8") as handle:
            handle.write(text)


def run_sync(gh, repo, labels_file):
    wanted = load_labels(labels_file)
    current = gh.get_all(f"/repos/{repo}/labels?per_page=100")
    create, update, extra = plan_definitions(wanted, current)
    for label in create:
        print(f"create {label['name']}")
        gh.write("POST", f"/repos/{repo}/labels", label)
    for label in update:
        print(f"update {label['old']} -> {label['name']}")
        gh.write("PATCH", f"/repos/{repo}/labels/{quote(label['old'])}",
                 {"new_name": label["name"], "color": label["color"], "description": label["description"]})
    print("not in labels.yml (kept): " + (", ".join(extra) or "none"))
    summary(f"## Labels\n\nCreated {len(create)}, updated {len(update)}.\n\n"
            f"Not in labels.yml (kept): {', '.join(extra) or 'none'}\n\n")


def cell(names):
    return ", ".join(sorted(names)) or "-"


def run_issues(gh, repo, only, labels_file):
    retired = {label["name"] for label in load_labels(labels_file) if label.get("retired")}
    if only:
        issues = [gh.request("GET", f"/repos/{repo}/issues/{only}")[0]]
    else:
        issues = gh.get_all(f"/repos/{repo}/issues?state=open&per_page=100")
    issues = [i for i in issues if "pull_request" not in i]
    rows = ["| Issue | Labels now | Labels after |", "| --- | --- | --- |"]
    for issue in sorted(issues, key=lambda i: i["number"]):
        number = issue["number"]
        plan = plan_issue(issue, retired)
        labels = {label["name"] for label in issue.get("labels", [])}
        after = (labels | plan.add) - plan.remove
        if after != labels:
            rows.append(f"| {repo.split('/')[1]}#{number} | {cell(labels)} | {cell(after)} |")
        if plan.add:
            print(f"#{number} add {cell(plan.add)}")
            gh.write("POST", f"/repos/{repo}/issues/{number}/labels", {"labels": sorted(plan.add)})
        for name in sorted(plan.remove):
            print(f"#{number} remove {name}")
            gh.write("DELETE", f"/repos/{repo}/issues/{number}/labels/{quote(name)}")
    table = "\n".join(rows) + "\n"
    if gh.dry_run:
        print(table)
    summary(f"## Issues changed{' (dry run)' if gh.dry_run else ''}\n\n{table}\n")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("mode", choices=["sync", "issues"])
    parser.add_argument("--repo", default=os.environ.get("GITHUB_REPOSITORY"))
    parser.add_argument("--labels-file", default=str(LABELS_FILE))
    parser.add_argument("--issue", type=int)
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args(argv)
    if not args.repo:
        parser.error("--repo or GITHUB_REPOSITORY is required")
    gh = GitHub(os.environ.get("GITHUB_TOKEN"), args.dry_run)
    if args.mode == "sync":
        run_sync(gh, args.repo, args.labels_file)
    else:
        run_issues(gh, args.repo, args.issue, args.labels_file)


if __name__ == "__main__":
    sys.exit(main())
