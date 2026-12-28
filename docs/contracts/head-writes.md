# HEAD writes nothing contract

Note, 2026-12-28: a finished record of one repair. `tests/test_head_writes.py` holds it.

**Goal: a request that is not a POST never runs a page's write. A HEAD to Delete my account, Foods or Goals is
answered as their GET is, and deletes, saves and sets nothing.**

Read against `main` at `15176b5`, 2026-12-02. Line numbers are from `15176b5`: the builder reads each line again on
the tree it starts from.

## For the owner

| What | Today | After |
|---|---|---|
| A signed-in HEAD to `/settings/delete` | Deletes the sign-in and every row, answers 200 | Answered as the GET: the page, no delete |
| A signed-in HEAD to `/foods` or `/goals` | Reaches the save branch with an empty form (by reading; not run) | Answered as the GET: nothing saved |
| A POST, a GET | Unchanged | Unchanged |

No model-read text changes, so no eval run is owed. No migration, no new package, one deploy.

## What exists

- Starlette adds HEAD to every route that takes GET, so the six routes with `["GET", "POST"]` (app/web.py 3533 to
  3560) also take HEAD.
- `app/csrf.py` 20 and 60: HEAD is in `SAFE_METHODS`, so it passes without a token. Right for a read.
- `with_form_key` (app/web.py 1113) reads no form for a safe method.
- Three handlers run their write for any method but GET: `foods_page` (`if request.method == "GET"`, near 2544),
  `goals_page` (near 3301) and `delete_account_page` (near 3387). Found 2026-12-02: Codex read it,
  the main chat ran it on a clean export of `15176b5`: a signed-in HEAD to `/settings/delete` gave 200, the
  provider's delete called, no user left.
- The other three (`settings_page`, `food_edit_page`, `edit_page`) write only when the method is POST (near 1540,
  2190, 2582): safe today.

## Decisions

The owner's, 2026-12-02: "Now, its own item".

| # | Decision | Why |
|---|---|---|
| H1 | **A write branch runs only when the method is POST.** In the three handlers the read branch takes every other method the route accepts | HEAD is a GET without its body: it must never change data |
| H2 | **One test walks the route table:** for every route that takes POST and GET, a signed-in HEAD writes nothing and answers with the GET's status | A new route that branches on GET is caught at once |
| H3 | **No change to the CSRF check, the form key or the route table** | They are right for a read; the fault is the handlers' branch |

## The package

One builder. Files: `app/web.py` (the three handlers only), a new test file `tests/test_head_writes.py`. No other
file. No existing test changes.

## Tests

- `/settings/delete`: a signed-in HEAD: the provider's delete not called, the user and their rows still there, the
  status the GET gives. The probe: `signed.head("/settings/delete")` with `provider_delete` and `user_count` (the
  fixtures of `tests/test_web_account.py` and `tests/test_web.py`). On `15176b5` it fails: 200, subjects
  `['user_01WEB']`, users 0.
- `/foods` and `/goals`: a signed-in HEAD writes no row, and no web write is logged.
- H2's walk over the route table, so the three other GET and POST routes are covered too.
- Each new test fails on `15176b5` where it should (the three fixed handlers), and passes after.
- The touched test files run plain and with `-W error`: `tests/test_head_writes.py`, `tests/test_web_account.py`,
  `tests/test_web.py`, `tests/test_web_goals.py`, `tests/test_edge.py`, and the Foods page tests (the builder
  finds them by grep for `"/foods"` in `tests/`).

## Exit check

The new tests green; the files above green plain and with `-W error`; the whole suite once on a clean export of the
commit before the push.

## Build note, 2026-12-02

Built as above in `d24327d`. Before the fix a HEAD with a valid form to `/foods` or `/goals` saved it (303),
so the Foods and Goals rows of "For the owner" were true, not only by reading. The whole suite then failed once on a
clock-dependent check in `tests/test_isolation_mcp.py`, fixed in `c2ea631` on the owner's yes. Live from `c2ea631`.
