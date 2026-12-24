# Building Spotter

The steps behind `CLAUDE.md`: how a change is checked, built, pushed and released. Read before a push, a release
or a migration.

## Four kinds of change and their checks

| Kind | Example | Check |
|---|---|---|
| Docs only | README, a contract, BUILD_LOG | The tests that read docs: `test_docs`, `test_mcp`, `test_web`, `test_switch`, `test_text_rules` (README), `test_evals`, `test_switch` (`docs/evals.md`), `test_data` (`docs/contracts/data-on-request.md`), `test_policy_pages`, `test_web` (`docs/contracts/consent-and-policy.md`) |
| Code | A service, a page | The test files for the code touched, plain and with `-W error`. The whole suite runs by hand before the push |
| Model-read text | A function's description, the server's instructions, `docs/can-and-cant.md`, text inside a result such as a note or a fix line | As code, and `python -m evals.need main` says yes: an eval run is owed at the release. It does not read `docs/can-and-cant-switched.md`, `CONTEXT.md` or `playbooks/plateau.md`: a change to one of those is owed a `--switched` run whatever it says |
| Migration | A new table or column | As code, and one run on a local Postgres: up, down, up, over a written row |

Tests: `.venv\Scripts\python.exe -m pytest -q -p no:cacheprovider <files>`, then the same with `-W error`. Never
run app code from the repo root without a database set: it leaves a `spotter.db` that fails the schema test.

## How an item is built

1. **Contract.** `docs/contracts/<name>.md`, read against the code as it is now: decisions, what exists,
   what changes, the files of each package, the tests, the eval cases, the exit check.
2. **Build.** One `builder` agent per package. It touches only its package's files, runs its own test
   files, and never commits.
3. **Review.** A separate `reviewer` agent on a frozen copy (`git archive` of a tree), never the live tree.
   It changes nothing and confirms each finding with a probe.
4. **Fix round.** One. A fresh re-check only when the review had a must fix; otherwise the fix diff is read.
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

## Moving a database to the new stores

`python -m app.move check` reads the database and says yes or no to each condition. `python -m app.move move --writer
NAME` switches the six areas (`docs/rebirth.md`), all or none, and prints the seven variables the site then needs. A
second run with the same name says the move is made and changes nothing. **There is no way back in that database.** No
old entry is copied: the old rows stay in the old tables, in no answer.

A build runs with none of the seven variables set, on the old tables, so it is released first by the steps above and
moved after.

**Onto a new empty database.** The old one stays whole, and is the way back.

1. Add an empty Postgres beside the old one.
2. In one change on the service, then one deploy: `DATABASE_URL` pointed at the new database; the seven variables;
   `SIGNUPS_PER_DAY` high enough for whoever signs in first; and the pre-deploy command `sh -c "python -m alembic
   upgrade head && python -m app.move move --writer NAME --new-after 1000000 && python -m app.exercises"`, on one line.
   Keep the old `DATABASE_URL`.
3. The live check above. A browser that was signed in before is asked to sign in. Everyone signs in again, which makes
   their account new, and ticks the boxes again. An assistant that was connected works once its person has: in a new
   chat, as the functions are not the ones an open chat holds.
4. The pre-deploy command back to what it was, and `SIGNUPS_PER_DAY` once everyone who had an account has signed in.
5. To go back, in one change and one deploy, undo all of step 2: `DATABASE_URL`, the pre-deploy command and
   `SIGNUPS_PER_DAY` as they were, and the seven variables taken out. `SIGNUPS_PER_DAY` left as step 2 set it lets a new
   person onto the old site. Only while nobody but the owner has used the new database: the old one is as it was before
   step 2, so it has nothing logged since, and an account deleted, a yes taken back or a setting changed since is there
   again as before. After that, what is wrong is put right on the new one.

**`--new-after NUMBER` is what makes it a new database.** A signed cookie names an account by its number, and an old link
or chat names an entry by its own; an empty database would give the same numbers again, to other people and entries. With
it, every number comes after NUMBER: any round one above what the old database gave (`python -m app.move check` there
prints the last number of each kind and of an account). It also refuses a database that holds an account, so a
pre-deploy command left standing never moves the old one, and one that was moved before without that number.

**The database the site has now.** The accounts, settings and yeses stay; there is no way back without a copy taken
first. Set the variables and the pre-deploy command `sh -c "python -m alembic upgrade head && python -m app.move move
--writer NAME && python -m app.exercises"`, on one line and without `--new-after`, which refuses a database that holds
an account; stop the running deployment, then deploy. The move refuses while anybody else is connected, a database
browser included. The site is down from the stop to the start.

| Seen | Means | Then |
|---|---|---|
| Pre-deploy stops at the move, with a "no" and its reason | Nothing switched | Put right what it names, deploy again |
| Pre-deploy stops at `app.exercises`, or the site does not start, and the log names a variable | The variables and the database disagree | Set the seven as the move printed them |
| `/ready` says `migration` | The database is not at the code's last migration | Look at the pre-deploy log |
| `/ready` says `settings` | The database was switched, or not, against the variables; with none of the seven set the site still starts, and says it only here | Set them right and start it again |
| `/ready` says `rights` | The site's database role may not do something it needs; the log names each | Grant what is named |

- The variables: `SPOTTER_REBUILD=1`, and the one same name in `SPOTTER_WEIGHT_WRITER`, `SPOTTER_MEASURE_WRITER`,
  `SPOTTER_ACTIVITY_WRITER`, `SPOTTER_FOOD_WRITER`, `SPOTTER_PLAN_WRITER` and `SPOTTER_MEMORY_WRITER`.
- `--app-role NAME` when the site signs in to the database as another role than the move: it says what that role lacks.
- A page left open across the move has to be opened again before its form is sent; what was typed in it is lost.
- If anybody but the owner has an account, they are told first: the privacy page promises it.
- After the move, once the live check passes: take the block "Not on at the live site yet" out of `README.md`. It is the
  one place there that says the live site is behind the page. `docs/evals.md` (two sentences) and `docs/rebirth.md`
  ("No area is switched on the live site") say it too. Then push them as a docs-only change.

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
