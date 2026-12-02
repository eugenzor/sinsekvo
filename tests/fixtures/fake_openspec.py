"""A controllable stand-in for the OpenSpec command line.

It is started by a small wrapper as ``fake_openspec.py <state-dir> <args...>``
and has no dependency on Sinsekvo. By default it derives its answers from the
``openspec/`` tree in the current directory, in the shapes OpenSpec 2.2.0
prints. ``<state-dir>/scenario.json`` can override the reported version and
the complete response of any command, and every invocation is appended to
``<state-dir>/invocations.jsonl``.
"""

import datetime
import json
import re
import sys
import time
from pathlib import Path
from typing import Any

DEFAULT_VERSION = "2.2.0"
LAST_MODIFIED = "2026-12-01T10:00:00.000Z"
TASK_LINE = re.compile(r"^\s*- \[( |x|X)\] (.*)$")
NO_DELTAS = "Change must have at least one delta. No deltas found."


def _load_scenario(state_dir: Path) -> dict[str, Any]:
    path = state_dir / "scenario.json"
    if not path.exists():
        return {}
    scenario = json.loads(path.read_text(encoding="utf-8"))
    assert isinstance(scenario, dict)
    return scenario


def _record(state_dir: Path, args: list[str]) -> None:
    with (state_dir / "invocations.jsonl").open("a", encoding="utf-8") as log:
        log.write(json.dumps({"argv": args, "cwd": str(Path.cwd())}) + "\n")


def _print(document: dict[str, Any]) -> None:
    sys.stdout.write(json.dumps(document, indent=2) + "\n")


def _root() -> dict[str, str]:
    return {"path": str(Path.cwd()), "source": "nearest"}


def _changes_dir() -> Path:
    return Path.cwd() / "openspec" / "changes"


def _change_names() -> list[str]:
    directory = _changes_dir()
    if not directory.is_dir():
        return []
    return sorted(
        entry.name
        for entry in directory.iterdir()
        if entry.is_dir() and entry.name != "archive" and not entry.name.startswith(".")
    )


def _tasks(change: Path) -> list[dict[str, Any]]:
    path = change / "tasks.md"
    if not path.exists():
        return []
    tasks: list[dict[str, Any]] = []
    for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
        match = TASK_LINE.match(line)
        if match:
            tasks.append(
                {
                    "id": str(len(tasks) + 1),
                    "description": match.group(2),
                    "done": match.group(1) != " ",
                    "sourcePath": str(path),
                    "line": number,
                }
            )
    return tasks


def _change_error(name: str) -> int:
    available = "".join(f"\n  {change}" for change in _change_names())
    _print(
        {
            "status": [
                {
                    "severity": "error",
                    "code": "change_error",
                    "message": f"Change '{name}' not found. Available changes:{available}",
                }
            ]
        }
    )
    return 1


def _list() -> int:
    if not (Path.cwd() / "openspec").is_dir():
        _print(
            {
                "changes": [],
                "root": None,
                "status": [
                    {
                        "severity": "error",
                        "code": "no_openspec_root",
                        "message": "No OpenSpec root found from the current directory.",
                        "target": "openspec.root",
                        "fix": "Run openspec init to create a root here.",
                    }
                ],
            }
        )
        return 1
    changes = []
    for name in _change_names():
        tasks = _tasks(_changes_dir() / name)
        done = sum(1 for task in tasks if task["done"])
        if not tasks:
            status = "no-tasks"
        elif done == len(tasks):
            status = "complete"
        else:
            status = "in-progress"
        changes.append(
            {
                "name": name,
                "completedTasks": done,
                "totalTasks": len(tasks),
                "lastModified": LAST_MODIFIED,
                "status": status,
            }
        )
    _print({"changes": changes, "root": _root()})
    return 0


def _artifact_states(change: Path) -> dict[str, str]:
    proposal = (change / "proposal.md").exists()
    specs = any((change / "specs").rglob("*.md")) if (change / "specs").is_dir() else False
    design = (change / "design.md").exists()
    tasks = (change / "tasks.md").exists()
    return {
        "proposal": "done" if proposal else "ready",
        "specs": "done" if specs else ("ready" if proposal else "blocked"),
        "design": "done" if design else ("ready" if proposal else "blocked"),
        "tasks": "done" if tasks else ("ready" if specs and design else "blocked"),
    }


def _status(name: str) -> int:
    if name not in _change_names():
        return _change_error(name)
    change = _changes_dir() / name
    states = _artifact_states(change)
    requires = {"proposal": [], "specs": ["proposal"], "design": ["proposal"]}
    artifacts = [
        {
            "id": artifact,
            "outputPath": "specs/**/*.md" if artifact == "specs" else f"{artifact}.md",
            "status": state,
            "requires": requires.get(artifact, ["specs", "design"]),
        }
        for artifact, state in states.items()
    ]
    _print(
        {
            "changeName": name,
            "schemaName": "spec-driven",
            "changeRoot": str(change),
            "isPlanningComplete": all(state == "done" for state in states.values()),
            "isComplete": all(state == "done" for state in states.values()),
            "applyRequires": ["tasks"],
            "artifacts": artifacts,
            "root": _root(),
        }
    )
    return 0


def _instructions_apply(name: str) -> int:
    if name not in _change_names():
        return _change_error(name)
    change = _changes_dir() / name
    tasks = _tasks(change)
    done = sum(1 for task in tasks if task["done"])
    if not (change / "tasks.md").exists():
        state = "blocked"
    elif tasks and done == len(tasks):
        state = "all_done"
    else:
        state = "ready"
    _print(
        {
            "changeName": name,
            "changeDir": str(change),
            "schemaName": "spec-driven",
            "progress": {"total": len(tasks), "complete": done, "remaining": len(tasks) - done},
            "tasks": tasks,
            "taskTrackingConfigured": True,
            "state": state,
            "root": _root(),
        }
    )
    return 0


def _validate(name: str) -> int:
    # Like the real command, an unknown change is reported as invalid, not missing.
    specs = _changes_dir() / name / "specs"
    has_delta = specs.is_dir() and any(
        "## ADDED Requirements" in path.read_text(encoding="utf-8") for path in specs.rglob("*.md")
    )
    issues = [] if has_delta else [{"level": "ERROR", "path": "file", "message": NO_DELTAS}]
    passed = 1 if has_delta else 0
    totals = {"items": 1, "passed": passed, "failed": 1 - passed}
    _print(
        {
            "items": [
                {
                    "id": name,
                    "type": "change",
                    "valid": has_delta,
                    "issues": issues,
                    "durationMs": 1,
                }
            ],
            "summary": {"totals": totals, "byType": {"change": totals}},
            "version": "1.0",
            "root": _root(),
        }
    )
    return 0 if has_delta else 1


def _archive(name: str, scenario: dict[str, Any]) -> int:
    change = _changes_dir() / name
    if not change.is_dir():
        sys.stderr.write(f"Change '{name}' not found.\n")
        return 1
    date = scenario.get("archive_date") or datetime.datetime.now(datetime.UTC).date().isoformat()
    target = _changes_dir() / "archive" / f"{date}-{name}"
    if target.exists():
        sys.stderr.write(f"Archive '{target.name}' already exists.\n")
        return 1
    target.parent.mkdir(parents=True, exist_ok=True)
    change.rename(target)
    sys.stdout.write(f"Change '{name}' archived as '{target.name}'.\n")
    return 0


def _option(args: list[str], name: str) -> str | None:
    if name in args and args.index(name) + 1 < len(args):
        return args[args.index(name) + 1]
    return None


def _dispatch(args: list[str], scenario: dict[str, Any]) -> int:
    if args == ["--version"]:
        sys.stdout.write(str(scenario.get("version", DEFAULT_VERSION)) + "\n")
        return 0
    if args == ["list", "--json"]:
        return _list()
    change = _option(args, "--change")
    if args[:1] == ["status"] and change and "--json" in args:
        return _status(change)
    if args[:2] == ["instructions", "apply"] and change and "--json" in args:
        return _instructions_apply(change)
    if args[:1] == ["validate"] and len(args) > 1 and "--json" in args:
        return _validate(args[1])
    if args[:1] == ["archive"] and len(args) > 1:
        return _archive(args[1], scenario)
    sys.stderr.write(f"error: unknown command '{' '.join(args)}'\n")
    return 1


def main(argv: list[str]) -> int:
    state_dir = Path(argv[1])
    args = argv[2:]
    scenario = _load_scenario(state_dir)
    _record(state_dir, args)
    for override in scenario.get("overrides", []):
        match = override["match"]
        if args[: len(match)] == match:
            time.sleep(override.get("delay", 0.0))
            sys.stdout.write(override.get("stdout", ""))
            sys.stderr.write(override.get("stderr", ""))
            return int(override.get("exit_code", 0))
    return _dispatch(args, scenario)


if __name__ == "__main__":
    sys.exit(main(sys.argv))
