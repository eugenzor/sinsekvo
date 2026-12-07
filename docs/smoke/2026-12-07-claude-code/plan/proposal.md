# Proposal: lending

## Why

The Shelf library can hold books but cannot lend them. There is no notion of a member, a loan
or a date anywhere in the package. The developer wants members to borrow and return books,
every loan to carry a due date, the library to tell which loans are overdue on a given day, and
a plain-text report that lists the current loans and marks the overdue ones. With that, the
library answers the two questions a lending desk asks every day: what is out, and what is late.

## Scope

- **001 — Borrow and return books:** `Loan`, `borrow_book`, `return_book`, `loans`, two loan
  errors, and the refusal to remove a book that is on loan; new capability `lending`.
- **002 — Overdue loans:** `Library.overdue_loans(on)`, added to the `lending` capability.
- **003 — Loans report:** `loans_report(library, on)` in a new `shelf/report.py`, with the
  overdue loans marked; new capability `loans-report`; one line in `README.md`.

## Non-goals

- A member registry, membership checks, or limits per member.
- Loan periods, borrow dates, renewals, fines, reminders and reservations.
- Several copies of one book: one ISBN stays one lendable book.
- A loan history: a returned loan is forgotten.
- Persistence, a command line interface, and any reading of a clock.
- A specification of the existing book catalogue.
- Report layout beyond the fixed lines: no header, alignment, truncation or escaping; titles
  and members that contain a line break are out of scope.

## Approach

The three items follow the exploration's recommended cut, and the developer's decision that the
plan has exactly three items. Each depends on the one before and has value of its own:

1. Item 001 delivers the loan itself and everything that keeps book and loan state consistent,
   including the guard in `remove_book`. These parts are not split, because a library that can
   lend a book and then remove it from under the loan is not safe to deliver.
2. Item 002 adds the one query that needs a day. It is small, but it carries the only date
   rule of the initiative (the boundary on the due date), which deserves its own verification.
3. Item 003 is pure presentation over the public methods of the first two. It takes the
   decision of what is overdue from `overdue_loans` instead of repeating the rule.

Every item brings its own tests and its own specification, so no item exists only to test or
to integrate.

## Architecture decisions

- **Lending state lives in `Library`** (`shelf/library.py`), with `Loan` as a frozen dataclass
  beside `Book`. One object owns books and loans, so `remove_book` can see loans. A separate
  wrapping class would need two objects kept in step.
- **The report lives in `shelf/report.py`** as a pure function returning a `str`. Formatting
  stays out of the domain class and is tested by comparing strings.
- **Every date is an explicit `datetime.date` argument.** No code reads a clock, so the tests
  are deterministic and "overdue on a given day" is taken literally.
- **Overdue means strictly after the due date.** On the due date a loan is not overdue. The
  rule is implemented once, in `overdue_loans`; the report uses it.
- **One order for loans everywhere:** due date, then title, then ISBN, in `loans()`,
  `overdue_loans()` and the report.
- **Errors are specific classes derived from a built-in**, as today: `BookOnLoanError` and
  `BookNotOnLoanError` derive from `ValueError`; an unknown ISBN keeps raising
  `UnknownBookError`.
- **Existing conventions hold:** standard library only, type hints, public names re-exported
  from `shelf/__init__.py` and listed in `__all__`, and `tests/test_library.py` left untouched.

Assumptions. The exploration left three open questions. None changes the number or the order
of the items, so they are decided here as assumptions; say so at review if one should be
different.

- Members are plain strings; there is no registry and no "unknown member" error.
- The caller supplies the due date when borrowing; the library does not compute it from a
  borrow date and a loan period.
- The report layout is fixed by this plan: `<due date>  <title>  <member>`, two spaces between
  the fields, `  OVERDUE` appended to overdue lines, and `No loans.` for an empty library.
- Returning or borrowing with an ISBN that is not in the library raises `UnknownBookError`.

## Risks

- **Migration:** None identified. The library is in-memory and has no stored data.
- **Compatibility:** `remove_book` starts to refuse a book that is on loan. No existing caller
  can be affected, because no book can be on loan before item 001; the six existing tests stay
  unchanged and must pass after every item. `shelf.__all__` only grows.
- **Security:** None identified. No input is parsed, nothing is stored or sent, and no
  dependency is added.
- **Integration:** Items 002 and 003 build on names from item 001 (`Loan`, `loans`,
  `overdue_loans`). The plan fixes those names in the prompts and criteria, and each later
  prompt tells its workers to inspect the code and specifications as they are then. Item 002
  changes the `lending` capability that item 001 creates; this is safe because item 001 is
  archived, and its specification merged, before item 002 starts.

## Acceptance criteria

- A member can borrow a book that is in the library and not on loan, and return it later; while it is on loan the book cannot be borrowed again or removed.
- Every loan carries the due date that was given when the book was borrowed.
- Given a day, the library returns exactly the current loans whose due date lies before that day.
- A plain-text report for a given day lists every current loan on one line and marks exactly the overdue ones with `OVERDUE`.
- No code in the `shelf` package reads a clock; every day is passed in as a `datetime.date`.
- The six tests in `tests/test_library.py` are unchanged and pass, and `python -m pytest -q` passes as a whole.
- `openspec/specs/` contains a `lending` specification covering borrowing, returning, current loans and overdue loans, and a `loans-report` specification covering the report.
- The `shelf` package imports nothing outside the standard library.
