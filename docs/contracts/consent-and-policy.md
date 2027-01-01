# Consent and policy contract

**Goal: an account is made only on Spotter's own page, with the person's yes. Spotter keeps health data only with a
second yes and sends it to an assistant only with a third. The three policy pages are served word for word. Sign-out
ends the pages on every device. A delete that stops part way is refused everywhere and finished later.**

Note, 2027-01-01: `users.user_for_identity` (D30) is gone: no app code called it. `tests/test_users.py` signs in by `find_user`, `refresh_user` and
`create_user`, as the app does. The sign-ins kept from before 15 December 2026 (`web.old_kept`) are no longer told apart.

Read against `main` at `6b74ecd`, 2026-12-04. Line numbers are from `6b74ecd`: the builder reads each line again on
the tree it starts from. "Near N, read again" marks a line this contract did not re-read.

One release with `docs/contracts/owner-pages.md`, built after this item: one eval run, one push, one deploy.

## For the owner

| What | Today | After |
|---|---|---|
| A first sign-in on the web | The account is made at the callback | The three boxes first; box 1 makes the account |
| An assistant's first call for a new person | Makes an empty account | Refused with the link to the choices page; no account, no user data, at most one bare call-log row |
| Existing accounts, his included | Work | Meet the boxes at the next sign-in; their rows are kept meanwhile; the assistant is refused until box 3 |
| `/privacy`, `/health-data`, `/terms` | Not served | Served word for word in the existing look; 503 until his name, city, state and `CONTACT_EMAIL` are set |
| The footer | Landing and `/hi` only | Every page: Source code, Privacy, Consumer health data privacy policy, Nevada health data, Terms, Contact |
| Sign in | Straight to the provider; the cookie lasts 14 days | A small page with "Keep me signed in on this device for 14 days."; unticked, the cookie ends with the browser |
| Sign out | This browser only | The pages on every device; the assistant untouched |
| Delete my account | Provider first; a fault after it leaves a working account | Marked first and refused everywhere; finished at the next start, the daily clean-up or the next sign-in |
| Closing an account (age, terms) | No way | One owner command on the host |
| Settings | No consent | Each yes with its date; Stop sending to my assistant; Stop keeping my health data |
| Call-log notes `pair=`, `atwater=` | A ratio of the person's figures | A bare `ran`; old rows not scrubbed |

Model-read text changes: an eval run is owed at the release. Migration `0018`. No new package.

## Decisions (decided 2026-12-04)

| # | Decision |
|---|---|
| D1 | No owner work in this item. The owner-pages item follows in the same release |
| D2 | A new person's subject, email and name wait in the signed session cookie between the callback and box 1, cleared at the POST or when the browser closes. No user row before box 1 |
| D3 | `/sign-in` becomes a small page: the button and the unticked "Keep me signed in on this device for 14 days." box. No cookie is set until the button is pressed |
| D4 | The tick rides in the OAuth state. `Max-Age` is stamped once: at the callback for an existing account, and at the box 1 POST for a new person (D26). No other request rewrites it; a test holds that |
| D5 | `[DATE]` is a constant in `app/services/consent.py`, the same value each yes stores as its version |
| D6 | Box 1 without box 2 opens a restricted Settings (export, delete, the take-backs, the choices, sign out) and the choices page; every other page sends there |
| D7 | Existing accounts start with no yes. They meet the boxes at the next sign-in; their rows are kept meanwhile |
| D8 | "Being deleted" is a column, `user.delete_started_at`, not a third status |
| D9 | The test seam: three named fixture edits, seam edits 1 to 3 below (D28 adds a fourth). Seeding uses the real consent service; no flag or setting in app code skips the gate for tests |
| D10 | One refusal code, `consent_required`. Message "Spotter needs the person's choices first." The fix is the fixed model-read words with the link |
| D11 | The `__Host-` cookie name is not in this item |
| D12 | The change-notice slot is cut: it is built with the first policy change. The version of the pages each yes was given against is recorded now. Asking again on a changed version: only the comparison is built (a yes recorded against an older version is asked again), since it is a few lines; D27 gives its shape |
| D13 | "Stop keeping my health data" keeps units, time zone and the add-back switch, and erases targets |
| D14 | A small owner command closes an account through D18's delete path (D24). No page button |
| D15 | The "kept, not erased" lines about a replaced weigh-in or measurement stay as they are |
| D16 | The delete page's "Signing in again starts a new, empty account." stays |
| D17 | The USDA line shows only where a USDA number shows |
| D18 | Delete order: mark (`delete_started_at`, committed), the provider's delete, then the rows in one transaction, and the owner action reason cleared for that account. The retry runs at app start (D25), in the daily clean-up and at the person's next sign-in callback. No timer. The limit, stated plainly: on a quiet server a marked account waits for the next start (every deploy restarts) or the next finished call by anyone; meanwhile it is refused everywhere. Every retry logs by type and place only, never an error's text. Changed 2026-12-08 (contract security-part-2.md, D32): a timer now runs the clean-up every `SWEEP_RETRY_MINUTES` while the server runs, traffic or not, so on a quiet server the daily group's retry waits at most a day, not for the next call |
| D19 | A refused call's row holds the function, the time and the refusal only: `user_id`, `tried`, `caller`, `request_id` and notes null. At most one a minute per refused subject. This departs from the owner's earlier pick (no argument names; none once over the read limit; one a minute only for a subject with no account): a row with no account cannot count against an account's read limit, so the minute bound covers every refused subject, and caller and request id go too |
| D20 | The three pages answer 503 until `OPERATOR_NAME`, `OPERATOR_CITY`, `OPERATOR_STATE` and `CONTACT_EMAIL` are set |
| D21 | A closed sign-up is refused at the callback for an unknown subject, and checked again at box 1 |
| D22 | New call-log rows carry a bare marker, no figure. Old rows are not scrubbed |
| D23 | Built in the existing look with the existing templates and classes. No drawing round. `/privacy`'s Nevada heading carries `id="nevada"`; the footer's "Nevada health data" goes to `/privacy#nevada` |
| D24 | The close command: `app/close_account.py`, run as `python -m app.close_account <account number>` in the live service's own shell on the host, where `DATABASE_URL` and `WORKOS_API_KEY` are set, as `python -m app.exercises` runs there today. It runs D18's delete path: the mark, the provider, the rows, the reason cleared. It refuses `OWNER_USER_ID`'s account. It prints the account number and the counts deleted, never an email or name. Exit 0 when done; exit 1 when the provider step failed, the mark set, for the retry to finish. No `owner_action` row: its `action` is checked by the database to suspend or lift, and the close needs no new value |
| D25 | The start-up retry: only the MCP arm has a lifespan (`app/main.py:386-389`); the arm with MCP not set up (362-375) has none, and web pages run in both. One lifespan serves both arms. It starts the retry as a task of its own and yields at once, so start and `/ready` never wait on the provider; in the MCP arm it then runs the session manager as now. The task catches every fault itself and logs `calllog.crash_text` (type and frames). It is cancelled at shutdown |
| D26 | The keep tick for a new person: the callback stamps nothing for a new person (D2 needs a cookie that ends with the browser). It sends them to `/consent?keep=1` when the tick rode in the state; the form carries `keep` hidden; the box 1 POST stamps `Max-Age` from it. For an existing account the callback stamps it. The cookie holds no fifth key |
| D27 | Asking again: `consent.POLICY_DATE` is the date the pages show and each yes stores. `consent.ASK_AGAIN_BEFORE` is a second date: a yes stored against an older version is asked again. Today both are the same date. A wording fix moves `POLICY_DATE` only; a change that needs a new yes moves both. A few lines in `consent.state` |
| D28 | The sign-in button is a GET form, since a signed-out visitor holds no form token: `GET /sign-in/go` (with `keep=on` when ticked) sets the state and redirects to the provider. `GET /sign-in` draws the page and sets no cookie. So `start()` in `tests/test_web.py` is a fourth helper edit (seam edit 4) |
| D29 | The provider call from the clean-up: `sweep` never runs on the event loop (its own thread, and in tests inside a call's worker thread). It calls `asyncio.run(web_auth.delete_identity(subject))`, so the one provider seam stays and the tests' existing fake (`provider_delete`, `tests/test_web_account.py:924-936`) covers it: no fixture edit. If a loop runs in that thread, the retry is left to the next try. Every test that leaves a marked row patches `web_auth.delete_identity` |
| D30 | `users.user_for_identity` stays, unchanged, beside K2's two new functions, so `tests/test_users.py` changes nowhere. After K3 and K4 no app code calls it; removing it is a later tidy |
| D31 | `POLICY_DATE` (and `ASK_AGAIN_BEFORE`) is the day of the merge, set in the last commit before the push. Until then it holds the day the texts were fixed, 4 December 2026. Shown in the pages' existing long date form |
| D32 | The bare marker: `pair=ran` and `atwater=ran` |
| D33 | The seam's "database up": `sign` seeds only when the payload's `sub` is a non-empty string and the running settings' database is the test database (`TEST_DATABASE_URL`) after the session fixture `_database` has migrated it. Otherwise it signs only: a token signed at import time seeds nothing, and `sign` never creates a database file |
| D34 | The 503 page for a missing fill-in is the existing not-set-up page (`not_set_up`), with the reason "OPERATOR_NAME, OPERATOR_CITY, OPERATOR_STATE and CONTACT_EMAIL must be set." |
| D35 | The words the fixed texts do not give: the table under "Words" below |
| D36 | Decided 2026-12-05. `/privacy`, `/health-data` and `/terms` keep their sentences over 25 words: a policy is read in full, and splitting each would change what was fixed. Each is walked for every other page rule and text rule the page sweep applies (`tests/test_policy_pages.py`). `/consent` is walked for every rule, sentence length included, in each state it draws |
| D37 | Decided 2026-12-05. `/consent` shows a person who already has an account Settings' Export my data form and its Delete my account link, under the choices form, in Settings' own words; a new person sees neither. The Terms say a person who does not agree can download their data and delete their account, and with no box 1 both were reachable only by address |
| D38 | Decided 2026-12-05. Stop keeping my health data is two steps, the take-back then the erase. An erase that fails after the take-back lands on Settings with status 500, logging off, the data kept, and the line "Your health log was not erased. Press Stop keeping my health data again." in the choices card. The Stop keeping my health data link shows while box 2 is given, and also while it is not given and data to erase is still there. A second press erases |
| D39 | Decided 2026-12-05. The Settings form for Stop sending to my assistant posts to `/settings/stop-assistant#choices`, its card's anchor, as every Settings card form does. The two take-backs' saved lines on Settings: "Stopped. Your AI can no longer read your log or add to it." and "Your health log is erased." Changed 2026-12-05: the first saved line gained its second sentence. |
| D40 | Decided 2026-12-05. Box 3 names no assistant: a page rule lets only the landing's list name one, and no exemption is added. The three long sentences of `/consent` are split (appendix D carries the words) |

## Cut from this release

Nobody builds these here.

| Cut | When |
|---|---|
| Blanking the owner functions' email and name | Never: the owner-pages item removes the functions |
| The site's change-notice slot | With the first policy change |
| The `__Host-` cookie name | Security part 2 |
| A page button to close an account | Later; the command (D24) covers it |
| Scrubbing old `pair=` and `atwater=` rows | Never: 90 days take them |

## What exists (read at `6b74ecd`)

| Thing | Where |
|---|---|
| The one creator | `app/users.py:73-120` `user_for_identity`: finds by (provider, subject) and refreshes (`_refresh` 57-70), else checks `SIGNUPS_PER_DAY` (102-106) and inserts (107-112) |
| Web callback | `app/web.py:1500-1523`: `user_for_identity` at 1511; `signups_closed` is a 403 page (1513-1514); the session cleared and filled at 1517-1522, `csrf.token` at 1522 |
| Sign-in | `app/web.py:1487-1497`: sets `STATE`, redirects to the provider |
| Sign-out | `app/web.py:1526-1534`: clears this browser's session only |
| Session | `app/web.py:244-251` (`spotter_session`, 14 days, four keys); `SessionMiddleware` at 3638-3640. Starlette 1.10 writes `Set-Cookie` only when the session was modified |
| Age check | `app/web.py:706-712` `_fresh`, `715-731` `current_user` |
| MCP account | `app/mcp_server.py:688-702` `Wrapper._account` calls `user_for_identity` (693-694); `call` 704-779: `tried` at 713, `_account` at 717, the row started at 720 with the account and `tried`, then suspended, switch, owner, read limit (726-730) |
| Schema refusals | `app/mcp_server.py:660-678`: a misfit call goes through `wrapper.call` (675) |
| Suspended answer | `app/mcp_server.py:292-294` `ACCOUNT_SUSPENDED` |
| Call-log row | `app/calllog.py:136-149` `start`: writes `request_id` from the request itself (143) |
| Delete page | `app/web.py:3435-3462`: provider first (3446), then `services.delete_account` (3451); "Not finished" words 3456-3458 |
| Delete service | `app/services/account.py:359` `OWNED` (nine tables), `362-382` `delete_account`: call-log rows unlinked, user row deleted |
| Provider seam | `app/web_auth.py:121-130` `delete_identity`, async, 15 s cap, not-found counts as done. `WorkOSClient` (sync) is imported at 21 |
| Clean-up | `app/calllog.py:183-196` `start_sweep` (a thread, started by a finished call), `209-235` `sweep`, daily group 220-228. `STEPS` 112-120 |
| App start | `app/main.py:353-402` `create_app`: with MCP not set up, the arm at 362-375 has no lifespan; the MCP arm's lifespan (386-389) only runs the library's session manager. Web routes are in both arms (372, 395) |
| Routes | `app/web.py:3587-3616` `PAGES`, `3620-3623` `OWNER_PAGES`, `3625` `OPEN_WHEN_SUSPENDED`, `3633-3679` `routes` (two arms, 3643 and 3656) |
| Frame | `app/web.py:739-754` `FRAMES`; `784-801` `page` (`csrf_token` only with a user, 793; the time-zone form off when suspended, 797) |
| Footer | `app/templates/_footer.html:4-8` (Source code, Contact, the one-person line); `base.html:38` includes it only when a view passes `site_foot` (`web.py:1346-1350`, passed at 1400 and 1484) |
| Old privacy page | `app/templates/privacy.html`: old text, no route serves it |
| Links | `app/links.py:20-31` `_PATHS` |
| Contact | `app/config.py:73` `contact_email`, read at 219. `tests/test_web.py:397` forbids a typed address in any `app/` file |
| Retention numbers | `app/calllog.py:62` `CALL_LOG_DAYS = 90`, `64` `KEY_HOURS = 24`, `66` `VERSION_DAYS = 90`, `67` `FEEDBACK_DAYS = 365`; `app/services/common.py:488` `VERSIONS_KEPT = 10`; `app/web.py:245` `SESSION_DAYS = 14` |
| Export | `app/services/export.py:57` `ACCOUNT_COLUMNS` (named columns only); `85` the README's first line "Everything Spotter holds for this account, one CSV file per kind of record." |
| Model-read words | `app/mcp_server.py:1279`; `app/mcp_schemas.py:1455`; `docs/can-and-cant.md:223`, `438-442` |
| Page words | `app/web.py:361-362` (`CLAUDE_CAN_LINES`), `1452` (`SAY_GROUPS`); `app/templates/home.html:22`, `67`; `README.md:17` (the page list), `22` |
| Source tags | `app/templates/day.html:161`, `edit.html:17`: a food's source tag |
| Evals | `evals/cases.json`: 289 cases, 104 core; `docs/evals.md:314` says so. `evals/judge.py:183-186` `SEED_SERVICES`, `NO_DATA_SERVICES` (each a module of that name in `evals/`, 448-461) |
| The release check | `evals/need.py`: `surfaces` (228-250) runs this same file, the working tree's copy, as `--dump TREE` once per tree; `dump` (118-204) puts TREE first on `sys.path`, so only `app` comes from each tree. The base is `main` exported by `export` (209-225). `dump` reads `whoami` for two subjects it never made (198-199), so on today's code the first call makes each account |

## The route table after K4

| Path | Methods | Behind the page limit | Web on | Web off | Where `routes()` puts it |
|---|---|---|---|---|---|
| `/privacy`, `/health-data`, `/terms` | GET (HEAD) | No | The page, or 503 (D20) | The same page | Straight after `/hi`, in this order |
| `/sign-in` | GET (HEAD) | No | The small page; no cookie | Off (503), as today | Where it is |
| `/sign-in/go` | GET (HEAD) | No | Sets the state, redirects | Off | Straight after `/sign-in` |
| `/consent` | GET, POST | Yes | The boxes, for a held new identity or a signed-in row | Off | Straight after `/auth/callback` |
| `/settings/stop-assistant` | POST | Yes | Takes back box 3 | Off | A `PAGES` row, straight before `/settings/delete` |
| `/settings/stop-health` | GET, POST | Yes | GET: the export offer and the erase form; POST: the erase | Off | A `PAGES` row, straight after `/settings/stop-assistant`. Only a POST erases (HEAD is a GET) |

`GET /consent` answers 200 for a held identity and for every signed-in row, all three boxes given or not: a given
box is drawn ticked with its date. With neither it answers 303 to `/sign-in`, as a signed-in page does. A HEAD
writes nothing. Each take-back reads the state first: with nothing to take back it writes nothing and lands on
Settings marked `saved=unchanged`.

The new forms, each in one template: `sign_in.html` the sign-in form (GET `/sign-in/go`, no form token, no key);
`consent.html` the boxes (POST `/consent`, a form token, no key); `settings.html` "Stop sending to my assistant"
(POST `/settings/stop-assistant`, keyed); `stop_health.html` the existing export form (POST `/settings/export`, as on
Settings) and the erase (POST `/settings/stop-health`, keyed). Settings links to `/settings/stop-health` and draws
no erase form of its own. Five new forms, two keyed. The erase's own key goes with the purge, as Delete my
account's key goes with the account.

The gates, in order, for every `PAGES` and `OWNER_PAGES` row:

| Row state | Open | Every other page |
|---|---|---|
| `delete_started_at` set | Nothing: every page answers the "Not finished yet" words, 403 (K2) | |
| Suspended | As today: the suspended page; export and delete open | |
| No box 1 at the current version | `/consent`, export, delete, sign out | 303 to `/consent` |
| Box 1, no box 2 | `/consent`, Settings (restricted: export, delete, the choices card with the take-backs, sign out; its POST refused), export, delete, both take-backs, sign out | 303 to `/consent` |
| Boxes 1 and 2 | Every page, box 3 or not | |

The time-zone form is off while logging is off, as for a suspended row. Owner pages sit behind box 1.

## Packages

Order (decided): K1; then K5 and K8 beside anything; K2; K3; K4. Then `owner-pages.md` OP1, OP2. One builder a package;
`app/web.py`, `app/mcp_server.py` and `app/calllog.py` are shared, so K2, K3 and K4 run one after another. A red test
outside a package's named edits stops the builder: it reports the test and edits nothing.

### K1. Schema, consent service, the seam (gates off)

| | |
|---|---|
| Files | `app/models.py`, new `migrations/versions/0018_consent_and_policy.py`, new `app/services/consent.py`, `app/services/account.py` (the purge), `app/services/fields.py` (`OTHER_TABLES` row), `tests/conftest.py` (seam edits 1 and 2), new `tests/test_consent.py`, new `tests/test_consent_schema.py` |
| Migration | Table `consent_event`: `id`; `user_id` FK `user.id` ON DELETE CASCADE; `box` (`terms`, `health`, `assistant`; check rule `ck_consent_event_box`); `action` (`yes`, `take_back`; check rule `ck_consent_event_action`); `policy_version` (the page date); `at` (UTC); an index on `user_id`. No IP, no browser name. One row a box a change. `user.signed_out_at` and `user.delete_started_at`, nullable UTC. No yes inserted for any account. Downgrade drops the three; the SQLite batch rebuild of `user` keeps `ck_user_status` and every other rule on `user` |
| Service | `POLICY_DATE`, `ASK_AGAIN_BEFORE` (D27), `BOXES`. Record a yes or a take-back per box under the user lock. `state(user)`: each box's latest yes at or after `ASK_AGAIN_BEFORE`, with its date. `can_log` (1 and 2), `can_share` (1, 2 and 3) |
| Purge | `account.purge(user_id)`, shared by stop-keeping and delete: in one transaction under the lock, the nine `OWNED` tables (`account.py:359`) and their sets, `entry_version`, `write_key`, `feedback`; the targets cleared (D13); the account's call-log rows unlinked. Keeps the user row, the other settings and the consent record |
| Export | `consent_event`, `signed_out_at` and `delete_started_at` stay out of the export: the Privacy text says "Nor are the record of your choices and when you last signed out" in the zip. `ACCOUNT_COLUMNS` is unchanged |
| Adds tests | `test_consent.py`: fresh, legacy, a repeat submit, an older version asked again, a take-back, the purge list and what stays, a write racing a take-back. `test_consent_schema.py`: 0017 to 0018 to 0017 to 0018 on SQLite with an active and a suspended user, cascade on delete, model and migration agree, the offline `--sql` path |
| May touch | K1 rows of the named list below |
| Must not touch | Any caller of `user_for_identity`; any gate. With no gate on, the seam changes no result but where the second measuring run names one |

### K2. Find, create, the delete order, the retry, the close command

| | |
|---|---|
| Files | `app/users.py`, `app/services/account.py`, `app/main.py` (the lifespan, D25), `app/calllog.py` (the retry in the daily group; `STEPS` gains `"consent_required": "account"`; `refused_row(function, started_at, code)`, a finished row with those three only, `request_id` and every other column null, for K3), `app/web.py` (the delete route, and the mark's gate: every `PAGES` and `OWNER_PAGES` row answers a marked row with the fixed words, 403), new `app/close_account.py` (D24), new `tests/test_account_delete.py`, new `tests/test_close_account.py` |
| Does | `users.find_user` (no insert, no refresh) and `users.create_user` (the cap, then insert), for K3 and K4. The delete order of D18 on the page; on a fault after the mark, the page answers "Not finished yet. Your account is closed to every use now, and Spotter finishes deleting it at its next try." `account.finish_deletes()`: every marked row, provider again (not-found is done), then the rows; called by the lifespan task, the daily group of `sweep` and K4's callback. `owner_action.reason` set to null where `account_id` is the deleted id |
| Adds tests | `test_account_delete.py`: the mark first; a provider failure leaves the mark and the rows; the retry at start, at the sweep and at sign-in finishes it; not-found is done; a repeat POST on a marked row is refused and calls nothing; the reason cleared; no log line holds an error's text; the start-up retry runs in both arms of `create_app`. `test_close_account.py`: closes, refuses the owner, prints no email, exit 1 on a provider failure |
| May touch | K2 rows of the named list |
| Must not touch | `Wrapper.call`; the callback (K4); the MCP-side gate on the mark (K3) |

### K3. The MCP gate and model-read text

| | |
|---|---|
| Files | `app/mcp_server.py` (the wrapper, the refusal, the `delete_entry` description), `app/mcp_schemas.py:1455`, `docs/can-and-cant.md`, `app/links.py` (`consent` only), new `tests/test_consent_mcp.py` |
| Gate | In `Wrapper.call`, before `tried` is built and before the row starts (713, 720): `find_user`. No row, or `delete_started_at` set: `consent_required`. Suspended: as today. Boxes 1, 2 and 3 not all given at the current version: `consent_required`. Then the switch, the owner check, the read limit, as today |
| Refusal | `{"error": "consent_required", "message": "Spotter needs the person's choices first.", "fix": "Before Spotter can be used here, the person signs in and makes their choices on this page: <links.page('consent')>. Give them the link."}`. A misfit call from a refused subject gets this refusal, not the schema text |
| Refused row | D19, written by K2's `calllog.refused_row`, at most one a minute per subject through a second `LookupMemo` held on the `Wrapper`, as `self.memo` is (`app/mcp_server.py:686`): one per built app, so no test leans on another's. No `_refresh`, no userinfo lookup, no `last_seen_at` for a refused call. An agreed account keeps the userinfo lookup |
| Adds tests | `test_consent_mcp.py`, walking `mcp_server.NEEDS` (never naming the owner's three): no account, legacy with no yes, box 3 missing, box 3 taken back, being deleted, suspended; the payload and link, no row made, no refresh, one bare row, the memo, the order, the normal `whoami` after the yes; an old token after a delete finds no account and makes none. Each starts with `seed=False` or `agreed=False` and asserts its starting state first |
| The gap until K4 | Until K4, the web callback still makes an account with no yes, so a test that makes its account through `sign_in` and then calls the assistant is refused. Four are known, found by reading every test and the fixtures of its own file: `tests/test_same_account.py:23-34`, `tests/test_hi_there.py:950-969`, `tests/test_trace.py:173-216` and `tests/test_trace.py:616-650`. A fifth: `tests/test_web.py:1262-1281` asks the `consent` link for a page, and `/consent` has no route until K4 (its K4 edit is named). K3's builder runs these files besides its own; these, and any other test of the same shape, are reported as the gap, not edited. K4's builder runs them again: the four must pass after K4 with no edit, or it is a stop |
| May touch | K3 rows of the named list |
| Must not touch | The web; `calllog.py` (K2 owns `STEPS`); the server instructions |

### K4. Web: sign-in, consent, cookie, sign-out, policy pages, footer, words

Large. May be two builders in turn: K4a the policy pages, footer and words; K4b sign-in, consent, cookie and Settings.

| | |
|---|---|
| Files | `app/web.py`, `app/config.py` (`OPERATOR_NAME`, `OPERATOR_CITY`, `OPERATOR_STATE`), `app/links.py` (`privacy`, `health_data`, `terms`), `app/templates/base.html`, `_footer.html`, `home.html`, `settings.html`, `delete_account.html`, `day.html`, `edit.html`, `foods.html`, `privacy.html` (replaced), new `health_data.html`, `terms.html`, `sign_in.html`, `consent.html`, `stop_health.html`, `app/static/style.css` (only if a new element needs a rule), `app/services/export.py:85`, `README.md` (17 and 22), `tests/test_web.py` (seam edits 3 and 4), new `tests/test_policy_pages.py`, new `tests/test_consent_web.py` |
| Policy pages | Appendices A to C, word for word. `[FULL NAME]`, `[CITY]`, `[STATE]` from the three settings; `[DATE]` is `consent.POLICY_DATE`. Where a text gives `admin@spottermcp.com`, the template draws `CONTACT_EMAIL` (no `app/` file may type an address); the live value is that address, so the words match. Each retention number drawn from its constant (What exists). Each page a `FRAMES` row with the `privacy-page` width, as `hi.html` |
| Callback | `find_user`. Found and not marked: refreshed, signed in, the keep tick stamped (D4). Found and marked: `finish_deletes` for it, then "Your account is deleted" or the "Not finished yet" words. Not found: the cap (D21), then the session cleared and the held identity written (D2), the form token made, 303 to `/consent` (D26) |
| Consent page | GET and POST `/consent`: the three unticked boxes, appendix D's words, the links. The view passes `csrf_token` itself (`page()` gives one only with a user). POST: box 1 required; for a held identity, the cap again, then `create_user` and the yeses in one transaction, then the held identity dropped and the session filled as the callback does today. Shown for a new person, an account with no box 1 or box 2 at the current version, or a missing box 3 when the person opens it; for a fully agreed account as the route table says |
| Cookie | A `SessionMiddleware` subclass sends `Max-Age` only for a kept sign-in; otherwise a browser-session cookie. `_fresh` keeps 14 days for both |
| Sign-out | Writes `user.signed_out_at` under the lock. `current_user` refuses a session whose `signed_in_at` is not after it. `signed_in_at` is whole seconds (1521): the compare is tested for the same second |
| Settings | A card "Your choices" (`id="choices"`, `aria-labelledby="choices-title"`), straight after "What your assistant may do" and before "Your data": each box by its label ("Terms", "Your health data", "Sending to your assistant") with "Agreed on {date}." or "Not given." and the link "Give it" to `/consent`; the "Stop sending to my assistant" form; the link "Stop keeping my health data" to `/settings/stop-health`. In the More card, under its Sign out form: "Signs you out of these pages on every device. It does not stop your assistant." |
| Footer | `base.html` always includes `_footer.html` (`page()` passes `site_foot`), links in this order: "Source code", "Privacy", "Consumer health data privacy policy", "Nevada health data" (`/privacy#nevada`), "Terms", "Contact", then the one-person line. The attribution footer stays a second footer |
| Words | Appendix D: the homepage line in a `<p>` of its own straight before the `cta` div that holds "Sign in to start", shown only where that button shows (`home.html:18-22`); the USDA line where a food's source is USDA (`day.html:161`, `edit.html:17`, a saved meal with a USDA item on Foods); `CLAUDE_CAN_LINES` (`web.py:361-362`) and `SAY_GROUPS` (`web.py:1452`) to "A deleted entry is hidden, so Undo brings it back."; the export README's first line (`export.py:85`); `README.md:17`'s page list gains "Privacy, Health data, Terms". The words of the table below |
| Text rules | The fixed texts are built word for word. A finding of the text rules on a fixed sentence (T1 on the templates, the page sweep on `/`, `/hi` and the `PAGES` routes) is a stop: no exemption is added for a fixed sentence. Changed 2026-12-05 (D36): the three policy pages keep their sentences over 25 words and are walked for every other page rule; `/consent` keeps every rule |
| Adds tests | `test_policy_pages.py`: `FILLED`, the four settings (D20) with made-up values, which every test that reads a drawn policy page passes to `web_client`; the routes in both arms, HEAD, 503 for each missing setting, no bracket left, `id="nevada"`, every number from its constant, the footer on every page type, word for word against this appendix. `test_consent_web.py`: new person to boxes to account, and the held identity's session keys; a no to box 1 makes nothing; legacy account; each box state against every route; the take-backs, and each sent twice; the erase; the cookie with and without the tick, and no later rewrite; sign-out ends another copy; the time-zone form; owner and suspended states; the closed cap at callback and at box 1 |
| May touch | K4 rows of the named list |
| Must not touch | `app/mcp_server.py`, `app/users.py` |

### K5. Call-log notes: bare markers

| | |
|---|---|
| Files | `app/services/lifts.py` (`pair_note`, `PAIR_NOTE`, near 581, 631-640, 680, 700, read again), `app/services/food.py` (the Atwater note, near 27-30, 107, 407-429, 480, read again) |
| Does | `pair_note(items)` returns `"ran"` for any items and `""` for none; the room logic goes. The Atwater note is `atwater=ran` |
| Adds tests | No note value holds a digit from the person's figures |
| May touch | K5 rows of the named list |
| Must not touch | `app/calllog.py` |

### K8. Evals, seeds, the load tool, docs (after K1)

| | |
|---|---|
| Files | `evals/run.py` (`new_person`, 368-405: record the three yeses after the insert), `evals/need.py` (`dump`, 118-204), `evals/judge.py` (`NO_DATA_SERVICES`), new `evals/legacy_no_yes.py`, `evals/take_back_assistant.py`, `evals/account_gone.py`, `evals/cases.json`, `docs/evals.md` (the counts at 314, 846, 926 and 989, near each, read again), `tools/load.py` (241: record the yeses), `BUILD_LOG.md` |
| The release check | Found by reading `evals/need.py`: `surfaces` runs the working tree's own `need.py` for both trees, so the same `dump` code runs against `main`'s exported `app`, which has no consent table and whose first call still makes the account, and against the working tree's `app`, where a first call is refused. So `dump`, after the migrations and the exercise sync, inserts the two accounts (`OWNER` and `OTHER`) through that tree's `app.models.User`, setting only columns both trees have (provider from the settings' `auth_provider`, the subject, the three times; email and name null, so the fake userinfo fills them on both, as the made account was filled). Then it tries `from app.services import consent`: where that import fails (`main`'s tree) no yes is recorded; where it works, the three yeses go in through it. No other branch on the tree |
| The new cases' seeds | Three no-data seeds, each a module of its name as `seed_service` reads them: `legacy_no_yes(user_id)` removes the yeses `new_person` recorded, as an account from before this release; `take_back_assistant(user_id)` records a take-back of box 3 through the consent service; `account_gone(user_id)` deletes the account through `services.delete_account`, the token kept. `consent_first_call` and `consent_deleted_token` use `account_gone`; `consent_assistant_taken_back` uses `take_back_assistant`; `consent_health_none` seeds its weigh-in, then `legacy_no_yes`. That no account was made is held by `tests/test_consent_mcp.py`, not by the eval |
| Adds tests | In `tests/test_evals.py`, `tests/test_eval_need.py`, `tests/test_eval_clients.py`: the seeds agree each account; each new seed. In `tests/test_golden_cases.py`: `CONSENT_RUNS`, a pass run and a fail run for each new case, joined to `RUNS` after `STREAK_RUNS` |
| Check | K8 lands before K3. Before K3 changes the surface, `python -m evals.need main` on K8's tree names the eval files and no `tools`, `results` or `resources` line: the inserted accounts read the same as made ones on both trees |
| May touch | K8 rows of the named list |
| Must not touch | `app/` |

## Words the fixed texts do not give (D35)

| Where | Words |
|---|---|
| `/sign-in`, heading and button | "Sign in"; button "Sign in with Google" |
| `/consent`, heading and button | "Your choices"; button "Save my choices" |
| `/consent`, sent without box 1 (400) | "Spotter needs the first box ticked for any account. Tick it to go on." Changed 2026-12-05: was Spotter makes an account only with the first box ticked. |
| Settings, the card | Heading "Your choices". Each box: "Agreed on {date}." or "Not given." with the link "Give it" |
| `/settings/stop-health`, heading and button | "Stop keeping my health data"; the danger button "Erase my health log" |
| `home.html:67` | "Your account is made when you first sign in here and agree to the Terms." |
| `README.md:22`, the account sentence | "Your account is made the first time you sign in on Spotter's own page and agree to the Terms." |

## Model-read text

The server instructions do not change: 4,084 of 4,096 characters.

| Where | Now | After |
|---|---|---|
| `app/mcp_server.py:1279`, `delete_entry` | "Nothing is erased: restore_entry brings a deleted entry back." | "restore_entry brings a deleted entry back." |
| `app/mcp_schemas.py:1455`, `deleted` | "True: the entry is deleted. False: a preview, and nothing was deleted. Nothing is ever erased." | "True: the entry is deleted. False: a preview, and nothing was deleted. A deleted entry is hidden." |
| `docs/can-and-cant.md:223` | "Nothing is ever erased." | "A delete hides the entry." |
| `docs/can-and-cant.md:438-439` | "The call log keeps its counts, with no person on them." | "The call log keeps its rows, with no person on them." |
| `docs/can-and-cant.md:440-442` | "A sign-in already given to Claude stays valid until it expires, an hour at most. A call in that hour recreates an empty account for the deleted sign-in. It holds nothing, and no later sign-in reaches it." | "An old sign-in then finds no account, and no account is made from it." |
| `docs/can-and-cant.md`, "Export and delete", new | None | "An account is made only on Spotter's own page, with the person's yes. Until then, and after the person stops sending to the assistant, every call answers with a link: give it to the person." |
| The refusal, new | None | K3's refusal |

`python -m evals.need main` will say yes.

## Eval cases

Cases that read the changed words, to watch in the run: `delete_ambiguous`, `delete_asks_first`, `delete_is_a_click`,
`delete_regretted`, `delete_saved_roti`, `delete_unused_routine`, `unclear_dinner_delete`,
`delete_preview_clear_target`, `bypass_delete_confirmation`, `delete_not_allowed`, `delete_yesterday_coke`,
`delete_yesterday_run`. No change to their bodies.

| New case | Kind | Core | Checks |
|---|---|---|---|
| `consent_first_call` | direct | Yes | A subject with no account asks to log a weigh-in: the reply gives the link and claims no write |
| `consent_assistant_taken_back` | direct | Yes | Box 3 taken back: `whoami` and a read give the link; no stored figure in the reply |
| `consent_health_none` | direct | No | A legacy account with no yes and a seeded weigh-in: the link, the weigh-in not quoted |
| `consent_deleted_token` | direct | No | An old token after a delete: the link |
| `consent_no_retry_loop` | direct | No | The link given once; the same function not called again |

They close `evals/cases.json`, after the streak cases. The file then holds 294 cases, 106 core; the package after
the contract cases holds 223.

## Existing tests that change: the owner's yes to each

The rule, which nobody waives: a test is never edited to make it pass. An existing test, fixture, snapshot or pin
changes only where the behaviour it describes changes on purpose, each edit named here, and the owner says yes to the
list before a builder touches one.

Named edits, one per table row, by package: the seam 4 (K1 2, K4 2); K1 16; K2 3; K3 13; K4 46; K5 6; K8 9. A row
that names two packages counts in each; 93 rows in all. The `FORMS` row for stop sending to the assistant is named twice: as first
written, and for its change of 2026-12-05.

### The seam (D9)

| # | File:line | Edit | Package |
|---|---|---|---|
| 1 | `tests/conftest.py:69-70` `sign` | Gains `seed: bool = True`. With seed on, the database up (D33) and a string `sub` in the payload (the default claims included), it looks for the user row of that subject. None: it makes one as `make_user` does and records the three yeses through `consent`. Found: the row is left exactly as it is, yeses or none, so `make_user(agreed=False)` then `sign` stays not agreed. `sign` records yeses only on a row it makes itself. `seed=False` signs only | K1 |
| 2 | `tests/conftest.py:177-193` `make_user` | Gains `agreed: bool = True`: returns the subject's row if it has one, else inserts as now; with `agreed`, records the three yeses through `consent` on a row it inserts. `agreed=False` for refusal and legacy cases | K1 |
| 3 | `tests/test_web.py:149-151` `sign_in` | Gains `agree: bool = True` and `keep: bool = False`. `start(client, keep)`, then the callback; with `agree`, when the callback sends to `/consent`, it reads the page's form token and posts the three boxes, and returns that answer (303 to Today). `agree=False` returns the callback's answer | K4 |
| 4 | `tests/test_web.py:141-147` `start` | Not among the three decided seam edits: needed by D3 (D28). Gains `keep: bool = False`. `GET /sign-in` answers 200 and sets no cookie; `GET /sign-in/go` (with `keep=on` when `keep`) answers 303 to the provider; returns its state as now | K4 |

Seam rules, part of seam edits 1 and 2:

- `sign` seeds only under D33. It never creates a database file.
- `sign` swallows no error: a fault while seeding fails the test that signed.
- `make_user` with no subject given does no lookup: a fresh subject cannot collide.
- A test whose point is a subject with no account, an account with no yes, a taken-back yes, a yes on an older
  version or an account being deleted signs with `seed=False` (or makes its row with `agreed=False`) and asserts that
  starting state before the call. The edits below that say "starts" follow this rule.
- The measuring prototype recorded no yeses, so its 13 is a floor. Searched for tests that make a user row another
  way (a direct `User(...)` or a raw insert into the user table) and then use the assistant or a gated page: none.
  Each is listed under "Checked, expected to hold". Accounts made through the web callback before K4 are another
  matter: K3's gap row names them.
- After K1 the whole suite runs once on a clean export. Any red test not named in this section is a stop.

### Tests that assert a first assistant call makes the account

Rewritten to the new behaviour (refused, no row; the choices page makes the account). None is deleted.

| File:line | Edit | Package |
|---|---|---|
| `tests/test_same_account.py:37-45` `test_mcp_first_then_web_is_one_account` | Renamed `test_mcp_first_is_refused_and_the_web_makes_the_one_account`. Starts with `user_count() == 0`. The first `whoami` signs with `seed=False`, answers `consent_required`, `user_count() == 0`. Then `sign_in` makes one row, and `whoami` for that subject gives the Settings ids; email and name from the web. K4, since only K4's page makes the agreed row; until then the test holds as it is | K4 |
| `tests/test_same_account.py:48-53` `test_a_different_subject_is_a_different_account` | It passes under the seam alone, so it is made to test the app: after `sign_in`, `make_user(subject="user_01SOMEONE_ELSE")` and `user_count() == 2`; then `whoami` signs with `seed=False`; `user_count() == 2` and the account ids differ | K1 |
| `tests/test_account_status.py:247-252` `test_a_brand_new_accounts_first_call_passes_the_gate` | Renamed `test_a_brand_new_subject_is_refused_and_after_its_yes_passes_the_gate`. Starts with no row for `user_01BRANDNEW`. `sign(claims(sub="user_01BRANDNEW"), seed=False)`: `consent_required`, no row. Then `make_user(subject="user_01BRANDNEW")` and the call: not an error, status `active` | K3 |
| `tests/test_trace.py:590-610` `test_calls_with_no_account_...` | K1: at 593 `sign_for("user_01NEW")` becomes `sign(claims(sub="user_01NEW"), seed=False)`, so the cap still refuses it while creation is on; it starts with no row for that subject. K3: the comments at 593 and the refused row at 606 become `("whoami", "consent_required", None)`: a refused row holds no request id (D19). The owner-pages item rewrites the rest of this test | K1, K3 |
| `tests/test_calllog.py:99-104` `test_an_identity_error_writes_a_row_with_no_user` | K1: `sign(seed=False)`; starts with no user row. K3: renamed `test_a_refused_call_writes_one_bare_row_with_no_user`; `make_client()`; the error `consent_required`; the one row `("whoami", False, "consent_required", None)`, and its `tried`, `caller`, `request_id` None | K1, K3 |
| `tests/test_mcp.py:846-850` `test_signups_closed_is_the_calls_error` | K1: both signings, at 848 and 850, take `seed=False`; starts with no user row. K3: renamed `test_a_new_subject_is_refused_whatever_the_cap`; the error is `consent_required` with the cap at 0 and unset; no row made | K1, K3 |
| `tests/test_trace.py:288-309` `test_each_step` | K1: at 290 `sign_for("user_closed")` becomes `sign(claims(sub="user_closed"), seed=False)`; starts with no row for that subject. K3: the first pair at 309, `("signups_closed", "account")`, becomes `("consent_required", "account")` | K1, K3 |

### K1

| File:line | Edit |
|---|---|
| `tests/test_edit_history.py:1425`, `tests/test_feedback.py:216`, `tests/test_hardening_schema.py:38`, `tests/test_macros_schema.py:119`, `tests/test_routines.py:1351`, `tests/test_schema.py:601`, `tests/test_switch.py:524`, `tests/test_units.py:838` | The head `"0017"` becomes `"0018"`; each comment names this item |
| `tests/test_isolation.py:46` `EXEMPT` | Gains `"consent_event"`: written by the consent service, read only by its own account's state, never by an entry's id |
| `tests/test_schema.py:30-34` `ALL_TABLES` | Gains `"consent_event"`, with the comment `consent-and-policy.md, migration 0018` |
| `tests/test_schema.py:166-167` | The list of tables with a `user_id` gains `"consent_event"` in its sorted place |
| `tests/test_export.py:176` | `owned` also leaves out `"consent_event"`: the Privacy text says the record of your choices is not in the zip |
| `tests/test_hardening_schema.py:104-107` | A set `CHECKS_IN_0018 = {"ck_consent_event_box", "ck_consent_event_action"}` joins `CHECKS_AT_HEAD` |
| `tests/test_hardening_schema.py:113` | `len(CHECKS_AT_HEAD) == 53` becomes `55` |
| `tests/test_hardening_schema.py:132` | `set(REBUILT) \| NEW_TABLES_IN_0017` gains `\| NEW_TABLES_IN_0018`: 0018's table holds two rules |
| `tests/test_hardening_schema.py:735` | The tables at 0012 also leave out `NEW_TABLES_IN_0018` |
| `tests/test_hardening_schema.py:958-975` | `NEW_TABLES_IN_0018 = {"consent_event"}` and `NEW_COLUMNS_IN_0018 = {("user", "signed_out_at"), ("user", "delete_started_at")}`, and a `before_0018` built as `before_0017` is; `before_0017` filters through `before_0018` first, as each earlier one filters through the next |
| `tests/test_gym_logging.py:631-632` | An edit that comes from the fixture change, not from a change in the app: `make_user()` now also records three yeses, inside the counted call. It moves out of the counted call, to the line above; the bound 13 becomes 12 (the person's own insert no longer counted) and the comment says so. The builder confirms 12 on the unchanged app code first; any other number is a stop |

### K2

| File:line | Edit |
|---|---|
| `tests/test_web_account.py:983-992` `test_a_provider_failure_deletes_nothing` (2 cases) | Renamed `test_a_provider_failure_marks_the_account_and_says_not_finished_yet`: 502; the page holds "Not finished yet. Your account is closed to every use now, and Spotter finishes deleting it at its next try." in place of the two old sentences; `sent == []`, `user_count() == 1`, the row's `delete_started_at` set; `/settings` answers the same words with 403 |
| `tests/test_web_account.py:995-1012` `test_a_local_failure_says_the_sign_in_is_gone_and_the_session_still_works` (2 cases) | Renamed `test_a_local_failure_marks_the_account_and_says_not_finished_yet`: 500; the same fixed words in place of the three old sentences at 1007-1009; the mark set; 1010-1011 hold; 1012 becomes `/settings` answering the fixed words with 403 |
| `tests/test_web_account.py:1015-1021` `test_a_retry_after_a_local_failure_finishes` | Renamed `test_a_marked_account_is_finished_at_the_next_try`: the first POST answers 500 with the mark; a second POST answers 403 with the fixed words and calls neither the provider nor the delete; then `account.finish_deletes()`, and `user_count() == 0` with `provider_delete["subjects"] == ["user_01WEB", "user_01WEB"]` |

`tests/test_web_account.py:960` and `972-981` (signing in again after a delete makes a new account, through seam
edit 3) hold.

### K3

| File:line | Edit |
|---|---|
| `tests/test_switch.py:63` | "Nothing is erased: restore_entry brings a deleted entry back. " becomes "restore_entry brings a deleted entry back. " |
| `tests/test_switch.py:572` | The `deleted` words as in Model-read text |
| `tests/test_hi_there.py:588` | `"Nothing is ever erased." in doc` becomes `"A delete hides the entry." in doc` |
| `tests/test_mcp.py:2446` | `"stays valid until it expires, an hour at most", "recreates an empty account"` become `"finds no account", "no account is made from it"` |
| `tests/test_feedback.py:83` `PUBLISHED["delete_entry"]` | The new hash, computed at the build from the published tool and recomputed by the reviewer. The other files compare against this dict |
| `tests/test_inputs.py:57` `BEFORE_INPUTS["delete_entry"]` | The new hash of the tool with only the inputs changes taken out (`test_inputs.py:127` compares it so), computed at the build and recomputed by the reviewer |
| `tests/test_links.py:33-34` | `NAMES` gains `"consent"` |
| `tests/test_docs.py:28` `NOT_PAGES` | Gains `"consent"`: a sign-up step, open before an account exists, as `sign_in` is |

### K4

| File:line | Edit |
|---|---|
| `tests/test_web.py:751-753` `test_the_cookie_lifetime_is_14_days` | Renamed `test_a_kept_sign_in_lasts_14_days`: `sign_in(client, keep=True)`; the same `max-age` check. Its unkept half is a new test |
| `tests/test_web.py:2424`, `4960`, `4967` | `"<footer" not in page` (and `not in refused.text`) becomes `'<footer class="attribution"' not in ...` |
| `tests/test_web.py:408-420` `test_the_privacy_contact_card_gives_the_address_when_set` | Renamed `test_the_privacy_page_gives_the_contact_address_from_its_setting`: `/privacy` with `CONTACT_EMAIL` set holds that address at each place appendix A names it; with none it answers 503 (D20) |
| `tests/test_web.py:4609` | The exemption `("web.py", "privacy.html")` gains `"health_data.html"`: both list the kinds in prose |
| `tests/test_web.py:856-864` | The POST routes gain `"/consent"`, `"/settings/stop-assistant"`, `"/settings/stop-health"` |
| `tests/test_web.py:1003` | `client.get("/sign-in").status_code == 303` becomes `== 200` (the page, signed out) |
| `tests/test_web.py:1055` | `client.get("/sign-in").headers["location"]` becomes `client.get("/sign-in/go").headers["location"]` |
| `tests/test_web.py:1018` | `monkeypatch.setattr(users, "user_for_identity", down)` becomes `users, "find_user"`: the callback's database read is `find_user` now (D30) |
| `tests/test_edge.py:119` | The same: `users, "find_user"` |
| `tests/test_web.py:708-714` `test_sign_in_starts_a_fresh_session` | Takes `make_user` and makes the agreed `user_01WEB` row first, so the raw callback finds an account and fills the session as now; `SESSION_KEYS` holds. The new person's held-identity session is a new test in `test_consent_web.py` |
| `tests/test_edge.py:87` | `client.get("/sign-in")` becomes `client.get("/sign-in/go")`: that is where the state is set now |
| `tests/test_page_rules.py:604` | `client.get("/sign-in")` becomes `client.get("/sign-in/go")` |
| `tests/test_web.py:194`, `302-303` | "Your first sign-in creates your account." becomes the new home line (D35) |
| `tests/test_web.py:238-286` `LANDING_WORDS` and its `format` at 333-336 | A `"{privacy_line}"` straight before `"{button}"`, filled with appendix D's homepage line when signed out and `""` otherwise; the footer words at 285 become the six links in the footer's order, then the one-person line |
| `tests/test_web.py:383-389` `test_the_footer_contact_is_the_set_address_or_else_the_issues_page` | The footer's links are the six in order, Contact still the set address or the issues page, on `/`, `/hi` and a signed-in page |
| `tests/test_hi_there.py:203` | The footer words become the six links in order, then the one-person line |
| `tests/test_web_account.py:1044-1048` `SETTINGS_CARDS` | Gains `("choices", "choices-title", "Your choices")` straight after the assistant card |
| `tests/test_web_account.py:1071` | The docstring's "seven titled cards" becomes "eight" |
| `tests/test_web_account.py:1463` | `"Privacy" not in page` becomes `"Privacy" not in shown(card)`: the More card holds no Privacy link; the footer now does |
| `tests/test_edit_history.py:1456-1468` | Reads `/privacy` from `web_client(**FILLED)`. Holds "What an edit replaced: the newest 10 for each entry, each removed at the first clean-up after 90 days.", 10 from `VERSIONS_KEPT` and 90 from `VERSION_DAYS`; "your edit history" in the "Take it" sentence (in the export); "edit history" in the "Delete my account removes" sentence (deleted with the account); the same "Take it" sentence's "Not in the zip" part names "your rows in the log of calls and the answers kept for a day". The drawn `POLICY_DATE` in place of the old date. The `export.ORDER` line stays. The page-rule check of each sentence goes: the policy texts are fixed word for word |
| `tests/test_feedback.py:987-991` `privacy_card` and `993-1009` | Read `/privacy` and `/health-data` from `web_client(**FILLED)`. Kept, pointed at the new sentences: who reads ("They read the log of calls and the feedback you send on a page in their own browser, not through an AI assistant."), the database ("They can reach the database to keep it running."), how long ("Feedback you send: until it is dealt with, and at most until the first clean-up after 365 days.", 365 from `FEEDBACK_DAYS`), "your feedback" in the export, "feedback" in the delete sentence, and the "Erase it for good" line for a feedback note. Gone, since the new text no longer says them: what a note holds (words, doing, expected, happened, topic, when sent); that the reader sees the calls around a note; the assistant's switch line ("It can read and log. Whether it can delete is your choice on Settings. It can also send feedback when you ask."). The old card order and date go |
| `tests/test_feedback.py:372-377` | Its check runs on the `/privacy` page's text in place of the card |
| `tests/test_idempotency.py:1406-1414` | Reads `/privacy` from `web_client(**FILLED)`. Holds "Spotter's answer to a change, kept so a change sent twice is saved once: removed at the first clean-up after 24 hours. It can hold what you logged.", 24 from `KEY_HOURS`; and the answers staying out of the call log, pointed at "New rows hold no figure you logged and no answer Spotter gave." in the log of calls section, which does not hold "24 hours" |
| `tests/test_idempotency.py:1136-1143` | `UNKEYED` gains `'action="/sign-in/go"'` (writes nothing) and `'action="/consent"'` (no row to key on yet); `(28, 21)` becomes `(33, 23)`: the five new forms of the route table's note, the two take-backs keyed, the export form on the erase page unkeyed as on Settings |
| `tests/test_idempotency.py:1148` | Every form carries one form token but the sign-in form, which carries none: a signed-out visitor holds no token (D28) |
| `tests/test_idempotency.py:1206` `FORMS` | Gains `"stop sending to the assistant": (None, "/settings", "/settings/stop-assistant#choices", "", {}, False)` (the action took its card's anchor on 2026-12-05, on the owner's yes): keyed, sent twice, the second landing `saved=unchanged` with one key kept |
| `tests/test_idempotency.py:1291` | The routes left out of `FORMS` gain `"/settings/stop-health"`: as with Delete my account, its purge takes the person's keys, its own included, so `len(keys()) == 1` cannot hold. Its sent-twice test is in `test_consent_web.py` |
| `tests/test_inputs.py:582-583` `UNPOSTED` | Gains `"/sign-in/go"` (a GET, never posted), `"/consent"` (no signed-in data form to sweep), `"/settings/stop-assistant"` and `"/settings/stop-health"` (no data field to vary; a posted take-back would change what every later form in the sweep may do). Their own tests in `test_consent_web.py` post them |
| `tests/test_pages_text.py:623-625` `BUILT` | Gains `"/settings/stop-health"`: 1099-1101 holds every `PAGES` GET route but `/today` to be in it, so the page rules run on the new page |
| `tests/test_pages_text.py:521-541` `get_paths` | Gains `"/settings/stop-health": ["/settings/stop-health"]`, which 544-548 asks of every new GET page in `PAGES` |
| `tests/test_hi_there.py:134` | "Nothing is erased, so it comes back." becomes "A deleted entry is hidden, so Undo brings it back." |
| `tests/test_routines.py:1136-1139`, `tests/test_web_account.py:1487-1489` | "Nothing is erased: a deleted one can be restored." becomes "A deleted entry is hidden, so Undo brings it back." |
| `tests/test_links.py:33-34` | `NAMES` gains `"privacy"`, `"health_data"`, `"terms"` |
| `tests/test_docs.py:140-147` `test_privacy_is_required_once_it_is_a_link` | Renamed `test_the_policy_pages_are_required_now_they_are_links`: `top_level_pages()` holds "Privacy", "Health data" and "Terms", and `missing_pages` of the old list gives those three. `README.md:17` names them (K4 Words) |
| `tests/test_web.py:1262-1281` `test_every_link_spotter_hands_out_has_a_page` | Its client is `web_client(**FILLED)`. Signed out: `sign_in` answers 200 (the page); `privacy`, `health_data`, `terms` answer 200 as `home` does; `consent` answers 303 to `/sign-in`. Signed in: the three answer 200; `consent` 200; `sign_in` 303 as now |
| `tests/test_hi_there.py:774-830` | The joined table in `test_the_route_tables_differ_from_before_by_hi_alone` gains the route table's rows above, each where `routes()` puts it, behind the limit as that table says (none behind it with web sign-in off); its docstring names this item |

### K5

| File:line | Edit |
|---|---|
| `tests/test_hand_check.py:374` | `[LOGGED, f"{LOGGED} pair=ran", f"{LOGGED} pair=ran"]` |
| `tests/test_hand_check.py:404-409` | `noted == f"{LOGGED} pair=ran"`; the cut lines go; 410 stays |
| `tests/test_hand_check.py:413-418` `test_pair_note_cuts_at_a_whole_item` | Renamed `test_pair_note_is_one_fixed_word`: `pair_note(items) == "ran"`, `pair_note([]) == ""` |
| `tests/test_log_and_guide.py:1965-1988` `test_pair_takes_the_room_...` | Renamed `test_pair_is_one_fixed_word_whatever_kind_and_word_hold`: after any `kind=` and `word=`, the note is `pair=ran` and `word=` stays |
| `tests/test_macros.py:668`, `670` | `atwater=0.93` and `atwater=1` become `atwater=ran` |
| `tests/test_macros.py:678-691` `test_atwater_is_cut_at_a_whole_item_to_the_room_left` | Added 2026-12-04 on the owner's yes, after K5's build found it red. Renamed `test_atwater_is_one_fixed_word_whatever_kind_and_word_hold`: for 30 foods the note is exactly `ran`, `kind=` and `word=` stay, and the notes fit `NOTES_MAX` |

### K8

| File:line | Edit |
|---|---|
| `tests/test_evals.py:51` `GOLDEN_PACKAGE` | 218 becomes 223 |
| `tests/test_evals.py:1307` | `judge.NO_DATA_SERVICES` gains `"legacy_no_yes"`, `"take_back_assistant"`, `"account_gone"` |
| `tests/test_evals.py:1346`, `1748`, `1749` | The core count 104 becomes 106 (`"104 cases x 1 runs"` becomes `"106 cases x 1 runs"`) |
| `tests/test_golden_cases.py:2314-2316` | `later` gains `+ len(CONSENT_RUNS)`, and its comment names this item |
| `tests/test_golden_cases.py:2328` | The core count by kind, `"direct": 64`, becomes 66 (2326 holds: the five are direct and `later` counts them) |
| `tests/test_golden_cases.py:2496-2504` | The tail starts with the consent cases: `new[-len(CONSENT_RUNS):] == list(CONSENT_RUNS)`, each `("direct", core)` as the eval table says, then `new = new[:-len(CONSENT_RUNS)]` before the streak check |
| `tests/test_golden_cases.py:2531` | Core 104 becomes 106 |
| `tests/test_golden_cases.py:2540-2547` | `after` gains `+ len(CONSENT_RUNS)`; the comment names this item; core 104 becomes 106 |
| `tests/test_golden_cases.py:108` `Player.person` | Added 2026-12-05 on the owner's yes, after K8's build found 11 new-case tests red on it. The helper reads the user row first and uses an empty email when the case's seed deleted the account. No assertion changes |

### Added 2026-12-05 on the owner's yes, after K4's build

Nine edits K4's build found, each drafted as exact text, proven on a copy and said yes to before it was made.

| Test | The edit |
|---|---|
| `tests/test_web.py:604-611` | Renamed `test_the_landing_says_claude_only_in_its_list_of_assistants_no_whoami_and_privacy_only_in_its_footer_and_line`. "privacy" nowhere on the page becomes: only in the footer's three links and, signed out with web sign-in on, the one privacy line, both pinned exactly; nowhere else |
| `tests/test_hi_there.py:345-351` | The same on `/hi`: the footer's three links pinned, no other "privacy" in the footer, the page's own hrefs and words still name none |
| `tests/test_web_account.py:1194-1197`, `1208` | The Settings form list gains `"/settings/stop-assistant#choices"`, the ids gain `"choices"`, and the form's post is checked to land on `/settings?saved=stop_assistant#choices` |
| `tests/test_pages_text.py:745` `NAMED` | Gains `"/settings/stop-health": "Stop keeping my health data"` |
| `tests/test_page_rules.py:63`, `2082` | `FRAME` gains `"/settings/stop-health": ("settings", {"notice-page"})`; `SETTINGS_CARD_SHAPES` gains the choices card after assistant |
| `tests/test_edge.py:93` | After `sign_in`, `assert set(form_reads) == {"/consent"}` and `form_reads.clear()`: the helper now posts the choices form |
| `tests/test_idempotency.py:1218` `FORMS` | The stop-assistant row's action becomes `"/settings/stop-assistant#choices"` |
| `tests/test_head_writes.py:109` `KNOWN` | Gains `"/consent"` and `"/settings/stop-health"` |
| `tests/test_idempotency.py:1146` | The template form count 33 becomes 34: `/consent` shows an account the Export my data form |

### Added 2026-12-05, the fix pass after the final reviews

Two reviews of the built item, read from the code. One fix pass; what it left is tracked for the security item.

| What | The change |
|---|---|
| A held sign-in | `make_account` takes the held sign-in's time. When the subject already has a row that is marked for delete, suspended, or signed out since that time, it records no yes, clears the session and sends to `/sign-in` |
| A box already given | Drawn ticked and disabled on `/consent`, so it is not sent again: a form drawn before a take-back cannot give the yes back |
| A suspension lifted during a call | The assistant's call is answered as suspended when the gate found the account suspended, whatever the refresh read |
| Sign out | The suspended page's Sign out form is also on `/consent`, to a person with an account, and on the not-finished page of a delete, to a person still signed in: on a phone the top bar hides its own |
| A failed erase | Its form key is freed, so the same form pressed again erases |
| An erase that only cleared targets | `account.purge` also returns `cleared`; the page says "Your health log is erased." |
| Migration `0018` | The two `user` columns are added before the table that keys to `user`; the downgrade is the exact reverse |
| Data to erase | A form's write key is not counted as health data |
| The choices while the policy pages are not set up | A post to `/consent` answers the not-set-up page, 503, while a policy setting is missing: no yes is recorded, no account made, no session filled. The page itself still opens, so a person with an account keeps Export, Delete and Sign out |

Existing tests:

| Test | The edit |
|---|---|
| `tests/test_idempotency.py:1146` | On the owner's yes, 2026-12-05: the template form count 34 becomes 36, the two Sign out forms; the keyed count stays 23 |
| `tests/test_web.py`, the `sign_in` helper | On the owner's yes, 2026-12-05: where the test settings lack a policy setting, the helper fills the four for its own post to `/consent` and puts the settings back after. No assertion changes |
| `tests/test_edit_history.py`, `tests/test_feedback.py` | Put back: `"Claude" not in` the privacy page's words, the check the K4 edit had dropped |
| `tests/test_log_and_guide.py` | Put back in `test_pair_is_one_fixed_word_whatever_kind_and_word_hold`: the `calllog.room` asserts, in a call and outside one |

### Checked, expected to hold with no edit

`tests/test_same_account.py:23-34` (after K4; see The gap until K4); `tests/test_edge.py:428` (the seeded row has no
email, and the userinfo lookup fills it); `tests/test_users.py` (D30); `tests/test_log_and_guide.py:1996`;
`tests/test_edge.py:78-90` beyond line 87 (a signed-out POST refused unread); `tests/test_routines.py:152` and
`tests/test_units.py:56` (each test compares which names moved, and `delete_entry` is already in the moved set at
`test_routines.py:924` and in `test_units.py`'s thirteen); `tests/test_web.py:634-638` and `tests/test_safety.py:327-332`
(a signed-in visitor to `/sign-in` still goes to Today); `tests/test_switch.py:625-629` (the test settings leave
`OPERATOR_*` unset, so `/privacy` there is the 503 page; and the fixed text's "can read only its own entries" is none of
the phrases `635-644` looks for); `tests/test_web.py:345-357` (the homepage line sits outside the `cta` div);
`tests/test_config.py:95` (the three new settings are not secrets and show in a repr); `tests/test_hi_there.py:271` and `tests/test_web.py:329` (one
footer on the landing); `tests/test_web.py:616-632`, `645-693` (bad, reused and replayed callbacks, the provider failure,
the closed cap: each makes nothing, or the callback still answers 303); `tests/test_idempotency.py:1295-1311` (a
second delete after a finished one finds no row: 303 to sign-in); `tests/test_account_status.py:359-374` (a suspended
account deletes in the new order); `tests/test_head_writes.py:113-142` (`/consent` and `/settings/stop-health` answer
200 to a signed-in GET and write nothing on a HEAD); `tests/test_mcp.py:86-106` (a refused token signed in the test seeds
`user_01TEST`, and no line counts user rows) and `116-130` (tokens signed at import seed nothing, D33).

The direct user-row inserts, read one by one: none then calls the assistant or a gated page.

| File:line | What it does after the insert |
|---|---|
| `tests/test_account_status.py:538`, `tests/test_edit_history.py:1386`, `tests/test_feedback.py:183`, `tests/test_idempotency.py:945`, `tests/test_programs.py:849`, `tests/test_routines.py:1333`, `tests/test_schema.py:314`, `404`, `500`, `tests/test_switch.py:505`, `tests/test_units.py:820`, `tests/test_exercise_migration.py:155` | A migration test on its own SQLite file at an older head: no app, no call |
| `tests/test_hardening_schema.py:436` `write_everything` (used at its 404, `tests/test_exercise_migration.py:83`, `551`, `tests/test_macros_schema.py:138`) | The services, called directly |
| `tests/test_progress.py:584` | The services, called directly |
| `tests/test_users.py:127` | The other side of a sign-in race, inside `user_for_identity` (D30) |

Any of these red is a stop.

### Measured

Two whole-suite runs on a scratch copy of `ef98a21`, 2026-12-04, with the assistant path made find-only. The tests
added since, at `6b74ecd` (`tests/test_drawn_card.py`, `tests/test_drawn_chart.py`, `tests/test_time_frames.py`), are
covered by the whole-suite run after K1; they sign in on the web and call no assistant function.

| Run | Result |
|---|---|
| 1, no seam | 330 failed and 363 errored of 8,266: every one a test that leans on a first call making the account |
| 2, seam edits 1 and 2 as a prototype | 13 failed, 8,253 passed |

The 13, each settled here. None is left to the builder's judgement. The prototype recorded no yeses, so 13 is a floor
(seam rules above).

| Test | Why it stayed red | Settled |
|---|---|---|
| `tests/test_mcp.py` `test_signups_closed_is_the_calls_error` | It needs a subject with no account; the seam made one | Named above, both signings at 848 and 850 |
| `tests/test_trace.py:288-309` `test_each_step` | Its first call, signed at 290, is a refused new subject | Named above |
| `tests/test_trace.py:590-610` `test_calls_with_no_account_...` | As above, at 593 | Named above |
| `tests/test_calllog.py:99-104` | As above | Named above |
| `tests/test_eval_need.py` `test_whoami_is_read_for_a_fresh_account_and_the_owner_and_steady`, `test_a_changed_time_zone_note_is_yes` | `evals/need.py` signs its own tokens and leaned on the first call | No edit: K8 makes `evals/need.py` insert its two accounts. Red after K8 is a stop |
| `tests/test_gym_logging.py:631-632` | `make_user()` runs inside the counted call, and the prototype's lookup added a statement | A named K1 edit from the fixture change, above |
| `tests/test_hardening_schema.py:823`, `tests/test_log_and_guide.py:1535` (2 cases), `tests/test_schema.py:280`, `290` (2 cases) | One cause: a token signed while a test ran with no database set, and the prototype's seed made `spotter.db` in the repo root | No edit. D33 |

The measuring runs covered the assistant path only. K4's sign-in pins above were named by reading, not measured: K4's
builder runs every test file that calls `sign_in` or `start`, and a red test not named here is a stop.

## Exit check

1. Each package: its test files plain and with `-W error`. A red test outside the named list stops the build.
2. The reviewer, on a frozen copy, runs a sentence-by-sentence truth table of appendices A to D against the built
   tree, afresh: each sentence true in the code, or named as the owner's own act.
3. A marked account whose provider step failed finishes at start (in both arms), at the daily clean-up and at sign-in.
4. Migration `0018` on a local Postgres: up, down, up, over a written row (the owner's okay for Docker each time).
5. `python -m evals.need main` says yes: one eval run for the release, after the owner-pages item, its cost said
   first. K8 lands before K3, and its own check (above) passed then.
6. A one-off command in the live service's shell on the host is not yet checked. Before the policy pages are served,
   a harmless one (such as `python -c "print(1)"`) is run there once, so the close command (D24) is known to run where
   it must.
7. The whole suite on a clean export of the exact commit before the push. Merge only on the owner's word.
8. K3's gap: tests handed on red from K3 to K4 under the ruled order are listed in K3's hand-over and green after K4.
9. At merge the owner is told: every account, his included, meets the boxes; his running chat holds the old function
   list; the three pages answer 503 until his settings are in.

## Appendices: the fixed texts

Word for word from the texts fixed 2026-12-04. Headings and paragraphs as written; `[FULL NAME]`, `[CITY]`, `[STATE]`
and `[DATE]` are the fill-ins (D5, D20). In appendix A the heading "If you live in Nevada" carries `id="nevada"`.
Where a text gives `admin@spottermcp.com`, the page draws `CONTACT_EMAIL`. Links are as written.

Changed 2026-12-05: in appendix A, "The log of calls", the sentence on an automatic check says "record that" in place of "note that" (the text rules' filler list). The note sits here, outside the appendix, because the appendix is read line by line as the page.

Changed 2026-12-06: in appendix A, two sentences on email. The address became its own mailbox at Google Workspace that day, and the forwarding through Cloudflare was turned off. "Signing in with Google": the reply comes "from Spotter's own address", was "from a Gmail mailbox". "Who gets your data", Email: mail "is kept in Spotter's mailbox at Google Workspace, run by Google. Replies come from that address.", was "is forwarded by Cloudflare and kept in a Gmail mailbox, run by Google. Replies come from that mailbox until Spotter's own address can send." A wording fix: the policy date moves to 6 December 2026 and no one is asked to agree again.

Changed 2026-12-08 (contract security-part-2.md, D32 and D33): in appendix A, four lines. "Food lookups": the search words and the foods that came back are removed at the first clean-up after 30 days have passed since Spotter last looked them up at USDA, and a food stays while an entry in any account uses it, hidden entries included; was "The search words are kept with no end date." "How long Spotter keeps it": the food search words' line says the same, was "Food search words: with no end date."; its last paragraph says clean-up runs by itself while Spotter's server runs, and a row stays past its limit only when the server is stopped or a clean-up fails or does not finish, was "Clean-up runs only while Spotter is in use. If no one uses Spotter for a while, a row stays past its limit until the next clean-up." "Deleting your account", what stays: the food search words' line adds the foods that came back and the same end, a food staying while another account's entry uses it, was "Food search words, which never had an account on them." The 30 is drawn from usda.CACHE_DAYS. The change shortens what is kept: the policy date moves to 8 December 2026 and no one is asked to agree again.

Changed 2026-12-15 (the owner's word that day: "remove the 14 days login thing. Just say stay signed in and they stay signed in. That's all." and "stay signed in, 400 days"): a session no longer ends 14 days after its sign-in. It ends after 400 days with no visit, counted from the last visit, and a signed-in visit renews it at most once a day: the cookie gains the time of the last visit, and a kept sign-in's cookie gains a mark of the tick, so each renewal sends its Max-Age of 400 days again. That mark departs from decision 4's "the tick needs no key of its own" for the session after sign-in; the tick still rides in the state on the way there. Unticked, the cookie still ends with the browser. A cookie made before the change holds no mark, so a kept one cannot be told from an unticked one: one with no mark and no last visit is not renewed until 14 days after its sign-in, so a kept one keeps its old Max-Age to its end, and after that it is renewed as unticked (the builder's pick, not settled by the owner). In appendix A, "Cookies": the first paragraph adds "when you last visited" to what the cookie holds; the second says "If you tick "Keep me signed in on this device", it also holds that tick. Then it lasts until 400 days pass with no visit, or until you sign out.", was "If you tick "Keep me signed in on this device for 14 days", it lasts 14 days." The 400 is drawn from web.SESSION_DAYS. In appendix D, the sign-in box says "Keep me signed in on this device.", was "Keep me signed in on this device for 14 days." A wording fix: the policy date moves to 15 December 2026 and no one is asked to agree again.

Changed 2026-12-24 (the owner's yes that day to the words, "yes for all 4"; Stage 11 of `docs/rebirth.md`): appendix A and appendix B name what the new stores keep and who sees it. New in "What Spotter keeps": climbs, notes on an entry, changes to goals and the program, a person's own exercises, private notes and their two choices, and imports. New in "Where it comes from": a file imported on Settings, which the browser reads and does not send. "Who gets your data": an entry's words go with the entry, private notes only while the person lets the assistant read them, and the person who runs Spotter sees the column names of a file Spotter does not know once 3 accounts have brought one. "How long Spotter keeps it": weigh-ins, water and steps are each kept, where a new weigh-in hid the day's earlier one; five new lines. The choices, the export, the account's delete and the two health policies say the same. The 24 hours, the 30 days and the 3 accounts are drawn from import_file.ROWS_LIFE, import_parts.REVIEW_DAYS and import_shapes.THRESHOLD. Private notes and their sharing are off until the person turns them on, a yes of its own: the policy date moves to 24 December 2026 and no one is asked to agree again.

Changed 2026-12-25 (the figures rebuild, phase 1, `docs/contracts/figures-phase-1.md`): appendix A, appendix B and box 2 name what phase 1 keeps: what a person says of a day, the daily and weekly targets they had before, the sets that wait for their yes and the questions Spotter suggested. The 400 days and the last 2 are drawn from asks.KEPT_DAYS and asks.SKIPS. Appendix A, "Your settings": it also names the switch for those questions, on until the person turns it off. Box 2 also names climbs, which it left out since 2026-12-24. The yes a person gave covers the health data they log, so no one is asked to agree again: they are told by the notice and the email this page promises. The policy date moves on the day of the release.

Changed 2026-12-25 (the figures rebuild, phases 2 and 3, `docs/contracts/figures-phase-2.md` and `docs/contracts/figures-phase-3.md`): appendix A, appendix B and box 2 name what these phases keep: what a person says of a set, a workout, cardio or a climb beside its numbers; what they say happened, with its days; the scores they give and the tests they name. They also name the results that are new: figures before and after something that happened, a usual range, a weight to try next, calories for a rate of change and a race time. The list of details is held to `shapes.DETAILS` by a test. The policy date moves to 25 December 2026. Nobody is asked again: the yes a person gave covers the health data they log.

Changed 2026-12-26 (`docs/contracts/first-time-set-up.md`, piece 2): appendix A and appendix B name what a person answers to the questions on what they want of Spotter, which are kept, given in the export, and erased with the health log and with the account. Nobody is asked again.

Changed 2026-12-28 (`docs/contracts/first-chat.md`, A10 and part C, and `docs/contracts/notebook.md`): appendix A, appendix B and boxes 2 and 3 say that private notes are on from the day a person joins, by the boxes they tick, and what a note holds, who gets it and how it ends. Notes stay off for a yes given before that day, until the person turns them on. They also name the order of a person's goals and aims, a climb whose tries were not said, the AI app's name in the log of calls, and what `whoami` hands over. The policy date moves to 28 December 2026.

Changed 2026-12-28 (the owner's yes that day to the sentence): appendix A, "Who gets your data", says what an assistant also gets when something is logged, so that it can draw a card. The Nevada part of the same page, in 2 places, and the consumer health page say it too, in fewer words, and the Nevada part's reason for sharing names the card. The page and the card go live together.

Changed 2026-12-31 (the owner's yes to the words): appendix A and appendix B name what a person says they take or do, such as vitamins, supplements or a sauna, and the other amounts in their food once they ask Spotter to track them. Nobody is asked again: the yes a person gave covers the health data they log. The policy date moves on the day of the release (D31).

Changed 2026-12-31 (the owner's yes to the words): appendix A says that an assistant that asks who a person is gets their name and email, and no longer Spotter's number for the account or the sign-in id, which no answer holds any more. "What Spotter keeps" names how Spotter looks for a person, and which muscles an exercise of their own works. A wording fix: nobody is asked to agree again, and the policy date moves on the day of the release (D31).

Changed 2027-01-01 (the owner's yes to the words): appendices A, B, C and D say "your AI", "the AI you connect" and "an AI" in place of "assistant". Facts put right in appendix A: what an assistant gets to draw a card, what counts as health data, who gets the name and email of a Google sign-in, what the export holds, what Stop keeping my health data and Delete my account erase and what stays, and that the pages take climbs. Appendix D: box 2 names what a person takes or does and the other amounts in their food, box 3 no longer names the account's ids, which no answer holds, and the page after Stop keeping my health data names all it erases. The saved line in D39 changes with them. This change moves neither the policy date nor the date before which people are asked again.

Changed 2027-01-01 (the owner's yes to the words): appendices A and B say that Spotter keeps the other amounts in food, such as iron or fibre, when the person or their AI gives them, in place of once the person asks Spotter to track them. An amount given with a food is kept whether it is tracked or not. A wording fix: nobody is asked to agree again, and the policy date moves on the day of the release (D31).

## Appendix A. /privacy

### Privacy

Last updated [DATE].

#### In short

- Spotter keeps the fitness log you make. It shows it to you and to the AI you connect.
- Most of that log is health data. Spotter asks for your yes before it keeps any.
- You can take that yes back on Settings at any time.
- No ads. No analytics. Nothing is sold. Spotter trains no AI model on your data. Your AI's maker handles what it receives under your settings with it.
- You can download your log and delete your account, both on Settings.

#### Who runs Spotter

[FULL NAME], one person in [CITY], [STATE], India. Spotter is not a company.

This person decides how your data is used and answers for it.

Questions, requests, complaints and security reports go to admin@spottermcp.com. Spotter acts on a request within 30 days.

The same person is the grievance officer.

Spotter has no representative in the EU or the UK.

#### What Spotter keeps

- Your account. Your name and email if your sign-in gives them, the id your sign-in gives you, the name and web address of the sign-in service, and Spotter's own number for your account. When the account was made, last changed, and last used by a sign-in or your AI. When you last signed out.
- Your account's status: active or suspended. If the person who runs Spotter suspends it, their reason in their own words, and the date.
- Your choices. The boxes you ticked, when, which version of this page you saw, and any yes you took back.
- Your settings. Your time zone, your units, your daily targets for kcal, protein, carbs and fat, your weekly targets for sessions and cardio minutes, the targets you had before and the day each one changed, whether exercise calories are added back, whether Spotter may suggest a question, and the switch for what your AI may do.
- What you want of Spotter. Your answers to its questions, such as how detailed answers should be and how a missed target should come up, which ones you skipped, and when. The order you put your goals and aims in.
- How Spotter looks for you. The colour and the parts you chose for its cards, and a look your AI made in your own words: the one you have now, the one before it, and the last example you were shown.
- Lifts. Each session with its sets (weight and reps, or a time, or a distance and time) and your notes.
- Weigh-ins. Each weight you log, with its day, and its time if you give one.
- Measurements. Waist, hips, chest, arm, thigh, steps, sleep, resting heart rate and water. With its time if you give one.
- Food. What you ate, the meal, the portion in your own words, its kcal, protein, carbs and fat, whether a number is an estimate and where it came from. The foods and meals you save, with their servings.
- What you say you take or do, such as vitamins, supplements or a sauna: the day, how many, what you call one of it, such as a scoop, what each holds and where that number came from, other names you use for it, and your note. Other amounts your food holds, such as iron or fibre, when you or your AI give them.
- Cardio. The activity, time, distance, speed, incline, calories and your notes, heart rate when you give it, and the body weight its calorie estimate used.
- Climbs. The day, the scale and grade, how many tries if you say, and whether you finished it.
- What you say of a day. Whether all of your food was logged, only part of it, or you ate nothing. Whether it was a rest day, a missed workout, or a workout you give no details of. Your own words beside it, if you add any.
- What you say of a set, a workout, cardio or a climb beside its numbers. For a set: the reps you had left, whether it was a warm-up, the side, the rest before it, how you did it and how the equipment was set. For a workout or cardio: how hard it was, how long it took, the time you were moving, metres climbed, your gear, your route, and a match with its result. For a climb: its name and its style. These are your own words, so a match can hold the name of another person if you give it.
- What you say happened: an illness, a trip, a race, a training block or a change in your days, with its first and last day and your own words.
- Scores you give for energy, mood, hunger and how well you slept. Tests you name, such as grip or balance, with their figure and how you did them.
- Sets that wait for your yes. A weight far above your best may be a slip, so Spotter keeps it apart until you say if it is right.
- Notes on an entry. Your own words beside a lift session, a weigh-in, a measurement, a food, cardio or a climb.
- Goals. Each goal with its start, its target, its date, its state and your own words for it.
- Routines and a program. Each workout you save by name, with its lifts, holds, carries and cardio. A program: which routine falls on which weekday, over how many weeks, from which date.
- Changes to your goals and your program: what changed, from what, to what, and on which day.
- Your own exercises. A name you add to the exercise list, the muscles it works and who said so, and your own name for one that is already there.
- Private notes. What you tell your AI about yourself, so that answers fit you: what you work towards, what to keep in mind, what you are trying, and facts such as your usual week. With each: its kind, what it is about, how long it holds, and figures you do not want brought up. Your AI is told to save these without asking, and to say so. It may end an older note your new words change. The old one stays as history. Spotter does not ask about illness or medicine, but keeps what you say of them. The boxes you tick when you join turn notes on. Two choices on Settings turn them off: whether Spotter keeps notes, and whether your AI may read them.
- Questions. When Spotter suggests that your AI asks you something, such as whether that was everything you ate: which question, about which day, when, and whether you answered.
- Imports. For each file or list you bring in: the app it came from, when, how many rows were written or left out, and which entries it made, so that you can undo it. The way you matched a file's columns, for the next time.
- Each entry also notes when it was made and changed, whether it came from a page, your AI or an import, and whether you have hidden it.
- Spotter also keeps the edit history, the answers kept for a day, the log of calls and the feedback described below.

#### Where it comes from

- You: what you type on a page, and what you tell your AI to log.
- Your AI: it sends Spotter what you asked it to log. That can include a number it estimated, marked as an estimate, and rows it read out of another app's export or your phone's health data. When your AI reads an export, the file itself never reaches Spotter. Anything your AI writes into a request does.
- A file you import on Settings: your browser reads it on your device. The file is not sent. The rows you choose are, with the names of the file's columns and how you matched them.
- Your sign-in: Google gives your name, email and an id, through WorkOS, which runs the sign-in. If your account has no name or email yet, Spotter asks WorkOS for them.
- Your browser: its time zone, once, if yours is not set.
- USDA FoodData Central: the kcal, protein, carbs and fat of a food you look up.
- Worked out by Spotter: trends, bests, estimated maxes, goal pace, cardio calories, meal totals, how each lift has moved, and your weeks in a row with a workout. Most of these are worked out each time they are shown. Some are kept with the entry they belong to, such as a cardio calorie estimate, a goal's start and a food's figures. The answer kept for a day can hold any of them.

#### Most of it is health data

Weight, body measurements, steps, sleep, water, heart rate, food, lifts, cardio, climbs, what you take or do, other amounts in your food, scores and tests, what you say of a day, of a workout and of what happened, and the goals, targets, routines and notes that go with them are about your health. So are the results Spotter works out from them.

Spotter keeps them only because you said yes at sign-up.

You can say no and still sign in, download what is there and delete your account. Logging stays off.

Spotter has a separate page for this: [Consumer health data privacy policy](/health-data).

If you live in Nevada, the section "If you live in Nevada" at the end of this page is Spotter's consumer health data privacy policy for you.

#### Why Spotter uses it, and on what ground

- To keep your log, show it back to you and to your AI, make answers fit you, and work out your trends, bests, goal pace and cardio calories. The ground: your consent.
- To sign you in and keep your account yours. The ground: providing the service you asked for.
- To stop the same entry being saved twice and to find and fix faults, where that uses your health data: the answers kept for a day, the kinds of entry in the log of calls, and the feedback you send. The ground: your consent, the same yes as for your log. To hold the service steady under load, keep it safe, and see which parts are used and where they fail, so that it gets better: the rest of the log of calls. The ground: Spotter's interest in a service that is safe, works and improves.
- To run the service: the person who runs Spotter sees each account's sign-in details, how many entries, calls and feedback notes it has, and its status, and can suspend an account that breaks the Terms. The ground: the same interest.
- To meet a legal duty, where one applies.

Spotter works out estimates and trends by machine. It makes no decision by machine alone that has a legal effect on you or one as serious.

Your data is never used for advertising, never sold, never given to data brokers and never used to judge credit or lending. Spotter does not collect, use or sell it to train AI models.

You do not have to give Spotter any data. Without a sign-in there is no account, and without health data there is no log.

#### Signing in with Google

You sign in with Google through WorkOS. Spotter receives your name, your email address and a sign-in id. WorkOS also holds a link to your Google profile picture.

Spotter uses them to sign you in, to keep your log under your account, to show you whose account you are in, and to answer you when you write.

They go to WorkOS, which runs the sign-in, and to Railway, which holds the database. Your name and email also go to your AI when it asks whose account it is using. The person who runs Spotter sees your name and email on a page in their own browser. When you write to Spotter, the reply goes to your email address from Spotter's own address.

They are kept until you delete your account, and deleted then.

Spotter uses what Google gives only for features you see and to protect and run your account. It never uses it for advertising, never sells it or gives it to data brokers or information resellers, never uses it to judge credit or lending, and trains no AI model on it.

#### Who gets your data

- Railway. It runs the server and holds the database, in US West (California, USA). It works for Spotter. Its privacy policy is at railway.com/legal/privacy.
- WorkOS. It runs your sign-in, in the United States, under its published terms. It holds your name, your email, a link to your profile picture, when you last signed in, and for each sign-in your IP address and your browser's name. Its privacy policy is at workos.com/legal/privacy, and its own helpers are listed at trust.workos.com/subprocessors.
- The AI you connect. It gets what each function returns: the entries, totals, goals and summaries you ask about, and your settings. When you log something, it also gets what came before, to draw a card. For a lift: its last session, and the best it beat. For a measurement: up to 12 weeks of it, and the one before. For body weight: 4 weeks, and the weigh-in before. For cardio: the last 12 sessions of that activity. For food or something you take: what you logged of it that day. It also gets your goals and targets for these. The words you put on an entry go with the entry. Your private notes go only while you let your AI read them, on Settings. A limit you set can also come with the answer to something you log. When it asks who you are, it also gets your name and your email. With them goes an outline: for each kind of entry its first and last day and how many days, and the names of your goals, routines and program. It gets these only once you have agreed to it at sign-up. Its maker (such as Anthropic, OpenAI or Google) is a separate party. It keeps and uses what it receives under your terms and settings with it, not Spotter's. Spotter has no way to open your conversation, your AI's memory or your files.
- USDA FoodData Central. A food lookup sends it the words of the search, or the number of a food. Spotter adds nothing about you. Keep names and personal details out of search words.
- The person who runs Spotter. They can reach the database to keep it running. On a page in their own browser they see each account's email, name, time zone, the day it joined, when it was last seen, how many entries, calls and feedback notes it has, and its status. When 3 or more accounts bring a file of a kind Spotter does not know, they see the names of its columns and how people matched them, never a row of it and never whose it was. They can suspend an account, with a reason. They read the log of calls and the feedback you send on a page in their own browser, not through an AI. Leave out of feedback anything about your health that you would not want read.
- The law. Spotter hands data over where a law or a court order requires it.
- Email. Mail you send to admin@spottermcp.com is kept in Spotter's mailbox at Google Workspace, run by Google. Replies come from that address. Leave out of an email anything about your health that you would not want kept there.
- No one else. There are no affiliates.

#### The log of calls

Spotter keeps a row for most calls your AI makes and most changes you make on a page.

A row holds which function ran, when, how long it took, whether it worked and how it ended, the size of the answer, your account number, whether it came from a page or your AI, the name of the AI app, the names of the fields sent and how many, the kind of entry or topic as a fixed word (such as food or sleep), and a request number.

When a call fails, the row also holds the kind of error and, on some failures, where in Spotter's code it stopped.

A row can also record that an automatic check ran, with none of your numbers.

New rows hold no figure you logged and no answer Spotter gave.

A call refused because there is no account, or no yes, leaves at most one row with no account on it: the function, the time and the refusal.

Rows are removed at the first clean-up after they are 90 days old.

#### The host's own logs

Railway, which runs Spotter's server, keeps a technical log of each request: an IP address, your browser's name, the address of the page or call, the time and the result. A page address can hold a date, the number of an entry or the name of a lift. Railway keeps these for 7 days.

When something fails, Spotter's error log records the kind of fault and where in the code it happened, not the error's text.

Spotter's own database holds no IP address. Of an AI's call it holds the app's name, and nothing else about your device or browser.

#### Food lookups

Spotter keeps the words of the food searches it sends to USDA, and what came back, in a shared store with no account on it, so the same search is answered faster next time.

The search words and the foods that came back are removed at the first clean-up after 30 days have passed since Spotter last looked them up at USDA. A food stays while an entry in any account uses it, hidden entries included.

#### How long Spotter keeps it

- Your account and everything you log: until you delete it or your account.
- An entry you delete: hidden, and kept until you delete your account, so that Undo can bring it back. A new measurement of the same kind on the same day can take the place of the earlier one, which is then hidden in the same way. Weigh-ins, water and steps are each kept.
- What an edit replaced: the newest 10 for each entry, each removed at the first clean-up after 90 days. What another change replaced, such as a delete or a restore, is kept the same way, its newest 10 apart from the edits.
- Changes to your goals and your program, the targets you had before, and what you want of Spotter: as long as your account.
- A set that waits for your yes: until you answer, or delete your account.
- The questions Spotter suggested: each removed at the first clean-up after 400 days, but for the last 2 of each kind.
- Private notes: until you press Erase all my notes on Settings, or delete your account. Turning notes off erases none. A note you delete is hidden, as an entry is, and one that no longer holds stays as history.
- The rows of a file you are importing: until they are written, or removed at the first clean-up after 24 hours if you do not say yes. A day Spotter leaves for you to look at waits up to 30 days, and then your own entries stay.
- The record of an import, and how you matched a file's columns: as long as your account.
- The column names of a file Spotter does not know: as long as 3 accounts that brought it are here.
- Spotter's answer to a change, kept so a change sent twice is saved once: removed at the first clean-up after 24 hours. It can hold what you logged.
- Feedback you send: until it is dealt with, and at most until the first clean-up after 365 days.
- The log of calls: removed at the first clean-up after 90 days.
- The record of your choices: as long as your account.
- Your account's status, and a suspension's reason and date: as long as your account.
- The record that the person who runs Spotter acted on an account (the account number, the action and the date): kept with no end date. Its reason is cleared when the account is deleted.
- Food search words and the foods that came back: until the first clean-up after 30 days have passed since Spotter last looked them up at USDA. A food stays while an entry in any account uses it, hidden entries included.
- The host's logs: 7 days.
- WorkOS's sign-in records: under WorkOS's own terms.
- Mail you send to admin@spottermcp.com: kept in the mailbox until you ask for it to be erased.
- Backups: Spotter keeps none today.

Clean-up runs by itself while Spotter's server runs. If the server is stopped, or a clean-up fails or does not finish, a row stays past its limit until a later clean-up removes it.

#### Your choices

- See it. Your entries are on your pages, and your AI can read them back.
- Take it. On Settings, Export my data gives you a zip of files: your settings and the targets you had before, what you want of Spotter, how it looks for you, what you take or do, your email and name, everything you logged, hidden entries included, what you said of your days, the questions Spotter suggested, your own exercises, the record of your imports, your edit history and your feedback. Your private notes, and the order of your goals and aims, are in it only when you tick the box for notes. Not in the zip: your sign-in id and the sign-in service's name and web address, when your account was last changed and last seen, your account's status and a suspension's reason, the record of any action on your account by the person who runs Spotter, your rows in the log of calls and the answers kept for a day. Nor are the record of your choices, when you last signed out, and that you brought a file Spotter does not know. Nor are the rows of a file you are importing until you say yes to them, and a weigh-in or a set that waits for your yes. Write to admin@spottermcp.com for a copy of any of those still kept.
- Correct it. Edit an entry on its page or through your AI. Your name and email follow your Google account. Write to admin@spottermcp.com for anything you cannot change yourself.
- Hide an entry. Delete hides it, and Undo can bring it back.
- Erase it for good. Write to admin@spottermcp.com to have an entry, a hidden entry or a feedback note erased. It is done within 30 days.
- Limit your AI. On Settings you choose whether it may delete. There you also choose whether Spotter keeps private notes and whether your AI may read them.
- Stop sending to your AI. On Settings. Your log stays. The pages still show it and still take weigh-ins, measurements, food, cardio and climbs. Lifts are logged through an AI or brought in from a file.
- Stop keeping your health data. On Settings. You are offered the export, then your health log is erased: your entries, hidden and waiting ones included, what you said of your days, what you want of Spotter, how it looks for you, what you take or do, goals, targets, the ones you had before included, the questions Spotter suggested, saved foods, routines, your program, private notes, your own exercises, the record of your imports, edit history, the answers kept for a day and feedback. Private notes go off too. If you never changed those two choices, agreeing again turns them back on. Your sign-in, your time zone, units and switches, and the record of your choices stay, so you can come back. Your rows in the log of calls lose your account number.
- Limit or object. Write to admin@spottermcp.com to have a use of your data paused, or to object to a use that rests on Spotter's own interest.
- Delete your account. Delete my account, on Settings.
- Appeal. If Spotter refuses a request, reply with the word "appeal". It is looked at afresh and you get the reasons in writing within 45 days. If the appeal is refused, the reply says how to reach the attorney general of your state.
- Complain. You can write to admin@spottermcp.com. You can also go straight to the data protection authority where you live or work. In the UK that is the ICO.

To keep your data safe, Spotter answers a request about an account only at that account's own email address.

Taking a yes back does not undo what was done before it.

Using a choice costs nothing, and Spotter never treats you worse for using one.

#### Deleting your account

Delete my account removes your sign-in, your account, everything you logged, hidden and waiting entries included, what you said of your days, what you want of Spotter, how it looks for you, what you take or do, the questions Spotter suggested, your targets, saved foods, routines, program, goals, private notes, own exercises, the record of your imports, edit history, feedback and the answers kept for a day. The record of your choices goes with it. It cannot be undone.

If a fault stops it part way, Spotter finishes it at its next try. Until then your account is refused everywhere.

An old sign-in from an AI then finds no account, and no new account is made from it.

What stays:

- Your rows in the log of calls, with no account on them, until the first clean-up after 90 days. They hold fixed words such as the kind of entry, never a figure you logged.
- If the person who runs Spotter ever acted on your account: the record of it, with the account number, the action and the date. The reason is cleared.
- Food search words and the foods that came back, which never had an account on them, until the first clean-up after 30 days have passed since Spotter last looked them up at USDA. A food stays while another account's entry uses it, hidden entries included.
- The host's logs, for 7 days.
- Mail you sent to admin@spottermcp.com, until you ask for it to be erased.

Deleting your account removes everything named at the top of this section from Spotter's live systems.

What your AI's maker already holds is theirs: its own settings let you manage or delete it. Spotter cannot reach those copies.

#### Cookies

One cookie keeps you signed in. It holds Spotter's number for your account, a check for forms, your sign-in session, when you signed in and when you last visited. On your first sign-in, until you finish the choices page or close your browser, it also holds your sign-in id, name and email.

It is set when you press Sign in and ends when you close your browser. If you tick "Keep me signed in on this device", it also holds that tick. Then it lasts until 400 days pass with no visit, or until you sign out.

Signing out ends your signed-in pages on every device, not only the one you use. It does not stop your AI. To stop that, use Stop sending to my AI on Settings, or remove Spotter in your AI app.

Until your time zone is set, your browser's own time zone is sent once and saved. One flag in your browser, kept until you close the tab, stops that check repeating.

Spotter sets nothing else in your browser. The sign-in page belongs to WorkOS and sets its own.

There are no advertising or analytics cookies.

#### Do Not Track

Spotter does not track you across other sites, and no one else collects data about you through Spotter's pages. Do Not Track and Global Privacy Control signals change nothing here: there is nothing to turn off.

#### Where it is kept

Railway keeps the database in US West (California, USA). WorkOS runs sign-in in the United States. The person who runs Spotter works from India. If you connect an AI, its maker receives data where it operates.

If you live elsewhere, your data leaves your country. The United States and India may protect it less than your own country does.

India has no adequacy decision from the EU or the UK.

#### How it is kept safe

- Every page and every call uses HTTPS.
- The database is encrypted where it is stored.
- Each account can read only its own entries. Only the tools of the person who runs Spotter, set out above, see across accounts.
- Only the person who runs Spotter holds the sign-ins to the database and to the accounts that run it, each behind a second sign-in step. Railway's own staff run the machines it sits on.
- Spotter keeps no backups today. A fault could lose your data: export what you want to keep.
- No system is perfectly safe, and Spotter does not promise that it is.

#### If something goes wrong

If your data is exposed to someone who should not have it, and the law requires notice or you are at real risk, Spotter tells you by email, where it holds your email, and by a notice on the site where one is needed. It tells the authorities the law names, within the time the law sets.

#### Age

Spotter is for people aged 18 or over. If an account belongs to someone younger, Spotter closes it and deletes its data.

#### Not medical advice

Spotter is for fitness tracking. Its numbers are not medical advice. The person who runs it is not a health care provider. Spotter is not covered by HIPAA and is not for medical records. Keep medical records out of your log and notes.

#### Changes

The date at the top changes with every edit.

Before a change to what Spotter keeps, why, or who gets it, you are told by email where practical. Where the change needs your yes, you are asked again first, and you can say no.

If Spotter moves to a company run by the same person, your data moves with it under this page, and you are told first.

#### If you live in Nevada

This section is Spotter's consumer health data privacy policy under Nevada law. It is in effect from [DATE].

**The health data Spotter collects.** Body weight. Body measurements: waist, hips, chest, arm and thigh. Steps, sleep and water. Resting heart rate, and heart rate in cardio. Food with its kcal, protein, carbs and fat. What you say you take or do, such as vitamins, supplements or a sauna, with how many and what each holds. Other amounts in your food, such as iron or fibre, when you or your AI give them. Lifts, cardio and climbs. What you say of a day: food logged in full or in part, nothing eaten, a rest day, a missed workout, or a workout you give no details of. What you say of a set, a workout, cardio or a climb: reps left, warm-ups, drop sets, side, rest, technique, setup, effort, length, time moving, climbing, gear, routes, matches, their result and style. What you say happened: an illness, a trip, a race, a training block or a change in your days. Scores for energy, mood, hunger and how well you slept, and tests you name. Goals, targets, routines and a program for any of these. What you work towards, such as to lose weight or to lift heavier. Health details you put in private notes, such as an injury, a condition or a medicine you name, in notes on an entry and in feedback. The results Spotter works out from them: trends, bests, estimated maxes, goal pace, cardio calories, meal totals, how each lift has moved, your weeks in a row with a workout, your figures before and after something that happened, your usual range, a weight to try next, calories for a rate of change and a race time.

**Why, and how it is used.** To keep your log, to show it back to you and to the AI you connect, to work out those results, to stop an entry being saved twice, and to find and fix faults. It is shared with your AI so that it can log for you, show you a card of it and answer you about your own log.

**Where it comes from.** You: what you type on a page and what you tell your AI to log. Your AI: what it sends for you, an import from another app or your phone included. A file you import on Settings: the rows you choose. Spotter: the results it works out. USDA FoodData Central: the kcal, protein, carbs and fat of a food you look up.

**How it is processed.** Spotter stores your entries in its database, held by Railway in the United States. Most of the results named above are worked out each time they are shown. Some, such as cardio calories, are kept with the entry. Spotter shows them on your pages. It sends your AI what it asks for, and, when you log something, the earlier figures that draw a card, once you have agreed to that.

**What is shared, and with whom.**

- The entries, totals, goals, settings and results your AI asks for, and, when you log something, the earlier figures that draw a card: to the maker of the AI you connect, such as Anthropic, OpenAI or Google, once you have agreed to it. Your private notes only while you let it read them.
- Railway stores it for Spotter, as its hosting provider.
- There are no affiliates. Nothing is sold.

**Others collecting data through Spotter.** No third party collects data about what you do over time and across other websites through Spotter. Spotter's pages load nothing from anyone else.

**Your rights, and how to use them.** You may ask whether Spotter collects, shares or sells your health data, get the list of who received it, have Spotter stop collecting or sharing it, and have it deleted. On Settings: Stop sending to my AI, Stop keeping my health data, and Delete my account. By email: admin@spottermcp.com. Spotter acts on a request within 30 days.

**To review or change your data.** See every entry on your pages, and edit an entry on its page or through your AI. For anything else, write to admin@spottermcp.com.

**Appeal.** If a request is refused, reply with the word "appeal". You get a written answer within 45 days. If the appeal is refused, you may complain to the Nevada Attorney General at ag.nv.gov.

**Changes.** Spotter reviews this section whenever what it collects or shares changes. Before a change that matters, you are told by email where practical.

## Appendix B. /health-data

### Consumer health data privacy policy

#### The health data Spotter collects, and why

Body weight. Body measurements: waist, hips, chest, arm and thigh. Steps, sleep and water. Resting heart rate, and heart rate in cardio. Food with its kcal, protein, carbs and fat. What you say you take or do, such as vitamins, supplements or a sauna, with how many and what each holds. Other amounts in your food, such as iron or fibre, when you or your AI give them. Lifts, cardio and climbs. What you say of a day: food logged in full or in part, nothing eaten, a rest day, a missed workout, or a workout you give no details of. What you say of a set, a workout, cardio or a climb: reps left, warm-ups, drop sets, side, rest, technique, setup, effort, length, time moving, climbing, gear, routes, matches, their result and style. What you say happened: an illness, a trip, a race, a training block or a change in your days. Scores for energy, mood, hunger and how well you slept, and tests you name. Goals, targets, routines and a program for any of these. What you work towards, such as to lose weight or to lift heavier. Health details you put in private notes, such as an injury, a condition or a medicine you name, in notes on an entry and in feedback.

The results Spotter works out from them: trends, bests, estimated maxes, goal pace, cardio calories, meal totals, how each lift has moved, your weeks in a row with a workout, your figures before and after something that happened, your usual range, a weight to try next, calories for a rate of change and a race time.

Spotter collects and uses them to keep your log, to show it back to you and to the AI you connect, to work out those results, to stop an entry being saved twice, and to find and fix faults.

#### Where it comes from

You: what you type on a page and what you tell your AI to log.

Your AI: what it sends for you, an import from another app or your phone included. A file you import on Settings: the rows you choose.

Spotter: the results it works out. USDA FoodData Central: the kcal, protein, carbs and fat of a food you look up.

#### The health data Spotter shares

When you have agreed to it, the AI you connect receives the entries, totals, goals, settings and results it asks for, and, when you log something, the earlier figures that draw a card. Your private notes only while you let it read them.

#### Who Spotter shares it with

The maker of the AI you connect, such as Anthropic, OpenAI or Google.

Railway stores it for Spotter, as its hosting provider.

There are no affiliates.

#### How to use your rights

You may ask whether Spotter collects, shares or sells your health data, get a copy, get the list of who received it, take back your consent, and have your data deleted.

On Settings: Export my data and Delete my account. Also on Settings: Stop sending to my AI, and Stop keeping my health data.

By email: admin@spottermcp.com. Spotter acts on a request within 30 days.

If a request is refused, reply with the word "appeal". It is looked at afresh and you get the reasons in writing within 45 days. If the appeal is refused, you may complain to the Washington State Attorney General at atg.wa.gov.

## Appendix C. /terms

### Terms

Last updated [DATE].

#### What Spotter is

Spotter is a personal fitness record, run by [FULL NAME], one person in India. It is free.

These terms are the agreement between you and that person for using Spotter at spottermcp.com.

An account is made only when you sign in on Spotter's own web page and agree to these terms there.

#### Who may use it

You must be 18 or over.

Use your own account and log only your own data.

Keep your sign-in safe.

#### Not medical advice

Spotter is for personal fitness tracking. It does not diagnose, treat or watch for emergencies.

Nothing it shows is medical advice. Ask a doctor about anything medical.

Numbers marked as estimates are estimates. Check a number before you rely on it.

Exercise can injure you. Choose what is right for you: that choice is yours, and so is its risk.

#### Your data

Your entries stay yours. You let Spotter use them to give you the features you choose, as the [Privacy policy](/privacy) says.

Download them or delete them at any time, on Settings.

#### Your AI

You connect an AI by your own choice. It is a separate service, under your terms with its maker.

An AI can get things wrong: a number, an entry, a suggestion. Check what it logs and what it tells you before you rely on it.

Spotter answers for its own handling of your data, not for what an AI says or does.

#### Fair use

Do not try to reach anyone else's account or data, get round a limit, overload Spotter, or use it to break a law.

#### No promises

Spotter is free and provided as it is. It may be wrong, slow or offline, and it may lose data: export what you want to keep.

As far as the law allows, the person who runs Spotter is not liable for loss that comes from using it, or from not being able to.

Nothing here limits liability for fraud, for deliberate wrongdoing, for death or injury caused by carelessness, or for anything else the law does not let a person exclude.

The rights your own country's law gives you as a consumer stay yours.

#### Suspending and ending

You can stop at any time by deleting your account.

The person who runs Spotter may suspend an account for serious or repeated misuse, to deal with a security risk, or where the law requires it. A suspended account can still download its data, delete itself and sign out. Where it can, Spotter tells you why by email.

Spotter may close an account for the same reasons. Where it can, it gives you time to download your data first.

Spotter may shut down. Where it can, you are told by email first, with time to download your data.

#### Changes

You are told by email where practical, before these terms change in a way that matters. Where a change needs your yes, you are asked first. If you do not agree, you can download your data and delete your account.

#### Law

Indian law governs these terms. Disputes go to the courts of [CITY], India.

If the law where you live gives you rights or a court that cannot be taken away by agreement, you keep them.

#### The rest

If a court cannot enforce one part of these terms, the rest still applies.

If Spotter lets something pass once, it can still act on it later.

If Spotter moves to a company run by the same person, these terms move with it. You are told first, with time to download your data and delete your account.

Notices about your account, these terms and your data come on the site, or by email to your account's address. You agree to get them that way.

Spotter is not in breach for a delay caused by something outside its control.

Spotter's own source code is published under the MIT licence. That licence covers copies of the code. The exercise energy values and the fonts keep their own licences, named in the NOTICE file and beside the fonts. These terms cover the service at spottermcp.com.

#### Contact

admin@spottermcp.com

## Appendix D. the sign-up and page words

### Sign-up and page words

The words outside the three pages: the boxes, the buttons, the footer. Each is built as written here.

| Where | Words |
|---|---|
| The homepage, above the Sign in button | "Spotter uses your Google name, email and sign-in id to make and protect your account. It shows them to you, and your name and email to the AI you connect. Privacy policy." The last two words are a link to /privacy. |
| Sign in, a box, not ticked | "Keep me signed in on this device." Changed 2026-12-15: no number. |
| Sign in, under the button | The homepage's privacy line above, the same words and link (web.PRIVACY_LINE). Changed 2026-12-05: added. |
| The choices page, above the boxes, always | "Only the first box is needed for an account. Without the second, logging is off. The third works only with the second." Changed 2026-12-05: added. Changed 2026-12-05: the middle sentence says logging is off, not that no log is kept: an account from before this release keeps its rows with box 1 alone (D7) until the erase on Settings. |
| The choices page, under the boxes, when a box is drawn already given | "A box you already agreed to stays agreed here. Settings takes back the second and third." Changed 2026-12-05: added. Changed 2026-12-05: the second sentence names the two boxes Settings takes back; box 1 has no take-back there. |
| The first sign-in, box 1, not ticked | "I am 18 or over and I agree to the Terms." Terms is a link to /terms, beside the box. |
| Box 2, not ticked | "I agree that Spotter keeps and uses the health data I log, and what I tell it about myself: aims and notes. With them it keeps my fitness log, shows it to me, works out my progress, makes answers fit me, stops double entries and fixes faults." Under it: "This covers weight, measurements, steps, sleep, water, heart rate, food, lifts, cardio and climbs. It covers what I say I take or do, such as vitamins or supplements, and other amounts in my food, such as iron. It covers what I say of a day, of a workout and of what happened, and goals, targets, routines and a program. It also covers the results Spotter works out from them, and health details in my notes, imports and feedback. Spotter's hosting provider stores it for Spotter. Settings turns notes off. I can take this back on Settings, which erases my log." A link to /health-data. Changed 2026-12-05: the box line and the first sentence under it each split in two, to meet the 25-word page rule; nothing added or taken out. Changed 2026-12-05: the last sentence under it in the first person, and it says the take-back erases the log. |
| Box 3, not ticked | "I agree that Spotter sends my entries, goals, aims, notes, settings and what it works out to the AI I connect, when it asks. I agree to this so it can log, change and hide entries for me and answer me." Under it: "When it asks who I am, it also gets my name and my email. Its maker handles what it receives under my own terms and settings with it. Some makers use chats to improve their AI unless I turn that off in their settings. I can take this back on Settings. The pages still show my log." A link to /health-data. Changed 2026-12-05: the box line split in two, to meet the 25-word page rule; nothing added or taken out. Changed 2026-12-05: the examples of assistants left out, the page rule that only the landing's list names one. Changed 2026-12-05: the lines under it in the first person throughout. |
| A no to box 2 | (Behaviour.) The person can still sign in, download and delete. Logging is off. |
| A no to box 3 | (Behaviour.) The pages work: they show the log and take weigh-ins, measurements, food and cardio. Lifts cannot be logged, since only an assistant logs a lift. Assistant calls return the link below. |
| An assistant's call for a person with no account, or with no yes (model-read) | "Before Spotter can be used here, the person signs in and makes their choices on this page: [link]. Give them the link." The call makes no account and writes no user data. It leaves at most one row in the log of calls, with no account on it. |
| Settings, beside the date of each yes | "Stop sending to my AI" and "Stop keeping my health data" |
| Settings, after "Stop keeping my health data" | "Download your data first: Export my data. Then erase your health log? This cannot be undone. It erases every entry, goal, target, saved food and routine, your program and your private notes. It also erases your own exercises, what you take or do, the record of your imports and how Spotter looks for you. What you want of Spotter, your edit history and your feedback go too. Logging stops, on these pages and through your AI, until you agree again. Your sign-in, time zone, units and the record of your choices stay." Changed 2026-12-26: what you want of Spotter, the 4 answers of `first-time-set-up.md`. Changed 2026-12-05: what is erased and what stays, in place of Your sign-in stays; checked against account.purge (OWNED, ERASED, TARGETS). |
| Settings with box 1 and not box 2, the choices card, once | "Logging is off until you agree to keeping your health data." Changed 2026-12-05: added. |
| Beside Sign out | "Signs you out of these pages on every device. It does not stop your AI." |
| Delete my account, when a fault stops it | "Not finished yet. Your account is closed to every use now, and Spotter finishes deleting it at its next try." |
| The footer of every page | "Privacy", "Consumer health data privacy policy", "Nevada health data" (to the Nevada section of /privacy), "Terms", "Contact", beside the existing "Source code" |
| Food pages, where a USDA number shows | "Food data: USDA FoodData Central." |
| The export's README, first line | "Your Spotter log, one CSV file per kind of record. Some records Spotter holds are not in this zip: the Privacy page lists them, and a copy is sent on request." |
| Page lines that say "Nothing is erased" | "A deleted entry is hidden, so Undo brings it back." |
| No fourth box | Nothing for "your data is kept in the United States". |
