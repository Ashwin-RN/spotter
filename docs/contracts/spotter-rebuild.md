# Spotter worktree rebuild

Note, 2026-12-28: a finished record of the worktree the rebuild was made in. Read `docs/rebirth.md` for what was built.

Note, 2026-12-24: on the new stores the import page reads the file in the browser, keeps its preview in the database and brings macros in, and the notes page is Private notes; see `docs/rebirth.md`, "Stage 9".

This branch intentionally leaves the existing worktree and production alone. The additions to the current database are migrations 0021 and 0022. They add separate context and climb records; they don't drop, replace, or copy the original fitness tables. The new timeline combines these original tables at read time. Do not downgrade a database with new context or climb rows unless you have reviewed and protected those rows: downgrade drops the new tables.

## Local use

In the rebuild worktree, use the project environment and a disposable database. Set `SPOTTER_REBUILD=1` to add the new Settings routes and three MCP tools. With the flag unset, the published tool list and settings keep their old shape. The offline synthetic walkthrough is `python -m tools.context_pilot`; it does not need live credentials or the flag.

| Entry point | What it does |
|---|---|
| Settings → Athlete context | Separate opt-ins to keep and share notes; first-party create, revision-checked edit, restore, and erase |
| Settings → Log a climb | Save date, grade system, grade, number of attempts, completion; safe repeats with the same key |
| Settings → Import a CSV | Preview, then explicit first-party confirm; bounded and owner-scoped |
| `review_context` | Plateau with relevant context and available program evidence, climbing, repeat food, or paged exercise and nutrition timeline |
| `query_context` | Up to five existing typed read queries, in one snapshot |
| `record_precision` | Stable numbered-set writes; ambiguities write nothing; unusual explicit weigh-ins wait for first-party confirmation |

Changed 2026-12-24 (Stage 11): once every store has switched, the last three are not offered. `get_progress`, `get_log`, `find_food`, `get_data` and `log` do their work.

The rebuild emits coarse operational labels and latency buckets, not note text or tool responses. These logs do not establish whether an outside assistant used the result well.

The existing data export includes the new context, revisions and climbing data when present. First-party context erasure, whole health erasure and account deletion cover the applicable new records. Ordinary restore creates a revision; erasure is not an undo. Admin, account and tool rules still apply. The outside assistant does not get the authorization token for a held weigh-in.

## Checks and limits

Use a real existing MCP client or `tests/test_rebuild_entrypoints.py` with the mock provider. The focused worktree tests also cover malformed inputs, compare duplicate calls, and verify deliberate validation and snapshot regressions fail.

Vendor CSV adapters have representative synthetic fixtures, not verified personal exports. Some unsupported fields (including vendor IDs and macros) are shown as limitations, not guessed. Imports have process-local expiring previews and the canonical importer cap. This worktree keeps the original schema alongside extensions; it is not a destructive cutover or a forced reduction to 15 tools. Platform cards, a hosted code runner, model fine-tuning and an actual PostgreSQL migration rehearsal are outside the verified local build. Older migration tests pin 0020 as the only head. Leave those release expectations unchanged until the new migration contract is accepted; the new focused check verifies 0020 → 0022 → 0020 → 0022 preserves an existing weigh-in. Do not merge or deploy from this document.
