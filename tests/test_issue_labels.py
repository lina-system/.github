import sys
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import issue_labels as il

DONE = "## Done when\n\n- [ ] The checked behaviour.\n"


def body(context, done=DONE, summary="A change."):
    return f"## Summary\n\n{summary}\n\n{done}\n## Context\n\n{context}\n"


def issue(title, text, labels=(), state="open", sub=0):
    return {
        "number": 1,
        "title": title,
        "body": text,
        "state": state,
        "labels": [{"name": name} for name in labels],
        "sub_issues_summary": {"total": sub},
    }


JUDGE_CASES = [
    # (case, title, body, size, tool)
    ("lina#80 docs(design)", "docs(design): carry the Hermes operating patterns into the fork",
     body("- Depends on: none\n- Size: M",
          done="## Done when\n\n- [ ] The note exists.\n- [ ] No dates, machine names or secrets; the grep is in the PR.\n"),
     "M", "agy"),
    ("lina#79 fix S", "fix(update): stop update from offering the official Hermes repository as upstream",
     body("- Depends on: none\n- Size: S"), "S", "cursor"),
    ("lina#78 fix S", "fix(lina_helper): keep endpoint-based driver resolution during recovery",
     body("- Depends on: none\n- Size: S"), "S", "cursor"),
    ("lina#77 fix S", "fix(workspace): load Desk instructions for nested task workspaces",
     body("- Depends on: none\n- Size: S"), "S", "cursor"),
    ("lina-app#2 scaffold", "chore(repo): scaffold the web client with alpha versioning, CI and the generated API client",
     body("- Depends on: none. Size: M (a few days)."), "L", "claude"),
    ("lina#61 ci(merge) M", "ci(merge): enforce the delivery procedure with required checks and write it down",
     body("- Part of #26. Depends on: none. Size: M."), "M", "claude"),
    ("lina#9 build(deps) S", "build(deps): drop the extras of deleted features",
     body("- Part of #4. Depends on: #8. Size: S (about a day).",
          done="## Done when\n\n- `pyproject.toml` and `uv.lock` are trimmed, and the installed size is recorded.\n"),
     "S", "cursor"),
    ("research prefix", "research(os): pick the base image", body("- Size: S"), "S", "claude"),
    ("measurement in body no longer decides", "test(memory): x",
     body("- Size: S", summary="Measure the cache hit rate."), "S", "cursor"),
    ("size L", "feat(memory): x", body("- Size: L (a week or more)."), "L", "claude"),
    ("risky scope at S", "feat(install): x", body("- Size: S"), "S", "claude"),
    ("risky scope in a list", "fix(api, auth): x", body("- Size: S"), "S", "claude"),
    ("credentials in body", "fix(home): x", body("- Size: S", summary="Move the API keys into the keychain."), "S", "claude"),
    ("negated secrets is not risky", "fix(home): x", body("- Size: S", summary="Logs carry no secrets."), "S", "cursor"),
    ("a negated list stays negated", "fix(home): x",
     body("- Size: S", summary="No dates, machine names or secrets in the output."), "S", "cursor"),
    ("a later keyword after a negated one still counts", "fix(home): x",
     body("- Size: S", summary="Logs contain no secrets, but credentials must be rotated."), "S", "claude"),
    ("far negation still counts as risky (lina#59)", "fix(memory): x",
     body("- Size: S", summary="The wizard does not catch this error, so setup aborts before credentials are set."),
     "S", "claude"),
    ("work devices go by size (lina#37)", "chore(work): x",
     body("- Size: M", summary="Every work device is listed, and a real task completes on each."), "M", "claude"),
    ("no Done when goes by size", "fix(home): x", "## Summary\n\nA change.\n\n## Context\n\n- Size: S\n", "S", "cursor"),
    ("empty Done when goes by size", "fix(home): x", body("- Size: S", done="## Done when\n\n- [ ]\n"), "S", "cursor"),
    ("open question", "feat(home): x", body("- Size: M", summary="Open question: which card order."), "M", "claude"),
    ("docs only", "docs(readme): fix the install steps", body("- Size: S"), "S", "agy"),
    ("M code", "feat(home): x", body("- Size: M (a few days)."), "M", "claude"),
    ("S code", "feat(home): x", body("- Size: S"), "S", "cursor"),
    ("unsized feat goes to claude", "feat(home): x", body("- Depends on: none"), None, "claude"),
    ("empty Size and Tool fields go to claude", "feat(home): x", body("- Size:\n- Tool:"), None, "claude"),
]


@pytest.mark.parametrize(("case", "title", "text", "size", "tool"), JUDGE_CASES, ids=[c[0] for c in JUDGE_CASES])
def test_judge(case, title, text, size, tool):
    judgment = il.judge(title, text)
    assert (judgment.size, judgment.tool) == (size, tool), judgment.reason


def test_no_size_goes_to_the_default_tool():
    judgment = il.judge("feat(home): x", body("- Depends on: none"))
    assert (judgment.tool, judgment.reason) == ("claude", "no size given; the default tool")


def test_unsized_idea_goes_to_claude():
    judgment = il.judge("feat(home): x", body("- Depends on: none"), {"idea"})
    assert (judgment.size, judgment.tool) == (None, "claude")
    assert judgment.reason == "idea label: an idea needs design before any work"


def test_size_s_with_measurement_goes_to_cursor():
    judgment = il.judge("feat(home): x", body("- Size: S", summary="Measure the startup time on a real device."))
    assert (judgment.tool, judgment.reason) == ("cursor", "size S")


def test_size_m_fix_with_reproduction_goes_to_claude_by_size():
    judgment = il.judge("fix(home): x", body("- Size: M", summary="It failed in 3 of 62 runs; flaky on CI."))
    assert (judgment.tool, judgment.reason) == ("claude", "size M")


# One row per rule, in rule order, then the real issues the claude rules were first decided on (2026-11-02).
# Since 2026-12-01 Claude Code is the default; documents and wide refactors go to agy, size S to cursor;
# measurement, a missing Done when and a reproduction no longer decide the tool.
RULE_CASES = [
    # (case, title, body, size, tool)
    ("Tool line claude beats size S", "fix(home): x", body("- Size: S\n- Tool: claude — the owner reads the result"),
     "S", "claude"),
    ("Tool line cursor beats a claude scope", "fix(store): x", body("- Size: M\n- Tool: cursor — one file in practice"),
     "M", "cursor"),
    ("Tool line agy with a hyphen reason", "feat(store): x", body("- Size: S\n- Tool: agy - schema is already decided"),
     "S", "agy"),
    ("Tool line is case-insensitive", "fix(home): x", body("- Size: S\n- tool: Claude: needs the phone build"),
     "S", "claude"),
    ("Tool line without a reason is ignored", "fix(home): x", body("- Size: S\n- Tool: agy"), "S", "cursor"),
    ("Tool line with a longer name is ignored", "feat(home): x", body("- Size: M\n- Tool: cursor-agent - y"),
     "M", "claude"),
    ("legacy Runner line is ignored", "fix(home): x", body("- Size: S\n- Runner: omo-opus — needs a person"),
     "S", "cursor"),
    ("claude: research", "research(store): x", body("- Size: M"), "M", "claude"),
    ("measurement at M goes by size", "fix(home): x", body("- Size: M", summary="Benchmark the writes."), "M", "claude"),
    ("no Done when at S goes by size", "feat(home): x", "## Summary\n\nA change.\n\n## Context\n\n- Size: S\n",
     "S", "cursor"),
    ("claude: open design", "feat(home): x", body("- Size: S", summary="The schema is TBD."), "S", "claude"),
    ("claude: design scope", "feat(architecture): x", body("- Size: S"), "S", "claude"),
    ("claude: config scope", "fix(config): x", body("- Size: S"), "S", "claude"),
    ("claude: models scope", "feat(models): x", body("- Size: S"), "S", "claude"),
    ("claude: store scope", "feat(store): x", body("- Size: S"), "S", "claude"),
    ("claude: ci scope", "ci(release, ci): x", body("- Size: S"), "S", "claude"),
    ("claude: turn-host scope", "feat(turn-host): x", body("- Size: S"), "S", "claude"),
    ("claude: rust scope", "fix(rust): x", body("- Size: S"), "S", "claude"),
    ("claude: core scope", "feat(core): x", body("- Size: S"), "S", "claude"),
    ("claude: migrate scope", "chore(migrate): x", body("- Size: M"), "M", "claude"),
    ("claude: migration in the title", "refactor(memory): migrate the notes table", body("- Size: S"), "S", "claude"),
    ("fix with a flaky test at S is cursor", "fix(test): x", body("- Size: S", summary="The test is flaky on CI."),
     "S", "cursor"),
    ("fix with no reproduction at S is cursor", "fix(test): x", body("- Size: S", summary="It is not flaky."),
     "S", "cursor"),
    ("claude: fix at M in one area", "fix(home): x", body("- Size: M"), "M", "claude"),
    ("claude: security", "feat(home): x", body("- Size: M", summary="Store the API keys safely."), "M", "claude"),
    ("agy: docs only at S", "docs(readme): x", body("- Size: S"), "S", "agy"),
    ("agy: docs at L", "docs(guide): x", body("- Size: L"), "L", "agy"),
    ("agy: docs with a design scope", "docs(design): x", body("- Size: S"), "S", "agy"),
    ("agy: docs with an open design decision", "docs(guide): x", body("- Size: M", summary="The layout is TBD."),
     "M", "agy"),
    ("agy: docs in a claude scope", "docs(rust): x", body("- Size: S"), "S", "agy"),
    ("agy: docs only at M", "docs(guide): x", body("- Size: M"), "M", "agy"),
    ("agy: docs only with no size", "docs(guide): x", body("- Depends on: none"), None, "agy"),
    ("claude: feat at L", "feat(home): x", body("- Size: L"), "L", "claude"),
    ("claude: perf at L in one area", "perf(memory): x", body("- Size: L"), "L", "claude"),
    ("claude: other work at L", "chore(repo): x", body("- Size: L"), "L", "claude"),
    ("claude: scaffold", "chore(app): scaffold the client", body("- Size: S"), "L", "claude"),
    ("claude: no size", "fix(home): x", body("- Depends on: none"), None, "claude"),
    ("claude: unsized rust scope", "feat(rust): x", body("- Depends on: none"), None, "claude"),
    ("cursor: feat in three areas at S", "feat(home, api, ui): x", body("- Size: S"), "S", "cursor"),
    ("agy: refactor at L", "refactor(worker): x", body("- Size: L"), "L", "agy"),
    ("agy: refactor in three areas at S", "refactor(home, api, ui): x", body("- Size: S"), "S", "agy"),
    ("agy: refactor in three areas at M", "refactor(home, api, ui): x", body("- Size: M"), "M", "agy"),
    ("agy: refactor in three areas with no size", "refactor(home, api, ui): x", body("- Depends on: none"),
     None, "agy"),
    ("claude: refactor at M", "refactor(worker): x", body("- Size: M"), "M", "claude"),
    ("claude: refactor in two areas at M", "refactor(home, api): x", body("- Size: M"), "M", "claude"),
    ("claude: refactor with no size", "refactor(worker): x", body("- Depends on: none"), None, "claude"),
    ("cursor: refactor at S", "refactor(worker): x", body("- Size: S"), "S", "cursor"),
    ("claude beats wide refactor: turn-host at L", "refactor(turn-host): x", body("- Size: L"), "L", "claude"),
    ("claude beats wide refactor: rust in three areas", "refactor(rust, home, api): x", body("- Size: M"),
     "M", "claude"),
    ("claude beats wide refactor: migration at L", "refactor(memory): migrate the notes table", body("- Size: L"),
     "L", "claude"),
    ("claude beats wide refactor: security at L", "refactor(home): x",
     body("- Size: L", summary="Store the API keys safely."), "L", "claude"),
    ("claude: turn-host feat at L", "feat(turn-host): x", body("- Size: L"), "L", "claude"),
    ("claude: fix at M in two areas", "fix(home, api): x", body("- Size: M"), "M", "claude"),
    ("claude: feat at M", "feat(home): x", body("- Size: M"), "M", "claude"),
    ("cursor: chore at S", "chore(repo): x", body("- Size: S"), "S", "cursor"),
    ("lina#12 store", "feat(store): keep each message once in memory.messages and have the core read and write it",
     body("- Part of #3. Depends on: #11, #8. Size: L (a week or more).",
          summary="Agent turns move from each agent's SQLite file to `memory.messages`, the one copy every engine reads.",
          done="## Done when\n\n- Each agent's `state.db` keeps only operational state.\n- The state tests pass on the new store.\n"),
     "L", "claude"),
    ("lina#36 work ledger move", "feat(work): move the work ledger into lina work and add lina work run",
     body("- Part of #26. Depends on: #30, #35. Size: L (a week or more).",
          summary="The work record moves into the core as it is, and handing work to a coding tool becomes `lina work run`.",
          done="## Done when\n\n- `lina work json` matches today's output on a copied ledger.\n"),
     "L", "claude"),
    ("lina#35 worker design", "feat(worker): add lina worker with pluggable coding tools",
     body("- Part of #26. Depends on: #34. Size: L (a week or more).",
          summary="Coding agents plug in through a small contract.",
          done="## Done when\n\n- `lina worker` runs as `ai.lina.worker` (`lina-worker` on Linux) on each work device.\n"),
     "L", "claude"),
    ("lina#67 skills trim", "chore(skills): trim the bundled skills to what the agents use and keep the self-improvement loop",
     body("- Size: M", summary="Cut the bundled `skills/` down to what the owner's eight agents use.\n\n"
          "### Self-improvement in use today (measured on the owner's agents, 2026-11-02)"),
     "M", "claude"),
    ("lina#95 flaky test fix", "fix(test): stop the compound background spawn test capturing another thread's Popen",
     body("Size: S",
          summary="The test failed `assert 2 == 1`. It failed in 3 of 62 lina CI runs today.",
          done="## Done when\n\n- [ ] The cause is found and fixed, with no retry, flaky marker or longer timeout\n"),
     "S", "cursor"),
    ("lina#27 inventory", "chore(inventory): take a read-only inventory of today's setup and a manifest of the frozen sources",
     body("- Part of #26. Depends on: none. Size: S (about a day).",
          summary="Before anything moves, record what runs today and freeze checksums of the sources LINA starts from.",
          done="## Done when\n\n- Checksums of every untouched source are written to a manifest.\n"),
     "S", "cursor"),
]


@pytest.mark.parametrize(("case", "title", "text", "size", "tool"), RULE_CASES, ids=[c[0] for c in RULE_CASES])
def test_judge_rules(case, title, text, size, tool):
    judgment = il.judge(title, text)
    assert (judgment.size, judgment.tool) == (size, tool), judgment.reason


LABEL_CASES = [
    # (case, issue, add, remove, old_tools)
    ("differing tool label is replaced",
     issue("fix(update): x", body("- Size: S"), labels=["bug", "agy", "size/S", "ready"]),
     {"cursor"}, {"agy", "ready"}, ["agy"]),
    ("fresh issue gets labels without a comment",
     issue("fix(update): x", body("- Size: S")), {"bug", "size/S", "cursor"}, set(), []),
    ("size label follows the judgment",
     issue("chore(repo): scaffold the app", body("- Size: M"), labels=["maintenance", "size/M", "cursor"]),
     {"size/L", "claude"}, {"size/M", "cursor"}, ["cursor"]),
    ("legacy label is replaced without a comment",
     issue("fix(update): x", body("- Size: S"), labels=["bug", "size/S", "dsh"]),
     {"cursor"}, {"dsh"}, []),
    ("every legacy label leaves an open issue without a comment",
     issue("feat(home): x", body("- Size: M"),
           labels=["enhancement", "size/M", "dsh", "grok-cursor", "omo-opus", "omo-astra", "omo", "needs-routing"]),
     {"claude"}, {"dsh", "grok-cursor", "omo-opus", "omo-astra", "omo", "needs-routing"}, []),
    ("legacy and a differing tool label: the comment names only the tool label",
     issue("fix(update): x", body("- Size: S"), labels=["bug", "size/S", "grok-cursor", "claude"]),
     {"cursor"}, {"grok-cursor", "claude"}, ["claude"]),
    ("legacy and the matching tool label: no comment",
     issue("fix(update): x", body("- Size: S"), labels=["bug", "size/S", "omo-opus", "cursor"]),
     set(), {"omo-opus"}, []),
    ("no size goes to claude and clears needs-routing",
     issue("feat(home): x", body("- Depends on: none"), labels=["enhancement", "needs-routing"]),
     {"claude"}, {"needs-routing"}, []),
    ("agy on a size L feat is replaced by claude with a comment",
     issue("feat(home): x", body("- Size: L"), labels=["enhancement", "size/L", "agy"]),
     {"claude"}, {"agy"}, ["agy"]),
    ("Tool line overrides a hand-set label with a comment",
     issue("fix(update): x", body("- Size: S\n- Tool: agy — the owner wants it"), labels=["bug", "size/S", "cursor"]),
     {"agy"}, {"cursor"}, ["cursor"]),
    ("matching labels change nothing",
     issue("fix(update): x", body("- Size: S"), labels=["bug", "size/S", "cursor"]), set(), set(), []),
    ("parent keeps no tool or legacy label",
     issue("chore(parity): x", body("- Size: M"), labels=["maintenance", "agy", "omo", "blocked"], sub=18),
     set(), {"agy", "omo", "blocked"}, []),
    ("Roadmap is left alone", issue("Roadmap", "Order of work.", labels=[]), set(), set(), []),
    ("closed issue keeps legacy and tool labels, drops retired and needs-routing",
     issue("fix(update): x", body("- Size: M"),
           labels=["dsh", "omo-opus", "omo", "grok-cursor", "agy", "ready", "needs-routing"], state="closed"),
     set(), {"ready", "needs-routing"}, []),
    ("existing kind wins",
     issue("fix(update): x", body("- Size: S"), labels=["enhancement", "size/S", "cursor"]), set(), set(), []),
]


@pytest.mark.parametrize(("case", "item", "add", "remove", "old"), LABEL_CASES, ids=[c[0] for c in LABEL_CASES])
def test_plan_issue(case, item, add, remove, old):
    plan = il.plan_issue(item)
    assert (plan.add, plan.remove, plan.old_tools) == (add, remove, old)


def test_one_comment_is_created_then_edited():
    plan = il.plan_issue(issue("fix(update): x", body("- Size: S"), labels=["agy"]))
    action, text = il.plan_comment(None, plan)
    assert action == "create"
    assert il.MARKER in text and "Tool label" in text and "`cursor`" in text and "(was `agy`)" in text
    assert "Tool: <claude|agy|cursor> — <reason>" in text
    assert il.plan_comment({"id": 7, "body": text}, plan) == (None, None)
    later = il.plan_issue(issue("fix(update): x", body("- Size: M"), labels=["cursor"]))
    assert il.plan_comment({"id": 7, "body": text}, later)[0] == "update"
    unchanged = il.plan_issue(issue("fix(update): x", body("- Size: S"), labels=["cursor"]))
    assert il.plan_comment({"id": 7, "body": text}, unchanged) == (None, None)


@pytest.mark.parametrize("legacy", il.LEGACY_LABELS)
def test_replacing_a_legacy_label_never_comments(legacy):
    plan = il.plan_issue(issue("fix(update): x", body("- Size: S"), labels=["bug", "size/S", legacy]))
    assert legacy in plan.remove and "cursor" in plan.add
    assert il.plan_comment(None, plan) == (None, None)
    # Not even an edit of a marked comment left from an earlier run.
    assert il.plan_comment({"id": 7, "body": f"{il.MARKER}\nold"}, plan) == (None, None)


def test_labels_file_matches_the_script():
    labels = {label["name"]: label for label in yaml.safe_load((ROOT / "labels.yml").read_text(encoding="utf-8"))}
    assert set(il.TOOLS) | set(il.LEGACY_LABELS) | set(il.SIZE_LABELS.values()) | il.KINDS <= set(labels)
    assert not set(labels) & set(il.RETIRED)
    assert not set(il.TOOLS) & set(il.LEGACY_LABELS)
    for name in il.TOOLS:
        assert labels[name]["description"].startswith("Tool: ")
    for name in il.LEGACY_LABELS:
        assert labels[name]["description"] == "Retired 2026-12-01: replaced by the tool labels claude, agy, cursor"
    colors = [str(label["color"]).lower() for label in labels.values() if label["name"] not in ("follow-up", "ui")]
    assert len(colors) == len(set(colors))


def test_definitions_create_update_and_keep_extra():
    wanted = [{"name": "cursor", "color": "006b75", "description": "a"},
              {"name": "agy", "color": "fbca04", "description": "b"},
              {"name": "Bug", "color": "d73a4a", "description": "c"}]
    current = [{"name": "agy", "color": "FBCA04", "description": "b"},
               {"name": "bug", "color": "d73a4a", "description": "old"},
               {"name": "ready", "color": "0e8a16", "description": ""}]
    create, update, extra = il.plan_definitions(wanted, current)
    assert [c["name"] for c in create] == ["cursor"]
    assert [(u["old"], u["name"]) for u in update] == [("bug", "Bug")]
    assert extra == ["ready"]


def test_research_label_without_title_prefix_goes_to_claude():
    text = body("- Size: S")
    assert il.judge("Compare two parsers", text).tool == "cursor"
    assert il.judge("Compare two parsers", text, {"research"}).tool == "claude"
    plan = il.plan_issue(issue("Compare two parsers", text, labels=("research",)))
    assert "claude" in plan.add and "cursor" not in plan.add


def test_label_descriptions_fit_github():
    """GitHub refuses a label description over 100 characters, which would fail the whole definitions sync."""
    import yaml

    labels = yaml.safe_load((Path(__file__).resolve().parent.parent / "labels.yml").read_text())
    labels = labels if isinstance(labels, list) else labels["labels"]
    assert [label["name"] for label in labels if len(label.get("description") or "") > 100] == []


def test_label_routing():
    """The documentation label routes like a docs title; the ui label no longer decides the tool."""
    assert il.judge("Write the install guide", body("- Size: L"), {"documentation"}).tool == "agy"
    judgment = il.judge("feat(home): x", body("- Size: M"), {"ui"})
    assert (judgment.tool, judgment.reason) == ("claude", "size M")
    assert il.judge("feat(home): x", body("- Size: S"), {"ui"}).tool == "cursor"
    assert il.judge("feat(rust): x", body("- Size: M"), {"ui"}).tool == "claude"


def test_reasons_name_the_route():
    assert il.judge("docs(guide): x", body("- Size: L")).reason == "documentation: Antigravity with Neon alone"
    assert il.judge("refactor(worker): x", body("- Size: L")).reason == "wide refactor: Antigravity Orchestrator"
    assert il.judge("refactor(turn-host): x", body("- Size: L")).reason == "risky scope (turn-host)"
    assert il.judge("feat(home): x", body("- Size: L")).reason == "size L"
    assert il.judge("feat(home): x", body("- Size: M")).reason == "size M"
    assert il.judge("feat(home): x", body("- Size: S")).reason == "size S"
    assert il.judge("feat(home): x", body("- Depends on: none")).reason == "no size given; the default tool"


def test_tool_line_sends_pattern_work_to_agy():
    """Aside hands wide, pattern-following work to agy by hand; no rule can see the pattern."""
    judgment = il.judge("feat(home): x", body("- Size: M\n- Tool: agy — follows the pattern in X"))
    assert (judgment.size, judgment.tool, judgment.reason) == ("M", "agy", "Tool line: follows the pattern in X")


TOOL_LINE_WINS = [
    ("docs at L", "docs(guide): x", "- Size: L", ()),
    ("docs with an open design decision", "docs(guide): x", "- Size: M\n- Note: TBD", ()),
    ("feat at L", "feat(home): x", "- Size: L", ()),
    ("turn-host at L", "feat(turn-host): x", "- Size: L", ()),
    ("ui label at M", "feat(home): x", "- Size: M", ("ui",)),
    ("size S", "fix(home): x", "- Size: S", ()),
]


@pytest.mark.parametrize(("case", "title", "context", "labels"), TOOL_LINE_WINS, ids=[c[0] for c in TOOL_LINE_WINS])
def test_tool_line_claude_wins(case, title, context, labels):
    judgment = il.judge(title, body(f"{context}\n- Tool: claude — the owner reads the result"), set(labels))
    assert (judgment.tool, judgment.reason) == ("claude", "Tool line: the owner reads the result")
