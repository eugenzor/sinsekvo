"""The verify skill: its inputs, its rules and its evidence examples."""

import pytest

from sinsekvo.execution.gates import verification_exit
from sinsekvo.verification.evidence import VerificationEvidence, parse_evidence
from tests.fixtures.bundle_rules import OTHER_VERIFY_SKILLS, normalized
from tests.fixtures.instructions import (
    InstructionFile,
    bundled_instructions,
    check_file,
    evidence_examples,
    instruction,
)


@pytest.fixture(scope="module")
def verify() -> InstructionFile:
    return instruction(bundled_instructions(), "skill", "sinsekvo-verify")


@pytest.fixture(scope="module")
def examples(verify: InstructionFile) -> list[VerificationEvidence]:
    parsed = []
    for number, (raw, _) in enumerate(evidence_examples(verify.body), 1):
        document = parse_evidence(raw, f"sinsekvo-verify example {number}")
        assert isinstance(document, VerificationEvidence)
        parsed.append(document)
    return parsed


def test_item_inputs_are_named(verify: InstructionFile) -> None:
    text = normalized(verify.body)

    for member in (
        "`prompt`",
        "`criteria`",
        "`initiative`",
        "`changeId`",
        "`checks`",
        "`fingerprint`",
        "`evidencePath`",
        "`priorOutcomes`",
    ):
        assert f"| {member} |" in text, member
    assert "`proposal.md`, `design.md`, the delta specifications under `specs/` and `tasks.md`" in (
        text
    )
    assert "the actual implementation" in text
    assert (
        "Checked task boxes, the implementer's report and a green test run that tests nothing "
        "relevant prove nothing" in text
    )
    for aspect in ("Completeness and scope", "Correctness", "regressions", "security problems"):
        assert aspect in text, aspect


def test_final_stage_is_distinguished(verify: InstructionFile) -> None:
    text = normalized(verify.body)

    assert "### The final stage" in verify.body
    assert "its goal and its acceptance criteria, which are your `criteria`" in text
    assert "every entry of `priorOutcomes`: the archive of each item's change" in text
    assert "that the items work together" in text
    assert "a new approved plan item" in text


def test_checks_are_run_and_recorded_exactly(verify: InstructionFile) -> None:
    text = normalized(verify.body)

    assert "with exactly the argument array `checks` gives" in text
    assert "Do not append options, pipes or redirections" in text
    assert "not even to print the exit code" in text
    assert "a chained command may be denied where the plain one is allowed" in text
    assert "An empty list of configured checks waives nothing" in text
    assert "the verdict is `blocked`: say what is missing" in text
    assert "openspec validate <change-id> --type change --strict --json" in verify.body
    assert "the argument array as you ran it, the exit code, and the time before and after" in text
    assert "If a configured check cannot be run at all, the verdict cannot be `passed`" in text


def test_criteria_and_verdict_rules(verify: InstructionFile) -> None:
    text = normalized(verify.body)

    assert "Every criterion of `run context` exactly once" in text
    assert "copied character for character" in text
    assert (
        "`passed`: every check exited with 0, every criterion is met with evidence, and no "
        "finding of severity `critical` or `major` remains" in text
    )
    assert "Report at least one finding" in text
    assert "Missing evidence is never `passed`" in text
    assert "Read a criterion in its plain meaning" in text
    assert "is a finding and not by itself an unmet criterion" in text
    assert "`major` when ordinary use reaches it, `minor` when only a contrived input does" in text
    assert "the correction would need more than the approved scope" in text


def test_fingerprint_is_taken_last(verify: InstructionFile) -> None:
    text = normalized(verify.body)

    assert "## The fingerprint, taken last" in verify.body
    assert "take the fingerprint after the last check" in text
    assert "Run `sinsekvo run context` again" in text
    assert "advises adding them to `.gitignore`" in text
    assert "Start the verification over, once" in text
    assert "Copy the whole `fingerprint` object into the evidence, unchanged" in text


def test_verification_changes_nothing_it_judges(verify: InstructionFile) -> None:
    text = normalized(verify.body)

    assert "You write exactly one file: the evidence document at the `evidencePath`" in text
    assert "Do not edit application code or tests, not even to fix an obvious defect" in text
    assert "A defect is a finding" in text
    assert "Do not edit OpenSpec artifacts or specifications, and do not mark a task done" in text
    assert "Do not edit `plan.md`, a completion line" in text
    assert "Do not archive a change" in text


def test_only_run_context_is_named(verify: InstructionFile) -> None:
    findings = check_file(verify)

    assert findings.problems == []
    assert findings.command_paths == {"run context"}
    assert {"--final", "--json"} == findings.options
    assert findings.openspec_paths == {("validate",)}


def test_verification_is_native(verify: InstructionFile) -> None:
    text = normalized(verify.body)

    assert "This skill is the whole verification workflow" in text
    assert "neither one of OpenSpec nor one of your host" in text
    assert "it is not the verdict" in text
    for other in OTHER_VERIFY_SKILLS:
        assert other not in verify.text


def test_examples_are_passed_and_failed_items_and_a_passed_final(
    examples: list[VerificationEvidence],
) -> None:
    assert [(example.item_id, example.outcome) for example in examples] == [
        ("001", "passed"),
        ("001", "failed"),
        ("002", "failed"),
        (None, "passed"),
    ]
    assert {example.schema_version for example in examples} == {2}
    assert examples[3].fingerprint.change is None
    assert examples[0].fingerprint.change is not None


def test_passed_examples_satisfy_the_verification_gate(
    examples: list[VerificationEvidence],
) -> None:
    for example in (examples[0], examples[3]):
        failure = verification_exit(
            example,
            checks=[list(check.argv) for check in example.checks],
            criteria=[result.criterion for result in example.criteria],
            current=example.fingerprint,
        )

        assert failure is None
        assert example.checks
        assert all(result.result == "met" for result in example.criteria)


def test_failed_example_carries_a_finding_for_the_repair(
    examples: list[VerificationEvidence],
) -> None:
    failed = examples[1]

    assert [finding.severity for finding in failed.findings] == ["major"]
    assert failed.findings[0].file == "reports/csv_writer.py"
    assert failed.findings[0].line == 31
    assert failed.findings[0].origin == "item"
    assert failed.outside_files() == []
    assert [result.result for result in failed.criteria] == ["unmet", "met"]
    failure = verification_exit(
        failed,
        checks=[list(check.argv) for check in failed.checks],
        criteria=[result.criterion for result in failed.criteria],
        current=failed.fingerprint,
    )
    assert failure is not None
    assert failure.code == "gate.blocking_findings"


def test_examples_use_the_criteria_of_the_propose_example(
    examples: list[VerificationEvidence],
) -> None:
    propose = instruction(bundled_instructions(), "skill", "sinsekvo-propose")

    for example in examples:
        for result in example.criteria:
            assert f"- {result.criterion}\n" in propose.body


def test_worker_report_names_the_model_rule(verify: InstructionFile) -> None:
    text = normalized(verify.body)

    assert "the model identifier your host context states for you, or `unknown`" in text
    assert "the path of the evidence file" in text


def test_failed_example_outside_the_item_names_the_file_to_repair(
    examples: list[VerificationEvidence],
) -> None:
    outside = examples[2]

    assert [finding.origin for finding in outside.findings] == ["outside"]
    assert outside.outside_files() == ["tests/fixtures/report_tables.py"]
    assert "3 of 20 times alone" in outside.findings[0].message
    assert "keep every assertion of the test" in outside.findings[0].message
    assert [check.result for check in outside.checks] == ["failed", "passed"]
    assert [result.result for result in outside.criteria] == ["met", "met"]


def test_failing_checks_are_classified_by_origin(verify: InstructionFile) -> None:
    text = normalized(verify.body)

    assert "## Failures the item did not cause" in verify.body
    assert "decide for every failing check and every regression whether the item caused it" in text
    assert "Run the failing test alone, several times" in text
    assert "the configured check stays recorded as failed in `checks`" in text
    assert "Compare the files of the failure" in text
    assert "with the files the item changed" in text
    assert "Suggest no repair of that test" in text
    assert 'When you cannot show which, the origin is `"item"`' in text


def test_verdict_rule_for_failures_outside_the_item(verify: InstructionFile) -> None:
    text = normalized(verify.body)

    assert (
        "for a failure the item did not cause, in a file that a pattern of "
        "`adaptiveRepair.paths` matches while `adaptiveRepair.remaining` is at least 1" in text
    )
    assert (
        "a failure the item did not cause whose repair needs a file that no pattern matches, "
        "or `remaining` is 0" in text
    )
    assert "for a repair outside the policy, name the file and the repair" in text
    assert "The repair policy is the `adaptiveRepair` member of the run context alone" in text


def test_recorded_repairs_are_reviewed(verify: InstructionFile) -> None:
    text = normalized(verify.body)

    assert "## Recorded adaptive repairs" in verify.body
    assert "review the change of every repaired file with `git diff HEAD`" in text
    assert (
        "A repair that removes, skips or weakens what a test asserts about specified behavior, "
        'or that changes specified behavior, is a `major` finding with the origin `"item"`' in text
    )
    assert "When `recorded` is empty, there is nothing to review" in text
