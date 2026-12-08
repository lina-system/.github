"""Shared org text names no development tool, model or internal role.

Label descriptions, issue and pull request forms, the profile, the policies and the text the
label rules print are read by everyone who opens an issue in lina-system. They say what the
work is, not which tool or model does it. Codex is allowed: it is the named pull request
reviewer in POLICY.md.
"""

import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
FILES = sorted(
    p for pattern in ("*.md", "*.yml", "ISSUE_TEMPLATE/*", "profile/*.md", "scripts/*", ".github/workflows/*")
    for p in ROOT.glob(pattern) if p.is_file()
)
# Names that are no English word, in any case.
NAMES = re.compile(r"\b(claude|gemini|gpt|antigravity|agy|magpie|omo|management session)\b", re.IGNORECASE)
# Names that are also English words ("set aside", "a text cursor", "neon light"): capitalized only.
PROPER_NAMES = re.compile(r"\b(Aside|Opus|Sonnet|Haiku|Fable|Neon|Grok|Cursor)\b")


def findings(text):
    return [match.group(0) for pattern in (NAMES, PROPER_NAMES) for match in pattern.finditer(text)]


def test_the_check_reads_the_shared_files():
    names = {p.relative_to(ROOT).as_posix() for p in FILES}
    assert {"labels.yml", "PULL_REQUEST_TEMPLATE.md", "profile/README.md", "scripts/issue_labels.py"} <= names
    assert any(name.startswith("ISSUE_TEMPLATE/") for name in names)


def test_the_check_catches_a_tool_name():
    assert findings('description: "Size S goes to Claude Code"') == ["Claude"]
    assert findings("Only the management session adds it.") == ["management session"]
    assert findings("Size S goes to agy; omo-opus takes the rest") == ["agy", "omo"]
    assert findings("Ask the Aside session first.") == ["Aside"]
    assert findings('description: "Kind: a new capability (feat:)"') == []


@pytest.mark.parametrize("text", [
    "An apology that turns the matter aside",
    "The app reads it with its one cursor",
    "A neon sign, a magnum opus, a haiku and a fable",
    "Read the next row 4 of the table",
    "homonym, omouth, agyrate, legacy",
])
def test_the_check_passes_ordinary_english(text):
    assert findings(text) == []


@pytest.mark.parametrize("path", FILES, ids=lambda p: p.relative_to(ROOT).as_posix())
def test_shared_text_names_no_tool(path):
    hits = findings(path.read_text(encoding="utf-8", errors="replace"))
    assert not hits, f"{path.relative_to(ROOT)} names {sorted(set(hits))}: describe the work, not the tool"
