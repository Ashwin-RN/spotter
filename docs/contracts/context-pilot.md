# Context pilot (worktree only)

Note, 2026-12-28: a finished record. The pilot's three functions are gone. Read `notebook.md` for notes and `one-read.md` for what goes with an answer.

Note, 2026-12-24: on the new stores the plateau read is `get_progress` with `plan`, and private notes are stored, in the person's two choices; see `docs/rebirth.md`, "The switched surface".

Baseline: `services.get_progress` already returns the official lift evidence. This pilot adds evidence selection and a small response contract without changing that service, the MCP interface, or the database schema. It does not ship a new feature.

| Job | Read-only evidence | Check |
|---|---|---|
| Bench plateau | Official lift trend, same-window plan comparison if available, deliberately scoped fixture context | Numbers unchanged, unrelated and invalid records excluded, one useful follow-up at most |
| Climbing | Typed, dated attempts within a grade and grading system | Never combine grades from different systems |
| Repeat food | Matching and serving basis from confirmed history | Confirm identity and amount, preserve source and estimate |
| Write integrity | Separate SQLite experiment, not linked to the read pilot or live writes | Retry uses same receipt; revision and authorization checks; rollback, restore, erasure |

Run the offline demo with the existing project environment: `python -m tools.context_pilot`. It emits the baseline, scoped evidence, food confirmation flow, and a sample of allowlisted operational events. The demo builds a temporary synthetic database and does not contact the live site.

The application-level pilot takes context fixtures rather than storing private notes. No provider or model calls. Full evaluations, direct confirmation, PostgreSQL and any production integration are release work. Run the focused suite from the worktree with the project's existing Python environment and `-m pytest -q -p no:cacheprovider tests/test_context_pilot.py tests/test_context_examples.py tests/test_context_write_guard.py tests/test_context_trace.py`.
