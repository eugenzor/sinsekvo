# large-plan-responsiveness Specification

## Purpose

Keeps the ordinary read-only views of a plan responsive for initiatives with hundreds of items, as section 14 of the specification requires, by a measured time limit.

## Requirements

### Requirement: Views of a 300-item plan finish within two seconds
`sinsekvo status`, `sinsekvo list` and `sinsekvo run reconcile`, in text and with `--json`, SHALL each finish within two seconds of wall-clock time, process start included, on a plan with 300 items, both before any item has started and after every item is completed and the plan is accepted.

#### Scenario: Plan that has not started
- **WHEN** a valid, approved plan with 300 items has no item started and `status`, `status --json`, `list`, `list --json` and `run reconcile --json` are run
- **THEN** each command exits with code 0 within two seconds and reports 300 items, none completed

#### Scenario: Fully completed plan
- **WHEN** all 300 items of the plan are recorded as completed with their archives, verification evidence, completion intents and checked boxes, final acceptance is recorded, and the same commands are run
- **THEN** each command exits with code 0 within two seconds, reports 300 of 300 items completed and reports no drift

#### Scenario: The measured plan is consistent
- **WHEN** the completed 300-item plan of the measurement is inspected with `run reconcile --json`
- **THEN** it reports no finding, so the measured time is that of a consistent plan and not of an early refusal
