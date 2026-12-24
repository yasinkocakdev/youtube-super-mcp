"""Supply chain rules for the GitHub Actions workflows."""

import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
WORKFLOWS = sorted((ROOT / ".github" / "workflows").glob("*.yml"))
PINNED = re.compile(r"^[\w.-]+/[\w./-]+@[0-9a-f]{40} # v\d+\.\d+\.\d+$")


def _uses(path: Path) -> list[str]:
    lines = path.read_text(encoding="utf-8").splitlines()
    return [m[1].strip() for line in lines if (m := re.match(r"\s*(?:- )?uses:\s*(.+)$", line))]


def test_workflows_are_found():
    assert {"ci.yml", "codeql.yml", "release.yml"} <= {p.name for p in WORKFLOWS}


@pytest.mark.parametrize("path", WORKFLOWS, ids=lambda p: p.name)
def test_every_action_is_pinned_to_a_commit(path):
    # A tag or branch can be moved to other code; a commit SHA cannot. Dependabot updates both
    # the SHA and the version comment.
    uses = _uses(path)
    assert uses
    assert [u for u in uses if not PINNED.match(u)] == []


def test_each_action_has_one_version_everywhere():
    versions: dict[str, set[str]] = {}
    for path in WORKFLOWS:
        for use in _uses(path):
            name, _, rest = use.partition("@")
            versions.setdefault(name, set()).add(rest)
    assert {n: v for n, v in versions.items() if len(v) > 1} == {}


@pytest.mark.parametrize("path", WORKFLOWS, ids=lambda p: p.name)
def test_checkout_does_not_keep_the_token(path):
    text = path.read_text(encoding="utf-8")
    assert text.count("persist-credentials: false") == text.count("actions/checkout@")


def test_release_builds_without_cache_and_only_from_main():
    text = (ROOT / ".github" / "workflows" / "release.yml").read_text(encoding="utf-8")
    assert "enable-cache: false" in text
    assert "fetch-depth: 0" in text  # the check below needs origin/main
    assert "git merge-base --is-ancestor" in text
    assert text.index("git merge-base --is-ancestor") < text.index("uv build")
