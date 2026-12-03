"""The fingerprint of the inputs a verification judged."""

import hashlib
import subprocess
from pathlib import Path

import pytest

from sinsekvo.verification.fingerprint import (
    change_part,
    compute_fingerprint,
    differing_parts,
    source_part,
    specs_part,
)
from tests.fixtures.fake import FakeOpenSpec
from tests.fixtures.repos import add_change


def _git(repo: Path, *args: str) -> None:
    subprocess.run(
        ["git", "-c", "user.name=Test", "-c", "user.email=test@example.com", *args],
        cwd=repo,
        check=True,
        capture_output=True,
    )


@pytest.fixture
def repo(openspec_repo: Path) -> Path:
    (openspec_repo / "src").mkdir()
    (openspec_repo / "src" / "app.py").write_text("print('app')\n")
    (openspec_repo / ".gitignore").write_text("build/\nsinsekvo/.runtime/\n")
    plan = openspec_repo / "sinsekvo" / "plans" / "demo" / "plan.md"
    plan.parent.mkdir(parents=True)
    plan.write_text("- [ ] Complete\n")
    (openspec_repo / "openspec" / "specs" / "demo").mkdir()
    (openspec_repo / "openspec" / "specs" / "demo" / "spec.md").write_text("# demo\n")
    (openspec_repo / "openspec" / "specs" / "other").mkdir()
    (openspec_repo / "openspec" / "specs" / "other" / "spec.md").write_text("# other\n")
    _git(openspec_repo, "add", ".")
    _git(openspec_repo, "commit", "--quiet", "-m", "initial")
    return openspec_repo


def _source(repo: Path) -> str:
    return source_part(repo, repo / "openspec")


def _u64(number: int) -> bytes:
    return number.to_bytes(8, "big")


def test_known_answer(tmp_path: Path) -> None:
    change = tmp_path / "change"
    (change / "specs" / "demo").mkdir(parents=True)
    (change / "proposal.md").write_bytes(b"P\n")
    (change / "specs" / "demo" / "spec.md").write_bytes(b"S")
    (change / "run.sh").write_bytes(b"#!/bin/sh\n")
    (change / "run.sh").chmod(0o755)
    (change / "link").symlink_to("proposal.md")

    entries = sorted(
        [
            (b"link", b"l", b"proposal.md"),
            (b"proposal.md", b"f", b"P\n"),
            (b"run.sh", b"x", b"#!/bin/sh\n"),
            (b"specs/demo/spec.md", b"f", b"S"),
        ]
    )
    stream = b"sinsekvo fingerprint v1 change\n" + _u64(len(entries))
    for path, kind, content in entries:
        stream += _u64(len(path)) + path + kind + _u64(len(content)) + content

    assert change_part(change) == "sha256:" + hashlib.sha256(stream).hexdigest()


def test_specs_map_each_file(tmp_path: Path) -> None:
    specs = tmp_path / "specs"
    (specs / "demo").mkdir(parents=True)
    (specs / "demo" / "spec.md").write_bytes(b"D")
    (specs / "alias").symlink_to("demo")

    assert specs_part(specs) == {
        "alias": "sha256:" + hashlib.sha256(b"link:demo").hexdigest(),
        "demo/spec.md": "sha256:" + hashlib.sha256(b"D").hexdigest(),
    }


@pytest.mark.parametrize("edit", ["tracked edit", "untracked file", "deletion", "mode"])
def test_source_edits_change_the_source_part(repo: Path, edit: str) -> None:
    before = _source(repo)

    if edit == "tracked edit":
        (repo / "src" / "app.py").write_text("print('changed')\n")
    elif edit == "untracked file":
        (repo / "src" / "new.py").write_text("x = 1\n")
    elif edit == "deletion":
        (repo / "src" / "app.py").unlink()
    else:
        (repo / "src" / "app.py").chmod(0o755)

    assert _source(repo) != before


def test_ignored_runtime_and_plan_files_do_not_count(repo: Path) -> None:
    before = compute_fingerprint(repo, repo / "openspec", None)

    (repo / "build").mkdir()
    (repo / "build" / "out.bin").write_bytes(b"\0")
    runtime = repo / "sinsekvo" / ".runtime" / "demo" / "evidence"
    runtime.mkdir(parents=True)
    (runtime / "item-001-verify-1.json").write_text("{}")
    plan = repo / "sinsekvo" / "plans" / "demo" / "plan.md"
    plan.write_text("- [x] Complete\n")
    (repo / "sinsekvo" / "plans" / "demo" / "report.md").write_text("Report\n")

    assert compute_fingerprint(repo, repo / "openspec", None) == before


def test_specification_edit_changes_only_that_entry(repo: Path) -> None:
    before = compute_fingerprint(repo, repo / "openspec", None)

    (repo / "openspec" / "specs" / "demo" / "spec.md").write_text("# demo edited\n")
    after = compute_fingerprint(repo, repo / "openspec", None)

    assert after.source == before.source
    assert after.specs["other/spec.md"] == before.specs["other/spec.md"]
    assert after.specs["demo/spec.md"] != before.specs["demo/spec.md"]
    assert differing_parts(before, after) == ["specs/demo/spec.md"]


def test_changes_under_the_openspec_root_are_not_source(repo: Path) -> None:
    before = _source(repo)
    add_change(repo, "sv-demo-001-step")

    assert _source(repo) == before


def test_archive_only_move_keeps_the_change_part(repo: Path, fake_openspec: FakeOpenSpec) -> None:
    change = add_change(repo, "sv-demo-001-step", tasks_done=2, tasks_total=2)
    (change / "notes").symlink_to("proposal.md")
    before = compute_fingerprint(repo, repo / "openspec", change)
    fake_openspec.set_archive_date("2026-12-03")

    subprocess.run(
        [str(fake_openspec.executable), "archive", "sv-demo-001-step", "--yes"],
        cwd=repo,
        check=True,
        capture_output=True,
    )

    archived = repo / "openspec" / "changes" / "archive" / "2026-12-03-sv-demo-001-step"
    assert change_part(archived) == before.change
    assert not change.exists()


def test_changed_change_part(repo: Path) -> None:
    change = add_change(repo, "sv-demo-001-step")
    before = change_part(change)

    (change / "tasks.md").write_text("- [x] 1.1 Task\n")

    assert change_part(change) != before
