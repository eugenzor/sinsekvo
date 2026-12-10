# Release preconditions

The checks that sections 17 and 19 of the specification require before Sinsekvo is released, with
their state on 2026-12-07 and the evidence for each. Nothing has been uploaded, tagged, pushed or
released: publishing is the owner's decision. `tests/unit/test_release_document.py` checks that
every precondition and open decision has its entry and that every piece of evidence exists.

## Preconditions

| Precondition | State | Evidence |
| --- | --- | --- |
| Package name | verified | The read-only lookup below, 2026-12-07 |
| License | verified | `LICENSE` (MIT) and `License-Expression: MIT` in the wheel, `tests/integration/test_packaging.py::test_wheel_metadata_is_complete`; final confirmation is an open decision |
| Compatibility matrix | verified | `docs/compatibility.md`, `tests/unit/test_documentation.py::test_compatibility_matrix_agrees_with_the_package_and_the_record` |
| Security checks | verified | `tests/unit/test_security_static.py::test_package_has_no_shell_process_start_or_network_client`, `tests/integration/test_no_network.py::test_every_command_runs_without_a_network_attempt`, `tests/integration/test_stored_records.py::test_no_token_environment_value_or_program_output_is_stored`, `tests/integration/test_entry_points.py::test_unsafe_plan_ids_are_refused` |
| Dependency audit | verified | The audit below, 2026-12-07; the `audit` job of `.github/workflows/ci.yml` |
| Acceptance audit | verified | `docs/acceptance.md`, `tests/unit/test_acceptance_audit.py::test_acceptance_matrix_is_complete` |
| Specification review | verified | `docs/spec-review.md`, `tests/unit/test_spec_review.py::test_review_covers_every_section` |
| Clean-environment installation | verified | `tests/contract/test_clean_install.py::test_init_and_doctor_in_a_fresh_openspec_repository` |
| Minimum dependency versions | verified | The run below, 2026-12-07; the `minimum-dependencies` job of `.github/workflows/ci.yml` |

## Package name

On 2026-12-07 at 20:09 UTC, three unauthenticated read requests were made with `curl`:

| Address | Response |
| --- | --- |
| `https://pypi.org/pypi/sinsekvo/json` | HTTP 404 |
| `https://pypi.org/simple/sinsekvo/` | HTTP 404 |
| `https://test.pypi.org/pypi/sinsekvo/json` | HTTP 404 |

No project named `sinsekvo` existed on PyPI or TestPyPI at that time. The lookup registered,
reserved and uploaded nothing. What it does not establish: a name is reserved only by the first
upload, so another project can still take it before then, and PyPI may refuse a name it considers
too similar to an existing project or otherwise prohibited. Repeat the lookup immediately before
the first upload.

## License

`LICENSE` holds the MIT license, and the package metadata declares the license expression `MIT`
with that file. Section 19 of the specification lists the license as pending the owner's decision,
so it is verified as configured but remains an open decision until the owner confirms it.

## Dependency audit

On 2026-12-07, `uv audit --locked --preview-features audit-command` (uv 0.12.3, OSV advisory
database) reported for the committed `uv.lock`:

```text
Found no known vulnerabilities and no adverse project statuses in 25 packages
```

The audit covers the runtime and the development dependencies and exits with code 0. The CI job
`audit` repeats it on every pull request and fails on a reported
vulnerability. If an advisory is reported that does not apply to Sinsekvo, record it in this
section with its ID and the reason, and pass its ID to the audit with `--ignore`; otherwise upgrade the package in the
lock.

## Minimum dependency versions

The declared minimums are `markdown-it-py>=3.0`, `pydantic>=2.7`, `pyyaml>=6.0.1` and
`typer>=0.28`. They were found by installing the lowest allowed versions on Python 3.12 and raising
each minimum that failed:

- PyYAML 6.0 has no wheel for Python 3.12 and fails to build from source; 6.0.1 is the first
  release that installs.
- Typer releases before 0.28.0 fail the test suite: 0.27 and earlier have no `typer.exceptions`,
  which the command line's error handling uses, and 0.26 and earlier also print the help of
  `run start` with its option names truncated.

On 2026-12-07 the commands of the `minimum-dependencies` job ran in a copy of the working tree
outside the repository, with both `REQUIRE` variables set. The one difference from the CI job is
the OpenSpec release: the job installs the pinned 2.2.0, and the local run used the installed
2.3.0, the other tested release (installing a second release system-wide was not done):

```bash
uv venv --python 3.12 .minimum
uv pip install --python .minimum --no-build --resolution lowest-direct -r pyproject.toml "pytest>=8.0"
uv pip install --python .minimum --no-deps .
.minimum/bin/python -m pytest
```

They installed Python 3.12.13 with markdown-it-py 3.0.0, pydantic 2.7.0 (pydantic-core 2.18.1),
PyYAML 6.0.1, Typer 0.28.0 and pytest 8.0.0, every dependency from a wheel (`--no-build`; only
Sinsekvo itself was built). The whole suite, contract and packaging tests included, ran: 2998
passed and 3 failed. The failures were fixed and their modules run again on the same versions,
where they passed:

- `test_wheel_metadata_is_complete` parsed the wheel's UTF-8 metadata as ASCII; it failed in every
  environment and now decodes it first.
- The two schema tests compared the bundled JSON Schemas byte for byte with a rendering by the
  installed Pydantic. Pydantic 2.7 renders the same models with other keywords (`enum` beside
  `const`, no `propertyNames`). The members of every schema are now compared on every version, and
  the byte comparison runs only with the locked Pydantic; on the minimum versions it is the one
  skipped test.

## Owner decisions

These remain open; nothing in this repository makes them:

| Decision | Notes |
| --- | --- |
| Confirm the MIT license | Section 19: "MIT, pending owner decision". |
| Trademark check of the name | No trademark search was made; the PyPI lookup says nothing about trademarks. |
| Publish, tag and create a release | Whether and when to upload to PyPI, tag the version and create a release. |

## Follow-up after the release

The bundled skills, command wrappers and worker templates are released as the versions the
recorded real session ran (design D6 of this change). The deviations of `docs/spec-review.md` that
only new instructions can close are the first change after the release: the apply skill should
forbid overriding the effort as explicitly as the model (DEV-09); `sinsekvo-verify` should verify
the stated reason of a spec-free change (DEV-14), receive the recorded baseline (DEV-22) and run
configured checks without shell interpretation where the host allows it (DEV-30); verification
evidence could gain artifact references and recorded alternative evidence (DEV-23, DEV-24). Each
needs new asset versions and a new real session.

## Release steps

For the owner, in order. None of them has been performed.

1. Decide the open questions above: the license, the trademark check, and whether to publish.
2. Repeat the name lookup and `uv audit --locked --preview-features audit-command`; record both
   here.
3. Replace every "not published" statement: the changelog entry's "Unreleased" by the release
   date, the specification's status row, and the installation section and known limitations of
   the README (DEV-01 in `docs/spec-review.md`); update their checks in
   `tests/fixtures/documents.py` (`CURRENT_STATUS`, `changelog_problems`) in the same change.
4. Make sure CI is green on every job of a pull request whose head is the commit to release;
   CI runs only on pull requests, not on pushes.
5. Build the distributions from a clean checkout of that commit with `uv build`.
6. Check them: install the wheel into a new environment with `uv tool install` and run
   `sinsekvo --version`, `sinsekvo init` and `sinsekvo doctor` in a fresh OpenSpec repository.
7. Upload the wheel and the sdist to PyPI.
8. Tag the commit `v0.1.0`, push the tag and create the release on GitHub.
