"""The ``sinsekvo plan validate`` command."""

from pathlib import Path

import pytest

from sinsekvo.plans import diagnostics as codes
from tests.fixtures.cli import CliResult, run_cli
from tests.fixtures.fake import FakeOpenSpec
from tests.fixtures.plan_corpus import INVALID, invalid_plan, valid_plan
from tests.fixtures.plans import (
    EXAMPLE_PLAN_ID,
    ROOT_PLAN_ID,
    ItemSpec,
    chained_items,
    render_plan,
    root_plan,
    section_8_1_example,
    write_plan,
)
from tests.fixtures.repos import add_archive, add_change, snapshot_tree

EXAMPLE_PATH = "sinsekvo/plans/organization-permissions/plan.md"
DEMO_PATH = "sinsekvo/plans/demo/plan.md"

INVALID_CLASSES = {
    "missing completion marker": "completion-missing.md",
    "duplicate completion marker": "completion-duplicate.md",
    "unsupported completion marker": "completion-uppercase.md",
    "missing plan section": "section-missing-criteria.md",
    "duplicate plan section": "section-duplicate-goal.md",
    "missing item section": "item-section-missing-prompt.md",
    "duplicate item section": "item-section-duplicate.md",
    "missing metadata field": "metadata-missing-revision.md",
    "duplicate metadata field": "metadata-duplicate.md",
    "missing item field": "field-missing-depends.md",
    "duplicate item field": "field-duplicate.md",
    "unsupported schema version": "schema-version-3.md",
    "duplicate item ID": "item-id-duplicate.md",
    "duplicate change ID": "change-id-duplicate.md",
    "unknown dependency": "dependency-unknown.md",
    "forward dependency": "dependency-forward.md",
    "cyclic dependency": "dependency-cycle-three.md",
    "self dependency": "dependency-self.md",
    "empty plan criteria": "criteria-empty.md",
    "empty item criteria": "item-criteria-empty.md",
    "empty prompt fence": "prompt-empty.md",
    "malformed prompt fence": "prompt-fence-tilde.md",
    "unclosed prompt fence": "prompt-unclosed.md",
    "missing prompt fence": "prompt-missing.md",
    "plan ID differs from directory": "plan-id-mismatch.md",
}


def _validate(
    repo: Path, plan_id: str, *flags: str, env: dict[str, str] | None = None
) -> CliResult:
    return run_cli("plan", "validate", plan_id, *flags, cwd=repo, env=env)


def _found(result: CliResult) -> list[tuple[str, int | None]]:
    return [(item["code"], item["line"]) for item in result.json()["diagnostics"]]


# Valid plans


def test_section_8_1_example_as_text(openspec_repo: Path) -> None:
    write_plan(openspec_repo, EXAMPLE_PLAN_ID, section_8_1_example())

    result = _validate(openspec_repo, EXAMPLE_PLAN_ID)

    assert result.returncode == 0
    assert result.stderr == ""
    lines = result.stdout.splitlines()
    assert lines[:6] == [
        "Plan organization-permissions: valid",
        "  Title:    Organization-based permissions",
        "  Revision: 1",
        "  Items:    2 (1 checked)",
        "    [x] 001 \N{EM DASH} Organization data model "
        "(sv-organization-permissions-001-org-model; depends on: none)",
        "    [ ] 002 \N{EM DASH} Membership and authorization "
        "(sv-organization-permissions-002-memberships; depends on: 001)",
    ]
    assert lines[6].startswith("  Digest:   sha256:")
    assert lines[6].endswith(" (sha256, version 1; inputs: plan.md)")
    assert len(lines) == 7


def test_section_8_1_example_as_json(openspec_repo: Path) -> None:
    write_plan(openspec_repo, EXAMPLE_PLAN_ID, section_8_1_example())

    result = _validate(openspec_repo, EXAMPLE_PLAN_ID, "--json")
    document = result.json()

    assert result.returncode == 0
    assert result.stderr == ""
    digest = document.pop("digest")
    assert document == {
        "schemaVersion": 1,
        "planId": "organization-permissions",
        "path": EXAMPLE_PATH,
        "valid": True,
        "legacyFormat": None,
        "title": "Organization-based permissions",
        "planSchemaVersion": 2,
        "revision": 1,
        "items": [
            {
                "id": "001",
                "title": "Organization data model",
                "changeId": "sv-organization-permissions-001-org-model",
                "dependsOn": [],
                "checked": True,
                "line": 19,
            },
            {
                "id": "002",
                "title": "Membership and authorization",
                "changeId": "sv-organization-permissions-002-memberships",
                "dependsOn": ["001"],
                "checked": False,
                "line": 47,
            },
        ],
        "diagnostics": [],
    }
    assert set(digest) == {"algorithm", "version", "value", "inputs"}
    assert (digest["algorithm"], digest["version"], digest["inputs"]) == ("sha256", 1, ["plan.md"])
    assert digest["value"].startswith("sha256:")
    assert len(digest["value"]) == 71
    assert set(digest["value"][7:]) <= set("0123456789abcdef")


def test_text_and_json_report_the_same_digest_and_the_proposal_input(openspec_repo: Path) -> None:
    directory = write_plan(openspec_repo, EXAMPLE_PLAN_ID, section_8_1_example())
    (directory / "proposal.md").write_text("Why.\n")

    text = _validate(openspec_repo, EXAMPLE_PLAN_ID)
    document = _validate(openspec_repo, EXAMPLE_PLAN_ID, "--json").json()

    assert document["digest"]["inputs"] == ["plan.md", "proposal.md"]
    assert text.stdout.splitlines()[-1] == (
        f"  Digest:   {document['digest']['value']} "
        "(sha256, version 1; inputs: plan.md, proposal.md)"
    )


def test_root_plan_of_this_repository_validates(openspec_repo: Path) -> None:
    write_plan(openspec_repo, ROOT_PLAN_ID, root_plan())

    result = _validate(openspec_repo, ROOT_PLAN_ID, "--json")
    document = result.json()

    assert result.returncode == 0
    assert document["valid"] is True
    assert document["diagnostics"] == []
    assert [item["id"] for item in document["items"]] == [
        "001",
        "002",
        "003",
        "004",
        "005",
        "006",
        "007",
    ]
    assert document["items"][1]["changeId"] == "sv-sinsekvo-mvp-002-plan-documents"
    assert _validate(openspec_repo, ROOT_PLAN_ID).returncode == 0


def test_command_runs_from_a_subdirectory_and_through_the_console_script(
    openspec_repo: Path,
) -> None:
    write_plan(openspec_repo, "demo", valid_plan("minimal.md"))
    nested = openspec_repo / "src" / "package"
    nested.mkdir(parents=True)

    result = run_cli("plan", "validate", "demo", "--json", cwd=nested, use_console_script=True)

    assert result.returncode == 0
    assert result.json()["path"] == DEMO_PATH


def test_five_hundred_item_plan_validates(openspec_repo: Path) -> None:
    write_plan(openspec_repo, "demo", render_plan("demo", chained_items(500)))

    result = _validate(openspec_repo, "demo", "--json")
    document = result.json()

    assert result.returncode == 0
    assert document["valid"] is True
    assert [item["id"] for item in document["items"]] == [f"{n:03d}" for n in range(1, 501)]
    assert document["items"][499]["dependsOn"] == ["499"]
    assert not list(openspec_repo.rglob("plan.json"))


# Invalid plans


def test_invalid_plan_as_json(openspec_repo: Path) -> None:
    items = chained_items(5)
    items[2] = ItemSpec("003", items[0].change_id, depends_on=("002",))
    items[4] = ItemSpec("005", "sv-demo-005-step", depends_on=("004",), prompt="\n")
    write_plan(openspec_repo, "demo", render_plan("demo", items, schema_version="3"))

    result = _validate(openspec_repo, "demo", "--json")
    document = result.json()

    assert result.returncode == 2
    assert document["valid"] is False
    assert document["planId"] == "demo"
    assert document["path"] == DEMO_PATH
    for member in ("title", "planSchemaVersion", "revision", "items", "digest", "legacyFormat"):
        assert document[member] is None
    assert [
        (item["code"], item["severity"], item["path"], item["line"])
        for item in document["diagnostics"]
    ] == [
        (codes.SCHEMA_VERSION_UNSUPPORTED, "error", DEMO_PATH, 4),
        (codes.CHANGE_ID_DUPLICATE, "error", DEMO_PATH, 52),
        (codes.PROMPT_EMPTY, "error", DEMO_PATH, 93),
    ]
    assert all(item["message"] for item in document["diagnostics"])
    stderr = result.stderr.splitlines()
    assert len(stderr) == 3
    assert stderr[0].startswith(f"error: [plan.schema_version.unsupported] {DEMO_PATH}:4: ")
    assert stderr[1].startswith(f"error: [plan.change_id.duplicate] {DEMO_PATH}:52: ")
    assert stderr[2].startswith(f"error: [plan.prompt.empty] {DEMO_PATH}:93: ")


def test_invalid_plan_as_text(openspec_repo: Path) -> None:
    write_plan(openspec_repo, "demo", invalid_plan("completion-after-paragraph.md"))

    result = _validate(openspec_repo, "demo")

    assert result.returncode == 2
    assert result.stderr == ""
    lines = result.stdout.splitlines()
    assert lines[0] == "Plan demo: invalid"
    assert lines[1].startswith(f"  error    {DEMO_PATH}:19  plan.content.unexpected  ")
    assert lines[2].startswith(f"  error    {DEMO_PATH}:21  plan.item.completion_position  ")
    assert lines[3] == "Result: 2 error(s), 0 warning(s)"
    assert len(lines) == 4


@pytest.mark.parametrize("invalid_class", sorted(INVALID_CLASSES))
def test_each_invalid_class_exits_with_two_and_a_located_diagnostic(
    openspec_repo: Path, invalid_class: str
) -> None:
    fixture = INVALID_CLASSES[invalid_class]
    write_plan(openspec_repo, "demo", invalid_plan(fixture))

    as_json = _validate(openspec_repo, "demo", "--json")
    as_text = _validate(openspec_repo, "demo")

    assert as_json.returncode == 2
    assert as_text.returncode == 2
    assert _found(as_json) == list(INVALID[fixture])
    assert as_json.json()["valid"] is False
    assert as_json.json()["digest"] is None
    for code, line in INVALID[fixture]:
        assert line is not None
        assert f"  error    {DEMO_PATH}:{line}  {code}  " in as_text.stdout
        assert f"error: [{code}] {DEMO_PATH}:{line}: " in as_json.stderr


def test_unknown_plan(openspec_repo: Path) -> None:
    as_json = _validate(openspec_repo, "missing", "--json")
    as_text = _validate(openspec_repo, "missing")

    assert as_json.returncode == 2
    assert as_json.json()["error"]["code"] == "plan.not_found"
    assert as_text.returncode == 2
    assert as_text.stdout == ""
    assert "error: plan `missing` not found" in as_text.stderr
    assert not (openspec_repo / "sinsekvo").exists()


@pytest.mark.parametrize("plan_id", ["../../etc", "a/b", "Plan", "", "..", "demo/"])
def test_malicious_plan_identifier_is_rejected(openspec_repo: Path, plan_id: str) -> None:
    write_plan(openspec_repo, "demo", valid_plan("minimal.md"))
    before = snapshot_tree(openspec_repo)

    result = _validate(openspec_repo, plan_id, "--json")

    assert result.returncode == 2
    assert result.json()["error"]["code"] == "identifier.invalid"
    assert snapshot_tree(openspec_repo) == before


def test_outside_a_repository_the_environment_is_reported(tmp_path: Path) -> None:
    result = _validate(tmp_path, "demo", "--json")

    assert result.returncode == 4
    assert result.json()["error"]["code"] == "repository.not_found"


def test_legacy_plans_are_reported_as_requiring_migration(openspec_repo: Path) -> None:
    legacy_json = openspec_repo / "sinsekvo" / "plans" / "old-json"
    legacy_json.mkdir(parents=True)
    (legacy_json / "plan.json").write_text('{"items": []}')
    markdown = invalid_plan("legacy-no-checkboxes.md").replace(b"Plan ID: demo", b"Plan ID: old-md")
    write_plan(openspec_repo, "old-md", markdown)

    from_json = _validate(openspec_repo, "old-json", "--json")
    from_markdown = _validate(openspec_repo, "old-md", "--json")
    as_text = _validate(openspec_repo, "old-json")

    assert from_json.returncode == 2
    assert from_json.json()["legacyFormat"] == "json-plan"
    errors = [item for item in from_json.json()["diagnostics"] if item["severity"] == "error"]
    assert [item["code"] for item in errors] == [codes.LEGACY_JSON_PLAN]
    assert "migration and review are required" in errors[0]["message"]
    assert from_markdown.returncode == 2
    assert from_markdown.json()["legacyFormat"] == "markdown-without-checkboxes"
    assert [
        item["code"] for item in from_markdown.json()["diagnostics"] if item["severity"] == "error"
    ] == [codes.LEGACY_NO_COMPLETION_MARKERS]
    assert as_text.stdout.splitlines()[0] == "Plan old-json: invalid (legacy format: json-plan)"


# Collisions and containment


def _single_item_plan(plan_id: str, change_id: str) -> bytes:
    return render_plan(plan_id, [ItemSpec("001", change_id)])


def test_collision_with_another_plan(openspec_repo: Path) -> None:
    write_plan(openspec_repo, "alpha", _single_item_plan("alpha", "sv-shared-001-x"))
    write_plan(openspec_repo, "beta", _single_item_plan("beta", "sv-shared-001-x"))

    result = _validate(openspec_repo, "alpha", "--json")

    assert result.returncode == 2
    assert _found(result) == [(codes.CHANGE_ID_PLAN_COLLISION, 20)]
    assert "sinsekvo/plans/beta" in result.json()["diagnostics"][0]["message"]
    assert _validate(openspec_repo, "beta").returncode == 2


def test_collision_with_an_archived_plan(openspec_repo: Path) -> None:
    archived = openspec_repo / "sinsekvo" / "archive" / "2026-11-30-old"
    archived.mkdir(parents=True)
    (archived / "plan.md").write_bytes(_single_item_plan("old", "sv-old-001-x"))
    write_plan(openspec_repo, "new", _single_item_plan("new", "sv-old-001-x"))

    result = _validate(openspec_repo, "new", "--json")

    assert result.returncode == 2
    assert _found(result) == [(codes.CHANGE_ID_PLAN_COLLISION, 20)]
    assert "sinsekvo/archive/2026-11-30-old" in result.json()["diagnostics"][0]["message"]


def test_collision_with_an_active_openspec_change(openspec_repo: Path) -> None:
    add_change(openspec_repo, "sv-demo-001-model")
    write_plan(openspec_repo, "demo", _single_item_plan("demo", "sv-demo-001-model"))

    result = _validate(openspec_repo, "demo", "--json")

    assert result.returncode == 2
    assert _found(result) == [(codes.CHANGE_ID_OPENSPEC_COLLISION, 20)]
    assert "openspec/changes/sv-demo-001-model" in result.json()["diagnostics"][0]["message"]


def test_collision_with_an_archived_openspec_change(openspec_repo: Path) -> None:
    add_archive(openspec_repo, "2026-11-30-sv-demo-001-model")
    write_plan(openspec_repo, "demo", _single_item_plan("demo", "sv-demo-001-model"))

    result = _validate(openspec_repo, "demo", "--json")

    assert result.returncode == 2
    assert _found(result) == [(codes.CHANGE_ID_OPENSPEC_COLLISION, 20)]
    assert (
        "openspec/changes/archive/2026-11-30-sv-demo-001-model"
        in result.json()["diagnostics"][0]["message"]
    )


def test_similar_openspec_names_do_not_collide(openspec_repo: Path) -> None:
    add_change(openspec_repo, "sv-demo-001-model-extra")
    add_archive(openspec_repo, "2026-11-30-other-sv-demo-001-model")
    write_plan(openspec_repo, "demo", _single_item_plan("demo", "sv-demo-001-model"))

    result = _validate(openspec_repo, "demo", "--json")

    assert result.returncode == 0
    assert result.json()["diagnostics"] == []


def test_openspec_root_comes_from_the_configuration(openspec_repo: Path) -> None:
    custom = openspec_repo / "specs-root" / "changes" / "sv-demo-001-model"
    custom.mkdir(parents=True)
    write_plan(openspec_repo, "demo", _single_item_plan("demo", "sv-demo-001-model"))
    assert _validate(openspec_repo, "demo").returncode == 0
    (openspec_repo / "sinsekvo" / "config.yaml").write_text(
        "schema_version: 1\nopenspec:\n  root: specs-root\n"
    )

    result = _validate(openspec_repo, "demo", "--json")

    assert result.returncode == 2
    assert _found(result) == [(codes.CHANGE_ID_OPENSPEC_COLLISION, 20)]
    assert "specs-root/changes/sv-demo-001-model" in result.json()["diagnostics"][0]["message"]


def test_warning_about_another_plan_keeps_exit_code_zero(openspec_repo: Path) -> None:
    write_plan(openspec_repo, "demo", valid_plan("minimal.md"))
    write_plan(openspec_repo, "other", render_plan("other", chained_items(1, "other"), revision=0))

    as_json = _validate(openspec_repo, "demo", "--json")
    as_text = _validate(openspec_repo, "demo")

    assert as_json.returncode == 0
    assert as_json.json()["valid"] is True
    assert as_json.json()["digest"] is not None
    assert [(item["code"], item["severity"]) for item in as_json.json()["diagnostics"]] == [
        (codes.COLLISION_UNVERIFIED, "warning")
    ]
    assert as_json.stderr.startswith(f"warning: [plan.collision.unverified] {DEMO_PATH}: ")
    assert as_text.returncode == 0
    lines = as_text.stdout.splitlines()
    assert lines[0] == "Plan demo: valid"
    assert lines[-2].startswith(f"  warning  {DEMO_PATH}  plan.collision.unverified  ")
    assert lines[-1] == "Result: 0 error(s), 1 warning(s)"


def test_proposal_linked_outside_the_plan_directory(openspec_repo: Path, tmp_path: Path) -> None:
    outside = tmp_path / "outside.md"
    outside.write_text("outside the repository")
    directory = write_plan(openspec_repo, "demo", valid_plan("minimal.md"))
    (directory / "proposal.md").symlink_to(outside)

    result = _validate(openspec_repo, "demo", "--json")
    document = result.json()

    assert result.returncode == 2
    assert [(item["code"], item["path"]) for item in document["diagnostics"]] == [
        (codes.COMPANION_ESCAPES, "sinsekvo/plans/demo/proposal.md")
    ]
    assert document["digest"] is None
    assert outside.read_text() == "outside the repository"


def test_plan_directory_linked_outside_the_repository(openspec_repo: Path, tmp_path: Path) -> None:
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "plan.md").write_bytes(valid_plan("minimal.md"))
    plans = openspec_repo / "sinsekvo" / "plans"
    plans.mkdir(parents=True)
    (plans / "demo").symlink_to(outside, target_is_directory=True)

    result = _validate(openspec_repo, "demo", "--json")

    assert result.returncode == 2
    assert result.json()["error"]["code"] == "path.escapes_root"


# Validation is read-only


def _populate(repo: Path) -> None:
    """A valid, an invalid and two legacy plans whose change IDs do not collide."""
    write_plan(repo, "valid", render_plan("valid", chained_items(2, "valid")))
    (repo / "sinsekvo" / "plans" / "valid" / "proposal.md").write_text("Why.\n")
    unclosed = render_plan("invalid", chained_items(2, "invalid")).removesuffix(b"```\n")
    write_plan(repo, "invalid", unclosed)
    without_checkboxes = render_plan("legacy-md", chained_items(2, "legacy-md")).replace(
        b"- [ ] Complete\n", b""
    )
    write_plan(repo, "legacy-md", without_checkboxes)
    legacy_json = repo / "sinsekvo" / "plans" / "legacy-json"
    legacy_json.mkdir()
    (legacy_json / "plan.json").write_text("{}")
    (repo / "sinsekvo" / ".runtime").mkdir()
    (repo / "sinsekvo" / "archive").mkdir()
    add_change(repo, "sv-other-001-x")


def test_repository_is_unchanged_after_validation(
    openspec_repo: Path, fake_openspec: FakeOpenSpec
) -> None:
    _populate(openspec_repo)
    before = snapshot_tree(openspec_repo)
    expected = {"valid": 0, "invalid": 2, "legacy-md": 2, "legacy-json": 2}

    for plan_id, exit_code in expected.items():
        for flags in ((), ("--json",)):
            assert _validate(openspec_repo, plan_id, *flags).returncode == exit_code
    errors = {
        plan_id: [
            item["code"]
            for item in _validate(openspec_repo, plan_id, "--json").json()["diagnostics"]
            if item["severity"] == "error"
        ]
        for plan_id in expected
    }

    assert errors == {
        "valid": [],
        "invalid": [codes.PROMPT_UNCLOSED],
        "legacy-md": [codes.LEGACY_NO_COMPLETION_MARKERS],
        "legacy-json": [codes.LEGACY_JSON_PLAN],
    }

    assert snapshot_tree(openspec_repo) == before
    names = [path.name for path in openspec_repo.rglob("*")]
    assert names.count("plan.json") == 1
    assert not [name for name in names if "prompt" in name.lower()]
    assert list((openspec_repo / "sinsekvo" / ".runtime").iterdir()) == []
    assert fake_openspec.invocations() == []


def test_result_is_the_same_without_an_openspec_executable(
    openspec_repo: Path, fake_openspec: FakeOpenSpec, tmp_path: Path
) -> None:
    _populate(openspec_repo)
    add_change(openspec_repo, "sv-demo-001-first")
    write_plan(openspec_repo, "demo", valid_plan("minimal.md"))
    empty = tmp_path / "empty-path"
    empty.mkdir()

    for plan_id in ("valid", "invalid", "legacy-md", "legacy-json", "demo"):
        with_executable = _validate(openspec_repo, plan_id, "--json")
        without = _validate(openspec_repo, plan_id, "--json", env={"PATH": str(empty)})

        assert without.returncode == with_executable.returncode
        assert without.json() == with_executable.json()
        assert without.stderr == with_executable.stderr

    assert (codes.CHANGE_ID_OPENSPEC_COLLISION, 20) in _found(
        _validate(openspec_repo, "demo", "--json", env={"PATH": str(empty)})
    )
    assert fake_openspec.invocations() == []
