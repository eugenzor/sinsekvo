"""A controllable stand-in for the OpenSpec command line.

It is started by a small wrapper as ``fake_openspec.py <state-dir> <args...>``
and has no dependency on Sinsekvo. By default it derives its answers from the
``openspec/`` tree in the current directory, in the shapes OpenSpec 2.2.0
prints. ``<state-dir>/scenario.json`` can override the reported version and
the complete response of any command, and every invocation is appended to
``<state-dir>/invocations.jsonl`` together with the value of
``FAKE_OPENSPEC_ACTOR``, which a simulated agent sets so that tests can tell
its invocations from Sinsekvo's own.

With ``noise`` set in the scenario, every call also prints that marker on
standard error, and a failing call adds it as a member beside the members of
its JSON document (or as a line after its text) and is appended to
``<state-dir>/noisy-failures.jsonl``. Tests use it to show that Sinsekvo
stores no output of the programs it runs. It is off by default.

``new change`` and ``archive`` mutate the tree like the real commands:
archive merges the delta specifications into ``openspec/specs/`` the way
OpenSpec 2.2.0 does and moves the change directory unchanged into the
archive.
"""

import contextlib
import datetime
import io
import json
import os
import re
import sys
import time
from pathlib import Path
from typing import Any

DEFAULT_VERSION = "2.2.0"
LAST_MODIFIED = "2026-12-01T10:00:00.000Z"
TASK_LINE = re.compile(r"^\s*- \[( |x|X)\] (.*)$")
NO_DELTAS = "Change must have at least one delta. No deltas found."
SKIP_SPECS_INFO = (
    "skip_specs is set in .openspec.yaml: change declares no spec-level behavior changes, "
    "zero deltas accepted"
)
DELTA_HEADERS = tuple(
    f"## {operation} Requirements" for operation in ("ADDED", "MODIFIED", "REMOVED", "RENAMED")
)
REQUIREMENT = "### Requirement:"
ACTOR_VARIABLE = "FAKE_OPENSPEC_ACTOR"


def _load_scenario(state_dir: Path) -> dict[str, Any]:
    path = state_dir / "scenario.json"
    if not path.exists():
        return {}
    scenario = json.loads(path.read_text(encoding="utf-8"))
    assert isinstance(scenario, dict)
    return scenario


def _record(state_dir: Path, args: list[str]) -> None:
    entry = {"argv": args, "cwd": str(Path.cwd()), "actor": os.environ.get(ACTOR_VARIABLE)}
    with (state_dir / "invocations.jsonl").open("a", encoding="utf-8") as log:
        log.write(json.dumps(entry) + "\n")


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


def _skips_specs(change: Path) -> bool:
    metadata = change / ".openspec.yaml"
    if not metadata.exists():
        return False
    return any(
        line.strip() == "skip_specs: true"
        for line in metadata.read_text(encoding="utf-8").splitlines()
    )


def _artifact_states(change: Path) -> dict[str, str]:
    proposal = (change / "proposal.md").exists()
    specs = any((change / "specs").rglob("*.md")) if (change / "specs").is_dir() else False
    design = (change / "design.md").exists()
    tasks = (change / "tasks.md").exists()
    if _skips_specs(change):
        specs_state = "skipped"
    else:
        specs_state = "done" if specs else ("ready" if proposal else "blocked")
    return {
        "proposal": "done" if proposal else "ready",
        "specs": specs_state,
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
            "isPlanningComplete": all(state in ("done", "skipped") for state in states.values()),
            "isComplete": all(state in ("done", "skipped") for state in states.values()),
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


def _has_delta(specs: Path) -> bool:
    if not specs.is_dir():
        return False
    return any(
        line.rstrip() in DELTA_HEADERS
        for path in specs.rglob("*.md")
        for line in path.read_text(encoding="utf-8").splitlines()
    )


def _validate(name: str) -> int:
    # Like the real command, an unknown change is reported as invalid, not missing.
    change = _changes_dir() / name
    skip_specs = _skips_specs(change)
    has_delta = _has_delta(change / "specs") or skip_specs
    if skip_specs:
        issues = [{"level": "INFO", "path": "file", "message": SKIP_SPECS_INFO}]
    elif has_delta:
        issues = []
    else:
        issues = [{"level": "ERROR", "path": "file", "message": NO_DELTAS}]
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


def _fence_change(line: str, fence: str | None) -> tuple[str | None, bool]:
    """The fence after ``line`` and whether ``line`` was part of a fence."""
    stripped = line.lstrip(" ")
    run = stripped[: len(stripped) - len(stripped.lstrip(stripped[:1] or " "))]
    is_marker = len(run) >= 3 and run[0] in "`~"
    if fence is None:
        return (run, True) if is_marker else (None, False)
    if (
        is_marker
        and run[0] == fence[0]
        and len(run) >= len(fence)
        and not stripped[len(run) :].strip()
    ):
        return None, True
    return fence, True


def _split_blocks(lines: list[str]) -> tuple[list[str], list[list[str]], list[str]]:
    """Lines before the first requirement, the requirement blocks, and lines after them."""
    preamble: list[str] = []
    blocks: list[list[str]] = []
    trailer: list[str] = []
    fence: str | None = None
    for line in lines:
        fence, fenced = _fence_change(line, fence)
        header = not fenced and line.startswith("### ")
        section = not fenced and line.startswith("## ")
        if trailer or (section and blocks):
            trailer.append(line)
        elif header and line.startswith(REQUIREMENT):
            blocks.append([line])
        elif blocks:
            blocks[-1].append(line)
        elif not blocks:
            preamble.append(line)
    return preamble, [_trim(block) for block in blocks], trailer


def _trim(lines: list[str]) -> list[str]:
    trimmed = list(lines)
    while trimmed and not trimmed[-1].strip():
        trimmed.pop()
    return trimmed


def _name(block: list[str]) -> str:
    return block[0][len(REQUIREMENT) :].strip()


def _delta_sections(text: str) -> dict[str, list[list[str]]]:
    sections: dict[str, list[str]] = {}
    current: str | None = None
    fence: str | None = None
    for line in text.splitlines():
        fence, fenced = _fence_change(line, fence)
        if not fenced and line.startswith("## "):
            current = line.rstrip()[3:].split(" ")[0] if line.rstrip() in DELTA_HEADERS else None
            if current is not None:
                sections.setdefault(current, [])
            continue
        if current is not None:
            sections[current].append(line)
    parsed: dict[str, list[list[str]]] = {}
    for operation, lines in sections.items():
        if operation == "RENAMED":
            pairs = [
                line.strip() for line in lines if line.strip().startswith(("- FROM:", "- TO:"))
            ]
            parsed[operation] = [
                [pairs[index], pairs[index + 1]] for index in range(0, len(pairs) - 1, 2)
            ]
        else:
            parsed[operation] = _split_blocks(lines)[1]
    return parsed


def _renamed_name(entry: str) -> str:
    value = entry.split(":", 1)[1].strip().strip("`").strip()
    return value[len(REQUIREMENT) :].strip() if value.startswith(REQUIREMENT) else value


def _merge(change: Path, capability: str, delta: str, totals: dict[str, int]) -> None:
    target = Path.cwd() / "openspec" / "specs" / capability / "spec.md"
    if target.exists():
        preamble, blocks, trailer = _split_blocks(target.read_text(encoding="utf-8").splitlines())
    else:
        preamble = [
            f"# {capability} Specification",
            "",
            "## Purpose",
            "",
            f"TBD - created by archiving change {change.name}. Update Purpose after archive.",
            "",
            "## Requirements",
        ]
        blocks, trailer = [], []
    sections = _delta_sections(delta)
    for source, destination in sections.get("RENAMED", []):
        old, new = _renamed_name(source), _renamed_name(destination)
        for block in blocks:
            if _name(block) == old:
                block[0] = f"{REQUIREMENT} {new}"
                totals["renamed"] += 1
    for block in sections.get("REMOVED", []):
        remaining = [existing for existing in blocks if _name(existing) != _name(block)]
        totals["removed"] += len(blocks) - len(remaining)
        blocks = remaining
    for block in sections.get("MODIFIED", []):
        for index, existing in enumerate(blocks):
            if _name(existing) == _name(block):
                blocks[index] = block
                totals["modified"] += 1
    for block in sections.get("ADDED", []):
        if all(_name(existing) != _name(block) for existing in blocks):
            blocks.append(block)
            totals["added"] += 1
    text = "\n".join(_trim(preamble)) + "\n\n" + "\n\n".join("\n".join(b) for b in blocks) + "\n"
    if trailer:
        text += "\n" + "\n".join(trailer) + "\n"
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(text, encoding="utf-8")


def _archive(name: str, scenario: dict[str, Any], as_json: bool) -> int:
    change = _changes_dir() / name
    if not change.is_dir():
        message = f"Change '{name}' not found."
        if as_json:
            _print(
                {
                    "archive": None,
                    "root": _root(),
                    "status": [
                        {
                            "severity": "error",
                            "code": "archive_change_not_found",
                            "message": message,
                        }
                    ],
                }
            )
        else:
            sys.stderr.write(f"Error: {message}\n")
        return 1
    date = scenario.get("archive_date") or datetime.datetime.now(datetime.UTC).date().isoformat()
    target = _changes_dir() / "archive" / f"{date}-{name}"
    if target.exists():
        sys.stderr.write(f"Archive '{target.name}' already exists.\n")
        return 1
    skip_specs = _skips_specs(change)
    totals = {"added": 0, "modified": 0, "removed": 0, "renamed": 0}
    if not skip_specs and (change / "specs").is_dir():
        for path in sorted((change / "specs").rglob("spec.md")):
            capability = path.parent.relative_to(change / "specs").as_posix()
            _merge(change, capability, path.read_text(encoding="utf-8"), totals)
    target.parent.mkdir(parents=True, exist_ok=True)
    change.rename(target)
    if as_json:
        archive: dict[str, Any] = {
            "change": name,
            "archivedAs": target.name,
            "path": str(target),
            "specsUpdated": not skip_specs,
        }
        if not skip_specs:
            archive["totals"] = totals
        _print({"archive": archive, "root": _root()})
    else:
        sys.stdout.write(f"Change '{name}' archived as '{target.name}'.\n")
    return 0


def _new_change(name: str) -> int:
    change = _changes_dir() / name
    sys.stdout.write(f"- Creating change '{name}' with schema 'spec-driven'...\n")
    if change.exists():
        sys.stderr.write(f"Error: Change '{name}' already exists at {change}\n")
        return 1
    change.mkdir(parents=True)
    created = datetime.datetime.now(datetime.UTC).date().isoformat()
    (change / ".openspec.yaml").write_text(
        f"schema: spec-driven\ncreated: {created}\n", encoding="utf-8"
    )
    sys.stdout.write(f"Created change '{name}' at openspec/changes/{name}/\n")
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
    if args[:1] == ["archive"] and len(args) > 1 and "--yes" in args:
        return _archive(args[1], scenario, "--json" in args)
    if args[:2] == ["new", "change"] and len(args) == 3:
        return _new_change(args[2])
    sys.stderr.write(f"error: unknown command '{' '.join(args)}'\n")
    return 1


def _respond(args: list[str], scenario: dict[str, Any]) -> int:
    for override in scenario.get("overrides", []):
        match = override["match"]
        if args[: len(match)] == match:
            time.sleep(override.get("delay", 0.0))
            sys.stdout.write(override.get("stdout", ""))
            sys.stderr.write(override.get("stderr", ""))
            return int(override.get("exit_code", 0))
    return _dispatch(args, scenario)


def _noisy(state_dir: Path, args: list[str], scenario: dict[str, Any], noise: str) -> int:
    """Respond with ``noise`` on standard error and beside the output of a failing call."""
    captured = io.StringIO()
    with contextlib.redirect_stdout(captured):
        code = _respond(args, scenario)
    output = captured.getvalue()
    sys.stderr.write(noise + "\n")
    if code != 0:
        try:
            document = json.loads(output)
        except json.JSONDecodeError:
            document = None
        if isinstance(document, dict):
            output = json.dumps({**document, "noise": noise}, indent=2) + "\n"
        else:
            output += noise + "\n"
        entry = {"argv": args, "actor": os.environ.get(ACTOR_VARIABLE), "exitCode": code}
        with (state_dir / "noisy-failures.jsonl").open("a", encoding="utf-8") as log:
            log.write(json.dumps(entry) + "\n")
    sys.stdout.write(output)
    return code


def main(argv: list[str]) -> int:
    state_dir = Path(argv[1])
    args = argv[2:]
    scenario = _load_scenario(state_dir)
    _record(state_dir, args)
    noise = scenario.get("noise")
    if isinstance(noise, str):
        return _noisy(state_dir, args, scenario, noise)
    return _respond(args, scenario)


if __name__ == "__main__":
    sys.exit(main(sys.argv))
