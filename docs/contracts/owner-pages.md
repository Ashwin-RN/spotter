# Owner pages contract: calls and feedback on the web

**Goal: the owner reads the log of calls and the feedback on pages in his own browser, never through an assistant.
`owner_calls`, `owner_feedback` and `owner_delete_feedback` leave MCP. The accounts page shows one entry count per
account.**

Read against `main` at `6b74ecd`, 2026-12-04, and built after `docs/contracts/consent-and-policy.md` in the same
release. Line numbers are from `6b74ecd`: the builder reads each line again on the tree it starts from, which by
then carries the consent item. "Near N, read again" marks a line this contract did not re-read.

## For the owner

| What | Today | After |
|---|---|---|
| The log of calls | `owner_calls` through his assistant | `/owner/calls`: every account's lines, one account's calls, the calls with no account |
| Feedback | `owner_feedback` and `owner_delete_feedback` through his assistant | `/owner/feedback`: the newest 50 notes, or one account's; a note deleted for good after a confirm step |
| `/owner/accounts` | Five entry columns | One "Entries" column; the calls and feedback counts link to the two new pages |
| His function list | 25 | 22, the same list as everyone's. Everyone else's list is unchanged, byte for byte |
| His running chat | | Holds the old list until he starts a fresh one: a call of the three is then the library's unknown tool |

No text an assistant other than the owner's reads changes. `python -m evals.need main` names the owner's three as
removed; the consent item's eval run in the same release covers it. No migration, no new package, one deploy.

## Decisions (decided 2026-12-04)

| # | Decision |
|---|---|
| C1 | `OWNER_FUNCTIONS`, `is_owner` and `OWNER_ONLY` are removed, with the three functions |
| C2 | The email filter goes from the page and from both services |
| C3 | The calls page moves by links only: no form |
| C4 | No audit row for a feedback delete: no call-log row, no note, no `owner_action` row |
| C5 | One deploy. The owner is told to start a fresh chat |
| C6 | Every owner MCP result model is removed from `app/mcp_schemas.py` |
| C7 | `owner_accounts` returns one `entries` count per account; per-kind counts never leave the query |
| C8 | Calls: 200 a page. Feedback: 50. No paging |
| C9 | Built in the existing look from `owner_accounts.html`'s parts and classes. No drawing round |

## Cut from this release

The calls page has the default overview, the per-account view and the no-account view only. No request id,
function, caller, failed-only, every-call or extra time-window view. The services keep those filters, as the back
end for a later page item; their service tests (group B) stay.

## What exists (read at `6b74ecd`)

| Thing | Where |
|---|---|
| The owner tuple | `app/mcp_server.py:281` `OWNER_FUNCTIONS`; `283` `READ_FUNCTIONS` from `NEEDS` (265; the three rows near 277, read again) |
| Refusal and check | `app/mcp_server.py:287` `OWNER_ONLY`; `377` `is_owner`; `653-656` `list_tools` hides the three; `727-728` the wrapper's owner check |
| The three | `app/mcp_server.py`: `owner_calls` 1606-1630, `owner_feedback` 1644-1655, `owner_delete_feedback` 1667-1674 (their decorators and comments from near 1591, read again); imports 106-107; module note 29 |
| Result models | `app/mcp_schemas.py`: `OwnerAccount` 1801, `OwnerCall` 1810, `OwnerAccountCall` 1828, `OwnerCallsResult` 1835, `NoteAccount` 1860, `OwnerNote` 1866, `OwnerFeedbackResult` 1882, `OwnerDeleteFeedbackResult` 1890; `RESULTS` rows 2244-2246 |
| Calls service | `app/services/owner.py`: `HOURS = (1, 2160, 24)` 55, `LIMIT = (1, 200, 50)` 56, `TEXT_FILTERS` 60 (holds `email`), `ENTRY_COUNTS` 63, `filters` 72, `owner_calls` 95 (the email mode near 113-117, read again), `call_row` 161, `owner_accounts` 171 |
| Feedback service | `app/services/feedback.py`: `LIMIT_SHOWN = (1, 50, 10)` 55, `DELETE_MOST = 100` 56, `owner_delete_feedback` 117 with `calllog.note("feedback", "deleted")` at 124, `owner_feedback` 137 (the email filter near 144-145, read again) |
| Call log | `app/calllog.py:99` the comment on `owner_calls`' names in `KNOWN_NAMES`; `outcome`'s `feedback=deleted` path, docstring at 340 |
| Exports | `app/services/__init__.py:21-25` (doc), `54`, `61`, `73-74` |
| Config | `app/config.py:13` names `owner_calls` |
| Landing count | `app/web.py:1387` `FUNCTION_COUNT = len(mcp_server.NEEDS) - len(mcp_server.OWNER_FUNCTIONS)` |
| Owner page | `app/web.py:3476-3477` `OWNER_COUNTS`; `3480-3484` `owner_signed_in`; `3488-3500` the marks; `3503-3513` the GET; `3532-3541` the POST; `3620-3623` `OWNER_PAGES`; routes at 3651 (on) and 3662 (off) |
| HEAD walk | `tests/test_head_writes.py` walks every route taking GET and POST: owner routes stay GET-only or POST-only |
| Docs | `docs/evals.md:730` "The owner's three are left out." |

## Packages

OP1 then OP2, one builder each, after the consent item's K4 (shared `app/web.py`, and K3's rewrite of
`Wrapper.call`). A red test outside the named list stops the builder: it reports the test and edits nothing.

### OP1. The three leave MCP

| | |
|---|---|
| Files | `app/mcp_server.py` (the three `NEEDS` rows, `OWNER_FUNCTIONS`, `OWNER_ONLY`, `is_owner`, the `list_tools` override, the owner check in `Wrapper.call`, the three registrations, imports 106-107, the module notes); `app/mcp_schemas.py` (every owner model, the `RESULTS` rows); `app/calllog.py` (the owner inputs' names out of `KNOWN_NAMES` but `limit`, which `list_exercises` and `get_data` take; the comment at 99; `outcome`'s `feedback=deleted` path and docstring); `app/services/feedback.py` (docstring; the note at 124 goes); `app/services/owner.py` and `app/services/__init__.py` (docstrings); `app/config.py:13`; `app/web.py` (`FUNCTION_COUNT = len(mcp_server.NEEDS)` at 1387; the `owner_signed_in` docstring); `docs/evals.md:730` (the sentence goes) |
| Does | The services `owner_calls`, `owner_feedback` and `owner_delete_feedback` stay as the pages' back end; the email filter goes from both (C2) and `TEXT_FILTERS` loses `email`. `test_trace.py:248` settles `KNOWN_NAMES` against the published schemas |
| May touch | Group A, group B |
| Must not touch | The pages (OP2); `app/services/owner.py` beyond its docstring and the email filter |

### OP2. The pages

| | |
|---|---|
| Files | `app/web.py` (the owner section near 3473-3541, `OWNER_PAGES`; `OWNER_COUNTS` goes); `app/services/owner.py` (`owner_accounts` gives one `entries`); new `app/templates/owner_calls.html`, `owner_feedback.html`; `app/templates/owner_accounts.html` (one Entries column, the links, the nav line); dated notes on `docs/contracts/owner-accounts.md`, `feedback.md`, `trace.md`, `log-and-guide.md`; new `tests/test_owner_pages.py` |
| Routes | In `OWNER_PAGES`, behind the page limit, off when web sign-in is off, behind box 1 as every owner page: `GET /owner/calls`, `GET /owner/feedback`, `POST /owner/feedback/delete`. Anyone but the owner, signed in or out, and everyone when `OWNER_USER_ID` is unset, gets the one 404. Reads write no call-log row |
| Calls | `/owner/calls`: one line per account with calls in the service's default window (`HOURS[2]`, 24 hours), and the no-account line. `?account=ID`: that account's calls. `?no_account=1`: the calls with no account. Up to `LIMIT[1]` (200). An address value that is not a whole number is taken as left out. Dates in the owner's zone, as the accounts page |
| Feedback | GET: the newest `LIMIT_SHOWN[1]` (50) notes, or one account's with `?account=ID`. One `section.card` a note: the date and "Account N, email"; the topic; the text and its parts as plain paragraphs, escaped; the `around` calls in a `<details>` with the calls table, and "More calls than shown" when cut; a "Delete" link to `?confirm=ID`. `?confirm=ID` draws that note with the confirm words and a POST form (form token, hidden `ids`, no key), and a "Keep it" link. POST: the owner check first (404, nothing deleted), then `services.owner_delete_feedback({"ids": [id]})`, then 303 to `?saved=deleted` or `?saved=gone` |
| Accounts | `owner_accounts` sums the five live counts in the query into `entries`; no per-kind field leaves it. One `th.num` "Entries". The calls count links to `/owner/calls?account=ID`, the feedback count to `/owner/feedback?account=ID` |
| Adds tests | `test_owner_pages.py`: the three routes 404 for a non-owner signed in or out and with no owner set; 503 with web sign-in off; reads write nothing; HEAD writes nothing; each view; a bad address value taken as left out; the confirm step; the POST deletes one note, refused without a form token, a non-owner's POST deletes nothing; markup in a note and an email escaped; the text rules on every new string; no per-kind count on `/owner/accounts`; each outcome `calllog.outcome` gives is drawn in words |
| May touch | Groups C and D |
| Must not touch | `app/mcp_server.py`, `app/mcp_schemas.py` |

### The pages' words (decided 2026-12-04)

| Where | Words |
|---|---|
| Under each owner page's heading | Links "Accounts", "Calls", "Feedback" |
| Calls, the lede | "Calls in the last 24 hours." / "Account N: calls in the last 24 hours." / "Calls with no account, in the last 24 hours." |
| Calls, lines table | Account (the email, and "Account N" small), Calls, Failed, Last call |
| Calls, calls table | When, Function, Caller, Outcome, Error, Step, Line, Sent, Notes, ms, Size, Request |
| Calls, none | "No calls in this window." |
| Feedback, the lede | "N notes" |
| Feedback, confirm | "Delete this note for good? This cannot be undone." Button "Delete for good"; link "Keep it" |
| Feedback, after | "Note deleted." / "That note was already gone, so nothing changed." |

## Existing tests that change: the owner's yes to each

The rule, which nobody waives: a test is never edited to make it pass. Each edit below follows from a decision above.
Named edits, one per table row: OP1 52 (group A 28, group B 24), OP2 9 (group C 5, group D 4); 61 in all.

### Group A. Pins and lists that name the three (OP1)

| # | File:line | Edit |
|---|---|---|
| A1 | `tests/test_feedback.py:92` `PUBLISHED["owner_calls"]` | Remove the row. With no other edit this holds `test_feedback.py:538`, `test_log_and_guide.py:91`, `test_routines.py:1853`, `test_switch.py:605`, `test_units.py:720` (near each, read again) |
| A2 | `tests/test_inputs.py:66-68` `BEFORE_INPUTS` | Remove the three rows |
| A3 | `tests/test_inputs.py:263-265` `bases` | Remove the three rows |
| A4 | `tests/test_inputs.py:551-552` | Remove the `owner_delete_feedback` exception |
| A5 | `tests/test_inputs.py:1088-1092` `SCHEMA_ROWS` | Remove the three owner rows |
| A6 | `tests/test_inputs.py:1167` | The owner-check line goes; the switch and key lines stay |
| A7 | `tests/test_inputs.py:1335-1336` `STRICT` | Remove the three `owner_calls` rows |
| A8 | `tests/test_routines.py:161-163` `BEFORE` | Remove the three rows |
| A9 | `tests/test_routines.py:926`, `929` | Drop `"owner_calls"` from the moved set; `everyone == registered` with no owner filter |
| A10 | `tests/test_units.py:66`, `719` | Remove the row; drop `"owner_calls"` from the set |
| A11 | `tests/test_safety.py:196` | Drop the three names from the read set |
| A12 | `tests/test_web_account.py:1476-1477` `SWITCH_EVERYTHING` | Drop the three names and their comment |
| A13 | `tests/test_mcp.py:1528-1529` | `mcp_server.NEEDS == CONTRACT_NEEDS` |
| A14 | `tests/test_mcp.py:1524-1525` | No `OWNER_FUNCTIONS` subtraction |
| A15 | `tests/test_mcp.py:1129-1130` | The owner skip goes |
| A16 | `tests/test_mcp.py:2468` | `offered = list(mcp_server.NEEDS)` |
| A17 | `tests/test_web.py:44-46` `OFFERED` | `len(mcp_server.NEEDS)`; the comment says every function |
| A18 | `tests/test_evals.py:1336-1339` | `everyone = set(mcp_server.NEEDS)`; the docstring's owner sentence goes |
| A19 | `tests/test_log_and_guide.py:1877` | `owner == everyone` |
| A20 | `tests/test_account_status.py:186` | Drop the `OWNER_FUNCTIONS <= set(names)` clause |
| A21 | `tests/test_account_status.py:228-229` | The owner branch goes |
| A22 | `tests/test_trace.py:248` | `len(tools) == len(FUNCTIONS)`; `published == calllog.KNOWN_NAMES` stays |
| A23 | `tests/test_trace.py:421-422` | The two `OWNER_ONLY` checks go |
| A24 | `tests/test_eval_need.py:95-96` | The two owner-name asserts become `work["owner_tools"] == work["tools"]` |
| A25 | `tests/test_eval_need.py:135-140` | The second half edits `whoami` in the owner's list in place of `owner_feedback`, and expects `"owner tool whoami: description"` beside `"owner tool owner_more: added"`, in the order `need.differences` gives |
| A26 | `tests/test_switch.py:69-70`, `607-609` | `OWNER_FEEDBACK_BEFORE` and its check go; the test's first half stays |
| A27 | `tests/test_idempotency.py:29`, `1400-1403` | The `OwnerCall` import and its outcome-words test go (C6); `test_owner_pages.py` holds that the page draws every outcome |
| A28 | `tests/test_feedback.py:509` | `"ids"` leaves the set: no function but `owner_delete_feedback` sends `ids`, and OP1 takes the owner inputs' names out of `KNOWN_NAMES`. The four `send_feedback` names stay. `test_feedback.py:816` goes with B15 |

Not edited, they pass as they are: `tests/test_feedback.py:55-65` and `1036` (test-local strings); `tests/test_calllog.py`
and `tests/test_isolation_mcp.py` skip lists by name; `tests/test_feedback.py:1024`. Comments that name the three may
be left.

### Group B. The three's MCP tests (OP1; the page's own in OP2)

| # | File:line | Edit |
|---|---|---|
| B1 | `tests/test_feedback.py:157-167` | `owner_read` and `owner_delete` call `services.owner_feedback` and `services.owner_delete_feedback` directly; `owner_tool` goes |
| B2 | `tests/test_feedback.py:523` | Rewritten: the owner's list is everyone's, byte for byte |
| B3 | `tests/test_feedback.py:544` | Deleted: the function is gone |
| B4 | `tests/test_feedback.py:568` | Deleted |
| B5 | `tests/test_feedback.py:616` | Deleted |
| B6 | `tests/test_feedback.py:631-645` (2 cases) | Rewritten against the page: a non-owner's GET `/owner/feedback` and POST `/owner/feedback/delete` get the 404, the service never runs, nothing is deleted |
| B7 | `tests/test_feedback.py:646` | Rewritten against the page: with no owner set, the owner's subject gets the 404 |
| B8 | `tests/test_feedback.py:654` | Through B1; the email half goes (C2) |
| B9 | `tests/test_feedback.py:679` | Through B1; the schema range lines 687-688 go |
| B11 | `tests/test_feedback.py:714` | Two threads call the service; the barrier stays; the call-log rows check at 758-759 goes (C4) |
| B12 | `tests/test_feedback.py:763` | Through B1 for 1 and 100 ids; the schema half 771-777 goes |
| B13 | `tests/test_feedback.py:780` | Deleted: no switch on the page |
| B14 | `tests/test_feedback.py:786` | Deleted: no old client |
| B15 | `tests/test_feedback.py:798` | Deleted: a page delete leaves no trace (C4) |
| B18 | `tests/test_trace.py:476` | Rewritten: every list is the same |
| B19 | `tests/test_trace.py:491-505` (2 cases) | Rewritten against the page: GET `/owner/calls` gives the 404 to anyone else and with no owner set. The `services.owner_calls` crash patch at 494 stays, so the test still holds that the service never runs |
| B20 | `tests/test_trace.py:506` | Rewritten on `services.owner_calls`; the email lines 533, 539, 543-545 go (C2); the schema-range and refused-row lines 552-558 go |
| B21 | `tests/test_trace.py:561` | Deleted: the email mode is gone (C2) |
| B22 | `tests/test_trace.py:579` | Rewritten on the service with a planted in-progress row |
| B23 | `tests/test_trace.py:590` | Rewritten on the service; the refused call stays an MCP call, as the consent item leaves it |
| B24 | `tests/test_trace.py:616` | Rewritten on the service |
| B25 | `tests/test_trace.py:653` | Rewritten on the service; the email line 684 uses `account_id` |
| B26 | `tests/test_trace.py:719` | Rewritten on the service, the same words through `owner.filters`; 735 goes |
| B27 | `tests/test_inputs.py:1042-1060` (2 cases) | Rewritten on `owner.filters` and the services; the email rows go |

B10 (`test_feedback.py:693`), B16 (`:819`) and B17 (`:891`) pass unchanged once B1 is made. The service tests at
`test_feedback.py:583`, `831`, `850`, `874` stay.

### Group C. One entry count (OP2)

| # | File:line | Edit |
|---|---|---|
| C-2 | `tests/test_owner_accounts.py:104` | The five fields become `"entries": 0` |
| C-3 | `tests/test_owner_accounts.py:119-121` | `first["entries"] == 6`, `second["entries"] == 0` |
| C-4 | `tests/test_owner_accounts.py:139` | `[line[k] for k in ("entries", "calls", "feedback")] == [0] * 3` |
| C-5 | `tests/test_owner_accounts.py:159-160` | The five labels become `"Entries": "5"` |
| C-6 | `tests/test_owner_accounts.py:205` | `shown["Entries"] == "0"` |

`tests/test_owner_accounts.py:89-91` holds: `ENTRY_COUNTS` keeps its pairs inside the query.

### Group D. New routes and the new form (OP2, on top of the consent item's edits to the same lines)

| # | File:line | Edit |
|---|---|---|
| D1 | `tests/test_hi_there.py:821` `OWNER_ROUTES` | Add `("/owner/calls", "GET HEAD", True)`, `("/owner/feedback", "GET HEAD", True)`, `("/owner/feedback/delete", "POST", True)` in `OWNER_PAGES`' order |
| D2 | `tests/test_web.py:856-864` | The POST routes gain `"/owner/feedback/delete"` |
| D3 | `tests/test_inputs.py:582-583` `UNPOSTED` | Gains `"/owner/feedback/delete"`: the owner's alone |
| D4 | `tests/test_idempotency.py:1136-1143` | `UNKEYED` gains `'action="/owner/feedback/delete"'`; the form count one more than the consent item leaves it, the keyed count the same |

`tests/test_head_writes.py` and `tests/test_edge.py` (walks `OWNER_PAGES`) need no edit.

## Exit check

1. OP1 and OP2: their test files plain and with `-W error`.
2. The owner's `tools/list` equals everyone's; everyone else's is byte for byte as before.
3. `python -m evals.need main`: names the three as removed for the owner; the release's one eval run covers it.
4. The whole suite on a clean export of the exact commit before the push. Merge only on the owner's word.
5. At merge the owner is told: start a fresh chat; the calls and feedback are at `/owner/calls` and
   `/owner/feedback`, after he ticks the boxes.
