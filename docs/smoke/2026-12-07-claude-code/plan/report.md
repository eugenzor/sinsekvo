# Lending books from the Shelf library: final report

Accepted: all three items are verified and archived, and the final verification of the
initiative passed with every acceptance criterion met.

## Approved revision

Revision 1, digest `sha256:769f56d845ef4af9a1c030e9430daf7a5f72ab9e7025ddd7a10cfa1809f50763`.

## Outcomes

- **001 Borrow and return books.** `Library` gained `borrow_book`, `return_book` and `loans`,
  with the frozen record `Loan` and the errors `BookOnLoanError` and `BookNotOnLoanError`;
  `remove_book` refuses a book that is on loan. The `lending` capability was created, with
  21 tests in `tests/test_lending.py`.
- **002 Overdue loans.** `Library.overdue_loans(on)` returns the current loans whose due date
  is strictly before the given day, in the order of `loans()`. Four requirements were added
  to the `lending` capability and 15 tests to `tests/test_lending.py`.
- **003 Loans report.** The new module `shelf/report.py` holds `loans_report(library, on)`,
  which writes one line per current loan and marks the overdue ones with `OVERDUE`, or
  returns `No loans.`. It is exported from `shelf`, named in `README.md`, specified in the
  new `loans-report` capability and covered by 21 tests in `tests/test_report.py`.

## OpenSpec archives

- 001: `openspec/changes/archive/2026-12-07-sv-lending-001-borrow-and-return`
- 002: `openspec/changes/archive/2026-12-07-sv-lending-002-overdue-loans`
- 003: `openspec/changes/archive/2026-12-07-sv-lending-003-loans-report`

## Check results

| Verification | Command | Result |
| --- | --- | --- |
| Item 001 | `python -m pytest -q` | passed (27 tests) |
| Item 001 | `openspec validate sv-lending-001-borrow-and-return --type change --strict --json` | passed |
| Item 002 | `python -m pytest -q` | passed (42 tests) |
| Item 002 | `openspec validate sv-lending-002-overdue-loans --type change --strict --json` | passed |
| Item 003 | `python -m pytest -q` | passed (63 tests) |
| Item 003 | `openspec validate sv-lending-003-loans-report --type change --strict --json` | passed |
| Final | `python -m pytest -q` | passed (63 tests) |
| Final | `python -m pytest -q tests/test_library.py` | passed (6 tests) |
| Final | `openspec validate --specs --strict --json` | passed |

## Criterion coverage

1. **A member can borrow a book that is in the library and not on loan, and return it later;
   while it is on loan the book cannot be borrowed again or removed.** Met.
   `test_borrow_book_returns_loan`, `test_return_book_ends_loan`,
   `test_returned_book_can_be_borrowed_again`, `test_borrow_book_on_loan` and
   `test_remove_book_on_loan_is_refused` in `tests/test_lending.py`; `borrow_book` and
   `remove_book` in `shelf/library.py` refuse an ISBN that has a current loan.
2. **Every loan carries the due date that was given when the book was borrowed.** Met.
   `Loan` is a frozen dataclass built by `borrow_book` from the given `due`;
   `test_borrow_book_returns_loan` and `test_loan_is_frozen`.
3. **Given a day, the library returns exactly the current loans whose due date lies before
   that day.** Met. `overdue_loans` filters `loans()` with a strict comparison;
   `test_overdue_loans_are_exactly_the_loans_due_before_the_day`, the three boundary tests
   around the due date, and `test_returned_book_is_no_longer_overdue`.
4. **A plain-text report for a given day lists every current loan on one line and marks
   exactly the overdue ones with `OVERDUE`.** Met. `loans_report` takes its lines from
   `loans()` and its marks from `overdue_loans(on)`; `test_only_the_overdue_loans_are_marked`,
   `test_marks_agree_with_overdue_loans`,
   `test_report_has_one_line_per_loan_and_no_line_break_at_the_end` and
   `test_report_without_loans` in `tests/test_report.py`.
5. **No code in the `shelf` package reads a clock; every day is passed in as a
   `datetime.date`.** Met. A search of the package finds only `from datetime import date`;
   `due` and `on` are required parameters; `test_overdue_loans_requires_the_day`,
   `test_loans_report_requires_the_day` and the tests for the years 1999 and 2999.
6. **The six tests in `tests/test_library.py` are unchanged and pass, and
   `python -m pytest -q` passes as a whole.** Met. The file has no diff against the commit;
   its 6 tests pass on their own and the whole suite passes with 63 tests.
7. **`openspec/specs/` contains a `lending` specification covering borrowing, returning,
   current loans and overdue loans, and a `loans-report` specification covering the
   report.** Met. `openspec/specs/lending/spec.md` holds 12 requirements and
   `openspec/specs/loans-report/spec.md` holds 7; both validate strictly.
8. **The `shelf` package imports nothing outside the standard library.** Met. The three
   modules import only `dataclasses`, `datetime` and the package itself; the repository has
   no dependency file.

## Deviations

- The run was interrupted during the apply stage of item 002. The next invocation continued
  the same attempt: the method added by the interrupted session was kept, and the tests and
  task marks were completed. No stage was repeated and no verification failed.
- Item 003 specifies three details that no acceptance criterion names, each recorded as an
  assumption in its design: `on` has no default and a call without it raises `TypeError`;
  `loans_report` is appended at the end of `shelf.__all__`; and `shelf.loans_report` is the
  same object as `shelf.report.loans_report`.

## Unresolved risks

- The Purpose paragraph of `openspec/specs/lending/spec.md` does not name the overdue query
  that its requirements cover, because a delta cannot change it. A later change should bring
  it in line.
- Due dates are compared without a type check. Mixing `datetime.date` and
  `datetime.datetime` values would raise `TypeError` in `loans()`, `overdue_loans()` and
  `loans_report`. The plan and the specifications address `datetime.date` only.
- A title or member that ends with two spaces and `OVERDUE` gives a report line that cannot
  be told apart from a marked one; the plan settles that the report does no escaping.
- The whole initiative is uncommitted. The verdict applies to the worktree as it was
  verified.

## Alternative verification evidence

None.
