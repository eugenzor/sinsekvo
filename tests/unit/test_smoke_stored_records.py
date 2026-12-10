"""The session records stored under ``docs/smoke/``: complete, and free of what must not leak."""

import json
import re
from collections.abc import Mapping
from pathlib import Path

import pytest

from sinsekvo.execution.commits import archive_message, final_message, item_message
from sinsekvo.plans.models import parse_plan
from tests.smoke.checks import DEFAULT_ROUTING, WORKERS, model_matches
from tests.smoke.phases import PHASES, PLAN_ID
from tests.smoke.workspace import REPOSITORY

SMOKE = REPOSITORY / "docs" / "smoke"
RECORDS = sorted(path for path in SMOKE.iterdir() if path.is_dir())
LATEST = RECORDS[-1]
# A record keeps the routing of its day. The one of 2026-12-07 was made while archive
# defaulted to `opus`; as long as it is the most recent record, it is compared with the
# defaults it ran under instead of the present ones.
DEFAULTS_OF_ITS_DAY: Mapping[str, Mapping[str, tuple[str, str]]] = {
    "2026-12-07-claude-code": {**DEFAULT_ROUTING, "archive": ("opus", "medium")},
}
_UNMASKED_TOKEN = re.compile(
    r"--run-token[= ]+(?!<run-token>)\S|\"runToken\"\s*:\s*\"(?!<run-token>)"
)
_ABSOLUTE_PATH = re.compile(r"(?<![\w<>.])/(home|Users|tmp|root|var|private)/")


def _texts(record: Path) -> dict[str, str]:
    return {
        path.relative_to(record).as_posix(): path.read_text(encoding="utf-8")
        for path in sorted(record.rglob("*"))
        if path.is_file()
    }


def test_a_claude_code_session_is_recorded() -> None:
    assert [record.name for record in RECORDS if record.name.endswith("-claude-code")]
    assert not [record.name for record in RECORDS if "codex" in record.name]


@pytest.mark.parametrize("record", RECORDS, ids=lambda record: record.name)
def test_record_holds_no_token_path_or_session_identifier(record: Path) -> None:
    for name, text in _texts(record).items():
        assert not _UNMASKED_TOKEN.search(text), name
        assert not _ABSOLUTE_PATH.search(text), name
        assert '"session_id"' not in text, name
        assert "memory_paths" not in text and "mcp_servers" not in text, name


@pytest.mark.parametrize("record", RECORDS, ids=lambda record: record.name)
def test_summary_names_host_versions_date_and_every_phase(record: Path) -> None:
    summary = (record / "summary.md").read_text(encoding="utf-8")

    assert f"- Date: {record.name[:10]}" in summary
    assert re.search(r"^- Agent host: \d+\.\d+\.\d+ \(Claude Code\)$", summary, re.MULTILINE)
    assert re.search(r"^- OpenSpec: \d+\.\d+\.\d+$", summary, re.MULTILINE)
    assert re.search(
        r"^- Sinsekvo: \d+\.\d+\.\d+ \(installed from the wheel", summary, re.MULTILINE
    )
    assert "No part of this record comes from a simulated agent." in summary
    checks = re.search(r"^- Checks: (\d+) of (\d+) passed$", summary, re.MULTILINE)
    assert checks is not None and checks.group(1) == checks.group(2)
    assert "| FAILED |" not in summary
    for phase in PHASES:
        section = summary[summary.index(f"### {phase}\n") :]
        section = section[: section.index("\n### ", 1)] if "\n### " in section[1:] else section
        assert "- Permission mode: `dontAsk`; setting sources: `project,local`" in section
        assert "- Allow-list: `" in section
        assert "- Exit status: " in section
        assert (record / f"timeline-{phase}.md").is_file()
    assert "- Exit status: -9 (killed by the harness)" in summary
    assert "## Defects the session exposed" in summary
    assert summary.count("- **Symptom.**") >= 1
    assert summary.count("- **Symptom.**") == summary.count("- **Tests.**")


@pytest.mark.parametrize("record", RECORDS, ids=lambda record: record.name)
def test_provenance_covers_every_stage_with_the_routing_of_its_run(record: Path) -> None:
    provenance = json.loads((record / "provenance.json").read_text(encoding="utf-8"))
    attempts = provenance["attempts"]
    routing = {run["run"]: run["routing"] for run in provenance["runs"]}
    passed = {(a["target"], a["stage"]) for a in attempts if a["result"] == "passed"}

    assert provenance["status"] in ("completed", "archived")
    assert passed == {
        *((f"item {item}", stage) for item in ("001", "002", "003") for stage in WORKERS),
        ("final", "verify"),
    }
    for attempt in attempts:
        route = routing[attempt["run"]][attempt["stage"]]
        model, effort = route["model"], route["effort"]
        assert attempt["worker"] == route["worker"] == WORKERS[attempt["stage"]]
        assert (attempt["requestedModel"], attempt["requestedEffort"]) == (model, effort)
        assert model_matches(model, attempt["observedModel"])
        assert attempt["observedEffort"] in ("unknown", effort)
    reasons = [run["endReason"] for run in provenance["runs"]]
    assert reasons.count("interrupted") == 1 and reasons[-1] == "released"
    interrupted = reasons.index("interrupted") + 1
    assert {a["run"] for a in attempts if a["target"] == "item 001"} <= set(
        range(1, interrupted + 1)
    )
    assert all(len(run["skillVersions"]) == 6 for run in provenance["runs"])


def test_most_recent_record_shows_the_default_routing() -> None:
    provenance = json.loads((LATEST / "provenance.json").read_text(encoding="utf-8"))
    defaults = DEFAULTS_OF_ITS_DAY.get(LATEST.name, DEFAULT_ROUTING)
    expected = {
        stage: {"worker": WORKERS[stage], "model": model, "effort": effort}
        for stage, (model, effort) in defaults.items()
    }

    assert LATEST.name.endswith("-claude-code")
    assert [run["routing"] for run in provenance["runs"]] == [expected] * len(provenance["runs"])
    assert {attempt["stage"] for attempt in provenance["attempts"]} == set(expected)


def _listed_commits(summary: str) -> list[str]:
    """The messages of the section ``Commits`` of a summary, in its order."""
    section = summary[summary.index("\n## Commits\n") :]
    section = section[: section.index("\n## ", 1)]
    return [
        match.group(1)
        for line in section.splitlines()
        if (match := re.fullmatch(r"- `[0-9a-f]{7}` (.*)", line))
    ]


def test_most_recent_record_lists_the_commits_of_the_session() -> None:
    summary = (LATEST / "summary.md").read_text(encoding="utf-8")
    if LATEST.name in DEFAULTS_OF_ITS_DAY:
        # Made before a plan's progress was committed: that session committed nothing.
        assert "## Commits" not in summary
        return
    parsed = parse_plan(
        (LATEST / "plan" / "plan.md").read_bytes(), plan_id=PLAN_ID, path="plan/plan.md"
    )
    assert parsed.plan is not None, parsed.diagnostics
    announced = [
        *(item_message(item.title, item.change_id) for item in parsed.plan.items),
        final_message(PLAN_ID),
        archive_message(PLAN_ID),
    ]

    assert _listed_commits(summary) == announced
    assert len(announced) == 5
    for check in (
        "commits: the killed session committed item 001 and left the work of item 002 uncommitted",
        "commits: every item and the final result are committed with the announced message",
        "commits: the archived plan is committed and no message has a second line",
    ):
        assert f"| passed | {check} |" in summary


@pytest.mark.parametrize("record", RECORDS, ids=lambda record: record.name)
def test_record_holds_the_status_outputs_and_the_plan_documents(record: Path) -> None:
    texts = _texts(record)

    assert "Status: INTERRUPTED" in texts["status-interrupted.txt"]
    assert "Status: COMPLETED" in texts["status-completed.txt"]
    assert texts["status-interrupted-explained.md"].strip()
    assert texts["status-completed-explained.md"].strip()
    plan = texts["plan/plan.md"]
    assert plan.count("\n- [x] Complete\n") == 3 and "\n- [ ] Complete\n" not in plan
    assert plan.count("\n```text\n") == 3
    for name in ("exploration.md", "proposal.md", "report.md"):
        assert texts[f"plan/{name}"].strip(), name
    report = texts["plan/report.md"]
    for heading in (
        "## Approved revision",
        "## Outcomes",
        "## OpenSpec archives",
        "## Check results",
        "## Criterion coverage",
        "## Deviations",
        "## Unresolved risks",
        "## Alternative verification evidence",
    ):
        assert heading in report, heading
    assert report.count("openspec/changes/archive/") >= 3
