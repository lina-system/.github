import sys
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import issue_labels as il

WANTED = yaml.safe_load((ROOT / "labels.yml").read_text(encoding="utf-8"))
RETIRED = {label["name"] for label in WANTED if label.get("retired")}
GONE = sorted(RETIRED)[0]


def issue(title, body="", labels=(), state="open"):
    return {"number": 1, "title": title, "body": body, "state": state, "labels": [{"name": n} for n in labels]}


def after(item):
    plan = il.plan_issue(item, RETIRED)
    return ({label["name"] for label in item["labels"]} | plan.add) - plan.remove


@pytest.mark.parametrize("title, labels, want", [
    ("fix(talk): a stop ends the turn", (), {"bug"}),
    ("feat(engine): one frame", (), {"enhancement"}),
    ("ci: shorter path", (), {"maintenance"}),
    ("A test fails now and then", (), set()),
    ("fix(talk): a stop ends the turn", ("maintenance",), {"maintenance"}),
])
def test_kind_comes_from_the_title_only_when_missing(title, labels, want):
    assert after(issue(title, labels=labels)) == want


@pytest.mark.parametrize("body, labels, want", [
    ("- Size: S", (), {"size/S"}),
    ("- Size: S", ("size/M",), {"size/S"}),
    ("- Depends on: none", ("size/M",), {"size/M"}),
    ("- Size:", ("size/L",), {"size/L"}),
    ("", (), set()),
])
def test_size_follows_the_line_and_stays_as_set_without_one(body, labels, want):
    assert after(issue("An issue", body, labels)) == want


def test_a_retired_label_leaves_an_open_issue_and_stays_on_a_closed_one():
    assert after(issue("fix: x", labels=(GONE, "bug", "size/S"))) == {"bug", "size/S"}
    assert after(issue("fix: x", labels=(GONE, "bug"), state="closed")) == {GONE, "bug"}


def test_no_rule_adds_a_retired_label():
    for title in ("docs: x", "feat(core): x", "refactor(a,b,c): x", "research: x", "An idea"):
        for body in ("", "- Size: S", "- Size: L", "security and a migration, design TBD"):
            assert not il.plan_issue(issue(title, body), RETIRED).add & RETIRED


def test_sync_corrects_a_retired_label_and_never_creates_one():
    current = [{"name": GONE, "color": "123456", "description": "old words"}]
    create, update, _ = il.plan_definitions(WANTED, current)
    assert [u["name"] for u in update] == [GONE]
    assert not {c["name"] for c in create} & RETIRED
    assert {c["name"] for c in create} >= set(il.SIZE_LABELS.values()) | il.KINDS


def test_labels_the_rules_add_are_defined_and_not_retired():
    live = {label["name"] for label in WANTED} - RETIRED
    assert set(il.SIZE_LABELS.values()) | il.KINDS <= live
    assert all(len(label.get("description") or "") <= 100 for label in WANTED)


def test_a_run_writes_labels_and_no_comment(monkeypatch):
    calls = []

    class Fake:
        dry_run = False

        def request(self, method, path, data=None):
            return issue("fix: x", "- Size: S", (GONE,)), None

        def write(self, method, path, data=None):
            calls.append((method, path.split("/issues/1/")[1].split("/")[0]))

    il.run_issues(Fake(), "o/r", 1, ROOT / "labels.yml")
    assert calls == [("POST", "labels"), ("DELETE", "labels")]
