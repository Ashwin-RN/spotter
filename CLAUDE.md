# Spotter

A fitness record kept by talking to an AI assistant over MCP, plus a small web app. Python 3.12, Starlette, SQLAlchemy, Alembic, `mcp`; Postgres live, SQLite in tests. Numbers are worked out in `app/services/`, never by the assistant. Only `app/config.py` reads the environment.

## Never

- Print, log or render a secret.
- Let a test or test probe reach the network or a real account: replace it at a seam, `web_auth.delete_identity` included.
- Put a co-author or tool line in a commit.
- Add a commit hook.

## Tests before a push

- Never push a red run. A push that changes code runs the whole suite once on a clean export of the exact commit first. A docs-only push runs only the tests that read the changed docs (the owner's word, 2026-12-09). The steps are in `docs/building.md`, under the same heading.

## The owner's okay first

- A new package. Outside calls use `urllib`.

## Ask

- Who reads what I changed: a person on a page, an assistant (`python -m evals.need main` says), or a client still holding the old function list? What breaks for each of them?
- What is the smallest run that proves this works, and which tests open the files I touched?
- Where does each number in this change come from? Spotter's numbers are worked out and quoted, never estimated (a food's kcal excepted, marked).
- What would make this test pass today and fail next week: the date, the hour, the network, another test's leftovers?
- What does this commit hold besides what I meant to change?

## Know

- Running app code from the repo root with no database set leaves a `spotter.db` that fails the schema test.
- A built contract is a record: a later change adds a dated note.
- Before a picture, a chart, a goal's page or a figure made of two things: `library/CONTEXT.md` says which file to read.
- Before any push, a release or a migration: the steps are in `docs/building.md`.

## Text rules

- Text everywhere: no em dashes, no AI-isms, plain words, numbers as numbers. In full: `docs/building.md`.
