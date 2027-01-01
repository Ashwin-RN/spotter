# Spotter

A fitness record kept by talking to an AI assistant over MCP, plus a small web app. Python 3.12, Starlette, SQLAlchemy, Alembic, `mcp`; Postgres live, SQLite in tests. Numbers are worked out by the code in `app/`, never by the assistant. Only `app/config.py` reads the environment.

## Never

- Print, log or render a secret.
- Let a test or a test probe reach the network or a real account: replace the outside call with a stand-in, `web_auth.delete_identity` included.
- Put a co-author or tool line in a commit.
- Add a commit hook.

## Spare the SSD

- Build and try a change in a test folder (a worktree or the scratchpad), never in the main folder. Make all the changes there, then write the finished result to its real place once.
- Plan the edits to a file and write it once, not line by line. No second copy of the repo where 1 does.
- A script reads and prints. It writes a file only when the file is needed after.
- A test run cleans up after itself: `-p no:cacheprovider -o tmp_path_retention_policy=none`, with `--basetemp` in the scratchpad, deleted after the run.

## Tests before a push

- No push on a red run, unless the owner okays it for that push.
- Red because the code is wrong: fix the code, never the test.
- Red only because an old test's words are out of date: edit the test with the owner's okay, rerun that test and the tests its change touches, then push. The whole suite is not run again for it.
- Changing a test needs the owner's okay. The owner may give it ahead, for changes that are expected.
- A push that holds a merge or a wide change runs the whole suite once, on a clean export of the exact commit. A smaller change runs the tests that read what changed, each once. A docs-only push runs only the tests that read the changed docs.

## The owner's okay first

- A new package. Outside calls use `urllib`.

## Ask

- Who reads what I changed: a person on a page, an assistant (`python -m evals.need main` says), or a client still holding the old function list? What breaks for each of them?
- What is the smallest run that proves this works, and which tests open the files I touched?
- Where does each number in this change come from? Spotter's numbers are worked out by the code and quoted. The assistant never estimates what a person did. It may estimate what a food or a pill holds, such as kcal, protein or magnesium, and that is marked as an estimate.
- What would make this test pass today and fail next week: the date, the hour, the network, another test's leftovers?
- What does this commit hold besides what I meant to change?

## Know

- Before a push, a release or a migration, read `docs/building.md`: it has the steps.
- Before a picture, a chart, a goal's page or a figure made of two things: `library/CONTEXT.md` says which file to read.
- Running app code from the repo root with no database set leaves a `spotter.db` that fails the schema test.
- A built contract is a record: a later change adds a dated note.

## Text rules

- Text everywhere: no em dashes, no AI-isms, plain words, numbers as numbers. In full: `docs/building.md`.
