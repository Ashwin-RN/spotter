# Building Spotter

The steps behind `CLAUDE.md`: how a change is checked, built, pushed and released. Read before a push, a release
or a migration.

## Four kinds of change and their checks

| Kind | Example | Check |
|---|---|---|
| Docs only | README, a contract, BUILD_LOG | The tests that read docs: `test_docs`, `test_mcp`, `test_web`, `test_switch`, `test_text_rules` (README), `test_evals`, `test_switch` (`docs/evals.md`), `test_data` (`docs/contracts/data-on-request.md`), `test_policy_pages`, `test_web` (`docs/contracts/consent-and-policy.md`), `test_kept_and_offered` (`library/wants.md`), `tests/browser/test_import_p5.py` (`docs/rebirth.md`), `test_rebirth_review_fixes` (`CONTEXT.md`), `test_rebirth_agent_surface` (`playbooks/plateau.md`) |
| Code | A service, a page | The test files for the code touched, plain and with `-W error`. The whole suite runs by hand before the push |
| Model-read text | A function's description, the server's instructions, `docs/can-and-cant-switched.md`, text inside a result such as a note or a fix line | As code. When `python -m evals.need main` says yes, an eval run is owed at the release. That command does not read `CONTEXT.md` or `playbooks/plateau.md`: a change to either always needs a `--switched` run |
| Migration | A new table or column | As code. And one run on a local Postgres that already holds a written row: migrate up, down, then up again |

Tests: `.venv\Scripts\python.exe -m pytest -q -p no:cacheprovider <files>`, then the same with `-W error`. Never
run app code from the repo root without a database set: it leaves a `spotter.db` that fails the schema test.

## How an item is built

1. **Contract.** `docs/contracts/<name>.md`, with its row in `docs/contracts/README.md`, read against the code as it is now: decisions, what exists,
   what changes, the files of each package, the tests, the eval cases, the exit check.
2. **Build.** One `builder` agent per package. It touches only its package's files, runs its own test
   files, and never commits.
3. **Review.** A separate `reviewer` agent on a frozen copy (`git archive` of a tree), never the live tree.
   It changes nothing and confirms each finding with a probe.
4. **Fix round.** One round. The review is repeated only when it found a must fix. Otherwise the diff of the fixes is read.
5. **Commit** on a quiet tree, one item a commit, files added by name. Plain messages: no co-author or
   tool lines. The tests before a push are below.

Items that touch the same files are built one after another. Independent items may build in parallel,
each in its own git worktree, and are joined after.

## Tests before a push

There is no commit hook. Before a push, the test files of the files touched run plain and with
`-W error`, then the whole suite once on a clean export of the exact commit (`git archive` of it). A
docs-only push skips the whole suite: the tests that read the changed docs are enough (the owner's word,
2026-12-09). A red run is never pushed.

The clean export: `git archive` of the exact commit into a new folder, then `git init`, one commit and
`git branch -m main` inside it, so `tests/test_eval_need.py` can run. Run with `-p no:cacheprovider` and keep the
whole output.

## The secret scan before a push

1. Search the tracked files (`git ls-files`) for anything that looks like a secret: provider API keys (`sk_live_`,
   `sk_test_`), private keys (`BEGIN .*PRIVATE KEY`), database addresses with a password
   (`postgres(ql)?://[^:]+:[^@]+@`), and assignments to `WORKOS_API_KEY`, `SESSION_SECRET` or `DATABASE_URL` with a
   value.
2. Report each hit by file and line, never by printing its value. Values in tests that are plainly made up for the
   test are fine; say so.
3. Confirm `.env` and `*.db` are not tracked.

## Release

1. The items are committed on a branch.
2. One eval run for the whole release, when `python -m evals.need main` says yes. Its cost is said first.
3. The tests before a push, above, on the exact commit. Merge to `main` as a fast-forward and push.
   Railway deploys `main`: migrations run before the new build serves.
4. Live check: `/health` 200, `/mcp` 401 with no token, `/` 200, `/ready` 200 (the database is at the
   code's migration head), and a fresh assistant session (a running one keeps the function list it
   started with).

Removing a required result field or a column takes two deploys: optional first, removed later. A client
holding the old function list breaks otherwise.

## The stores, and what `/ready` says

**Note, 2026-12-26.** The move to the new stores is done and its code is gone. The live site moved on 2026-12-24, onto a new
empty database (`BUILD_LOG.md`, "The rebuild: the live move"), and migration 0038 drops the 16 tables it left. `app/move.py`,
the six writer variables and `SPOTTER_REBUILD` are last in commit `4e4ba23`, with the steps of the move in this file. A
variable of them that is still set on the server is ignored: it can be taken out at any time.

**0038 has run on the live database.** If another database still holds old entries, back it up first: the 16 tables come back only
from a backup. Stop every process. 0038 counts the rows first. With one row of an old table missing from the new stores, it stops, names the table and the count,
and changes nothing: the pre-deploy step fails and the old build goes on.

| Seen | Means | Then |
|---|---|---|
| Pre-deploy stops at 0038, "rows of them are not in the new stores" | Nothing changed. That database still holds old entries: it was moved in place, or never moved | Keep them first: a copy of that database is the only place they are |
| `/ready` says `migration`, or the log says "Not starting" and a revision | The database is not at the code's last migration | Look at the pre-deploy log |
| `/ready` says `stores` | A kind of entry has no counter in `fitness_writer`, or has one this code does not know; the log names it | Go back to the build that fits the database |
| `/ready` says `database` | The database is not set, or can not be reached; the log says which | Look at the database, then at `/ready` again: no new deploy is needed |
| `/ready` says `rights` | The site's database role may not do something it needs; the log names each | Grant what is named |

## Text rules, in full

For every page, every result an assistant relays, the README and the docs:

- No em dashes and no AI-isms. Plain words, short lines.
- Numbers as numbers. No needless decimals. Comments go in their own column.
- Spotter's numbers are quoted, never estimated, except a food's kcal marked as an estimate.

## Code rules, in full

- No new package without the owner's okay. Outside calls use `urllib`.
- Tests never touch the network: replace the outside world at a seam the code provides.
- Never print, log or render a secret.
- No test depends on the real date, weekday or hour.

## Migrations

`migrations/versions/`, numbered `0001` up. Each one gets one run on a local Postgres before it ships: up, down,
up, over a written row. Its tests run as code.
