"""The OpenSpec adapter against the fake executable."""

import json
from pathlib import Path
from typing import Any

import pytest

from sinsekvo.config import default_config
from sinsekvo.errors import ChangeNotFoundError, IncompatibleEnvironmentError, InvalidInputError
from sinsekvo.openspec.adapter import OpenSpecAdapter
from sinsekvo.openspec.compat import Compatibility, Version
from tests.fixtures.fake import FakeOpenSpec
from tests.fixtures.repos import add_change


def _adapter(
    root: Path, *, executable: str = "openspec", openspec_root: str = "openspec"
) -> OpenSpecAdapter:
    return OpenSpecAdapter(
        root=root, executable=executable, openspec_root=openspec_root, schema="spec-driven"
    )


@pytest.fixture
def adapter(openspec_repo: Path, fake_openspec: FakeOpenSpec) -> OpenSpecAdapter:
    return OpenSpecAdapter.from_config(openspec_repo, default_config().config)


def _incompatible(action: Any) -> IncompatibleEnvironmentError:
    with pytest.raises(IncompatibleEnvironmentError) as raised:
        action()
    assert raised.value.exit_code == 4
    return raised.value


# Executable and version detection


def test_executable_is_located_on_the_search_path(
    adapter: OpenSpecAdapter, fake_openspec: FakeOpenSpec
) -> None:
    assert adapter.resolve_executable() == fake_openspec.executable
    assert adapter.detect_version() == Version(2, 2, 0)


def test_missing_executable_names_it_and_how_to_install(openspec_repo: Path) -> None:
    error = _incompatible(_adapter(openspec_repo, executable="no-such-openspec").resolve_executable)

    assert error.code == "openspec.executable_missing"
    assert "'no-such-openspec'" in error.message
    assert error.remediation is not None
    assert "npm install -g @fission-ai/openspec" in error.remediation


def test_executable_given_as_absolute_path(
    openspec_repo: Path, fake_openspec: FakeOpenSpec, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("PATH", "/nonexistent")

    adapter = _adapter(openspec_repo, executable=str(fake_openspec.executable))

    assert adapter.resolve_executable() == fake_openspec.executable


def test_executable_given_relative_to_the_repository(
    openspec_repo: Path, fake_openspec: FakeOpenSpec
) -> None:
    tools = openspec_repo / "tools"
    tools.mkdir()
    (tools / "openspec").symlink_to(fake_openspec.executable)

    adapter = _adapter(openspec_repo, executable="tools/openspec")

    assert adapter.resolve_executable() == tools / "openspec"
    assert adapter.detect_version() == Version(2, 2, 0)


def test_path_that_is_not_executable_is_missing(openspec_repo: Path) -> None:
    (openspec_repo / "openspec.txt").write_text("not a program", encoding="utf-8")

    error = _incompatible(_adapter(openspec_repo, executable="./openspec.txt").resolve_executable)

    assert error.code == "openspec.executable_missing"


def test_tested_release(adapter: OpenSpecAdapter) -> None:
    assert adapter.require_supported_version() == (Version(2, 2, 0), Compatibility.TESTED)


def test_untested_release_inside_the_range(
    adapter: OpenSpecAdapter, fake_openspec: FakeOpenSpec
) -> None:
    fake_openspec.set_version("2.3.1")

    assert adapter.require_supported_version() == (Version(2, 3, 1), Compatibility.UNTESTED)


@pytest.mark.parametrize("version", ["1.9.0", "2.1.4", "3.0.0"])
def test_unsupported_release(
    adapter: OpenSpecAdapter, fake_openspec: FakeOpenSpec, version: str
) -> None:
    fake_openspec.set_version(version)

    error = _incompatible(adapter.require_supported_version)

    assert error.code == "openspec.unsupported_version"
    assert version in error.message
    assert ">=2.2.0, <3.0.0" in error.message
    assert error.remediation is not None
    assert "2.2.0" in error.remediation


def test_unparseable_version_quotes_the_output(
    adapter: OpenSpecAdapter, fake_openspec: FakeOpenSpec
) -> None:
    fake_openspec.set_version("OpenSpec two")

    error = _incompatible(adapter.detect_version)

    assert error.code == "openspec.version_unreadable"
    assert error.detail == "'OpenSpec two'"
    assert "OpenSpec two" not in error.message


def test_failing_version_command(adapter: OpenSpecAdapter, fake_openspec: FakeOpenSpec) -> None:
    fake_openspec.override("--version", stderr="node: not found\n", exit_code=127)

    error = _incompatible(adapter.detect_version)

    assert error.code == "openspec.version_unreadable"
    assert error.detail == "'node: not found'"
    assert "node: not found" not in error.message


# Structured reads


def test_changes_are_listed(adapter: OpenSpecAdapter, openspec_repo: Path) -> None:
    add_change(openspec_repo, "sv-demo-001-model", tasks_done=1, tasks_total=2)
    add_change(openspec_repo, "sv-demo-002-api", tasks_done=0, tasks_total=3)

    active = adapter.list_changes()

    assert active.root == openspec_repo
    assert active.names() == {"sv-demo-001-model", "sv-demo-002-api"}
    assert [(c.name, c.completed_tasks, c.total_tasks, c.status) for c in active.changes] == [
        ("sv-demo-001-model", 1, 2, "in-progress"),
        ("sv-demo-002-api", 0, 3, "in-progress"),
    ]


def test_output_that_is_not_json(adapter: OpenSpecAdapter, fake_openspec: FakeOpenSpec) -> None:
    fake_openspec.override("list", "--json", stdout="Usage: openspec [options]\n")

    error = _incompatible(adapter.list_changes)

    assert error.code == "openspec.malformed_response"
    assert "`openspec list --json`" in error.message
    assert "not JSON" in error.message
    assert error.remediation is not None


def test_output_that_is_not_a_json_object(
    adapter: OpenSpecAdapter, fake_openspec: FakeOpenSpec
) -> None:
    fake_openspec.override("list", "--json", stdout="[1, 2]")

    assert "not a JSON object" in _incompatible(adapter.list_changes).message


def test_missing_required_field_is_named(
    adapter: OpenSpecAdapter, fake_openspec: FakeOpenSpec, openspec_repo: Path
) -> None:
    fake_openspec.override("list", "--json", stdout=json.dumps({"root": {"path": "/x"}}))

    error = _incompatible(adapter.list_changes)

    assert error.code == "openspec.malformed_response"
    assert "field `changes`" in error.message


def test_mistyped_field_is_named(
    adapter: OpenSpecAdapter, fake_openspec: FakeOpenSpec, openspec_repo: Path
) -> None:
    document = {
        "changes": [{"name": "a", "completedTasks": "1", "totalTasks": 2, "status": "in-progress"}],
        "root": {"path": str(openspec_repo)},
    }
    fake_openspec.override("list", "--json", stdout=json.dumps(document))

    error = _incompatible(adapter.list_changes)

    assert "field `changes.0.completedTasks`" in error.message


def test_unknown_fields_are_ignored(
    adapter: OpenSpecAdapter, fake_openspec: FakeOpenSpec, openspec_repo: Path
) -> None:
    document = {
        "changes": [
            {
                "name": "a",
                "completedTasks": 1,
                "totalTasks": 2,
                "status": "in-progress",
                "addedInSomeFutureRelease": {"x": 1},
            }
        ],
        "root": {"path": str(openspec_repo), "source": "nearest", "extra": True},
        "newTopLevelField": [],
    }
    fake_openspec.override("list", "--json", stdout=json.dumps(document))

    assert adapter.list_changes().names() == {"a"}


def test_failing_list_with_a_root_is_unusable(
    adapter: OpenSpecAdapter, fake_openspec: FakeOpenSpec, openspec_repo: Path
) -> None:
    document = {"changes": [], "root": {"path": str(openspec_repo)}}
    fake_openspec.override("list", "--json", stdout=json.dumps(document), exit_code=2)

    assert "exit code 2" in _incompatible(adapter.list_changes).message


def test_listing_without_an_openspec_root(git_repo: Path, fake_openspec: FakeOpenSpec) -> None:
    error = _incompatible(_adapter(git_repo).list_changes)

    assert error.code == "openspec.not_initialized"
    assert error.remediation == "run `openspec init` in the repository root"


def test_artifact_readiness(adapter: OpenSpecAdapter, openspec_repo: Path) -> None:
    add_change(openspec_repo, "sv-demo-001-model")

    status = adapter.change_status("sv-demo-001-model")

    assert status.change_name == "sv-demo-001-model"
    assert status.schema_name == "spec-driven"
    assert status.is_complete is False
    assert status.apply_requires == ["tasks"]
    assert [(artifact.id, artifact.status) for artifact in status.artifacts] == [
        ("proposal", "done"),
        ("specs", "done"),
        ("design", "ready"),
        ("tasks", "done"),
    ]


def test_unknown_artifact_state_is_not_guessed(
    adapter: OpenSpecAdapter, fake_openspec: FakeOpenSpec, openspec_repo: Path
) -> None:
    document = {
        "changeName": "sv-demo-001-model",
        "schemaName": "spec-driven",
        "changeRoot": "/x",
        "isComplete": False,
        "applyRequires": ["tasks"],
        "artifacts": [{"id": "proposal", "status": "half-done", "requires": []}],
    }
    fake_openspec.override("status", stdout=json.dumps(document))

    error = _incompatible(lambda: adapter.change_status("sv-demo-001-model"))

    assert "field `artifacts.0.status`" in error.message


def test_status_for_another_change_is_rejected(
    adapter: OpenSpecAdapter, fake_openspec: FakeOpenSpec
) -> None:
    document = {
        "changeName": "some-other-change",
        "schemaName": "spec-driven",
        "changeRoot": "/x",
        "isComplete": False,
        "applyRequires": ["tasks"],
        "artifacts": [],
    }
    fake_openspec.override("status", stdout=json.dumps(document))

    error = _incompatible(lambda: adapter.change_status("sv-demo-001-model"))

    assert "answered for change 'some-other-change'" in error.message


def test_task_progress(adapter: OpenSpecAdapter, openspec_repo: Path) -> None:
    add_change(openspec_repo, "sv-demo-001-model", tasks_done=2, tasks_total=3)

    progress = adapter.apply_progress("sv-demo-001-model")

    assert (progress.progress.total, progress.progress.complete, progress.progress.remaining) == (
        3,
        2,
        1,
    )
    assert [task.done for task in progress.tasks] == [True, True, False]
    assert progress.state == "ready"


def test_all_tasks_complete(adapter: OpenSpecAdapter, openspec_repo: Path) -> None:
    add_change(openspec_repo, "sv-demo-001-model", tasks_done=2, tasks_total=2)

    progress = adapter.apply_progress("sv-demo-001-model")

    assert progress.progress.remaining == 0
    assert progress.state == "all_done"


def test_strict_validation_of_a_valid_change(adapter: OpenSpecAdapter, openspec_repo: Path) -> None:
    add_change(openspec_repo, "sv-demo-001-model")

    result = adapter.validate_change("sv-demo-001-model")

    assert (result.id, result.type, result.valid, result.issues) == (
        "sv-demo-001-model",
        "change",
        True,
        [],
    )


def test_strict_validation_lists_every_issue(
    adapter: OpenSpecAdapter, openspec_repo: Path, fake_openspec: FakeOpenSpec
) -> None:
    add_change(openspec_repo, "sv-demo-001-model", with_specs=False)

    result = adapter.validate_change("sv-demo-001-model")

    assert result.valid is False
    assert [(issue.level, issue.message) for issue in result.issues] == [
        ("ERROR", "Change must have at least one delta. No deltas found.")
    ]
    assert fake_openspec.invocations()[-1] == [
        "validate",
        "sv-demo-001-model",
        "--type",
        "change",
        "--strict",
        "--json",
    ]


def test_validation_without_a_result_for_the_change_is_unusable(
    adapter: OpenSpecAdapter, openspec_repo: Path, fake_openspec: FakeOpenSpec
) -> None:
    add_change(openspec_repo, "sv-demo-001-model")
    document: dict[str, Any] = {
        "items": [{"id": "another", "type": "change", "valid": True, "issues": []}]
    }
    fake_openspec.override("validate", stdout=json.dumps(document))

    error = _incompatible(lambda: adapter.validate_change("sv-demo-001-model"))

    assert "expected one result for change 'sv-demo-001-model'" in error.message


@pytest.mark.parametrize("operation", ["change_status", "apply_progress", "validate_change"])
def test_unknown_change_is_missing_not_invalid(
    adapter: OpenSpecAdapter, openspec_repo: Path, operation: str
) -> None:
    add_change(openspec_repo, "sv-demo-001-model")

    with pytest.raises(ChangeNotFoundError) as raised:
        getattr(adapter, operation)("sv-demo-001-mod")

    assert raised.value.exit_code == 3
    assert raised.value.code == "openspec.change_not_found"
    assert "'sv-demo-001-mod'" in raised.value.message


@pytest.mark.parametrize("operation", ["change_status", "apply_progress", "validate_change"])
def test_malicious_change_identifier_never_reaches_openspec(
    adapter: OpenSpecAdapter, fake_openspec: FakeOpenSpec, operation: str
) -> None:
    with pytest.raises(InvalidInputError):
        getattr(adapter, operation)("../../etc")

    assert fake_openspec.invocations() == []


# Root and schema acceptance


def test_repository_local_root_is_accepted(adapter: OpenSpecAdapter) -> None:
    adapter.require_local_root(adapter.list_changes())


def test_root_reported_outside_the_repository_is_rejected(
    adapter: OpenSpecAdapter, fake_openspec: FakeOpenSpec, openspec_repo: Path, tmp_path: Path
) -> None:
    store = tmp_path / "external-store"
    store.mkdir()
    fake_openspec.override(
        "list", "--json", stdout=json.dumps({"changes": [], "root": {"path": str(store)}})
    )

    error = _incompatible(lambda: adapter.require_local_root(adapter.list_changes()))

    assert error.code == "openspec.root_mismatch"
    assert str(store) in error.message
    assert str(openspec_repo) in error.message


def test_matching_schema_is_accepted(adapter: OpenSpecAdapter) -> None:
    assert adapter.require_schema() == "spec-driven"


def test_different_schema_is_rejected(adapter: OpenSpecAdapter, openspec_repo: Path) -> None:
    (openspec_repo / "openspec" / "config.yaml").write_text("schema: tdd\n", encoding="utf-8")

    error = _incompatible(adapter.require_schema)

    assert error.code == "openspec.schema_mismatch"
    assert "'tdd'" in error.message
    assert "'spec-driven'" in error.message


@pytest.mark.parametrize("content", ["context: |\n  Some context\n", "", "# only a comment\n"])
def test_absent_schema_key_means_spec_driven(
    adapter: OpenSpecAdapter, openspec_repo: Path, content: str
) -> None:
    (openspec_repo / "openspec" / "config.yaml").write_text(content, encoding="utf-8")

    assert adapter.require_schema() == "spec-driven"


def test_absent_openspec_configuration_means_spec_driven(
    adapter: OpenSpecAdapter, openspec_repo: Path
) -> None:
    (openspec_repo / "openspec" / "config.yaml").unlink()

    assert adapter.project_schema() == "spec-driven"


@pytest.mark.parametrize("content", ["schema: [unclosed\n", "schema: 3\n"])
def test_unreadable_openspec_configuration(
    adapter: OpenSpecAdapter, openspec_repo: Path, content: str
) -> None:
    (openspec_repo / "openspec" / "config.yaml").write_text(content, encoding="utf-8")

    error = _incompatible(adapter.project_schema)

    assert error.code == "openspec.config_unreadable"
    assert error.remediation is not None


def test_configured_root_outside_the_repository_is_rejected(openspec_repo: Path) -> None:
    with pytest.raises(InvalidInputError):
        _adapter(openspec_repo, openspec_root="../elsewhere")


def test_commands_run_where_the_openspec_root_lives(
    git_repo: Path, fake_openspec: FakeOpenSpec
) -> None:
    nested = git_repo / "tools" / "openspec"
    (nested / "changes" / "archive").mkdir(parents=True)

    adapter = _adapter(git_repo, openspec_root="tools/openspec")
    active = adapter.list_changes()

    assert adapter.project_dir == git_repo / "tools"
    assert active.root == git_repo / "tools"
    adapter.require_local_root(active)
