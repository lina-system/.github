#!/usr/bin/env python3
"""Judge size and tool for lina-system issues and keep their labels in line.

  issue_labels.py sync   [--repo OWNER/NAME] [--labels-file PATH] [--dry-run]
  issue_labels.py issues [--repo OWNER/NAME] [--issue N] [--dry-run] [--no-comment]

The repository comes from --repo or GITHUB_REPOSITORY, the token from GITHUB_TOKEN.
This file is the only copy of the rules; lina, lina-app and lina-os call it through
.github/workflows/issue-labels.yml in lina-system/.github.

Aside orchestrates LINA development with three coding tools, and every issue that is not a
parent or the Roadmap carries exactly one of four tool labels: claude (Claude Code, Opus-led;
the default), claude-fable (Claude Code, Fable-led; big, deep or new work), agy (Antigravity)
or cursor (Cursor). Which Claude Code seat runs an issue is decided here, on the issue, not at
hand-off or in the pull request. The Antigravity Orchestrator suits wide work on an
established pattern, which a rule cannot detect reliably, so rule 4 is conservative; Aside
sends other pattern-following work to agy by hand with a Tool line.

Tool, first rule that matches:
  1. A `Tool: <claude|claude-fable|agy|cursor> — <reason>` line. Without a reason it is ignored.
  2. Documentation -> agy (Antigravity with Neon alone): title type docs or the
     documentation label, at any size, design decision open or not.
  3. Deep or new work -> claude-fable: research work; the idea label (an idea needs design
     before any work); a design decision still open; a migration (the title moves or
     migrates something into a new place, or the title scope is migrate); security,
     credentials or personal data (in the body, or a title scope of secrets or auth); a
     scaffold or new subsystem; a new Rust core slice (title type feat with a scope in
     RUST_CORE_SCOPES). At size S an open design decision, a migration or a security mark
     keeps the issue with Claude Code but on the Opus-led seat (claude), since the work is small.
  4. Wide refactor -> agy (Antigravity Orchestrator): only a title type refactor that is
     size L or has MANY_SCOPES or more title scopes, and has no scope in CLAUDE_SCOPES.
  5. Size L -> claude-fable: big work, a size L refactor in a risky scope included.
  6. A title scope in CLAUDE_SCOPES -> claude: a size S fix in the Rust core stays with
     Claude Code, Opus-led.
  7. Size S -> cursor.
  8. Everything else -> claude: size M and no size given.

The labels used before 2026-12-01 (LEGACY_LABELS) are never added. They are removed from
open issues without a comment and kept on closed issues as history.

Size: S is 1-2 files, about 100 lines, one area; M is 3-8 files or a few hundred lines,
one area; L is larger, several areas, or a new subsystem or scaffold. The Size line is
used as written, except that scaffold work is always L.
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
TOOLS = ("claude", "claude-fable", "agy", "cursor")
NEEDS_ROUTING = "needs-routing"  # Retired like the others, but also removed from closed issues.
# Retired 2026-12-01. Still defined in labels.yml for closed issues; never added, removed from open issues.
LEGACY_LABELS = ("dsh", "grok-cursor", "omo-opus", "omo-astra", "omo", NEEDS_ROUTING)
SIZES = ("S", "M", "L")
SIZE_LABELS = {size: f"size/{size}" for size in SIZES}
RETIRED = ("ready", "blocked")  # GitHub's own issue dependencies replace these.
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
# After the GitHub Copilot coding agent guidance: keep sensitive, production-critical
# and cross-cutting work with the agent that can run and check it end to end.
# Risky areas that touch machines, settings, people, stored data or the Rust core go to
# Claude Code (claude-fable when the work is new or big, claude otherwise). A scope not listed
# is judged by the other rules.
CLAUDE_SCOPES = {
    "install", "config", "service", "release", "fleet", "secrets", "models",
    "store", "migrate", "auth", "merge", "ci", "turn-host", "rust", "core",
}
MIGRATION_SCOPES = {"migrate"}
SENSITIVE_SCOPES = {"secrets", "auth"}
RUST_CORE_SCOPES = {"turn-host", "rust", "core"}  # A feat in one of these is a new Rust core slice.
MANY_SCOPES = 3
DESIGN_SCOPES = {"design", "architecture", "adr", "rfc"}
MARKER = "<!-- lina-labels:runner -->"  # Kept as is so comments already posted are edited, not duplicated.

TITLE_RE = re.compile(r"^\s*([a-z]+)(?:\(([^)]*)\))?!?:", re.IGNORECASE)
SIZE_RE = re.compile(r"\bSize:[ \t]*([SML])\b")
TOOL_RE = re.compile(
    # (?![\w-]): a longer name such as cursor-agent must not match and take the rest as a reason.
    # claude-fable is tried before claude, so it is never read as claude followed by text.
    r"\bTool:[ \t]*(claude-fable|claude|agy|cursor)(?![\w-])[ \t]*(?:—|–|--?|:)[ \t]*(\S[^\n]*)",
    re.IGNORECASE,
)
HEADING_RE = re.compile(r"^#{1,6}[ \t]+(.+?)[ \t]*#*[ \t]*$", re.MULTILINE)
SCAFFOLD_RE = re.compile(r"\b(scaffold\w*|skeleton|new subsystem)\b|뼈대|새 하위 시스템", re.IGNORECASE)
SENSITIVE_RE = re.compile(
    r"\b(security|credentials?|secrets?|passwords?|private keys?|api keys?|"
    r"personal (?:data|information)|privacy|pii)\b|보안|자격 ?증명|개인 ?정보",
    re.IGNORECASE,
)
NEGATION_RE = re.compile(r"\b(no|not|never|without)\b", re.IGNORECASE)
NEGATION_WORDS = 4
CLAUSE_BREAK_RE = re.compile(r"\b(?:but|however|yet|although|though)\b", re.IGNORECASE)
OPEN_DESIGN_RE = re.compile(
    r"\b(tbd|open questions?|undecided|to be decided|decision needed)\b|미정|결정 필요",
    re.IGNORECASE,
)
MIGRATION_RE = re.compile(r"\bmigrat\w*|\bmov(?:e|es|ing)\b.+\binto\b|옮기", re.IGNORECASE)
SENTENCE_RE = re.compile(r"[^.;!?\n]+")


@dataclass
class Judgment:
    size: str | None
    tool: str
    reason: str


@dataclass
class Plan:
    judgment: Judgment | None  # None for parents, the Roadmap and closed issues.
    add: set = field(default_factory=set)
    remove: set = field(default_factory=set)
    old_tools: list = field(default_factory=list)  # Tool labels replaced by the judgment; legacy ones are not listed.


def parse_title(title):
    """Return (type, scopes) from a Conventional Commit title; type is None without a prefix."""
    match = TITLE_RE.match(title or "")
    if not match:
        return None, set()
    scopes = {s.strip().lower() for s in re.split(r"[,/ ]+", match.group(2) or "") if s.strip()}
    return match.group(1).lower(), scopes


def parse_size(body):
    match = SIZE_RE.search(body or "")
    return match.group(1) if match else None


def parse_tool(body):
    """Return (tool, reason) from a Tool line that gives a reason, else None."""
    match = TOOL_RE.search(body or "")
    if not match:
        return None
    return match.group(1).lower(), match.group(2).strip()


def section(body, name):
    """Return the text under the heading `name`, or None when there is no such heading."""
    headings = list(HEADING_RE.finditer(body or ""))
    for i, heading in enumerate(headings):
        if heading.group(1).strip().lower() == name.lower():
            end = headings[i + 1].start() if i + 1 < len(headings) else len(body)
            return body[heading.end():end]
    return None


def mentions(pattern, text):
    """Return the first match of pattern that is not negated, else None.

    A match is negated when its sentence opens with no/not/never/without ("No dates or
    secrets") or one of those words stands at most NEGATION_WORDS words before it.
    """
    for sentence in SENTENCE_RE.findall(text or ""):
        for match in pattern.finditer(sentence):
            before = re.findall(r"[\w'-]+", sentence[:match.start()])
            opens = bool(before) and NEGATION_RE.fullmatch(before[0])
            # A negation stops at a contrast word: in "no secrets, but credentials ..." the second word counts.
            # A list stays under one negation: "No dates, machine names or secrets".
            clause = CLAUSE_BREAK_RE.split(sentence[:match.start()])[-1]
            near = any(NEGATION_RE.fullmatch(word) for word in re.findall(r"[\w'-]+", clause)[-NEGATION_WORDS:])
            if CLAUSE_BREAK_RE.search(sentence[:match.start()]) and not NEGATION_RE.search(clause):
                opens = False
            if not (opens or near):
                return match.group(0)
    return None


def judge_size(title, body):
    found = SCAFFOLD_RE.search(title or "") or SCAFFOLD_RE.search(section(body, "Summary") or "")
    if found:
        return "L", f"scaffold or new subsystem ({found.group(0)})"
    size = parse_size(body)
    return (size, f"Size: {size}") if size else (None, "no Size line")


def judge(title, body, labels=()):
    body = body or ""
    kind, scopes = parse_title(title)
    # A form can set the kind by label alone (the research form adds `research`, no title prefix).
    kind = kind or ("research" if "research" in labels else None)
    size, _ = judge_size(title, body)

    override = parse_tool(body)
    if override:
        return Judgment(size, override[0], f"Tool line: {override[1]}")
    # Documentation goes to Antigravity at any size, design decision open or not.
    if kind == "docs" or "documentation" in labels:
        return Judgment(size, "agy", "documentation: Antigravity with Neon alone")
    # Deep or new work goes to the Fable-led seat, checked before wide refactors and risky scopes.
    if kind == "research":
        return Judgment(size, "claude-fable", "research work")
    if "idea" in labels:
        return Judgment(size, "claude-fable", "idea label: an idea needs design before any work")
    # A size S issue stays small whatever its wording says: these three marks keep it with Claude Code
    # (never cursor) but on the Opus-led seat.
    seat = "claude" if size == "S" else "claude-fable"
    design = sorted(scopes & DESIGN_SCOPES)
    open_design = mentions(OPEN_DESIGN_RE, body)
    if design or open_design:
        return Judgment(size, seat, f"design decision open ({', '.join(design) or open_design})")
    migration = MIGRATION_RE.search(title or "")
    migration = migration.group(0) if migration else ", ".join(sorted(scopes & MIGRATION_SCOPES))
    if migration:
        return Judgment(size, seat, f"migration ({migration})")
    sensitive = ", ".join(sorted(scopes & SENSITIVE_SCOPES)) or mentions(SENSITIVE_RE, body)
    if sensitive:
        return Judgment(size, seat, f"security, credentials or personal data ({sensitive})")
    scaffold = SCAFFOLD_RE.search(title or "") or SCAFFOLD_RE.search(section(body, "Summary") or "")
    if scaffold:
        return Judgment(size, "claude-fable", f"scaffold or new subsystem ({scaffold.group(0)})")
    rust_core = sorted(scopes & RUST_CORE_SCOPES)
    if kind == "feat" and rust_core:
        return Judgment(size, "claude-fable", f"new Rust core slice ({', '.join(rust_core)})")
    risky = sorted(scopes & CLAUDE_SCOPES)
    # Wide work on an established pattern: a refactor that is size L or spans many areas, none of them risky.
    if kind == "refactor" and (size == "L" or len(scopes) >= MANY_SCOPES) and not risky:
        return Judgment(size, "agy", "wide refactor: Antigravity Orchestrator")
    if size == "L":
        return Judgment(size, "claude-fable", "size L: big work")
    if risky:
        return Judgment(size, "claude", f"risky scope ({', '.join(risky)})")
    if size == "S":
        return Judgment(size, "cursor", "size S")
    if size is None:
        return Judgment(size, "claude", "no size given; the default tool")
    return Judgment(size, "claude", f"size {size}")


def is_parent_or_roadmap(issue):
    sub = issue.get("sub_issues_summary") or {}
    return sub.get("total", 0) > 0 or (issue.get("title") or "").strip().lower().startswith("roadmap")


def plan_issue(issue):
    labels = {label["name"] for label in issue.get("labels", [])}
    plan = Plan(judgment=None)
    plan.remove |= labels & set(RETIRED)
    if issue.get("state") == "closed":
        plan.remove |= labels & {NEEDS_ROUTING}
        return finish(plan, labels)

    kind = KIND_BY_TYPE.get(parse_title(issue.get("title"))[0] or "")
    if kind and not labels & KINDS:
        plan.add.add(kind)
    managed = set(TOOLS) | set(LEGACY_LABELS)
    if is_parent_or_roadmap(issue):
        plan.remove |= labels & managed
        return finish(plan, labels)

    judgment = judge(issue.get("title"), issue.get("body"), labels)
    plan.judgment = judgment
    if judgment.size:
        plan.add.add(SIZE_LABELS[judgment.size])
        plan.remove |= labels & (set(SIZE_LABELS.values()) - {SIZE_LABELS[judgment.size]})
    plan.add.add(judgment.tool)
    plan.remove |= labels & (managed - {judgment.tool})
    # Only a tool label that differs earns the comment; replacing a legacy label stays silent.
    current = sorted(labels & set(TOOLS))
    if current and current != [judgment.tool]:
        plan.old_tools = current
    return finish(plan, labels)


def finish(plan, labels):
    plan.add -= labels
    plan.remove &= labels
    return plan


def comment_body(old_tools, judgment):
    old = ", ".join(f"`{name}`" for name in old_tools)
    return (
        f"{MARKER}\nTool label set by the routing rules: `{judgment.tool}` (was {old}).\n"
        f"Reason: {judgment.reason}.\n\n"
        f"To choose another tool, write `Tool: <{'|'.join(TOOLS)}> — <reason>` in Context; "
        "a label changed by hand is put back on the next run. "
        "Rules: https://github.com/lina-system/.github/blob/main/scripts/issue_labels.py"
    )


def plan_comment(existing, plan, comment=True):
    """Return ('create'|'update'|None, body); existing is the marked comment or None.

    comment=False (--no-comment) plans none: in a rules migration the rule, not a person,
    moves many labels at once.
    """
    if not comment or not plan.old_tools or plan.judgment is None:
        return None, None
    body = comment_body(plan.old_tools, plan.judgment)
    if existing is None:
        return "create", body
    return ("update", body) if existing["body"] != body else (None, None)


def plan_definitions(wanted, current):
    """Return (create, update, extra) from the labels.yml entries and the repository's labels."""
    by_name = {label["name"].lower(): label for label in current}
    create, update = [], []
    for label in wanted:
        color = str(label["color"]).lower().lstrip("#")
        desc = label.get("description") or ""
        have = by_name.get(label["name"].lower())
        if have is None:
            create.append({"name": label["name"], "color": color, "description": desc})
        elif have["name"] != label["name"] or have["color"].lower() != color or (have.get("description") or "") != desc:
            update.append({"old": have["name"], "name": label["name"], "color": color, "description": desc})
    names = {label["name"].lower() for label in wanted}
    extra = sorted(label["name"] for label in current if label["name"].lower() not in names)
    return create, update, extra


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
    import yaml

    wanted = yaml.safe_load(Path(labels_file).read_text(encoding="utf-8"))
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


def run_issues(gh, repo, only, comment=True):
    if only:
        issues = [gh.request("GET", f"/repos/{repo}/issues/{only}")[0]]
    else:
        issues = gh.get_all(f"/repos/{repo}/issues?state=open&per_page=100")
    issues = [i for i in issues if "pull_request" not in i]
    rows = ["| Issue | Labels now | Labels after | Reason |", "| --- | --- | --- | --- |"]
    for issue in sorted(issues, key=lambda i: i["number"]):
        number = issue["number"]
        plan = plan_issue(issue)
        labels = {label["name"] for label in issue.get("labels", [])}
        after = (labels | plan.add) - plan.remove
        reason = plan.judgment.reason if plan.judgment else ("closed" if issue.get("state") == "closed" else "parent or Roadmap")
        mark = "" if after == labels else " (changed)"
        rows.append(f"| {repo.split('/')[1]}#{number}{mark} | {cell(labels)} | {cell(after)} | {reason} |")
        if plan.add:
            print(f"#{number} add {cell(plan.add)}")
            gh.write("POST", f"/repos/{repo}/issues/{number}/labels", {"labels": sorted(plan.add)})
        for name in sorted(plan.remove):
            print(f"#{number} remove {name}")
            gh.write("DELETE", f"/repos/{repo}/issues/{number}/labels/{quote(name)}")
        if not comment or not plan.old_tools:
            continue
        comments = gh.get_all(f"/repos/{repo}/issues/{number}/comments?per_page=100")
        existing = next((c for c in comments if MARKER in (c.get("body") or "")), None)
        action, body = plan_comment(existing, plan, comment)
        if action == "create":
            print(f"#{number} comment tool {cell(plan.old_tools)} -> {plan.judgment.tool}")
            gh.write("POST", f"/repos/{repo}/issues/{number}/comments", {"body": body})
        elif action == "update":
            print(f"#{number} update tool comment")
            gh.write("PATCH", f"/repos/{repo}/issues/comments/{existing['id']}", {"body": body})
    table = "\n".join(rows) + "\n"
    if gh.dry_run:
        print(table)
    summary(f"## Issues{' (dry run)' if gh.dry_run else ''}\n\n{table}\n")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("mode", choices=["sync", "issues"])
    parser.add_argument("--repo", default=os.environ.get("GITHUB_REPOSITORY"))
    parser.add_argument("--labels-file", default=str(LABELS_FILE))
    parser.add_argument("--issue", type=int)
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--no-comment", action="store_true",
                        help="issues mode: change labels but create or update no tool comment (rules migrations)")
    args = parser.parse_args(argv)
    if not args.repo:
        parser.error("--repo or GITHUB_REPOSITORY is required")
    gh = GitHub(os.environ.get("GITHUB_TOKEN"), args.dry_run)
    if args.mode == "sync":
        run_sync(gh, args.repo, args.labels_file)
    else:
        run_issues(gh, args.repo, args.issue, comment=not args.no_comment)


if __name__ == "__main__":
    sys.exit(main())
