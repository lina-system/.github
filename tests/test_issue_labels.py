import sys
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import issue_labels as il

WANTED = yaml.safe_load((ROOT / "labels.yml").read_text(encoding="utf-8"))


def issue(title, body="", labels=(), state="open"):
    return {"number": 1, "title": title, "body": body, "state": state, "labels": [{"name": n} for n in labels]}


def after(item):
    plan = il.plan_issue(item)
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


def test_a_closed_issue_is_left_as_it_is():
    assert after(issue("fix: x", "- Size: S", ("size/M",), state="closed")) == {"size/M"}


def test_labels_the_rules_add_are_defined():
    defined = {label["name"] for label in WANTED}
    assert set(il.SIZE_LABELS.values()) | il.KINDS <= defined
    assert all(len(label.get("description") or "") <= 100 for label in WANTED)


def test_a_run_writes_labels_and_no_comment(monkeypatch):
    calls = []

    class Fake:
        dry_run = False

        def request(self, method, path, data=None):
            return issue("fix: x", "- Size: S", ("size/M",)), None

        def write(self, method, path, data=None):
            calls.append((method, path.split("/issues/1/")[1].split("/")[0]))

    il.run_issues(Fake(), "o/r", 1)
    assert calls == [("POST", "labels"), ("DELETE", "labels")]
