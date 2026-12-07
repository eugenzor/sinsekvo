"""A bundled asset keeps the bytes that were released under its version."""

import json

from sinsekvo.resources import read_resource_bytes
from tests.fixtures.bundle_rules import SKILLS, WORKFLOWS
from tests.fixtures.release import WORKERS
from tests.fixtures.released import (
    RECORD,
    as_document,
    asset_digest,
    current_assets,
    recorded_assets,
    release_problems,
)


def test_every_bundled_asset_has_the_bytes_released_under_its_version() -> None:
    assert release_problems(current_assets(), recorded_assets()) == []


def test_record_covers_the_release() -> None:
    current = current_assets()

    assert sorted(current) == sorted(
        [
            *(("skill", skill, "1") for skill in SKILLS),
            *(("command", workflow, "1") for workflow in WORKFLOWS),
            *(("agent", worker, "2") for worker in WORKERS),
        ]
    )
    assert set(current) <= set(recorded_assets())


def test_record_keeps_the_first_version_of_the_worker_templates() -> None:
    recorded = recorded_assets()

    for worker in WORKERS:
        assert recorded["agent", worker, "1"] != recorded["agent", worker, "2"]


def test_changed_byte_without_a_new_version_is_detected() -> None:
    current = current_assets()
    key = ("skill", "sinsekvo-apply", "1")
    changed = read_resource_bytes("skills/sinsekvo-apply/SKILL.md") + b" "
    altered = {**current, key: asset_digest({"SKILL.md": changed})}

    (problem,) = release_problems(altered, recorded_assets())

    assert "the content of skill `sinsekvo-apply` differs from what was released as version 1" in (
        problem
    )
    assert "raise its version in index.json" in problem


def test_new_version_needs_its_own_entry() -> None:
    current = current_assets()
    digest = current.pop(("command", "status", "1"))
    current["command", "status", "2"] = digest

    (problem,) = release_problems(current, recorded_assets())

    assert problem == f"command `status` version 2 is not recorded; add its digest {digest}"


def test_digest_depends_on_paths_and_bytes() -> None:
    one = asset_digest({"SKILL.md": b"a", "notes.md": b"b"})

    assert one == asset_digest({"notes.md": b"b", "SKILL.md": b"a"})
    assert one != asset_digest({"SKILL.md": b"ab", "notes.md": b""})
    assert one != asset_digest({"SKILL.md": b"a", "other.md": b"b"})
    assert one.startswith("sha256:")


def test_record_file_is_in_canonical_form() -> None:
    assert RECORD.read_text(encoding="utf-8") == (
        json.dumps(as_document(recorded_assets()), indent=2) + "\n"
    )
