# Lending books from the Shelf library

- Plan ID: lending
- Schema version: 2
- Revision: 1

## Goal

Let the Shelf library lend its books. A member borrows a book until a due date and returns it
later; the library lists its current loans, tells which of them are overdue on a given day, and
a plain-text report lists the current loans for a given day with the overdue ones marked. The
existing book catalogue keeps working as it does today.

## Acceptance criteria

- A member can borrow a book that is in the library and not on loan, and return it later; while it is on loan the book cannot be borrowed again or removed.
- Every loan carries the due date that was given when the book was borrowed.
- Given a day, the library returns exactly the current loans whose due date lies before that day.
- A plain-text report for a given day lists every current loan on one line and marks exactly the overdue ones with `OVERDUE`.
- No code in the `shelf` package reads a clock; every day is passed in as a `datetime.date`.
- The six tests in `tests/test_library.py` are unchanged and pass, and `python -m pytest -q` passes as a whole.
- `openspec/specs/` contains a `lending` specification covering borrowing, returning, current loans and overdue loans, and a `loans-report` specification covering the report.
- The `shelf` package imports nothing outside the standard library.

## Items

### 001 — Borrow and return books

- [x] Complete
- Change ID: sv-lending-001-borrow-and-return
- Depends on: none

#### Acceptance criteria

- `Library.borrow_book(isbn, member, due)` for a book that is in the library and not on loan returns a `Loan` whose `book` is that `Book`, whose `member` is the given string and whose `due` is the given `datetime.date`.
- `Library.borrow_book` raises `UnknownBookError` for an ISBN that is not in the library, and `BookOnLoanError` for a book that is on loan; in both cases the current loans are unchanged.
- `Library.return_book(isbn)` ends the loan of a book that is on loan, after which the book can be borrowed again.
- `Library.return_book` raises `UnknownBookError` for an ISBN that is not in the library and `BookNotOnLoanError` for a book that is in the library but not on loan.
- `Library.loans()` returns the current loans as a list ordered by due date, then book title, then ISBN, and an empty list when nothing is on loan.
- `Library.remove_book` raises `BookOnLoanError` for a book that is on loan and leaves both the book and its loan in place; for a book that is not on loan it behaves as before.
- `Loan`, `BookOnLoanError` and `BookNotOnLoanError` can be imported from `shelf` and are listed in `shelf.__all__`.
- The change specifies borrowing, returning, the listing of current loans and the refusal to remove a book on loan in a capability named `lending`.
- `tests/test_library.py` is unchanged and `python -m pytest -q` passes.

#### Prompt

```text
Add lending to the Shelf library: a member borrows a book until a due date and returns it
later. Today the library can only hold books; this item is the base for the overdue query
and the loans report that follow in later items.

Requirements:
- Add a frozen dataclass `Loan` beside `Book` in `shelf/library.py`, with the fields
  `book` (the `Book`), `member` (a `str`) and `due` (a `datetime.date`).
- Add `Library.borrow_book(isbn, member, due)`, which returns the new `Loan`. It raises
  `UnknownBookError` when the ISBN is not in the library and a new `BookOnLoanError` when
  the book is already on loan. A failed call changes nothing.
- Add `Library.return_book(isbn)`, which ends the loan and returns `None`. It raises
  `UnknownBookError` when the ISBN is not in the library and a new `BookNotOnLoanError`
  when the book is in the library but not on loan.
- Add `Library.loans()`, which returns the current loans as a list ordered by due date,
  then book title, then ISBN.
- `Library.remove_book` must refuse a book that is on loan with `BookOnLoanError` and
  leave the book and the loan in place. Its behavior for other books does not change.
- Derive both new errors from `ValueError`, as `DuplicateBookError` is.
- Re-export `Loan`, `BookOnLoanError` and `BookNotOnLoanError` from `shelf/__init__.py`
  and list them in `__all__`.
- Add pytest tests for all of the above in a new file `tests/test_lending.py`.
- Specify the behavior in a new OpenSpec capability named `lending`.

Settled details:
- One ISBN is one lendable book: at most one current loan per ISBN.
- A member is a plain string. There is no member registry and no validation of the
  string; any string may borrow, and one member may hold any number of loans.
- The caller supplies the due date. There is no borrow date, no loan period, no renewal
  and no check of the due date against any other day.
- A returned loan is forgotten; there is no loan history.

Constraints:
- Standard library only. Read no clock: do not call `date.today()` or similar anywhere.
- Keep the lending state inside `Library`; do not introduce a second class that wraps it.
- Do not change `tests/test_library.py` or the existing public behavior of the catalogue.
- Do not add an overdue query and do not add any text output or report; later items do
  that. Do not write a specification for the existing book catalogue.
- Follow the conventions of the existing code: type hints, specific exception classes,
  deterministic sorted listings.
```

### 002 — Overdue loans

- [x] Complete
- Change ID: sv-lending-002-overdue-loans
- Depends on: 001

#### Acceptance criteria

- `Library.overdue_loans(on)` returns exactly the current loans whose due date is strictly before the `datetime.date` `on`.
- A loan is not returned by `Library.overdue_loans(on)` when `on` is its due date, and is returned when `on` is the day after its due date.
- `Library.overdue_loans(on)` returns its loans in the same order as `Library.loans()`, and an empty list when no current loan is overdue.
- A loan that was overdue is no longer returned by `Library.overdue_loans` after its book was returned.
- The change specifies the overdue query, including the rule for the due date itself, in the `lending` capability.
- `tests/test_library.py` is unchanged and `python -m pytest -q` passes.

#### Prompt

```text
Let the library tell which of its current loans are overdue on a given day. Item 001
added loans with a due date; nothing can yet answer which of them are late.

Inspect the code and the OpenSpec specifications as they are now before proposing
changes: item 001 has changed `shelf/library.py` and created the `lending` capability.

Requirements:
- Add `Library.overdue_loans(on)`, where `on` is a `datetime.date`. It returns the
  current loans whose due date is strictly before `on`, in the order that
  `Library.loans()` uses.
- A loan is not overdue on its due date; it is overdue from the following day.
- Only current loans count: a returned book has no loan and is never overdue.
- Add pytest tests, including the day before the due date, the due date itself and the
  day after it, to `tests/test_lending.py`.
- Add the behavior to the existing `lending` capability.

Constraints:
- `on` is always passed in. Give it no default and read no clock.
- Standard library only.
- Do not change the behavior or the signatures that item 001 delivered, and do not
  change `tests/test_library.py`.
- Do not add any text output or report; item 003 does that. Do not add fines,
  reminders or any other consequence of a loan being overdue.
```

### 003 — Loans report

- [x] Complete
- Change ID: sv-lending-003-loans-report
- Depends on: 001, 002

#### Acceptance criteria

- `loans_report(library, on)` in `shelf/report.py` returns a `str` with exactly one line per current loan, in the order of `Library.loans()`, without a line break at the end.
- For titles and members without line breaks, the line of a loan that is not overdue on `on` is the due date in ISO format, the book title and the member, separated by two spaces each, for example `2026-01-10  Dune  alice`.
- For titles and members without line breaks, the line of a loan that is overdue on `on` is the same line followed by two spaces and `OVERDUE`, and a loan is marked exactly when `Library.overdue_loans(on)` contains it.
- `loans_report` returns exactly `No loans.` when the library has no current loans.
- `loans_report` does not change the library: the books and the loans are the same before and after the call.
- `loans_report` can be imported from `shelf` and is listed in `shelf.__all__`.
- `README.md` names `shelf/report.py` and says what it holds.
- The change specifies the report, including the line layout, the overdue mark and the empty case, in a capability named `loans-report`.
- `tests/test_library.py` is unchanged and `python -m pytest -q` passes.

#### Prompt

```text
Add a plain-text report of the current loans for a given day, with the overdue loans
marked. Items 001 and 002 added the loans and the overdue query; this item only presents
what they provide.

Inspect the code and the OpenSpec specifications as they are now before proposing
changes: the earlier items have changed `shelf/library.py` and the `lending` capability.

Requirements:
- Add a new module `shelf/report.py` with a pure function `loans_report(library, on)`,
  where `on` is a `datetime.date`. It returns the report as a `str`.
- One line per current loan, in the order of `Library.loans()`. Lines are joined with a
  single line feed; the report has no line break at the end.
- A line is the due date in ISO format (`YYYY-MM-DD`), the book title and the member,
  separated by two spaces each: `2026-01-10  Dune  alice`.
- A loan that is overdue on `on` gets two spaces and `OVERDUE` appended:
  `2026-01-10  Dune  alice  OVERDUE`. Decide what is overdue with
  `Library.overdue_loans(on)`; do not repeat its rule in the report.
- When there are no current loans the report is exactly `No loans.`.
- Re-export `loans_report` from `shelf/__init__.py` and list it in `__all__`.
- Add pytest tests in a new file `tests/test_report.py`, comparing whole report strings.
- Add `shelf/report.py` to the list of files in `README.md`.
- Specify the behavior in a new OpenSpec capability named `loans-report`.

Settled details:
- Titles and members are written as they are, with no padding, alignment, truncation
  or escaping. Titles and members that contain a line break are out of scope.
- There is no header, footer, count or summary line.

Constraints:
- The function returns a string. It prints nothing, writes no file and reads no clock.
- It only reads the library through its public methods and changes nothing in it.
- Do not put formatting into `Library`, and do not change the behavior that items 001
  and 002 delivered or `tests/test_library.py`.
- Standard library only. Do not add a command line interface.
```
