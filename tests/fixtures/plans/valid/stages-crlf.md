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
Implement the first item.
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

#### Stages

| Action  | Model           | Effort | Tokens | Price  | Started at        | Duration |
| ------- | --------------- | ------ | ------ | ------ | ----------------- | -------- |
| explore | fable           | high   | 210k   | ~$0.40 | 2026-12-17 09:02Z | 4m       |
| apply   | claude-opus-5-5 | medium | 3.1M   |        | 2026-12-17 09:10Z | 1h 05m   |
