"""A bundled asset keeps the bytes that were released under its version."""

import json

from sinsekvo.resources import read_resource_bytes
from tests.fixtures.bundle_rules import SKILLS, WORKFLOWS
from tests.fixtures.release import AGENT_VERSIONS, SKILL_VERSIONS, WORKERS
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
            *(("skill", skill, SKILL_VERSIONS[skill]) for skill in SKILLS),
            *(("command", workflow, "1") for workflow in WORKFLOWS),
            *(("agent", worker, AGENT_VERSIONS[worker]) for worker in WORKERS),
        ]
    )
    assert set(current) <= set(recorded_assets())


def test_record_keeps_the_first_version_of_the_worker_templates() -> None:
    recorded = recorded_assets()

    for worker in WORKERS:
        assert recorded["agent", worker, "1"] != recorded["agent", worker, "2"]


# What was released as version 1 of every skill, and as the current version of every wrapper
# and worker template, before the apply and archive skills began to commit.
FIRST_RELEASE = {
    (
        "skill",
        "sinsekvo-apply",
        "1",
    ): "e0cdf2c6a0d3200b139137a28541e2a18849e75f80e0f2ac675f271d469081a4",
    (
        "skill",
        "sinsekvo-archive",
        "1",
    ): "9bb2bbdd66cf887e13c7729c2f35005728cf8c9637819b7bbebd631131db0b95",
    (
        "skill",
        "sinsekvo-explore",
        "1",
    ): "c025847ce654596b884e06cc527b18a46e726114923c29fac657829ee03f7022",
    (
        "skill",
        "sinsekvo-propose",
        "1",
    ): "a80145c82642d78d8060a27b9360d071c31659faa049371af87472a7c9b59db5",
    (
        "skill",
        "sinsekvo-status",
        "1",
    ): "82af1d5bc607c5f165d9dea48d38ede07d8d809bcddbaf70d4343987a42bd8e5",
    (
        "skill",
        "sinsekvo-verify",
        "1",
    ): "4ff45bb588089925940cf59d4f3205da009452649114f6c5d3e4b33a07c87896",
    (
        "agent",
        "sinsekvo-openspec-apply",
        "2",
    ): "c2759d671ece07e4a0e920bac431d874ab66e34d668dcb2b1166d8e3f069047c",
    (
        "agent",
        "sinsekvo-openspec-archive",
        "2",
    ): "7b9d76cfa8380070de83ee0fe7dff0868a347b25c608ffe947f7e31ba4c75b7e",
    (
        "agent",
        "sinsekvo-openspec-explore",
        "2",
    ): "4bbf84695c0c8e3519632caf06fd37c1b41ea15c81f3f556ec499775f204ce79",
    (
        "agent",
        "sinsekvo-openspec-propose",
        "2",
    ): "df28af31d19d43894e0ee57e6e0f34d7434870b586ba98d62d97c1d3e43bb49a",
    (
        "agent",
        "sinsekvo-verify",
        "2",
    ): "8bcc7189f9e7749b3d78800455b455f4ac0c708e9a55d6b9a3bc8d473ed849d5",
}


def test_recorded_digests_of_the_first_release_are_unchanged() -> None:
    recorded = recorded_assets()

    for key, digest in FIRST_RELEASE.items():
        assert recorded[key] == f"sha256:{digest}", key


# What the second release, in which the apply and archive skills began to commit, recorded.
SECOND_RELEASE = {
    ("skill", "sinsekvo-apply", "2"): (
        "73afddfae25ef4990a43bfb6ad72db83d2ea5668f7545c65d45e5207631e2d91"
    ),
    ("skill", "sinsekvo-archive", "2"): (
        "429c9ccdd18e602c33c97e8a0f9647641a24522d5a5061b46451fab66d13b440"
    ),
}


def test_recorded_digests_of_the_second_release_are_unchanged() -> None:
    recorded = recorded_assets()

    for key, digest in SECOND_RELEASE.items():
        assert recorded[key] == f"sha256:{digest}", key


def test_every_raised_version_has_new_bytes_and_the_rest_keep_theirs() -> None:
    """A version is raised only for changed bytes; the wrappers and three workers keep theirs."""
    current = current_assets()
    recorded = recorded_assets()

    for (kind, name, version), digest in current.items():
        previous = str(int(version) - 1)
        if (kind, name, previous) in recorded:
            assert recorded[kind, name, previous] != digest, (kind, name, version)
    unchanged = [key for key in FIRST_RELEASE if key in current]
    assert sorted(name for _, name, _ in unchanged) == [
        "sinsekvo-openspec-archive",
        "sinsekvo-openspec-explore",
        "sinsekvo-verify",
    ]
    for key in unchanged:
        assert current[key] == f"sha256:{FIRST_RELEASE[key]}", key


def test_changed_byte_without_a_new_version_is_detected() -> None:
    current = current_assets()
    key = ("skill", "sinsekvo-apply", SKILL_VERSIONS["sinsekvo-apply"])
    changed = read_resource_bytes("skills/sinsekvo-apply/SKILL.md") + b" "
    altered = {**current, key: asset_digest({"SKILL.md": changed})}

    (problem,) = release_problems(altered, recorded_assets())

    version = SKILL_VERSIONS["sinsekvo-apply"]
    assert (
        f"the content of skill `sinsekvo-apply` differs from what was released as version {version}"
        in problem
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
