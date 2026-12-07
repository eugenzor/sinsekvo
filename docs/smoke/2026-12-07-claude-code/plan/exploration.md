# Exploration: lending

## Problem statement

The Shelf library can hold books but cannot lend them. The developer wants:

- members to borrow and return books;
- every loan to carry a due date;
- the library to tell which loans are overdue on a given day;
- a plain-text report that lists the current loans and marks the overdue ones.

The developer wants this planned as exactly three items.

## Current state

- `shelf/library.py` holds everything: a frozen dataclass `Book(isbn, title, author)`, two
  exception classes (`UnknownBookError(KeyError)`, `DuplicateBookError(ValueError)`) and
  `Library`, an in-memory `dict` of books keyed by ISBN with `add_book`, `get_book`,
  `remove_book`, `books` (sorted by title, then ISBN) and `find_by_author`.
- `shelf/__init__.py` re-exports the public names and lists them in `__all__`.
- There is no notion of a member, a loan, a date or any text output. Nothing in the package
  imports `datetime` or reads a clock. One ISBN is one book; there are no copies.
- `tests/test_library.py` has six pytest tests over a shared `library` fixture, covering
  listing order, lookup, unknown and duplicate books, removal and author search.
- The tests run with `python -m pytest -q` (`README.md`); the same command is the item check
  and the final check in `sinsekvo/config.yaml`. I could not run the suite in this session
  (the host denied the command), so its passing state today is unconfirmed.
- `openspec/specs/` is empty (only `.gitkeep`) and `openspec list --json` reports no active
  changes. No capability is specified yet, including the existing book catalogue.
- `sinsekvo list --json` reports no plans.
- The package has no dependencies besides the standard library and uses a flat layout
  (`README.md`). There is no packaging file, no CLI and no persistence.

## Target state

1. A member can borrow a book that is in the library and not on loan; the result is a loan
   that records the book, the member and the due date. A book on loan cannot be borrowed
   again until it is returned. Returning a book ends its loan. The library can list its
   current loans.
2. Given a day, the library returns the current loans that are overdue on that day.
3. A function renders the current loans as plain text for a given day, one line per loan,
   with the overdue ones marked.
4. The existing tests keep passing, each new behavior has pytest tests, and each item leaves
   an OpenSpec specification behind for its behavior.

## Options

### Where the lending code lives

- **A. Extend `Library` in `shelf/library.py` (recommended).** `Loan` becomes a second frozen
  dataclass beside `Book`; `Library` gains a loans `dict` keyed by ISBN and the methods
  `borrow_book`, `return_book`, `loans`, `overdue_loans`. It follows the one existing
  convention, keeps book and loan state consistent in one object (removing a borrowed book
  can be checked), and the file stays small.
- **B. A separate `LendingDesk` class wrapping a `Library`.** Cleaner separation, but two
  objects must be kept in step, and `Library.remove_book` could not see loans without a
  back-reference. Too much structure for this size.

### Where the report lives

- **A. A new module `shelf/report.py` with a pure function `loans_report(library, on)`
  returning a `str` (recommended).** Keeps formatting out of the domain class and is trivial
  to test by string comparison.
- **B. A method `Library.loans_report(on)`.** Fewer files, but mixes presentation into the
  domain class.

### How time enters

- **A. Every date is an explicit `datetime.date` argument (recommended).** The developer's
  wording is "overdue on a given day". No clock is read, so tests are deterministic.
- **B. Default to `date.today()`.** Convenient, but hides a clock in the library and makes
  tests depend on the day they run.

### Splitting into three items

The recommended order, each item one OpenSpec change that depends on the previous one:

1. **Loans: borrow and return.** `Loan`, the loan errors, `borrow_book`, `return_book`,
   `loans`, the guard in `remove_book`, exports, tests.
2. **Overdue loans.** `Library.overdue_loans(on)`, tests for the boundary days.
3. **Loans report.** `shelf/report.py`, export, tests, a README line.

The alternative of merging overdue into the first item and splitting the report in two
(formatting, then overdue marks) gives less even items and a second item with no value of
its own.

## Constraints

- Exactly three plan items (developer's decision).
- Standard library only; flat layout with the `shelf` package in the repository root
  (`README.md`).
- Existing public API and the six existing tests must keep working; `python -m pytest -q`
  must pass after every item (`sinsekvo/config.yaml`).
- Follow the existing conventions: frozen dataclasses for records, specific exception
  classes derived from a built-in, type hints, deterministic sorted listings, public names
  re-exported from `shelf/__init__.py` and listed in `__all__`.
- In-memory only; no persistence, no CLI, no clock.
- OpenSpec uses the `spec-driven` schema (`openspec/config.yaml`); there are no existing
  specifications to stay compatible with.

## Affected capabilities

- **New OpenSpec capability `lending`**: borrowing, returning, current loans, overdue loans
  (items 1 and 2).
- **New OpenSpec capability `loans-report`**: the plain-text report (item 3).
- **Code touched:** `shelf/library.py` (new `Loan`, errors, `Library` methods, guard in
  `remove_book`), `shelf/__init__.py` (exports), `README.md` (file list).
- **Code added:** `shelf/report.py`, `tests/test_lending.py`, `tests/test_report.py`.
- The existing book catalogue has no specification; writing one is out of scope.

## Decisions

- **Decision (developer):** members can borrow and return books.
- **Decision (developer):** a loan has a due date.
- **Decision (developer):** the library tells which loans are overdue on a given day.
- **Decision (developer):** a plain-text report lists the current loans and marks the
  overdue ones.
- **Decision (developer):** the plan has exactly three items.
- **Assumption:** the plan ID is `lending`, the first word of the developer's arguments.
- **Assumption:** a member is identified by a plain string (name or ID). There is no member
  registry and no membership check; any non-registered string may borrow.
- **Assumption:** the caller supplies the due date as a `datetime.date` when borrowing;
  there is no loan period, no borrow date and no renewal.
- **Assumption:** one ISBN is one lendable book; at most one current loan per ISBN.
- **Assumption:** borrowing an unknown book raises `UnknownBookError`; borrowing a book
  already on loan and returning a book not on loan raise new specific errors.
- **Assumption:** removing a book that is on loan is refused with an error.
- **Assumption:** a loan is overdue on a day strictly after its due date; on the due date
  itself it is not overdue.
- **Assumption:** returned loans are forgotten; there is no loan history.
- **Assumption:** loans are listed by due date, then title, then ISBN, in both the listing
  and the report.
- **Assumption:** the report is a returned string, one line per loan with due date (ISO),
  title and member, an `OVERDUE` mark on overdue lines, and a fixed line when there are no
  loans. The exact layout is settled in the item's OpenSpec proposal.
- **Assumption:** no limits per member, no fines, no reservations.

## Open questions

None of these blocks planning; each has an assumption above. They change details inside an
item, not the number or order of the items.

- Should members be registered before they can borrow? A registry would enlarge item 1 and
  add an "unknown member" error.
- Should the library compute the due date from a borrow date and a loan period instead of
  taking it from the caller? This changes the signature of `borrow_book` in item 1.
- Is the exact report layout prescribed (column order, the overdue mark, the empty case)?
  This affects only item 3.

## Evidence references

- `shelf/library.py`
- `shelf/__init__.py`
- `tests/test_library.py`
- `README.md`
- `openspec/config.yaml`
- `openspec/specs/.gitkeep` (no specifications)
- `sinsekvo/config.yaml`
- `openspec list --json` (no active changes) and `sinsekvo list --json` (no plans), as run
  in this session
