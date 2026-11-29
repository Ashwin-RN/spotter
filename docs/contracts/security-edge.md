# Security part 1: the edge and the logs

Fixed 2026-11-29 on `main` at `f49edb7`, before the build. The first of three security items: this one, then the
consent and policy item, then security part 2. It changes nothing an assistant reads, so it owes no eval run
(`python -m evals.need main` confirms on the branch). One deploy.

## What it is for

A security scope of the whole product found no way for one account to reach another's data. It did find faults
at the edge and in the logs that an outsider can reach with no account, or that make a leak worse:

1. Whoever holds the WorkOS API key can sign a web session for any account, the owner's included: with no
   `SESSION_SECRET`, the cookie key is derived from that API key.
2. A crash or a lost database on a web page is logged with the error's own text, which can carry stored values.
3. `/ready` opens a database connection on every call, signed out, with nothing held.
4. A signed-out POST has its body read and parsed before the form check refuses it.
5. The MCP endpoint's responses carry none of the pages' `nosniff`, `no-store` and HSTS headers.

## Decisions

1. **The session key.** `web.problem` refuses a site whose session key would be derived from `WORKOS_API_KEY`
   when the site is public: `SESSION_SECRET` unset, `site_origin` https and its host not in
   `config.LOCAL_HOSTS`. The refusal turns web sign-in off with its own reason, the way a short secret does
   today; MCP is untouched. `config.session_key` keeps its derivation for a local http site (no change in
   `app/config.py`). The words live in `app/web.py`.
2. **Error logs.** No log line Spotter writes, and no line the server writes about an exception leaving the app,
   carries an exception's message. `_db` in `app/web.py` logs `calllog.crash_text(exc)` (type and frames) in place
   of `exc_info`. `PageErrors` keeps raising after it sends the 500 page (tests rely on it). A filter on the
   `uvicorn.error` logger, added once in `_set_up_logging`, turns any record with `exc_info` into its message
   plus `calllog.crash_text` of the exception, and clears `exc_info` and `exc_text`.
3. **`/ready` held.** The answer is held for `READY_HOLD_SECONDS = 5`, a cap named before any data: the platform
   calls `/ready` only during a deploy, so a deploy waits at most 5 seconds more, and a flood costs one database
   check every 5 seconds. Revisited from the logs. One check runs at a time: callers that come while it runs take
   its answer. The held answer belongs to the app `create_app` built, and the clock is a seam the tests set.
   `/health` is unchanged.
4. **Signed-out POST.** `csrf.valid` returns False before reading the body when the session holds no token. Read
   on `f49edb7`: pages mint a token only for a signed-in person (`app/web.py:775`) and at the sign-in callback
   (`:1494`), so a signed-out visitor holds none. The refusal and its page are unchanged.
5. **MCP response headers.** `web.fallback` adds `X-Content-Type-Options: nosniff`, `Cache-Control: no-store` and,
   on an https site, the HSTS header to every response from the MCP app (`/mcp`, `/.well-known/...`), each only
   when the response did not set it. The library's own `Cache-Control: public, max-age=3600` on the metadata
   stays. No CSP or frame header there.
6. **Tests run with a secret.** The shared web settings in the tests (`WEB` in `tests/test_web.py`) gain the
   file's `SESSION_SECRET`. A test that needs the derived key sets it up on purpose.
7. **No new text an assistant reads.** No string literal of 20 or more characters is added to or removed from any
   `app/` file but `app/web.py`, so `evals.need` stays no. Constants and log words in `app/main.py` stay short or
   go in docstrings.

### Considered and left out

- **A Host allowlist.** The platform's edge routes by host name and answers "Application not found" for a host no
  service holds (its forum, not its docs), and a browser always sends the address's own host, so a foreign Host
  cannot reach the app through a browser. The one reflected Host (`GET /mcp/` redirects to the Host it was sent)
  is then not reachable. The old platform address serves the same app; MCP tokens are bound to the site's
  address and the sign-in callback is fixed to it, so nobody can sign in there. Removing that address is a
  dashboard step, decided later.
- **`form-action` in the page policy.** Sign-out is a form whose answer is a redirect to the sign-in provider,
  and browsers apply `form-action` to a form's redirects, so `form-action 'self'` would break sign-out, and the
  consent item's sign-in form after it. No way to inject markup into a page was found.

## What exists (read on `f49edb7`)

- `app/config.py:100` `session_key`: `SESSION_SECRET`, else HKDF of `WORKOS_API_KEY` with a fixed label.
  `LOCAL_HOSTS` at line 45.
- `app/web.py:572` `problem`; `:556` `PAGE_HEADERS`; `:614` `PageErrors` (sends the page, re-raises); `:674` `_db`
  (logs with `exc_info=True`); `:876` `fallback`; `:1110` `logged_write` (already logs `crash_text`); `:3552`
  `routes` (the session middleware, `csrf.protect` on every non-GET route).
- `app/csrf.py:41` `valid`: reads `request.form()` before comparing.
- `app/main.py:182` `_set_up_logging` (filters on `uvicorn.access` and the `spotter` handler); `:227` `_readiness`,
  `:237` `ready`; `:259` `create_app`.
- Tests: `tests/test_web.py:35` `SITE`, `:38` `SESSION_SECRET`, `:39` `WEB` (client id and API key, no secret); 27
  test files import from it. `/ready` is tested in `tests/test_hardening_schema.py`. The MCP metadata's cache
  header is set by the library (`mcp/server/auth/handlers/metadata.py`).
- `docs/contracts/stage-2.md:42` says the key is derived when `SESSION_SECRET` is unset.

## What changes

| File | Change |
|---|---|
| `app/main.py` | The `uvicorn.error` filter (decision 2) in `_set_up_logging`; `/ready` held and single (decision 3) |
| `app/web.py` | `problem` refuses the derived key on a public site (decision 1); `_db` logs `crash_text` (decision 2); `fallback` adds the three headers to MCP responses (decision 5) |
| `app/csrf.py` | `valid` refuses before reading the body when the session holds no token (decision 4) |
| `tests/test_web.py` | `WEB` gains the session secret; tests of the derived key and the short secret adjusted to the new rule, never loosened |
| Other test files | Only where a test fails for decision 1 (web settings built without a secret), 3 (`/ready` read more than once inside the hold) or 5 (a pin of the MCP responses' headers) |
| `tests/test_edge.py` | New: the attack tests below |
| `docs/contracts/stage-2.md` | A dated note under its `SESSION_SECRET` row: required on a public site since this item |
| `docs/contracts/security-edge.md` | This contract, with dated build notes at the end |

Out of this item (security part 2, after consent): a fresh sign-in before export, delete and the owner page;
feedback read and delete moved to an owner web page; an invite list; limits on calls in flight; no call-log row
per refused call; a cap on sign-in code exchanges; sign-in state age and PKCE; a bearer issued before sign-out
refused; the import count by sets; the two MCP resources behind the account gate. The consent item carries:
sign-out that ends every copy of the cookie, the `__Host-` cookie name, the account delete order, accounts made
only by a web sign-in.

## Package

One package, one builder, every file above. Shared with the consent item, which builds after this one merges:
`app/web.py` (different functions), `app/main.py` (not the lifespan) and `tests/test_web.py` (`WEB`).

## Tests (`tests/test_edge.py`, each written to fail on today's code where the fault exists)

1. Signed out, a POST of a 1 MiB multipart body to a form route: 403 "Form expired", and the form is never parsed
   (a seam on `Request.form` records no call). Signed in with a wrong token: 403 as before.
2. A web page crash whose message holds a sentinel; a lost database on a page with the sentinel in its message;
   a web write crash with the sentinel: no captured log line holds the sentinel, and each holds the type.
3. The `uvicorn.error` filter: a record with `exc_info` whose message holds the sentinel formats with the type and
   frames and without the sentinel; `_set_up_logging` called twice adds it once; a record with no `exc_info` is
   untouched.
4. `/ready` called 50 times at once, and again inside the hold: the database is read once; after the hold, read
   again; a 503 is held the same way; a fresh app reads afresh.
5. A public https site with no `SESSION_SECRET`: web sign-in off with the new reason, every page the not-set-up
   page, `/mcp` still answers a valid token; a local http site with no secret still signs in.
6. A cookie signed with the HKDF of the API key, on a public site with a real secret set: refused.
7. A response from `/mcp` (a 401 with no token, and a 200 with one) carries `nosniff`, `no-store` and, on https,
   HSTS; `/.well-known/oauth-protected-resource` carries `nosniff` and keeps the library's cache header; the
   pages' headers are unchanged.

## Eval

None. `python -m evals.need main` on the branch head must say no; if it says yes, the builder stops and says which
literal moved.

## Exit check

1. The test files touched, plain and with `-W error`; the whole suite once on a clean export of the commit.
2. `python -m evals.need main`: no.
3. Release order, each step his word: he sets `SESSION_SECRET` (48 or more random characters, typed by him, never
   in a chat) on the platform and deploys the current code first, so the cookie key changes once and web sign-in
   keeps working; then this item merges and deploys. If web sign-in says "not set up" after the deploy, the
   secret is missing or short: he fixes the variable and deploys; MCP keeps working meanwhile.
4. Live check: `/health`, `/ready`, `/`, `/hi` 200 and `/mcp` 401; an `/mcp` 401 carries `nosniff` and
   `no-store`; signing in on the web works.

## Build notes, 2026-11-29

1. **Decision 1.** The check is `web.public_site` (https, host not in `LOCAL_HOSTS`, read as
   `Settings.database_problem` reads it), placed after the short-secret check. A plain http site on another host
   still derives its key, as the decision says. The new reason: "SESSION_SECRET is not set. A public site signs its
   session cookie with its own secret: set it to at least 32 random characters."
2. **Decision 2, tests.** Under the test client nothing writes the server's own line about a crash, so test 2
   catches the raised exception and writes it to `uvicorn.error` with `exc_info`, as uvicorn does, then reads every
   captured line. No log line was added to `PageErrors`. In test 3, "whose message holds the sentinel" is read as
   the exception's message: the record's own words are kept.
3. **Decision 3.** The hold runs from when a check ends. A caller that waited on a check that was cancelled runs
   its own. Three tests in `tests/test_hardening_schema.py` that read `/ready` before and after a change of revision
   now move the clock past the hold between the reads, and one also checks the answer is held before it.
4. **Decision 5, with no MCP settings.** There is no MCP app in that branch: `/mcp` is the server's own 503 route,
   and the stand-in router's 404s under `/mcp/` and `/.well-known` are raised to Starlette's own error layer, so
   neither gains the headers; only the redirect from `/mcp/` does. The pin in `tests/test_web.py` says so.
5. **Tests changed outside `tests/test_edge.py`.** `tests/test_web.py`: `WEB` with the secret; a duplicate keyword
   in the short-secret test; the no-secret-on-a-page test checks the derived key too; the lost-database test checks
   type and frames, and no message and no traceback, in the log; the MCP header pin gains the new headers.
   `tests/test_hardening_schema.py`: as in note 3.
6. **Checks.** Each new test was run on the code before the change, and each behaviour was undone once in a
   copy outside the worktree: every one turned tests red. `python -m evals.need main`: no.

## Build notes, 2026-11-29, fix round

1. **Decision 2, the library's own lines.** The MCP library's server runs `logging.basicConfig` on the root logger
   when it is built, and its `mcp` loggers wrote `logger.exception` lines there with the exception's message, for
   a crash outside `Wrapper.call` (such as in `SpotterServer.list_tools`). `_set_up_logging` now gives the `mcp`
   logger a handler of Spotter's own, added once and known by its name: stderr, the same format and request id as
   Spotter's own lines, and `_NoErrorText` as a handler filter. The `mcp` logger no longer passes its lines on to
   root. Its level stays as `build_server` sets it. Tests read that handler's real stream during a `tools/list` that
   crashes: the type and frames, never the message, and nothing reaches a handler on root.
2. **Decision 3, a cancelled leader.** The shield the review proposed made no difference when tried: an anyio
   scope cancel already left the worker thread's read to finish and be held, and a native task cancel (`Task.cancel`,
   which uvicorn sends its request tasks when a graceful shutdown runs out of time) went through the shield and
   the check ran again. So the check is now a task of
   its own on the `ReadyCheck`, owned by no request; it holds the answer and clears itself when it ends, and every
   caller waits on it through `asyncio.shield`. A cancelled caller stops waiting and the check still ends. Build
   note 3's line "a caller that waited on a check that was cancelled runs its own" no longer holds: no caller's
   cancel stops the check. The test cancels the leader's task natively while its read is held.
3. **Left as it is.** A failing app start (the lifespan) is logged by the server with its traceback as plain text,
   which no filter can rewrite. The lifespan only starts the library's session manager.

## Notes by the main chat, 2026-11-29, after the fix round

1. **A check task that never ran.** A check task cancelled before its first step never reaches its `finally`, so
   it would stay as the running check and every later `/ready` would wait on it and fail. Nothing cancels the check
   task but the server's own shutdown, so no path to it was found; `ReadyCheck.answer` now also starts a fresh check
   when the running one is done. Its test: `test_a_check_task_cancelled_before_it_ran_does_not_stop_later_calls`,
   red with the guard undone in a copy.
2. **The review's probe, rerun.** A crash planted in `calllog.tried` during a real `tools/call` writes, on Spotter's
   handler, the library's fixed line, the exception's type and frames, and not its message; a handler on root gets
   nothing.
3. **For part 2.** The library sends an unexpected tool error's own text back to the caller in its error result.
   The caller is the account's own assistant, so no other account sees it; it stays as it is in this item.
