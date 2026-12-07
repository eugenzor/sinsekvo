The sessions that led to this record exposed the defects below. Each was fixed at its cause and
has a regression test; the recorded session ran with the fixes in place.

### 1. The run was started without an owner process

- **Symptom.** The first apply session started its run without `--owner-pid`. After the session
  was killed, the repository lock named no owner, so the next apply could not prove it abandoned
  and would have needed the developer's confirmation to take it over.
- **Cause.** The apply skill had the agent read the session's process ID with
  `ps -o pid=,comm= -p "$PPID"` and, if that "prints something else or nothing", omit the option.
  Claude Code matches a command that contains a shell variable only against a permission rule that
  states the whole command, never against a prefix rule such as `Bash(ps:*)`. The lookup was
  denied, and the skill's fallback dropped the owner without a word.
- **Fix.** `sinsekvo-apply` now fixes the lookup as one command, character for character, has the
  agent pass the number as digits, forbids shell variables in every other command, and has the
  agent tell the developer what a run without an owner means when the lookup is denied. The
  harness allows the lookup as the whole command.
- **Tests.** `test_owner_lookup_is_one_exact_command_and_its_denial_is_reported`
  (`tests/unit/test_skill_apply.py`) guards the wording of the skill.
  `test_only_the_owner_lookup_contains_a_shell_variable`
  (`tests/unit/test_bundle_instructions.py`) keeps shell variables out of every other command,
  and `test_owner_lookup_of_the_skill_is_allowed_as_the_whole_command`
  (`tests/unit/test_smoke_phases.py`) keeps the harness rule equal to the skill's command.

### 2. A worker's effort was reported as a number and blocked the stage

- **Symptom.** The explore stage of item 001 did its work, and the transition then blocked the
  item with `provenance.mismatch`: "effort '30' was reported, 'high' requested". A provenance
  mismatch is not retried under the same approval, so the plan could not continue.
- **Cause.** The design assumed that the host exposes no effort to a worker. Claude Code states
  one, but as a number on its own scale. The worker templates asked for "the reasoning effort your
  host context states", the worker answered `30`, and the apply skill passed whatever effort a
  worker reported as `--observed-effort`. The command line compares the observed effort with the
  requested level as text, as specified; a number is not an observation of a level.
- **Fix.** The five worker templates (version 2) ask for the effort as a level name and for
  `unknown` when the host states a number or another scale. `sinsekvo-apply` passes
  `--observed-effort` only for a level name of the kind `run next` reports. The command line is
  unchanged on purpose: a reported effort that differs from the requested one blocks, as
  specified, so the fix is in what is reported.
- **Tests.** `test_effort_is_reported_only_as_a_level_name`
  (`tests/unit/test_workers_and_wrappers.py`) and `test_observed_settings`
  (`tests/unit/test_skill_apply.py`).

### 3. Chained commands were denied where the plain ones were allowed

- **Symptom.** The orchestrator's preflight (`sinsekvo doctor --json; echo "exit=$?"; …`) and a
  worker's `python -m pytest -q …; echo "exit=$?"` were denied. The orchestrator repeated its
  commands one by one; the worker gave up on the test run and reported that the tests had not
  been run.
- **Cause.** The skills showed several commands in one block and did not say how to run them. A
  chained command, or one with `$?`, is matched against no prefix rule, so under a narrow
  allow-list it is denied although each of its parts is allowed.
- **Fix.** Every skill and worker template now has the agent run each command on its own, written
  plainly, without chaining, shell variables, pipes or redirections. The worker templates and
  `sinsekvo-apply` also say that a denied chained command is not a blocker but is to be run in
  parts. The instruction checker reports a chained or piped `sinsekvo` command in an instruction.
- **Tests.** `test_commands_are_run_plainly` (`tests/unit/test_bundle_instructions.py`, every
  skill and template), `test_commands_are_run_plainly_and_a_denied_chain_is_split`
  (`tests/unit/test_workers_and_wrappers.py`), `test_commands_are_run_one_by_one`
  (`tests/unit/test_skill_apply.py`), `test_checks_are_run_and_recorded_exactly`
  (`tests/unit/test_skill_verify.py`) and `test_chained_or_piped_invocation_is_reported`
  (`tests/unit/test_instruction_checker.py`).

### 4. An item criterion about the merged specification blocked verification

- **Symptom.** Item 001 was explored, proposed and implemented, and its verification found every
  behavior correct and both checks passing. The verifier still reported `blocked`: the plan's
  criterion "The specification `openspec/specs/lending/spec.md` exists and describes …" was unmet,
  and nothing within the item's scope could meet it.
- **Cause.** The propose session had written that criterion into the plan. `sinsekvo-propose` did
  not say when item criteria are judged: at the item's verification, while its change is still
  active and before the archive merges its specifications into `openspec/specs/`.
- **Fix.** `sinsekvo-propose` now states this and forbids item criteria about `openspec/specs/` or
  the archive; the initiative's criteria, judged after every archive, may refer to the merged
  specifications.
- **Tests.** `test_propose_keeps_item_criteria_checkable_before_the_archive`
  (`tests/unit/test_skills_initiative.py`).

### 5. A revised plan with a started item could not be recorded

- **Symptom.** After the plan was revised to repair the criterion of defect 4,
  `sinsekvo plan record lending --activity proposal` exited with 2:
  "[plan.change_id.openspec_collision] change ID `sv-lending-001-borrow-and-return` equals an
  OpenSpec change that this plan does not own". `sinsekvo plan validate` reported the same plan
  as valid.
- **Cause.** A defect of the command line. `plan record` validated the plan without the changes
  that the plan's runtime state records as owned, so the active change of a started item counted
  as a foreign one. `plan validate`, `plan approve` and the run commands apply that ownership.
- **Fix.** `plan record` passes the recorded ownership to the validation
  (`record_activity` in `src/sinsekvo/plans/service.py`, called from `src/sinsekvo/cli.py`). The
  requirement "Change ID collisions with OpenSpec changes" of `plan-validation` now names
  `plan record`.
- **Tests.** `test_revised_plan_with_a_started_item_is_recorded` and
  `test_change_the_plan_does_not_own_still_collides_when_recording`
  (`tests/integration/test_plan_record_cli.py`).

### 6. An undecided edge case stopped the plan

- **Symptom.** The explore worker of item 003 found that three criteria of the report cannot all
  hold for a book titled `OVERDUE` or a member whose name contains a line break, reported that
  as a scope conflict, and the orchestrator recorded the stage as blocked. The plan stopped for
  an input no ordinary use reaches.
- **Cause.** The explore template called "anything that keeps the item from being delivered as
  approved" a scope conflict, and the apply skill stopped for every unresolved requirement. The
  specification stops for material conflicts and has low-risk assumptions recorded instead. The
  exploration's findings also reached nobody: the propose worker was not given them.
- **Fix.** The explore template distinguishes a material conflict from an edge case, which is
  settled with the most conservative assumption and reported as a minor finding. The apply skill
  says the same about its stop conditions and passes the exploration evidence to the propose
  worker, whose template has it state the assumptions in the design. `sinsekvo-verify` reads a
  criterion in its plain meaning for the input the prompt and the specification address, and
  `sinsekvo-propose` asks for criteria that say what they cover.
- **Tests.** `test_only_material_conflicts_stop_an_item`
  (`tests/unit/test_workers_and_wrappers.py`), `test_stop_conditions` and `test_delegation`
  (`tests/unit/test_skill_apply.py`), `test_criteria_and_verdict_rules`
  (`tests/unit/test_skill_verify.py`) and
  `test_propose_keeps_item_criteria_checkable_before_the_archive`
  (`tests/unit/test_skills_initiative.py`).

### 7. A denied script for writing a file ended the archive stage

- **Symptom.** The archive worker of item 003 tried to create the merged specification with a
  `python3 -c` script, the host denied the command, and the worker reported the stage as blocked.
  Earlier workers had used `sed -i` and scripts in the same way and, when denied, had fallen back
  to the file tools.
- **Cause.** The worker templates said nothing about how to write files, and their rule for a
  denied action ("stop and report") did not separate a denied shortcut from a denied action. A
  script that writes a file is covered by no permission rule that names the file.
- **Fix.** Every worker template has the worker read, create and change files with the host's
  file tools, says that a denied shell shortcut for a file operation is not a blocker, and names
  what is: a denial of the file tool on a file of the stage, or of a program the stage has to run.
  The archive template has the merged specification written with the file tools.
- **Tests.** `test_commands_are_run_plainly_and_a_denied_chain_is_split` and
  `test_archive_merges_exactly_and_forbids_skipping` (`tests/unit/test_workers_and_wrappers.py`).

### 8. A task that prescribed an ad-hoc command stopped an item

- **Symptom.** The proposal of item 003 contained a task whose check was
  `python -c "from shelf import loan_report"`. The host denied the command, the apply worker left
  the task unmarked although a passing pytest test covered the same import, and the item was
  blocked.
- **Cause.** After the fix of defect 7 the worker templates called every denied "program your
  stage has to run" a blocker, and nothing told the propose worker that the implementation runs
  under the developer's permission rules.
- **Fix.** The propose template asks for tests or the project's configured checks in tasks, not
  ad-hoc commands. The apply template has the worker run a permitted check that shows the same
  thing, mark the task and report the substitution. Every template says that this holds for
  checks only, never for a command that changes something, and counts as a blocker a check that
  no permitted test or configured check can replace. The harness allow-list is unchanged.
- **Tests.** `test_task_checks_are_tests_or_configured_checks` and
  `test_commands_are_run_plainly_and_a_denied_chain_is_split`
  (`tests/unit/test_workers_and_wrappers.py`).

### Found by the independent review, before the recorded session

A reviewer that wrote none of the code read the skills against the command line. Two instructions
of `sinsekvo-apply` were wrong for situations no session had reached; both were corrected before
the session of this record ran.

- **A withdrawn approval looked like a first approval.** When the command line withdraws an
  approval because the plan changed, `sinsekvo status` reports `approvedDigest: null`, which the
  approval table read as "no approval yet" and approved without a question. The skill now tells a
  plan that was never approved (`persisted` is `null`) from one whose approval was withdrawn, and
  asks for the developer's confirmation of the changed plan. Test:
  `test_withdrawn_approval_is_a_changed_plan_not_a_new_one` (`tests/unit/test_skill_apply.py`).
- **A refused `started` could repeat forever.** The skill said the command line records every
  refusal with exit code 3 and sent the agent back to `run next`. `config.changed_during_run`
  records nothing, so `run next` offers the same stage again. The skill now ends the run for that
  code and stops after the same refusal twice. Test: `test_refused_start_of_a_stage_cannot_loop`
  (`tests/unit/test_skill_apply.py`).

The review also led to a stricter instruction checker (commands named without the program,
required options in complete commands, chained commands, error codes and JSON members checked
against the source) and to a harness that kills the first apply session only after the worker has
begun to change files, reads every delegation message for the run token, and checks the record for
the user and host names.

### Findings about the harness, not about the product

- **User settings widened the allow-list.** With `--permission-mode dontAsk` and a short
  `--allowedTools` list, nothing was denied: the allow rules of the user's own settings are added
  to the list. The sessions therefore run with `--setting-sources project,local`, and OpenSpec's
  skills are installed in the disposable repository, because user-scope skills are then not
  loaded either.
- **OpenSpec's skills need a rule.** A skill that declares `allowed-tools`, as OpenSpec's do, is
  denied without a `Skill(<name>)` rule. In the session that showed this, the worker reported the
  denial, the orchestrator recorded the stage as blocked with evidence, released the lock and
  reported, and the next apply resumed the blocked item: the path the skills prescribe for a
  denied action.
