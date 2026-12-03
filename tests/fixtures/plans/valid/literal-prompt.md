# Demo plan

- Plan ID: demo
- Schema version: 2
- Revision: 1

## Goal

Deliver the demonstration.

## Acceptance criteria

- The demonstration works.

## Items

### 001 — First item

- [ ] Complete
- Change ID: sv-demo-001-first
- Depends on: none

#### Acceptance criteria

- The first item is done.

#### Prompt

```text
## Items
### 009 — Fake item
- Change ID: sv-other-001-x
- Depends on: 999
- [ ] Complete
# Title
#### Prompt
- Plan ID: other
```

### 002 — Second item

- [x] Complete
- Change ID: sv-demo-002-second
- Depends on: 001

#### Acceptance criteria

- The second item is done.

#### Prompt

```text
Implement the second item.
```
