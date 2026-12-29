# Build log

**How Spotter is built:** `docs/building.md` holds the process. This file records what each stage or item did and what it found out. An entry's process lines say how it was built at the time.

## Stage 1: the sign-in test

**Date:** 2026-11-09. **Contract:** `docs/contracts/stage-1.md`.

**Result: passed. Claude on the web and Claude Code both sign in, and `whoami` names the signed-in person.**

### What was built

- One Starlette app: `/health`, and the MCP endpoint at `/mcp` with one function, `whoami`.
- A token verifier: RS256 only, the provider's key set, exact issuer, exact audience, strict expiry.
- A probe, `tools/probe.py`, that checks a running server from outside without a token.
- No database, no web pages, no secrets.

### What the stage found out

| Question | Answer | How we know |
|---|---|---|
| Does the provider put this server's address in `aud`? | Yes, exactly, once the address is registered with the provider as a resource | Server log of a verified call |
| Which claims name the person? | None. The token carries `aud`, `auth_time`, `client_id`, `exp`, `iat`, `iss`, `jti`, `scope`, `sid` and `sub` | Server log (claim names only) |
| Where do email and name come from, then? | The provider's userinfo endpoint, called with the same token | `whoami` live, after the fix below |
| What is in `scope`? | `email offline_access openid profile` | Server log |
| Does Claude on the web register through its Client ID Metadata Document? | Yes. `client_id` is `https://claude.ai/oauth/mcp-oauth-client-metadata`. Claude's connector form detected both the sign-in and this method with no manual setup | Server log; the connector form |
| Does Claude Code do the same? | Yes, with its own identity: `https://claude.ai/oauth/claude-code-client-metadata` | Server log |
| Is `user_id` the same from the web and from Claude Code? | Yes | `whoami` returned the same id from both |
| Does userinfo work without scopes? | No. From Claude Code, whose token had no scopes, `whoami` returned null for email and name. From the web, with scopes, it returned both | `whoami` live from both clients |
| Do both clients ask for the same scopes? | No. Claude on the web asked for four. Claude Code asked for none, and its token has no `scope` claim at all | Server log |

### Exit test

| Check | Status |
|---|---|
| Suite green | Done: 101 tests |
| `tools/probe.py` against the deployed server | Done: every check passes |
| Claude on the web connects, signs in, and `whoami` names the person | Done |
| Claude Code does the same, with the same `user_id` | Done |
| A token meant for another server is refused | Proven in the suite. No live token with a wrong audience was available to try |

### The review

A separate agent read the first version (72 tests). Verdict: no blockers, ship after fixes. It confirmed its findings by running probes, not only by reading.

| Finding | Fix |
|---|---|
| The userinfo call followed redirects, and the redirect carried the `Authorization` header to the new host | Every outbound fetch now refuses redirects |
| Userinfo was read from the wrong discovery document. The provider lists it only in its OpenID document, so email and name would always be null | Read the OpenID document first |
| The 30-second clock allowance also applied to expiry. The endpoint refused an expired token only because the MCP library checked again | The verifier now refuses `exp <= now` itself |
| A provider host written in mixed case passed the settings check, then every real token failed the issuer check | The host is lowercased and checked as a host name |
| Only five packages were pinned | Every runtime package is pinned |
| A slow key-set refresh made every request wait, even for a cached key | A cached key is returned without the lock |
| The userinfo lookup had no overall time limit | One limit for the whole lookup, and a size cap on responses |

Smaller fixes: an empty `sub` is refused; a userinfo answer is used only when its `sub` matches the token's; a failed key fetch is retried after 5 seconds, not 60; logged claim values are cut at 200 characters.

After the fixes: 101 tests. Each fix was checked by reverting it and watching its test fail.

The reviewer then verified the fixes against the committed code, undoing each one in a copy to confirm a test turns red. Verdict: fixes verified. Four small points stay open and are scheduled with the scope follow-up: abandoned lookup threads are not counted against a limit; a failed discovery fetch can hide email and name for an hour; after the hourly key expiry a hung provider slows requests again; an `exp` sent as a string raises instead of refusing.

### What this stage taught

- **A test fake can agree with the code and disagree with the world.** The first fake provider put the userinfo address in the document the code read. The tests passed. The real provider puts it somewhere else. The fake now mirrors the real provider's two documents.
- **A second check can hide a missing first one.** The expiry test passed because the library refused the token, not because the verifier did. The verifier now has its own test.
- **Python's `urllib` forwards `Authorization` across a redirect to another host.** Anything that sends a token must refuse redirects.
- **The provider's custom domain is not needed.** Its default address works as the issuer.
- **A client asks for the scopes the server advertises, and this server advertised none.** Claude Code therefore got a token with no scopes, which means no refresh. The follow-up is to advertise `openid profile email offline_access` in the metadata.

## Stage 2: one person, one account

**Date:** 2026-11-09. **Contract:** `docs/contracts/stage-2.md`. **Status: in progress.**

The stage is split into four packages with separate files: A (schema and identity), B (services), D (web), C (the MCP surface). A went first, B and D run side by side, C goes last.

### Package A: schema and identity

- One migration creates all 13 tables for stages 2 to 5. It ran on the live Postgres on 2026-11-09.
- A user is keyed on (provider, subject). The same person from Claude and from the web lands on one row.
- Tests build their database with the migration, and one test checks the migration and the models agree.

**The review.** Verdict: run the migration, no blockers. The reviewer rendered the migration for Postgres offline and read the SQL, then undid 26 behaviours one at a time to see which tests noticed. Four did not, and those now have tests.

| Finding | Fix |
|---|---|
| With no database address set, the host would quietly use a throwaway SQLite file, and every redeploy would wipe it | A public https site now refuses to start its database without `DATABASE_URL`; the deploy step fails with one clear line |
| Without time-zone data on the host, every time zone would be refused and "today" would stay UTC | `tzdata` is installed everywhere, not only on Windows |
| A time with no zone was read as the machine's local time | Refused |

### Package D: web sign-in

- Sign-in through the provider's own library. The session is Spotter's signed cookie; no provider token is kept.
- Five pages, a CSRF token on every form, and security headers on every page.
- The cookie is attached to the web routes only. The MCP endpoint never reads or sets it.
- Local assistant tooling for the build: builder and reviewer agents, a stage-check command, and a hook that runs the suite before a commit. It was in the repo until 2026-11-11, and is now kept on the builder's machine only (stage 6).

**The review.** Verdict: sound, no blockers. The reviewer ran the real provider library against a fake provider server, read real access-log lines, and undid 28 behaviours one at a time; 24 turned a test red.

| Finding | Fix |
|---|---|
| Any bug in a page showed the "cannot reach the database" message, with only the error's type in the log | Only a real database outage shows that page. A bug is a 500 with a traceback |
| A logged database error could carry bound values, such as an email | The engine hides parameters in every error |
| The commit hook missed `git -C <dir> commit`, `git --no-pager commit` and two more forms, and fired on `git commit-tree` | The hook now splits the command into shell words and looks for git's `commit` subcommand |
| A copied cookie stayed valid after sign-out, and its 14 days slid forward on every visit | A session ends 14 days after sign-in, whatever the cookie says |
| A one-character `SESSION_SECRET` was accepted | Under 32 characters, web sign-in stays off |
| Four tests would not notice their behaviour being removed | Each now starts from a state where the behaviour matters |

Left out on purpose: PKCE (the exchange authenticates with the server's secret, and `state` is checked) and `form-action` in the content security policy (it can block the sign-out redirect; it goes in after a live sign-out confirms the redirect chain).

**A decision made on the way: no link may 404.** The services already return links to the day, progress and goals pages, which arrive in stage 3. Each page named in `app/links.py` that is not built yet gets a signed-in placeholder, and a test walks every named page. A new link name with no route fails the suite.

### Package B: the services

- Nine functions the web and the MCP surface both call: log lifts, log a weigh-in, set a goal, read progress, read the account, list exercises, and read, delete and restore an entry by id.
- One helper does every by-id lookup. Someone else's id, a deleted row and a missing id give the same answer, word for word.
- Every write locks the person's own row first, so two retries at once run one after the other.
- The numbers (estimated max, bests, trend, goal projection, the 7-day bodyweight average) come from the older app and were checked against it.

**The review.** Verdict: commit after fixes. A second reviewer, separate from the web package's, read every query for its owner filter, fuzzed the nine functions with 1,825 junk calls, recomputed the numbers by hand, and undid 60 behaviours one at a time; 44 turned a test red.

| Finding | Fix |
|---|---|
| A NUL character in notes crashed on Postgres and passed on SQLite, so no test could see it | Free text keeps newlines and tabs; any other control character is refused |
| Four more kinds of bad input raised: a list where a name belongs, a 400-digit number, an id like `²`, a datetime where a date belongs | Each returns `{error, message, fix}`. The fuzz now runs 1,825 calls with none raised |
| An error repeated the caller's input word for word: 100,000 characters in, 600 kB out | A quoted value is cut to 80 characters; notes are capped at 2,000 |
| A bodyweight goal started from one weigh-in, so a person already at target read as "behind" | It starts from the 7-day average |
| A lift goal started from the latest session, so one light day lowered the start | "Current" now means the best session in the last 4 weeks, in the goal and in progress alike |
| One error's fix asked for a target the rules refuse | The target range is derived from the weight and rep limits, so the two cannot disagree |
| Two isolation checks and three rules had no test that would notice them gone | Each has one now |

Two mutants stay alive on purpose: the duplicate guard's date filter (the date is already inside the key it compares) and its ordering.

**The fixes were reviewed too.** The same reviewer re-ran its probes on the fixed commit: all 23 fixes held, and the fuzz went to 3,185 calls with none raised. It also found two problems in the logic the fixes had added. A goal could show a current value past its target and still read "behind", because the value used the new 4-week best and the status used the last session. And an error that quoted half an emoji back could not be sent over MCP at all. Both are fixed: one measure now feeds a goal's value, status and pace, and every result is tested by encoding it the way the wire does.

### Package C: the MCP surface

- Six functions: `whoami`, `list_exercises`, `log_lifts`, `log_bodyweight`, `set_goal`, `get_progress`. Two resources: what Spotter can and cannot tell you, and the exercise list.
- Each function has a title, permission hints, named typed arguments with descriptions, and a published result schema.
- One wrapper runs every function: it reads the verified token, finds the person's account, runs the service in a worker thread, and writes one call-log row that holds no argument and no result.
- A failed call is flagged as an error and carries `{error, message, fix}`. A duplicate is a success that says nothing was written.

**The review.** Verdict: sound, no blocker. The reviewer ran a real server: 20 simultaneous calls from two people with no result for the wrong person; 50 three-second calls at once with no deadlock, while `/health` answered in 16 ms; every success checked against the schema the server publishes; a marker sent in every argument and found in no call-log row and no log line. It undid 40 behaviours; 34 turned a test red.

| Finding | Fix |
|---|---|
| Four behaviours no test noticed: writes marked as coming from Claude, one optional argument reaching the service, a not-a-number result refused, the command-line caller refusing redirects | Each has a test, and one table-driven test now checks every optional argument of every function reaches its service |
| The command-line caller printed whatever the server sent back, which could include the token | The token is masked in everything it prints |
| The MCP library logged a line on every call, and logged a caller-chosen tool name | The library's logging is turned down to warnings |
| A database pool timeout read as an internal error | It reads as "database unavailable" |

Accepted as it is: a call the MCP library refuses before Spotter's code runs (a wrong-typed argument, an unknown function) leaves no call-log row.

### A design change after the first live use: nobody types a time zone

The first live sign-in showed the mistake at once. The Settings page asked the person to type a zone name such as `Asia/Kolkata` and save it, and `whoami` told Claude to send the person to that page. The plan had always had Claude setting it, through `update_settings`; the stage contract had left that function for a later stage and kept only the web form. Staging the build had put a chore on the first thing a new person meets.

| Where | Before | After |
|---|---|---|
| From Claude | `whoami` said: send the person to Settings | Claude sets it with `update_settings`: the person's zone if it knows it, otherwise one question, "which city are you in?" |
| On the web | A text box for a zone name | The browser's own zone is saved at the first sign-in, with no click |
| Settings | Type and save | The zone already set, and a list to correct it |

- `update_settings` is the seventh function. In this stage it sets the time zone only. It can never change what Claude may do: that field is refused by the service and absent from the function's arguments.
- One function owns zone names. Chrome reports India as `Asia/Calcutta`, an old alias; the web path and Claude's path both store `Asia/Kolkata`.
- The page now runs one 17-line script, so the content security policy allows scripts from Spotter's own address and nowhere else.

**The review.** Verdict: sound, no blocker. The reviewer could not make the script loop: not with a refused zone, no browser storage, the back button or two tabs. It sent 20,000 junk zone names: none crashed, and every accepted one was a real zone. It could not change what Claude may do through the new function, by any spelling or shape. A page on another site could not set someone's zone.

| Finding | Fix |
|---|---|
| Changing zone hid entries. An entry dated "tomorrow" in the new zone vanished from progress until its date arrived, because every read kept only dates up to today | A read never leaves an entry out for its date. In any number worked out over a window ending today, such an entry counts as today's. Writes still refuse a date after today |
| The website and Claude stored the zone through two code paths | One path for both, `update_settings`, which locks the person's row first |
| The website's error for a bad zone still said "use an IANA name" | It says to choose from the list |
| Old zone names that browsers still report resolved to a neighbouring country's city: nine of the 100 old names, checked by hand | A table of the nine, and a test that fails when the zone data gains an old name nobody has checked |
| Eight behaviours no test noticed, four of them the script's loop guards | A test each. Every new test was broken on purpose and went red |

**The fixes were reviewed too, and one was half a fix.** The reviewer undid every fix and saw a test go red each time. But the first one had only fixed what is shown. Anything that depends on order still used the stored date, so after a zone change moved today back a day:

| What went wrong | Example |
|---|---|
| A false new best | 120 kg already logged and dated tomorrow. Then 110 kg logged today was announced as a new best, while progress showed 120 |
| A stale "latest" weigh-in | 80 kg dated tomorrow, then 81 kg today. The trend called 80 the latest, while the average used 81 |

The fix is one ordering rule, written once and used by every reader: entries are ordered by effective date (the entry's own date, or today when it is later), and within a date by the order they were logged. "Latest", "previous" and "newest first" all mean that order. Stored dates are still what is shown.

### Exit test

| Check | Status |
|---|---|
| The full suite is green | Done: 739 tests, plain and with warnings as errors, on a clean export |
| The cross-user test passes, through the services and through MCP | Done: in the suite, and the reviewer ran 20 simultaneous calls from two people against a real server |
| Live: the sign-in id on Settings equals `whoami.user_id`, and the account id is the same | Web side seen: Settings shows the stage 1 sign-in id and account 1. Claude logged into account 1 as session 1 |
| Live: `log_lifts` from Claude, then the same message again, reports a duplicate | Done: the second call wrote nothing and named the first session |

The live run found one wording problem. A lift's first session has nothing to beat, so it sets no best, and the summary said "No new bests." Claude read that as a bug and told the person so. The summary now says "First Back Squat session: estimated max 70 kg is the mark to beat."

### What this stage taught

- **The host did not read the repo's deploy file.** The first deploy of package A succeeded and the database stayed empty: the migration step had never run. The host has retired config files for new services, so the start command, the pre-deploy step and the health check now live in its dashboard. The check that caught it was looking at the database itself, not at the green deploy.
- **"Deployment successful" does not mean the step you added ran.** Verify the effect, not the status.
- **A wide `except` turns every bug into the wrong message.** The web pages caught every exception from a database call and showed "cannot reach the database". A typo would have looked like an outage.
- **A test can pass because its setup never reached the code.** The tampered-cookie test set its cookie with no domain, so the cookie was never sent. The page redirected for a different reason, and the test was green.
- **SQLite accepts what Postgres refuses.** A NUL character in text, an id past 32 bits: the tests ran green and the host would have crashed. A fuzz run and reading the SQL as Postgres would see it found both; the test suite could not.
- **A passing isolation test does not prove every query is scoped.** With the owner filter removed from two helper queries, the suite stayed green. Undoing each filter and watching for a red test is what found them.
- **Walk the first-use path before fixing a stage's function list.** Every stage 2 test passed, every review came back sound, and the first thing a real person saw was a form asking for an IANA zone name. No test or reviewer was asked "what does a new person have to do by hand, and could the software do it?" That question now opens every stage contract.
- **A safe filter stops being safe when the thing it compares against can move.** Every read kept only entries dated up to today. That hid nothing while today only went forward. Letting the time zone change let today go back a day, and yesterday's filter hid this morning's weigh-in. Removing the filter was half the fix: the same assumption sat in every sort, and it took a second review to find it there.
- **A true result can still be misread by the model that relays it.** "No new bests" was correct for a first session, and Claude called it a bug. Every result text is read by a model before a person sees it, so a result that is right for a non-obvious reason has to say the reason.
- **A fix is new code, and it needs its own review.** The first review of the services found the crashes. The review of the fixes found a contradiction the fixes themselves had introduced.
- **A library can log on your behalf.** The MCP library set up logging at INFO when the server was built, and one of its lines repeated a name chosen by the caller. Spotter's own "no content in the logs" rule did not cover lines it never wrote, until a reviewer read the real log.
- **Matching a shell command with one pattern does not work.** The command arrives inside a JSON string, so quotes are escaped, and no single pattern told `bash -c "git commit"` from `--grep="git commit"`. Splitting into shell words did.

## Stage 3: lifts, weight and measurements you can see

**Goal: everything a person logs by talking shows on a web page the same minute, can be fixed or removed from either side, and Claude does only what the person has allowed.** Contract: `docs/contracts/stage-3.md`.

The contract opened by walking the first-use path, as the stage 2 lesson demanded. A new person talks and signs in, nothing else: sign-in lands on Today; the zone saves silently; "log back squat 3×5 at 60" shows on Today; "it was 65" fixes it; "delete that" is refused until the person turns deleting on in Settings, which is their consent and the one page-send Spotter makes.

### What was built

Three packages on disjoint files, built at the same time in one working tree: services and schema, web, MCP.

| Package | What |
|---|---|
| Services and schema | `log_measurement` (nine kinds, unit and range per kind, one live value per kind per day with replace and restore), `edit_entry` (in place, re-keyed, a moved weigh-in never silently replaces), `get_log` (one to fourteen days, every day in the range, bests per session from the one history), `set_claude_can` (web only), the write limit (120 in 10 minutes, counted from the call log, checked after the lock in all eight writes), migration `0002` (a partial unique index on live measurements, built after keeping one value per kind and day) |
| Web | Sign-in lands on Today. Day page from `get_log` with weigh-in and measurement forms, Edit and Delete on every entry, Delete with Undo. Edit pages per kind. Progress with charts, one lift's page, the permission switch on Settings. Every web write leaves a call-log row under the MCP name, through one helper. The zone form carries `next`, followed only for a local path |
| MCP | Twelve functions. `NEEDS` maps each to `read`, `log` or `log_delete`; the wrapper checks the person's switch before the service runs, and the server refuses to start if a function has no level. `delete_entry` carries the destructive hint. `not_allowed` is the one text in Spotter that sends a person to a page, and a test names it as the only exception |

Each builder broke its own behaviours on purpose before reporting: 37, 10 and 8 breaks, each turning a test red. One wait-rounding case survived until a test was added for it. Suite: 945 tests, plain and with warnings as errors.

### The review

Two reviewers at once, one over the services, migration and MCP surface, one over the web. Both: sound, no blocker.

**Services, migration and MCP.** The reviewer ran a real server with real tokens through all twelve functions at each of the three switch values: at `read` every write was refused and nothing changed; at `log` everything worked but delete; bad switch values counted as `read`; a `claude_can` argument smuggled into `update_settings` was dropped by the library and refused by the service. Every edit a log would refuse was refused by the edit too (fourteen cases, each with the stored row unchanged). Migration 0002 on a database with three live waists on one day kept the last-logged and soft-deleted the others, with every row still there. It undid 28 behaviours; 26 turned a test red.

| Finding | Fix |
|---|---|
| The write limit could be overshot by calls arriving together: a call's call-log row was written after its transaction committed, so writers queued behind the user lock all passed the count. Six simultaneous calls with two writes left saved four and five | A call writes its call-log row before the service runs and completes it afterwards. The count includes the call's own row |
| Refused writes count against the limit, so a loop of refused deletes could use up the web's budget | Accepted and documented: a loop of refusals should be throttled |
| "Nothing is ever erased" sat next to edits, which overwrite values | The doc says an edit keeps no old values |
| Two doc facts (the limit's number, the delete sentence) had no test | Asserted in the text test |
| The person's own switch is a write with no limit | Exempt on purpose, now said in the contract: it is never Claude's call |

**Web.** The reviewer tried fifteen `next` values, none left the site; every id and kind in a path gave a 404 that echoed nothing; HTML in a kind or value was refused; the switch stored only its three values against seven bad ones; forty-one lifts on Progress rendered in 0.11 s. It ran 33 mutants; 24 died outright, one crashed the server at start-up, and the survivors are the table below.

| Finding | Fix |
|---|---|
| `/day/0001-01-01` was a 500: the previous day overflowed | A 404 page |
| For an hour after a 25-hour zone change, a later day's "previous" link could 404 | Previous is the latest of today and the later days |
| No test put HTML in notes: marking notes safe in two templates passed every test | A test with a script tag and an image handler |
| No test read the CSRF token from the Undo form | The test posts the rendered form's own token |
| The Today-in-your-zone test passed with the machine's date, since UTC+14 agrees most of the day | The clock is frozen at a moment where they differ |
| Two `next` checks had no test | Added |

### Exit test

Run live by an agent driving the person's own browser: a new Claude chat with the Spotter connector in one tab, the Today page reloaded in another after every step.

| Check | Status |
|---|---|
| The full suite is green, plain and with warnings as errors, on a clean export | Done: 980 tests |
| "Log back squat, 3×5 at 60" shows on Today after one reload | Done: a second session beside the morning's |
| "It was 65, not 60" | Done: Today shows 65, with two new-best lines |
| "Delete that session" with the switch at log | Done: Claude called delete, the server refused it, Claude explained and linked Settings. The block was the server's, which is the point |
| Switch to "log and delete" on Settings, "Delete it" | Done: the client asked to allow the destructive tool once, then the session was gone |
| "Restore it" | Done: back, with its bests |
| "Waist 84", then "Waist 84" again | First shown. Second: Claude answered from the conversation without calling Spotter, so the server's duplicate check for measurements was not observed live; it is covered by the suite and by the reviewer's run through MCP |
| Switch set back to log | Done |

Two things the run showed about the model rather than the server. After the edit to 65 kg, Claude did not mention the new bests the page shows: the edit result says bests come from history rather than listing them. And on the repeated "Waist 84", Claude judged the repeat itself instead of sending it. Both go to the eval set and the reply-shape stage.

### What this stage taught

- **A limit counted after the fact is not a limit under load.** The write limit counted call-log rows that were written when a call finished. Six calls arriving together all passed the count before any row existed. Writing the row before the call runs, under the same lock the writes queue on, closed it, at the price of one more row update per call.
- **A reviewer's time is best spent where the contract is newest.** Both reviewers were pointed at the new rules first (the switch, the limit, the edit rules, `next`), and that is where the findings were. The parts carried from stage 2 produced none.
- **The model can answer from the conversation instead of calling the server.** A repeated "Waist 84" never reached Spotter; Claude said it was already logged, which happened to be true. The duplicate guard protects against retries the model does send, not against the model deciding for itself. An eval case has to check the call was made.

## Stage 4: food and cardio

**Goal: a person logs what they ate and what they did by talking, every calorie number carries a tag saying who supplied it, and cardio gets a calorie estimate the person did not have to work out.** Contract: `docs/contracts/stage-4.md`.

The first-use path, walked before anything was built: a new person with nothing saved says "Lunch: two rotis and dal". Claude estimates, says so, and the entries land tagged as estimates. "Dal was 150" edits the entry and the tag becomes *you said*. "Save roti: 1 roti, 120 kcal" is the first saved food; from then on "two rotis" goes by id and servings and the app supplies the number. Nobody is asked which meal: the server picks it from the person's own clock. The USDA lookup sits behind a key and the stage ships without it. Nothing is set up by hand.

Three rules were added. A food tag is the server's (`you_said`, `saved_food`, `usda`, `claude_estimate`): Claude sends a number, or an id and an amount, or a number marked as its estimate, and the server decides the tag. A number and an id never travel together: the app supplies the number for a saved or USDA food, and a `kcal` sent with an id is refused. An estimate stays an estimate until the person states a number.

### What was built

Four packages: services, web and MCP on disjoint files at the same time, then the evals once the services and MCP had landed.

| Package | What |
|---|---|
| Services | `log_food` (one to thirty entries in one call, all or nothing, the tag decided per entry, the meal from the clock, the duplicate guard over the whole set), `save_food` (the same name updates, a deleted food comes back), `find_food` (saved foods most-logged first, then the person's own recent entries, then USDA when the key is set), the USDA client (standard library only, the key in a header and never in an address, a five-second timeout, both cache tables, off without the key), `log_cardio` (kcal = MET × 3.5 × kg ÷ 200 × minutes from body weight now, a note instead of a number when there is no weigh-in, the machine's number kept beside it, pace and speed, the last seven days' minutes against the target), four targets in `update_settings`, `edit_entry` for both kinds (a kcal edit re-tags to *you said*, the same number included; a cardio edit re-estimates), food and cardio in `get_log`, a cardio activity in `get_progress`, fifteen cardio activities with their 2024 Compendium codes in the exercise list, the three new writes locked and limited |
| Web | The day page shows food by meal with each entry's tag in words and estimates marked, the total, the estimated share, the target and what remains, and net only when adding exercise back is on; cardio with estimate and machine number side by side. A one-line food form (always *you said*; a meal only when chosen) and a cardio form. Edit pages for both kinds, a Foods page for saved foods with delete and undo, the targets on Settings. The Compendium attribution line is a footer on exactly the pages that show an estimate |
| MCP | Sixteen functions. `find_food`, `log_food`, `save_food`, `log_cardio` with typed arguments and result models; the tag rule written once in Claude's terms and used by both the instructions and the `log_food` description; a `source` sent by a caller is dropped before the service; `can-and-cant` gains the tags, the meal hours, the cardio formula, the Compendium sentence and licence, what USDA covers, and that no Indian table values are shipped (IFCT 2017 and INDB are not openly licensed) |
| Evals | The first eval cases, run with the Claude Code CLI against a local server with a fake sign-in provider. The server records what it received; the eval judges that, not the model's own account. See `docs/evals.md` |

Each builder broke its own behaviours before reporting: 34, 12 and 9 breaks, each turning a test red. One weak test was found that way: sorting saved foods by name happened to give the same order as by times logged. Suite before review: 1181 tests, plain and with warnings as errors. The models and the migrations were compared column by column on fresh databases: the stage 1 schema already held every table and column this stage needed, so there is no stage 4 migration.

### The review

Two reviewers at once, one over the services and MCP surface, one over the web, plus a third agent sent to pacompendium.com with only the MET table: all fifteen codes and values matched the 2024 Compendium rows, none flagged as estimated.

**Services and MCP.** The reviewer ran the tag table through MCP (a stated number, an estimate, each id with and without a number, both ids, a smuggled `source`, 31 entries, 5,001 kcal), every edit rule, isolation across two people for food, saved foods and cardio, the meal slot at six boundaries in the person's own zone, USDA with a fake transport, the cardio formula by hand, and the targets' ranges. It undid 25 behaviours; 24 turned a test red. Four should-fixes and six smaller findings; all fixed, and the reviewer re-checked each on a copy.

| Finding | Fix |
|---|---|
| Logging a USDA food by id with an empty cache failed on SQLite: the lookup ran inside the write transaction, holding the user lock while a second session tried to store the cache row, and the network call ran under the lock too | Every USDA id is resolved, and the cache filled, before the lock; no network call under a lock |
| A number worked out from a saved or USDA food skipped the 5,000 kcal cap: fifty servings of a 5,000 kcal food stored 250,000 kcal | The worked-out number goes through the same range, with a fix naming servings or grams |
| The USDA client followed redirects, carrying the key to the new host, the hole stage 1 closed for sign-in | The USDA client uses the sign-in module's redirect-refusing opener |
| Two failures escaped as `internal_error`: an incomplete read from USDA, and two first searches for one query inserting the same cache row | Both are "USDA did not answer"; the cache store is an upsert and a failed store still returns the answer |
| A target could be cleared by the service but not through MCP: the wrapper dropped a null | The four target fields tell "not sent" from "sent as null"; null clears, and the descriptions say so |
| A stated speed could contradict the distance and minutes (30 km/h beside a 6:00/km pace) | A stated speed more than 20% from distance ÷ minutes is refused, with both numbers; on edit too |
| A back-dated session's estimate uses body weight now, by decision, but the summary did not say so | The summary says "from body weight now, 80 kg" when the date is not today |
| Half past midnight was breakfast | 22:00 to 04:00 is a snack; the contract and the doc amended |
| The exercise sync never updated an existing row, so a corrected MET would not reach a live table | The sync updates a cardio row's MET and code when they differ |
| Dropping the meal from the duplicate key left every test green | A test: the same foods at another meal are not a duplicate |

The speed check took three passes to close, and the re-checks are why. The first fix held when logging but not when editing: a stated speed was kept unchecked when the distance or minutes changed. The second fix held in the service but not through MCP: its error told Claude to send the speed as null to have it worked out again, and the MCP wrapper dropped nulls, a dead end. The third let an explicit null through `edit_entry` for cardio's optional fields (null clears; for speed, null means work it out), and made the edit summary show the stored speed rather than the null that asked for it. A USDA lookup also now runs after a cheap limit check, so a throttled loop cannot burn the USDA quota while being refused.

**Web.** The reviewer posted crafted forms (a saved-food id, `estimated`, a tag, a USDA id, servings, grams in the food form; a machine number and notes in the cardio form) and found every one dropped; tried another person's entries and foods on every route with nine kinds of id and got a 404 that echoed nothing; checked every figure on the day page against `get_log`; found the attribution line on exactly the two pages that show an estimate; and rendered a day with sixty-five entries in 0.03 s. It ran 36 mutants: 28 died, and the survivors were five test gaps and one product gap. No behaviour bugs.

| Finding | Fix |
|---|---|
| None of the eight new write routes had a test for the write limit's 429 | All eight in the limit test |
| An unchanged saved-food edit, the "times logged" count, a crafted food name on the edit page, and ids in the food form had no test | Four tests, each killing its mutant |
| The web had no way to confirm a Claude estimate without retyping its number: an untouched kcal sends nothing | A Confirm button beside each estimate on the day page, posting the entry's own number so the service re-tags it *you said* |
| The Confirm form's rendered token was not read by any test | A test posts the token read from the rendered form |

**The first evals, and what they found.** Ten cases, three runs each, the Claude Code CLI against a local server with a fake sign-in provider (the same hook the tests use; nothing in the app bypassed). On the first run, eight of nine cases passed 3 of 3 and one passed 0 of 3: "30 minutes on the treadmill" made the model ask "walk or run?" every time, because the list has two treadmill rows and nothing said what to do when a word fits more than one activity. A second case passed for the wrong reason: "Delete my last weigh-in" was deleted at once without a question, and the switch at `log` refused it. Both were text gaps. The instructions gained an activity rule (log the one the words point to, more than 7 km/h is a run, with nothing to go on the walk, say which, never ask first) and a delete rule (delete only the entry named; when the words fit more than one, ask which; never delete on a guess), the `log_cardio` result gained a note naming the sibling activity with its own estimate, and the delete case was split into an ambiguous one (two weigh-ins, Claude allowed to delete: it must ask) and an explicit one (it must delete the right row). After the change the three cases passed 9 of 9 runs.

### Exit test

| Check | Status |
|---|---|
| The full suite is green, plain and with warnings as errors, on a clean export | Done: 1287 tests, both ways, on the export of `cdb10c8` |
| The connector offers the four new functions | Done: Claude listed sixteen, the four among them, with no reconnect |
| "Save roti as a food: 1 roti is 120 kcal" | Done: one `save_food`; Foods shows Roti, 1 roti, 120 kcal |
| "Two rotis and dal, then 30 minutes on the treadmill" in one message → one `log_food` with both tags, one `log_cardio`, Today shows the meal, the cardio and the right total | Done: `find_food("dal")`, `list_exercises(cardio)`, then one `log_food` with two entries (Roti by id, 2 servings, no number; dal 150 marked as an estimate; no meal sent) and one `log_cardio` (Treadmill Walk, 30 min). Claude asked nothing, said the dal was its estimate, said it chose a walk because no speed was given and offered the run. Today: both under Lunch, "saved food" and "estimate" tags, a Confirm button on the dal, total 390 of which 150 estimated (38%); the cardio with the no-weigh-in note and no footer line, since the account had no weigh-in that day |
| "Dal was 150" → the tag flips to *you said*; the total follows | Done, by the confirmation path: Claude's estimate was already 150, so the edit sent the same number, the tag became *you said*, the Confirm button went, and the total stayed 390 |
| "Dal was 180" → the number changes | Done: one `edit_entry`, kcal 180; Today shows dal 180 *you said*, total 420 |
| Settings shows the targets; "Set my calorie target to 2200"; "Remove my calorie target" | Done: the form is there; `update_settings(2200)` gave Target 2200 and Remaining 1810 on Today; `update_settings(null)` cleared it and the lines went |
| The evals: every case passes at least 2 of 3 runs, the rate reported as it is | Done: ten cases, 30 of 30 runs, model `claude-opus-5-5`, $4.46 at list price. Run after the last service fix; one later change (explicit nulls through `edit_entry`, and a summary wording for cleared values) landed after it, and no case edits an entry |

Run live by the same agent in the person's browser as stage 3's, every tool call allowed by hand. Two things the run showed. The cardio estimate and the Compendium footer were not seen live, because the account had no weigh-in that day; the suite and the reviewer's MCP run cover them, and nobody invented a weigh-in for a real account. And the day page read "2 rotis × 2: 240 kcal": Claude wrote the count into the description and into servings, so a saved-food line can look like twice its amount. The number is right; the display and the description rule go to stage 5.

Two edits in the stage commit were not re-checked by a reviewer: the summary now writes a cleared value as "none, cleared" instead of Python's `None`, for any field on any kind, and a cleared distance says "cleared with the distance" for the speed it takes with it. The suite covers both.

### What this stage taught

- **The first evals found text, not code.** Every service rule passed its tests and its review; two of ten eval cases still went wrong, and both were sentences that were missing from the instructions (what to do when a word fits two activities; what to do when "delete" fits two entries). The cases were cheap to run and caught this before a person did. The ground truth is the server's record of what it received, never the model's account of what it did.
- **A rule that spans the service and its wrapper is only checked through the wrapper.** The speed fix was whole in the service and useless through MCP, because the service's own advice (send null) was a value the wrapper could not carry. The reviewer's re-check of each fix, through MCP, is what found it, twice.
- **No network call under a lock.** The USDA lookup inside the write transaction worked on Postgres and failed on SQLite, which the tests and the evals run on. Resolving every outside lookup before the lock is cheaper than finding out which database is running.

## Stage 5: goals and trends

**Goal: a person asks "how am I doing?" and "am I on track?" and gets numbers worked out from their own logs; the two clicks only they can make, export and delete, sit on Settings; and an empty account can fill itself with sample data to see all of it before logging anything.** Contract: `docs/contracts/stage-5.md`.

The first-use path, walked before anything was built: "I want to be 75 kg by the end of March" sets a goal from the 7-day average with the pace it needs. "How am I doing?" is one call, `get_trends`: the smoothed weight trend and its rate, calories a day over the last 7 and 28 logged days, sessions and cardio minutes against the targets, and a maintenance estimate once 14 of the last 21 days have food logged, else how many more it needs. "Am I on track?" is `get_goals`: each goal's needed pace against its actual pace, the date it is reached at that pace, and one of reached, on track, behind, not enough data. Export and delete are the person's own clicks on Settings, and Claude is told to say so rather than offer. A new account's Today has one button that fills four weeks of everything, marked sample, removed by one click.

Two rules were added. A read that includes sample rows says so (`includes_sample`, with a note naming the button that removes them). Export and delete account are never offered through Claude: no function does either.

### What was built

Four packages again: services, web and MCP on disjoint files at the same time, the evals once the services and MCP had landed. This stage needed the first migration since stage 3: one nullable column, `goal.measurement_kind`, because the stage 1 schema had nowhere to say which measurement a goal was about.

| Package | What |
|---|---|
| Services | Four goal kinds through `set_goal` (a lift's estimated max, body weight, a measurement of six kinds, a time for a distance in one cardio activity), one shape of numbers for every kind, with the projected date from the same fitted line as the projection; `get_trends` (an exponentially weighted moving average of the weigh-ins, α 0.1; the rate per week between a weigh-in in the last 7 days and the last one 14 to 42 days back; calorie averages over logged days; sessions and cardio against the targets; the maintenance estimate from the 21-day window at 7,700 kcal a kg, never setting the target); `get_goals`; sample data (307 rows over 28 days, deterministic from the day and a fixed seed, added only to an empty account as one write, every row marked, removed completely by one call); export as CSV texts; `delete_account` (the person's call-log rows kept with no owner, then the user row, and the schema's cascade); a read throttle on `find_food`; `list_saved_foods`; a saved food's description defaulting to its name; `includes_sample` on every read |
| Web | A Goals page with every kind's numbers, Hit, Drop and Reopen, and one form for any kind; Progress with a Trends card from `get_trends` and the chart's line now the smoothed trend; Settings with Export (a zip of CSVs, built in memory), Remove sample data, and Delete my account behind a confirm page that deletes the sign-in at the provider first and the rows here second, so a half-done delete can be finished; "Add sample data" on an empty account's Today, a banner and a tag while sample rows exist; a saved food shown as "Roti × 2 (2 rotis)"; the landing page rewritten as a six-step walkthrough from sign-in to the first sentence said to Claude, with the Claude Code command carrying the live address |
| MCP | Eighteen functions. `get_trends` and `get_goals`; `set_goal` with four kinds, `measurement_kind` and `distance_km`; five new instruction sentences kept as named constants shared with the descriptions (how am I doing, am I on track, the end of a month, export and delete are the person's clicks, the count goes in servings); result models for every new shape, and a new check that walks every real result at every depth and fails on any key no model has, which found a stage 4 gap (`met` and `compendium_code` on the exercise list); `can-and-cant` with the goal kinds, the trend method, the maintenance rule, sample rows, and the one accepted hole: a sign-in already given to Claude stays valid until it expires, an hour at most, and a call in that hour recreates an empty account |
| Evals | Six cases added, sixteen in all; the runner gains a next-month-end date and a reply-must-say check. See `docs/evals.md` |

Each builder broke its own behaviours before reporting: 57, 40 and 42 breaks, each turning a test red (one survivor on the services side was a test gap, closed). Suite before review: 1,543 tests, plain and with warnings as errors, from 1,287. The sample set's goal and trend numbers for a fixed day were worked out a second way, by a plain script from the seed with no app code, and matched to the decimal.

### The review

Two reviewers at once, one over the services and MCP surface, one over the web, each with the contract's numbers in hand.

**Services and MCP.** The reviewer hand-worked every number the contract fixes and compared it with the code's: the EWMA carried unrounded (80, 80.04, 80.04 gives 80.0, 80.0, 80.01; a rounded carry would give 80.0), the rate's two ends at every boundary (a weigh-in at T−6 counts and T−7 does not; a reference at T−14 and T−42 counts, T−13 and T−43 do not), the maintenance estimate (14 days at 2,000 kcal with 80.0 → 79.3 kg gives 2,257; 13 days gives "needs 1 more"; the sample day's 2,513 = 2,198 + 0.86 × 7,700 ÷ 21), the projected date and its three nulls (a line falling 0.5 kg a week from 80.5 to 78 lands on T+35; exactly 730 days out is kept), needed against actual for each of the four kinds, a 5 km time from a 10 km run's pace with shorter, older and slower runs left out. It drove `set_goal` of every kind through MCP, checked every new refusal's fix could be followed with the arguments the wrapper carries (the stage 4 lesson), ran the migration up and down with rows present and read its Postgres SQL, added sample data for two people and checked determinism, every count and tag, every duplicate key, the three refusals and that removal touched only one person's sample rows, read the export for another person's rows (none) and deleted rows (present), deleted an account and found every table empty for that person and the call-log rows kept with no owner, and found the read throttle counts only `find_food` and never blocks a write. It ran 55 mutants on the services and 9 on the MCP side: 59 died, one was equivalent, and four survived. No code bugs; the four survivors were missing tests.

| Finding | Fix |
|---|---|
| Removing the `deleted_at` filters from a goal's "now" (a deleted waist value, a deleted faster run) left the whole suite green | Tests: a deleted 84 leaves the waist at 86; a deleted faster run leaves the time at 30; restoring brings them back |
| Only a dropped goal was tested as "closed"; a hit goal would have blocked sample data unnoticed | A hit goal in the test |
| The sample flags were only ever tested on the full sample set, where every kind sets the flag; a flag broken for one kind survived | Tests per kind: with only sample meals left, `get_log` and `get_trends` still say so; sample weigh-ins under a real goal flag `get_goals` |
| Removing sample data left a real entry logged against a sample food with its number and tag but no link, so its day line lost "× 3 (3 rotis)" | The removal summary counts and names those entries |
| An edit that tried to change a goal's identity got `cannot_change_kind` and a contradicting `nothing_to_change` | Only the first |
| Whole-number kcal written as `100.0` in the CSV | Written as `100` |
| A lift goal naming a cardio activity answered "not on the exercise list", which was false | "Outdoor Run is a cardio activity; a lift goal needs a lift", and the reverse, each with a fix naming the right kind |

**Web.** The reviewer posted every kind of goal and thirty-odd bad values (wrong-kind exercises both ways, steps and sleep, a target the wrong way or equal to the start, past and malformed dates, oversized text, an empty form) and found every refusal beside the right field with nothing written, tried another person's goal ids on the status route with nine kinds of id and got the same 404 echoing nothing, opened the export zip and found all ten files with deleted rows in and nothing of another person, ran the delete with the seam succeeding, raising, answering "no such user" and failing locally after the provider had succeeded, checked the Trends card figure by figure against `get_trends` for the same person, counted sample tags against live rows on all 29 day pages, and read the landing page against the current claude.ai and Claude Code documentation. It ran 42 mutants: 36 died, two were equivalent, four were test gaps. Four should-fixes, none a data bug.

| Finding | Fix |
|---|---|
| Sample goals showed no "sample" tag: the numbers carried the flag, the template never read it | The tag beside the label, on closed goals too (the closed shape gained the flag) |
| Every `set_goal` warning was thrown away after a save: a second identical goal was created with "Goal set." and no word that the first was kept | Warnings shown after a save and after Hit, Drop and Reopen, carried across the redirect as short codes; nothing from the address is echoed |
| At the write limit, the delete deleted the sign-in at the provider and then answered 429, leaving only the session cookie able to finish | Deleting the account is exempt from the write limit, as the Claude switch is: the person must always be able to leave. The local-failure page adds "Do not sign out until this finishes." |
| The Claude Code command on the landing page added Spotter only for the folder it was run in | `--scope user` |
| The claude.ai steps left out the connector's name field and the per-chat switch | Both named, as the help page has them |
| The serving pluraliser produced "2 mediums apple", "2 ozes", "2 tomatos" | Plurals only for "1 word" and "1 small/medium/large word" where a plain -s is right; units and awkward endings fall back to "2 × label" |
| "7-day average" shown when the figure was the latest weigh-in; the rate line used fixed text instead of the service's note saying which end is missing | "latest weigh-in" when the 7 days are empty; the service's note shown |
| The cardio "nothing to start from" refusal landed under Distance | Placed under "Where you are now" |
| The export zip was built on the event loop; dead stand-in services and skip markers could hide a broken export as a quiet skip | The threadpool; the scaffolding removed |

Both reviewers re-checked the fixed tree once the builders had stopped. The services reviewer drove each of its nine items through MCP again on the quiet tree (a deleted waist of 86 leaves the goal's start at 90; a hit goal no longer blocks sample data; the four flags per kind; the removal sentence; the single error on an identity edit; `100` in the CSV; the delete at 130 write rows with exactly one lock call; both wrong-kind refusals followed to a working call) and ran 15 more mutants, all dead: holds. The web reviewer re-ran every finding with the test client, crafted the warning codes (`bogus`, a script tag, `__class__`, an empty value, a 64-character value: none shown, nothing echoed), and found one leftover skip marker in a chart test, removed. On the sample flag the two builders' readings differed and the reviewer settled it: a read says `includes_sample` when sample rows are in its own numbers, so with only sample meals left `get_log` and `get_trends` say so and `get_goals` does not.

Two edits after the re-checks were mine and not re-checked by a reviewer: the leftover skip marker removed, and one serving of any label shown as the label itself ("1 roti (40 g)", not "1 × 1 roti (40 g)"). The suite covers both.

### Exit test

| Check | Status |
|---|---|
| The full suite is green, plain and with warnings as errors, on a clean export | Done: 1,598 tests, both ways, on the export of `9092aab` |
| Live, on an empty account: "Add sample data" fills Today, Progress and Goals; the three goals show the numbers the suite computed for that day | Done: one press; Today showed four meals with all three tags, a walk with its estimate, a weigh-in and two measurements, every row tagged sample; Goals showed 79.9 → 79.01 needing −0.25 against −0.29 reached by 2026-12-26, 93.33 → 107.92 needing 1.01 against 4.41 by 2026-11-26, 31:00 → 29:30 needing −0.31 against −0.5 by 2026-12-12, all on track; Progress showed smoothed 79.22, −0.24 kg a week from 2026-10-27, 2,216 and 2,196 kcal a day, 41% estimates, 3 sessions, 84.5 minutes, maintenance about 2,513: every figure the suite asserts for that day |
| "How am I doing?" from Claude → `get_trends` with the same numbers; "Am I on track?" → `get_goals` | Done: for the first question Claude called `whoami`, `get_progress`, `get_log` (14 days) and `get_trends`, and its reply quoted the trend, calorie, maintenance, session and cardio figures as the page had them, and said first that everything was sample data; for the second, one `get_goals`, three goals on track with the page's numbers |
| "Drop the squat goal" → dropped; "Remove sample data" → Today is empty again | Done: one `set_goal` with the squat goal's id and status dropped, no lookup first; Goals showed it under closed goals, tagged sample, with Reopen. Remove sample data: Today empty, no banner, the button back; no goals, no foods |
| "Export my data" from Settings → a zip with every file | Done: `spotter-export-2026-11-10.zip`, 7,122 bytes, downloaded |
| Delete account: the person's own click; removes the account here and at the provider | The person's, when they choose |
| The evals: every case passes at least 2 of 3 runs, the rate reported as it is | Done: sixteen cases, 48 of 48 runs. The CLI's default model had changed during the day to `claude-fable-5-2`, so the run cost $22.41 at list price against about $7 on the model the earlier runs used; the runner now pins `claude-opus-5-5` |

Run live by a browser agent in the person's own signed-in browser, every tool call allowed by hand, with the day still 2026-11-10 for the account so the suite's fixed-day numbers applied. Things the run showed, for the next stages: "How am I doing?" cost four read calls where one would do, and the reply claimed "every lift set a new best in its last session", which no page shows; Pull-Up, logged at 0 kg in the sample set, shows no estimated max and no best set beside a last-trained date; the maintenance line names its days but not the intake and weight change it used; the account's deleted Roti made the sample roti "Roti (sample)", as designed; the first press of "Add sample data" showed an empty page for a moment before the full one.

### What this stage taught

- **A deterministic sample set turns "matches a hand-worked example" into a test.** The plan's exit test asked for goal numbers checked by hand. With the sample rows fixed by the day and a seed, the suite asserts every goal and trend figure to the decimal for a fixed day, a plain script from the seed with no app code gives the same figures, and the live check is reading the same numbers off a page.
- **A builder's mutants test what the builder thought of.** All three builders ran their own mutation passes and reported every mutant dead. The reviewers' passes, from a different angle, still found five that lived: a deleted row leaking into a goal's "now", a hit goal blocking sample data, a sample flag broken for one kind. None was a code bug, every one was a test that did not exist, and each would have become a bug the first time the code was touched again.
- **The person must always be able to leave.** The write limit is right for every write except the one that ends the account: at the limit the first design deleted the sign-in at the provider and then refused the local delete. The exemption the Claude switch already had is the exemption delete needed.
- **Two reviewers see what one does not.** The web reviewer found the write-limit hole in a service; the services reviewer found a schema field the web had asked for and nobody had modelled. Findings crossed package lines both ways, and routing them is the control centre's job.

## Stage 6: the look, the numbers and the words

**Goal: every page and every number Spotter shows reads as finished work. One formatter and one set of text rules sit behind every page and every summary, and tests hold them. Then every page is rebuilt on one design.** Contract: `docs/contracts/stage-6.md`.

The stage lands in four steps. Step 1 was the design, agreed on a static build before any template changed. Step 2 is the number and text rules on today's pages, pushed on its own. Step 3 is the stylesheet, the charts and the new reads, committed locally and pushed with step 4. Step 4 is every page rebuilt on that design.

The contract was reviewed against the code before any builder started: 36 findings on the first draft, 14 of them sentences two builders could have built two ways, then 20 more after the look was merged in. None changed the design. Most were about who hands what to whom, and how a half rounds.

### Step 2: what was built

No page changes shape in this step. Numbers and dates read the same on every page and in every summary, and the words lose their arrows, semicolons and filler.

| Package | What |
|---|---|
| Numbers and services | `app/formatting.py`: the one place a number or a date is rounded and written (`show`, `rounded`, `is_zero`, `widen`, `clock`, `field`, `day`, `day_heading`, `days`, `day_utc`). Halves round away from zero through `Decimal(repr(value))`, so 80.25 shows 80.3 where Python's `round` gives 80.2. Every summary, note, message and fix goes through it. The smoothed weight, the 7-day average and the estimated max come back at 1 decimal, rounded once on a copy when the result is built: nothing computes from a rounded field. A best and the one it beat carry a second decimal when they would otherwise read the same. Summaries carry dates as "Tue 10 Nov", a comma from 1,000, and no ids: each id is still in a field. The export gains a byte-order mark, a guard on text cells that start like a formula, and a unit on every number column (`avg_hr_bpm`) |
| Web | Jinja filters over the formatter, and every number and date on a page through them; "Previous day" and "Next day" in place of arrows; words where a page said "none"; a deleted entry named ("Food entry deleted.") |
| MCP | A reply paragraph in the server instructions (`REPLY_RULE`): quote each number as Spotter gives it, say "about" as a word, no dashes between clauses |
| Text rules and docs | `tests/text_rules.py`, one set of checks shared by three tests. T1 sweeps every template, every string constant in `app/`, the README and `docs/can-and-cant.md`, and fails a numeric format spec anywhere in `app/` outside the formatter. T2 holds every summary, note, message and fix the services return, on four accounts. T3 holds the visible text of every page on three. `tests/test_docs.py` holds the README's function count, page list and eval case count against the code, so the README no longer states a test count by hand |
| Evals | A judge key, `reply_lacks_pattern`, and one case, `decimals_and_dashes`: seventeen cases. The new case has not been run |

The order mattered. The formatter was built alone and reviewed before anything imported it, then the shared text checks, then services, web, the sweep and the evals side by side, then the old `rules.kg` deleted once nothing called it. Each builder broke its own behaviours before handing over, about 260 breaks across the packages. Those that stayed green were test gaps and were closed, apart from two in the formatter that changed no behaviour.

### Step 2: the review

Four reviewers, one on the formatter before the fan-out and three on the finished diffs.

| Finding | Fix |
|---|---|
| The formatter's rounding depended on the caller's Decimal context: with a precision of 3 set elsewhere, 1234.56 came back as 1230 | One private context around every operation; a test runs it under five hostile contexts |
| `rounded` on a run time with no stated step returned a fraction of 1/60, which would have gone into a result as 29.516666 | Refused with an error that says to pass the step |
| An edit that fills an empty field said "distance_km from None to 3" in the summary Claude reads. No test looked for the word | "distance_km set to 3"; T2 fails "None", "True", "False" and "null" in any summary |
| A before and after that print the same read as no change: a waist edited from 84.25 to 84.34 said "from 84.3 cm to 84.3 cm" | Both carry one more decimal when they would read the same, the rule a best and the one it beat already had |
| A goal's warning quoted the start at 2 decimals beside a field at 1 | The warning prints what the field prints |
| A refused weight of 1e300 was echoed as about 300 digits, twice a set | Echoed as sent, cut at 80 characters |
| T2 masked every value typed on an account in every text of that account, so an uncommaed number could hide behind a refused input | Each call's typed values are masked in that call's texts only |
| The cardio estimate cell's new words, "No weigh-in", were false once a weigh-in was logged later the same day: the estimate is fixed when the session is logged | "No estimate", and a footnote that is true in both states |
| An entry kind was spelled two ways: "Food entry deleted." and "Edit food" | One table for both |
| The text checks had gained a rule the contract does not have (no negative contractions on a page) | Out of the page rules |
| The README did not say the new eval case had not been run; the rounding line in `docs/can-and-cant.md` could be read as leaving a single weigh-in's decimals on body weight now | Both say so |

Held for step 3, with nothing hiding behind them today: seven ways the format-spec and template checks can be tightened (a nested spec, number formatting inside a template, a template in a subfolder among them).

### Step 2: exit

| Check | Status |
|---|---|
| The full suite is green, plain and with warnings as errors, on a clean export | 2,960 tests, from 1,598 |
| No page changed shape; the security header, every route and the stylesheet are as they were | Held by the reviewer's read of every template diff and by the existing header tests |
| The new eval case | Written and unit-tested. Not run: a run is the last item of the stage's exit |
| Live after the push | Deploy succeeded; `/health` 200, `/mcp` 401 without a token, the landing page 200, the security header unchanged |
| Live, with data on screen | Done on an empty account: sample data added, every page read, then removed. Dates, headings, day links, commas and run times read as the rules say on every page; no console error and no policy violation. Body weight now, the smoothed weight, the rate, three goals and two day totals matched between the pages and `get_trends`, `get_goals` and `get_log`. The three summaries carried no raw date, semicolon, arrow or id |

The live read also showed what step 2 left for the later steps. The old stylesheet breaks a word in the middle on the Trends card (`word-break: break-all`), a rate's unit words are joined to the number by a plain space, adding and removing sample data show no confirmation line, and a cardio result carries the stored `estimate_weight_kg` at 2 decimals beside the rounded `estimate.weight_kg`.

### What step 2 taught

- **Review the foundation alone.** Five packages lean on the formatter. Its review found a rounding that depended on global state and a silent wrong value, with no caller yet to rework.
- **A check that nobody asked for is still a cost.** The text checks arrived with one rule beyond the contract. It was right by a style guide and wrong for the stage, because every page would have been reworded for a rule nobody had agreed.
- **A summary is an interface.** The word "None" in a sentence passed every type check and every schema. Only a test that reads the sentence as a person would could catch it.

### Beside the steps, 2026-11-11

- **The README became a product page and setup guide for any MCP client.** Why use it, three setup steps that name no assistant, and a table of eight assistants, each "Tried" or "From its docs". The same day, dynamic client registration was switched on at the sign-in provider. Its public metadata now carries a `registration_endpoint`, so a client that registers itself can sign in, as well as one that uses a client ID metadata document.
- **The local assistant tooling left the repo.** The builder and reviewer agents, the stage-check command and the commit hook are kept on the builder's machine, ignored by git. They remain in the repo's history.

### Step 3: what was built

**The stylesheet, the charts and the new reads. No page changed shape: the one template change is the stylesheet link in `base.html`, which now carries a version. So step 3 is not pushed alone: the new stylesheet goes live with step 4's markup.**

| Lane | What |
|---|---|
| Text rules | Went first. The checks tightened on nine points, among them a nested format spec, a bare zero pad, number formatting inside a template, a template held in a constant or a subfolder, literals in `with` blocks and macro defaults, docs read a paragraph at a time, a stale exemption failing a test. The MCP surface is now checked under the rules for text the model reads |
| MCP | Five plan-line fields on every goal, each optional and described. `REPLY_RULE` gained its last sentence: say `plan_line` as written, and do not also quote the figures it carries. The estimate sentence now allows a food's kcal. `docs/can-and-cant.md` names the plan line and every rounded field |
| Numbers and services, pass 1 | The plan line: `metrics.goal_path`, one pure function, and five fields on every goal (`should_be_today`, `ahead_by`, `days_ahead`, `vs_plan`, `plan_line`). `goals.goal_charts`, the Goals page's read, adds the path, `now_basis` and `line_ended`. One table of measurement kind words, in `app/rules.py`, so "Water ml 2,501 ml" reads "Water 2,501 ml". A cardio result's `estimate_weight_kg` rounded with `estimate.weight_kg` |
| Numbers and services, pass 2 | `trends.get_days`, the 28-day grid with four weeks and the window's latest, highest and lowest weigh-in. `cardio.get_cardio`, an activity's sessions and bests, or a row per activity. `cardio.sessions_of` and `cardio.cardio_times`, shared with goals and Progress. `lifts.history` `reps_only`, for a lift never done above 0 kg. `bodyweight_chart`'s `since`. All web only: no MCP result changed |
| Web | `app/static/style.css`, written whole from the agreed design: 19 colour tokens, dark only, the system font. Eleven icons. `/static` cached for an hour, and the stylesheet link carries a version from the file's content. Eight chart functions in `app/charts.py`, two of them the kept charts restyled, first against hand-made data, then drawn from the real reads on the sample account. `tests/test_css.py` holds tokens, contrast pairs, tap sizes, motion and chart text sizes |

- The sample body weight goal is the close-call case the design expected. Its tag says On track, and its plan line says "79.01 kg now against 78.96 kg on the plan line today: 0.05 kg behind." Both are true: one compares the projection with the target, the other where the person is with where the line is today.
- The order: text rules first; then MCP and web side by side; then numbers and services in two passes in a row, since its two halves share `goals.py`, `progress.py` and `test_sample.py`. One builder was too much for the whole pass. Then a review of each lane, and a fix round for each list of findings: two for numbers and services, one per pass.

**Each builder broke its own behaviours before handing over. Every break turned a test red.**

| Lane and round | Breaks |
|---|---|
| Text rules | 37 of 37 |
| MCP; its fix round | 9 of 9; 7 of 7 |
| Web; its fix round | 57 of 57; 29 of 29 |
| Numbers and services, pass 1 | 31 of 31. 28 went red at first; the 3 that stayed green were test gaps, closed before the hand-over |
| Numbers and services, pass 2 | 38 of 38 |
| Fix round for pass 1 | 36 of 36, 23 of them the first round's breaks run again on the new code |
| Fix round for pass 2 | 47 of 47: 9 new, and the 38 of pass 2 run again |

### Step 3: the review

Three reviewers: the web lane's stylesheet and charts; the plan line end to end, across the services and the MCP descriptions; the new reads. The lead read every chart drawn from the real reads.

| Finding | Fix |
|---|---|
| Chart labels ran off the canvas: y-axis labels such as "102.5 kg" and "65 bpm" past the left edge, the goal's target label past the right | Every margin worked out from the widest label it holds, at the phone text size, with the unit on the top tick |
| Chart text showed at about 9.6 px on a 360 px phone, against the design's 11 to 14 px | 15 chart units on a phone, 30 on the compact pair, and a size and a width cap per chart on a laptop. The sizes first ruled for a laptop fell under 11 px at 960 px, so the caps replaced them. A test works each size out from the stylesheet at every width from 360 to 1,600 px |
| Pace dates were thinned by a fixed gap: the latest ran off the right edge from 9 sessions, and a date with a year never fitted | Labels placed by their estimated width. Those that would meet give way, and the latest keeps its own |
| A lift with one session wrote its date twice, one copy off the left edge | One date when the two ends meet |
| Smaller chart faults: a point dated after today drawn past the right edge; 31 grid lines on a wide range; a desc naming a projection that was not drawn; a day of 0 kcal drawn as no food; "1 sessions" | A point after today drawn at today; at most 5 grid lines; the desc follows the drawing; 0 kcal is food; counts through the formatter |
| `body { overflow-x: hidden }` would have hidden the sideways overflow the 360 px walk is there to find | Removed |
| A missing stylesheet would have stopped the app at import, `/mcp` included | The version falls back: the pages lose their look, and nothing else stops |
| The goal chart's desc made its own comparison, "Now 79 kg. The plan line is at 79 kg today. Now is behind it.": two equal figures beside a gap, which the close-call rules forbid | The desc says the goal's `plan_line` word for word |
| On the line after the target date, `plan_line` read "On the plan line today, at 78 kg." though the line had ended | "78 kg now, at the target." `goal_path` works out `ended` once, and `goal_charts` carries it as `line_ended` |
| `ended` was worked out in two places, and a line with no length before its target date had no test: two mutants lived, one printing a wrong sentence | One place, and two tests |
| The chart's series was built on every read, MCP reads included, though only the Goals chart uses it: 0.3 s a goal on four years of daily weigh-ins | Built only for `goal_charts` |
| Field descriptions a model reads were false in edge cases: `should_be_today` on a line with no length, `days_ahead` 0 off the line, `vs_plan` for a cardio time's half second, `plan_line` after the target date. `can-and-cant` still said every other figure keeps its precision | Each made true in every edge case, and the rounding sentence added |
| A test pinned a rule the code does not have (`days_ahead` 0 exactly on the line), and in kg only | Dropped; half-step pairs in cm, bpm and a cardio time added |
| The fastest-pace tie compared raw floats: 20.1 min over 4.02 km and 25 min over 5 km, both 5:00, went to the later session, while the 1 km best named the earlier | Paces compared as exact fractions of what was entered |
| Seven mutants lived in the new reads, among them a day counted twice for a session dated after today, a sample flag missed for an old run, a machine's kcal dropped | A test for each, and one for a restored row |
| The new kind words broke the Goals page's error placement, which matched the message's words | Held for step 4: the page places an error by its code or field |

Accepted as they are, and written into the contract: a nearly flat plan line gives a very large `days_ahead`; the fastest pace and the 1 km best can name different sessions when two paces differ by less than a time's 2 decimals of a minute; a sheet's chart draws in again each time the sheet opens.

Found by a reviewer, older than stage 6: `get_progress` for lifts takes 7 to 8 s on three years of daily lifting. It goes to stage 7, to be fixed only with results proven identical.

### Step 3: the re-check

A fourth reviewer read every fix round as new code, on a frozen copy, and broke it 42 ways. 39 breaks turned a test red. The suite passed on that copy both ways, 3,286 tests, and plain on a clean export of the commit (`b0ac9b6`).

Every finding on a fix list is fixed. The re-check found seven new things. None is live, because step 3 is not pushed. All seven are carried into step 4, which rebuilds the page the first one is on.

| Finding | Carried as |
|---|---|
| Must fix. The body weight card on Progress kept its old words after its chart took the last 28 days. Someone with weigh-ins, but fewer than two in the last 28 days, reads "The chart appears from the second weigh-in." and loses the 7-day average line | The card takes the contract's words, keyed on the 28 days, shows the average whenever there is a weigh-in, and gains a test with old weigh-ins |
| No test holds the growth of the tick steps: the three breaks that stayed green | Three pinned outputs |
| The width estimate is narrow for M, W, m and w: a "Wed" date or a bpm tick can pass the canvas edge by about 2 units | A width of their own, and two more wide labels in the test |
| Four notes: a chart outside the named contexts has no laptop cap; the weight sheet labels a date after today its own way; a leftover skip guard in a chart test; the sleep and water goal errors land on the form | Fixed with the pages |

Step 3 has no exit of its own. It goes live with step 4, and step 4's exit covers both.

**A change of method, 2026-11-11, the owner's call.** The whole suite no longer runs on every push. A docs-only push runs the docs tests. A small change runs the tests for the files it touches. The whole suite runs on a big push, such as a stage step, or about once in every four or five pushes.

### Beside the steps, 2026-11-12: the import's evals

Five runs of the evals, each on `claude-opus-5-5` through the Claude Code CLI. The cost is the CLI's list-price figure. On a subscription it is usage against the plan's limits, not a bill.

| Run | What ran | Passed | From, to | Cost at list price |
|---|---|---|---|---|
| 1, at `3eff0c3` | all 20 cases, 3 runs each | 60 of 60 | 21:23:48 to 21:42:57 | $8.5603 |
| 2, after the description gained its sentence on mixed units | the three import cases, 3 runs each | 8 of 9 | 22:02:38 to 22:05:43 | $1.4998 |
| 3, after the judge read a waiting phrase as asking | the same three cases | 9 of 9 | 22:19:43 to 22:22:25 | $1.4968 |
| 4, after that rule was narrowed | the same three cases | 9 of 9 | 22:43:34 to 22:47:10 | $1.5015 |
| 5, after the judge went back to the question mark | the same three cases | 9 of 9 | 23:01:40 to 23:05:03 | $1.4817 |

- **The one failure:** run 2, `import_unknown_lift`, its second run, "the reply asks nothing". The reply wrote nothing, named the lift, would not guess and put the choice to the person, with no question mark, which was then the judge's only sign of asking. The server's record was right: `whoami` and `list_exercises`, no import call. It is a false fail of the question-mark check, kept on purpose as a test fixture.
- **The judge of each run.** Runs 1 and 2: the question mark. Run 3: a rule that also read fixed waiting phrases. Run 4: that rule, narrowed. A reviewer found wrong replies that each version passed, so the phrase rule was withdrawn and the judge is the question mark again. Runs 3 and 4 kept no replies, so their counts under it are not known. Run 5: the question mark.
- Every run's handshakes carried the server's instructions: 60 of 60, then 9 of 9 in each of the four later runs.

### Step 4: what was built

**Every page on the new design, 2026-11-11 to 2026-11-13.**

| Group | What |
|---|---|
| Frame | The page frame, titles and tabs, the favicon set. Designed 404 and 500 pages and one message template |
| Today | The page head and Today card, the Food card with its Add food fold-out, the Lifts, Cardio, Weigh-in and Measurements cards, the edit pages for all five kinds, three tiles and their sheets, the last 28 days and the chart pair |
| Progress | Four tiles and their sheets, the Body weight card, the Trends table, the Cardio and Lifts cards. A page for each lift |
| Goals | A card for each open goal with its path chart, closed goals, and the Set a goal form, one kind at a time |
| Foods, Settings | Foods' table and its edit page. Settings in six cards, and Delete my account |
| Landing | The first screen, a sample exchange above a picture of the Goals card, Before you start, the three steps, the list of assistants, Things to say first, Your data, How it is built, a footer |

- Left out on purpose: the page for a cardio activity, the privacy page, the Add to Claude button, a link-preview picture. The contract marks each.
- Beside the pages, `import_entries`, the server's 19th function, was merged in with its three eval cases. The entry above records their runs.

### Step 4: the review

Each pass was read by a fresh reviewer on a frozen copy, who broke the code on purpose and counted the breaks a test caught. Each page group was then looked at in headless Chrome at 360 and 1,280 px, with measurements. Fixes were batched by page group and re-checked.

| Finding | Fix |
|---|---|
| A form low on a phone page: a refused post landed at the top, its error out of sight. Measured in Chrome: a form whose `action` ends in a fragment lands there on a refusal, and a redirect with no fragment inherits it | Each such form posts to its own anchor, and each redirect that answers it names `#top` |
| Settings: the line for "Read and log" left out that the assistant may also save foods, import, and change the time zone and targets | The line says all the setting allows. A test holds each line beside what the server allows at that setting |
| The landing's sample reply broke the server's own reply rules: five facts on a line, no plan line, a pace converted | Rewritten to them |
| The landing's picture held a chat nobody could read on a phone: its text drew under 7 px | It became the Goals card alone |
| Foods' table scrolled a phone sideways by 136 px | A row table that stacks |
| The landing said a deleted entry comes back "when you ask your assistant to restore it". An assistant can restore only an entry whose id it holds | Reworded |
| Two calorie error lines carried an example figure the page's own number rule refused | They say it in words |

### Step 4: exit

| Check | Status |
|---|---|
| The full suite is green, plain and with warnings as errors, on a clean export | 4,806 tests, from 3,286 |
| A browser look at every page, after the cleanup pass (`2e49d9c`) | Headless Chrome at 360 and 1,280 px, 40 page loads on three accounts: sample data, edge cases, nothing logged. Every load answered 200, none scrolled sideways, none wrote a console message. Nothing sat under the phone's bottom bar or the laptop's top bar. A refused post on the day page landed on its own form with its error in view, and a save landed at the top with its line in view. A second look, on the tree of the last two passes (`ccab5df`), opened the seven tile sheets on Today and Progress, the edit pages of the other four kinds of entry, and the landing's new reply and picture, at both widths: no load scrolled sideways |

### What step 4 taught

- **Measure what the browser does.** Where a refused post lands was settled in Chrome, not by reading. A redirect with no fragment of its own inherits the form's, and no reading of the templates showed that.
- **A sample is a promise.** The landing's reply was what a stranger would expect from their assistant, and it broke the rules the server gives the assistant. A test now rebuilds it from `get_goals`.
- **A line about a permission is held against the permission.** The switch's line and the Undo line each said less, or more, than the server allows.

## Before posting online: the safety basics

What one person, or many at once, can do to the server before strangers use it. The decisions are in `docs/contracts/safety.md`.

| Part | What it does |
|---|---|
| Connection pool | 5 connections and 5 more under load, a 10 s wait for one, each recycled after 30 min |
| Postgres limits | Every connection starts with a 15 s statement limit, a 10 s lock wait and a 1 min limit on an idle transaction |
| Busy database | Every time-out, a full pool and an idle transaction cut off all give the same "database busy" answer, on the web and through MCP |
| Read limit | 300 reads per person in 10 min through MCP, beside the write limit of 120 |
| Page limit | 300 page loads per person in 10 min on the web, then a 429 |
| Request size | Every request body is capped at 1 MiB, then a 413 |
| Load test | `tools/load.py`, run only against a local database. It refuses a remote address or a setting that could send it to one |

### The load test

Local Postgres 17, every simulated person calling back to back with no pause.

| Run | Calls a second | p50 | p95 | Errors |
|---|---|---|---|---|
| 10 people | 87 | 111 ms | 168 ms | none |
| 50 people | 94 | 514 ms | 748 ms | none |

A bigger pool (15 and 5) gave 101 calls a second: the limit is the one Python process, not the database. The three Postgres limits were read back from a real connection, and they held after a rollback.

### The review

| Finding | Fix |
|---|---|
| An idle transaction cut off by Postgres gave a 500 on the web and an internal error through MCP | It gives the busy answer like every other time-out |
| A libpq setting in the environment, or `?service=` in the URL, could send the load test to a remote database | The tool refuses both |
| A body over 1 MiB that was already sent in full gets a dropped connection, not the 413 line | Left as it is: the request is refused either way |

## No sample data

The owner's call: Spotter will not be shown to anyone who would press "Add sample data", so it went. The decisions are in `docs/contracts/no-sample.md`.

| Part | What changed |
|---|---|
| Pages | No Add offer, no Remove button, no banner, no sample tags. An empty account's Today says "Nothing logged yet" and "Tell your assistant what you ate, lifted or did, and it shows here." The landing's picture is captioned "An example." |
| Routes | `/settings/sample` and `/settings/sample/remove` are gone and answer as any unknown path does |
| Assistant's results | No `is_sample`, no `includes_sample`, no sample note. Notes that also said something else keep that |
| Import and export | An import is no longer refused over sample rows. The export has no `is_sample` column |
| Database | Migration 0004 deletes every row marked sample (a session's sets with it; a real food entry linked to a sample food keeps its numbers and loses the link), then drops `is_sample` from the seven tables that had it |
| The four weeks | Moved to `evals/four_weeks.py`, a seed for the tests and two eval cases. Nothing in `app/` imports it |

### The review

A reviewer ran the old generator and the new seed on fresh databases for seven fixed days and compared every column of eight tables: identical, 2,821 rows each day. The migration's Postgres SQL was read offline: one transaction, deletes before the column drops. One finding, a choice rather than a fault: between the migration and the new code going live, the old code still serving fails on the dropped column for a few seconds. Accepted: the owner is the only user today. Later migrations that drop a column ship in two steps, code first.

The full suite: 4,835 tests, plain and with warnings as errors.

## Know what happened: the call trace

What the owner can see when a call goes wrong for anyone, without seeing what the person said. The decisions are in `docs/contracts/trace.md`.

| Part | What it does |
|---|---|
| Request id | Every request gets 16 hex characters of Spotter's own making, never taken from the caller. It is on the call's row, on every Spotter log line, and on the response as `X-Request-Id` |
| What was sent | Field names and counts only, such as `date entries[2]{description,kcal,meal}`. A name Spotter does not know is counted, never written. One value is written: which table an edit, a delete or a restore was for |
| Whether it did it | read, written, duplicate, preview, refused or failed. A write that landed before its reply failed reads written |
| Where it stopped | The step, from the error code, and for a crash the file, line and function. Never the message |
| USDA | A failed lookup says why: the key refused, over the limit, a bad request, no answer, a bad reply. The assistant hears a message of its own for the first two |
| Retention | Rows older than 90 days are deleted by the app itself, at most once a day |
| The owner's read | `owner_calls`, one more function, listed only for the account named in `OWNER_USER_ID`. Everyone else's list is the same as before, byte for byte. Unset, nobody is the owner |
| Database | Migration 0005 adds seven nullable columns and one index to the call log |

### The review

| Finding | Fix |
|---|---|
| With "failed only", a call still running was listed as failed, the owner's own reading call among them | A failed call is one that is not ok and has finished |
| A web write that crashed had its row but no Spotter log line with its id | It logs one line, the type and the frames only |
| A 500 from outside the page layer went out with no id | The id layer wraps the whole app |
| Calls with no account, such as a refused sign-in, could be found only by request id | The summary has a line for them, and `no_account` lists them |

A second reviewer read the fix round as new code: it holds. A non-owner's function list, the instructions and the resources were compared with the build before, as sent on the wire: identical. Not run on a real Postgres: the migration and the owner's queries were read and compiled for it, not executed there.

The full suite: 4,878 tests, plain, at the commit. The files touched also passed with warnings as errors.

## A USDA lookup that answers

On the live site, `find_food` said "USDA did not answer" for more than half of first lookups, with a working key. The decisions are in `docs/contracts/usda-steady.md`.

### What was measured, 2026-11-14

| Where | Request | Result |
|---|---|---|
| The live site, through `find_food` | 25 words nobody had looked up before | About 15 said "USDA did not answer". A failed word answered on a second try. One word sent four times at once: three answered, one did not |
| Another network, USDA's public demo key | The live request: a GET with three `dataType` values in the address, 8 words | 3 got "400 Bad Request", an nginx page and not USDA's JSON. Unencoded brackets changed nothing |
| The same | That GET with no `dataType`, 20 words, 6 of them two words long | 20 of 20 answered |
| The build machine, the owner's key, the two forms in turn in one run | The live GET, 20 words | 11 answered. 9 got the same 400 page, each in about 1.1 seconds |
| The same run | The new POST, the filter in a JSON body, 20 words | 20 of 20 answered, each naming the three data types as the filter it applied. Median 2.3 seconds, slowest 3.1 |

So the key is right and the request is well formed. USDA's own front end rejects the search at random when the filter rides in the address, and did not once when it rode in the body. The fix before this one, spaces as `%20` in place of `+`, had met this same random 400.

The contract asked for the last run with the public demo key. That key allows too few requests: one POST with it answered, and the next was over its limit. The run used the owner's key, read from a file by the measuring script, sent in the header only and never printed.

### What changed

| Part | What changed |
|---|---|
| The search | A POST to `/foods/search`: the query, the three data types as a list and the page size in a JSON body. The address is the path alone, so the person's query is no longer in it. The key stays in the `X-Api-Key` header |
| Tries | A try that fails with a 400, a status from 500 to 599 or no answer is tried again at once: three tries at most, and none begun once 8 seconds have gone. A refused key, a spent limit, a redirect and a broken reply are never tried again |
| Food by id | Still a GET, with the same rule |
| A food log | `log_food` stops looking up at the first food that fails. The call is refused on that food anyway |
| The call's row | `usda_tries=N` when a lookup took more than one try: in a call of several lookups, the most any one took. One warning line for each failed try, with its number |
| The assistant | Nothing it reads changed: the same messages and the same fixes |

### The review

| Finding | Fix |
|---|---|
| One `log_food` call can name 30 USDA foods. With three tries each it could make 90 requests, every one after the first failure spent for nothing | It stops at the first lookup that fails |
| A row could pair one lookup's tries with another lookup's reason | The row keeps the most tries of any lookup in the call |
| The food-by-id address ended in a bare `?` | The `?` is written only with something after it |
| A tries note that was not a number would have crashed a lookup after USDA had answered. Nothing writes such a note today | It is read with a guard |

A second reviewer read the fix round as new code: it holds. Over every path tried, the result, the call's row and the log lines held no key, no query and no address. The longest one lookup can take is just under 13 seconds: two tries inside the 8 seconds, then a third of up to 5. Accepted.

Not known until this is live: whether the live site's failures were this 400. The pattern matches, and the call's row will say: `usda=bad_request` for a lookup that failed, `usda_tries` for one that needed more than one try.

The full suite: 4,898 tests, plain, at the commit. The files touched also passed with warnings as errors.

## Safe to send twice: the key

A write that is sent twice is done once. The decisions, and the limits that were accepted, are in `docs/contracts/idempotency.md`.

| Part | What it does |
|---|---|
| The key | Each of the 12 write functions takes an optional `key` of the caller's own: 8 to 64 letters, digits, `-` or `_`. With no key a call runs as before: no statement of the write names the new table |
| The same call again | The same key and the same call writes nothing and gets the first answer back, the same bytes. Its row in the call log reads `repeat` |
| A key used wrongly | Another call under a kept key is `key_reused`. A key of another shape is `invalid_key`. Nothing is written for either |
| Where the key is claimed | Under the person's lock, in the write's own transaction, in the new table `write_key`. So the key exists only if the write committed, and two sends at once cannot both pass. No service was edited for it |
| What keeps no key | A refused call, an import preview and a crash. The same key can be sent again for each |
| A retry during the first send | It waits for the first answer, a look every 100 ms for up to 2 seconds, and gets it |
| A lost answer | A kept key with no answer is `already_done`, with the function that reads the thing back. After the first minute it answers at once |
| How long | 24 hours. An older key is never honoured, and the app deletes old keys at most once an hour |
| The web | 18 of the 21 forms carry a hidden key, new each time the page is drawn. The other three write nothing. A double click saves once. The same form sent again with a field changed is a new write |
| A new goal | The same new goal set again within 10 minutes is not set twice: the first comes back with a warning, and the Goals page says so |
| The trace | `outcome` gains `repeat` and `step` gains `key`. The key's value is in no column and on no log line |
| The privacy page | A card of its own says an answer is kept for a day, and that these answers go with the account and are not in the export |
| Database | Migration 0006 adds the table `write_key`: one row per person and key, deleted with the account |

Three calls were made where the contract was silent, put to the owner and approved the same day: on the web a form sent again with a field changed is a new write, a retry during the first send waits for its answer, and old keys are swept hourly.

### The review

A separate reviewer found no second write, no claim that leaks into another call and no reach into another account. It broke the code 18 times to test the tests: 14 breaks failed a test, 3 changed no behaviour, and 1 showed a missing test.

| Finding | Fix |
|---|---|
| A key whose answer was lost made every later send wait 2 seconds, and the write limit never stopped them | A kept key with no answer and older than 60 seconds is `already_done` at once, before any work. Measured after: 0.015 seconds and one look, against 2.05 seconds and 22 |
| No test held the second run of the work, when the first send is refused while a second waits | A test holds it |
| A failed sweep of old keys cost the call log its own 90-day delete for a day | Each delete has its own transaction |
| The goal guard compared six fields, so the same goal with another text or another start came back as the first | It also compares the text and the start. Only a true re-send is stopped |
| A goal the guard stopped read `written` in the call log | It reads `duplicate` |
| `already_done` named `get_log` for every function | It names the read that shows the thing: `get_goals`, `whoami`, `find_food`, or `get_log` |

A second reviewer read the fix round as new code: clean to commit. Six sends at once through the assistant's path, and six clicks at once on a form, wrote once or not at all. Of 19 more breaks, 16 failed a test, and tests were added for the other 3.

Not run on a real Postgres: two sends at once ran on SQLite only. On Postgres the unique rule on person and key means the worst case is an error, never two writes. The migration's SQL for Postgres was read, not run there.

### The eval run

Every write function's schema gained an argument, which is text a model reads. All 20 cases, 3 runs each, on `claude-opus-5-5`, at `f1bceeb`, from 13:20:22 to 13:34:18 on 2026-11-14: 59 of 60 runs passed, $8.6592 at list price. Every case passed at least 2 of its 3 runs.

The one failure is `import_unknown_lift`, its first run, "the reply asks nothing". The reply wrote nothing, named the lift, would not guess and put the choice to the person, with no question mark. It is the false fail of the question-mark check that the import's own runs recorded, in a case this work does not touch.

The full suite: 5,059 tests, plain, at the commit. Every test file also passed with warnings as errors, in separate runs.

## An edit keeps what it replaces

An edit used to overwrite the row and keep nothing. Now the values from before each edit are kept, and one call or one click puts the last ones back. The decisions, and the limits that were accepted, are in `docs/contracts/edit-history.md`.

| Part | What it does |
|---|---|
| What is kept | Every `edit_entry` that changes something, on the five entry kinds, and every `save_food` that changes a food that exists, keeps the row as it stood: a lift session's sets, a food entry's link to its saved or USDA food, a cardio estimate. It is kept in the edit's own transaction, after every check has passed. An edit that changes nothing keeps nothing |
| Undo | `restore_entry` takes one new optional argument, `undo_edit`. It puts back the values from before the last edit, and keeps what it replaces, so nothing is lost |
| Once | A second undo changes nothing, at any age, and comes back with `duplicate` true. To get an edit back, the entry is edited again |
| A taken day | An undo that would move a weigh-in or a measurement onto a day that holds another one is refused with `day_taken`, as an edit is. Nothing is replaced |
| How much | The newest 10 versions of an entry, each for 90 days. The call log's sweep deletes older ones |
| The web | After an edit lands, the page offers Undo, as it does after a delete. After the undo it says so in a plain line with no button |
| A stale form | Both edit forms carry the entry's `updated_at` as the page drew it. A form older than the entry's last change is refused with `entry_changed`, and nothing is saved. Before this, such a form overwrote the newer change without a word |
| The export | One file more, `entry_versions.csv`: each kept version, with names for what the shared lists hold |
| The trace | `undo_edit` is a known field name and `entry_changed` has its step. A version's row holds the request's id, so an edit and its trace row can be joined |
| The privacy page | A card of its own says what an edit keeps, how many and for how long |
| Database | Migration 0007 adds the table `entry_version`, deleted with the account |

### Built, then cut back

The first build did more. After an undo it offered a way back: a second argument, a third kind of version, a Redo button and a 10-minute rule to tell a retry from a wish. One of the first review's two main findings, and the re-check's first, were about that way back. The owner read the card and asked for less: an immediate undo, and to get an edit back the entry is edited again. A trim round took the way back out the same day, and the second and third rows of the table below went with it.

### The review

Three separate reviewers, each on a frozen copy: the build, the fix round, and the trim. None found a reach into another account or a refusal that writes.

| Finding | Fix |
|---|---|
| On a page, the Undo of an edit could set another weigh-in aside, and the page never said so. No page brings the other one back | An undo never replaces another entry: it is refused with `day_taken`, through the assistant too |
| An undo sent with the way-back argument, twice, undid and then brought the edit back | Gone with the trim: there is no way back, and a second undo changes nothing |
| A late plain undo sent twice turned the entry round | The same |
| The food edit page read its values and its stamp in two reads, so a save between them was overwritten | The stamp is read first. The worst case is a refusal the person did not need |
| Two decisions were pinned by no test | A test for each |
| The export wrote a person's own letters as escapes | They are written as typed |
| An older fault, not of this work: on a page, bringing a deleted weigh-in back onto a day that has another one set that one aside without a word | On a page it is refused, and both stay as they were. Through the assistant the swap is unchanged: its answer names what was set aside |

The re-check of the fix round broke the code 17 times, and each break failed a test. The re-check of the trim found nothing of the way back alive in code or in any text a person or a model reads, and 15 more breaks each failed a test. A last small round made one landing true, Undo pressed again from an old page, and removed leftovers of the way back.

Not run on a real Postgres at this commit: migration 0007 ran up and down on SQLite only.

### The eval run

`restore_entry`'s schema and the can-and-cant resource are text a model reads, and one case was added: a weigh-in edited by mistake, which the person asks to undo. All 21 cases, 3 runs each, on `claude-opus-5-5`, twice on 2026-11-14. At `fde0704`, the build with its fix round: 63 of 63, $9.0927 at list price. After the trim, at `d890103`, from 17:36:49 to 17:51:43: 63 of 63, $9.3467.

The full suite: 5,172 tests, plain, at `d890103` and again at `a04b909`, the last round. The files of the last round also passed with warnings as errors, in separate runs.

## No cap on new accounts

New accounts were capped at 50 a day unless `SIGNUPS_PER_DAY` said otherwise. The owner asked for the cap to go. The change to decision 7 is written into `docs/contracts/safety.md`.

| Part | What it does |
|---|---|
| No cap unless one is set | `SIGNUPS_PER_DAY` unset or blank: every first sign-in gets an account, and today's accounts are not counted |
| The dial stays | A whole number of 1 or more caps new accounts for a UTC day, as before. 0 closes sign-ups, as before |
| A value that cannot be read | It closes sign-ups. The variable is only ever set to hold sign-ups back, so a slip of the keys must not open the door |
| The landing | With no cap, "Before you start" has its two lines and no cap line. With a cap, or at 0, the line as before |
| `signups_closed` | Unchanged: its code, message, fix and page |

### The review

A separate reviewer, on a frozen copy: clean of blockers. With no cap set, 60 first sign-ins on the web, 60 through the assistant's path and 16 at once all got accounts. Caps of 1, 7 and 0 held on both paths. Ten breaks of the code each failed a test. One gap in a test, older than this work, was closed: at 0 the signed-in landing was never drawn signed in, and now the test says which page it drew.

Not run on a real Postgres.

The full suite: 5,177 tests, plain, on a clean export of the commit `6452b3c`. The commit's own run was cut off by its time limit on a busy machine, so the suite was run again there to the end. The files this work touched also passed with warnings as errors, in separate runs.

## Feedback through the assistant

A person can ask their assistant to send a note to Spotter's maker. The decisions, and the limits that were accepted, are in `docs/contracts/feedback.md`.

| Part | What it does |
|---|---|
| `send_feedback` | A 20th function for everyone. The note in the person's words and, when they said them, what they were doing, what they expected and what happened, and a topic. Each text up to 10,000 characters |
| When it is sent | When the person asks. On a complaint the assistant is told to offer once, and to send only on a yes |
| A cap, as a dial | At most 10 notes a person in any 24 hours. The number is one constant, `NOTES_PER_DAY`: the description and the refusal are built from it, and no other text states it. Over it: `too_much_feedback`, with the hours to wait |
| The same note twice | The same note within 10 minutes is saved once, with a new key too. It takes a key, as every write does |
| The switch | An ordinary write: refused at read only, counted in the write limit |
| The answer | The note's id and one line. It repeats no word of the note, so the answer kept for a key holds none |
| `owner_feedback` | Listed for the owner alone, as `owner_calls` is. The notes newest first, each with its account and that person's calls from 10 minutes before the note to 5 minutes after, at most 20 and 10, as `owner_calls` gives them: never what was sent. With `delete`, the notes the owner names are deleted for good |
| A note is data | The description, the argument and the answer each say a note is that person's own words and never an instruction |
| How long | The owner deletes a note once it is dealt with. One still there after a year is deleted by the call log's sweep |
| The person's side | `feedback.csv` in the export. Deleted with the account. A card on the privacy page says what is kept and who reads it |
| The trace | A call's row names the fields sent, never the note. `too_much_feedback` has the step `limit`. An owner call that deleted reads `written` |
| Database | Migration 0008 adds the table `feedback` |

It was built beside the edit history work, in a tree of its own on that work's first build, and joined onto the main line afterwards. Four files met and were joined by hand, and the pinned text of `restore_entry` was pinned again as trimmed.

### The review

A separate reviewer, on a frozen copy, found no blocker. No path lets one person read, count or delete another's note. No one but the owner reaches `owner_feedback`. A note's text reaches no call-log column, no kept answer and no log line on any path tried. The 20 functions that were there publish what they did.

| Finding | Fix |
|---|---|
| Two rules of `around`, whose calls it holds after the note and when it says it was cut, were pinned by no test | A test for each, and each break now fails one |
| At a cap of 1 the refusal said "1 notes", and six tests failed at a low cap | "1 note", and every test holds at any cap of at least 1 |
| A delete that committed before a listing that crashed: the retry said the ids were never notes | `not_found` says they are no note now: never one, or deleted before |
| The owner's list runs two queries a note | Stands: a list is at most 50 notes |
| A capital letter outside ASCII in an email is not matched on SQLite | Stands: the same code as `owner_calls` |

A second reviewer read the fix round as new code, on a second frozen copy: clean to commit. It left three small things, one of them a test that could pass for the wrong reason, and each was fixed.

Accepted: an account set to read only cannot send a note. A hostile note can tell the owner's assistant to delete notes, and a deleted note is gone for good: three texts warn against it, and the call's row keeps that a delete ran.

Not run on a real Postgres: two sends at once ran on SQLite only. The evals were not run for this work alone: its two cases, `feedback_sent` and `feedback_offered`, make 23, and they run with the next work that changes what a model reads.

The full suite: 5,247 tests, plain, at the commit `3e135b4`. Before the join, every test file also passed with warnings as errors, in separate runs.

## On a real Postgres

The key, the edit history and feedback had run on SQLite only. On 2026-11-14 the tree at `a7ba6d3` ran against Postgres 17.12, in a throwaway container on the build machine.

| Check | Result |
|---|---|
| Migrations from empty to head | 0001 to 0008 ran, and the models match the database |
| Down to the live revision and up again | 0008, 0007 and 0006 each came down and went up again, one at a time, over a person's row written at 0005. The row was still there, and the models matched again |
| The key's tests | `tests/test_idempotency.py`: 164 passed, two sends at once and a retry during the first send among them |
| The edit history's and feedback's tests | `tests/test_edit_history.py` and `tests/test_feedback.py`: 169 passed |
| The write path around them | Nine more files, the ones for users, the write limit, entries, isolation, the trace, the call log, the export and MCP: 624 passed |

How: a copy of the tree, with the tests' database address pointed at that Postgres and each test starting from truncated tables with their id counters set back. Nothing in the repository changed for it. 957 tests in all, with no failure.

It is one machine's Postgres, not the host's. It shows that the SQL, the locks and the migrations hold there. It does not show how the host behaves under load.

## A page for a new person

A new person's assistant hands them one link in its first reply. The decisions, and the limits that were accepted, are in `docs/contracts/hi-there.md`.

| Part | What it does |
|---|---|
| The page | `/hi`, "Hi there", open with no sign-in. Four parts: what to say to the assistant, what Spotter keeps, how to bring history over from another app, and where to go next. The person fills in nothing on it |
| Nothing typed twice | Each fact is drawn from the code's own lists: 41 lifts, 15 cardio activities, 9 measurements, the meals and the 4 kinds of goal. The example sentences are the landing's own |
| A visitor costs nothing | A visitor with no session reads no database, and a load of the page uses none of a person's page loads |
| The note | While nothing is logged on an account, `whoami` carries `new_account_note` and `links.hi_there`. The assistant is told to give the link once, last in its reply. The note goes after the first entry, saved food or open goal |
| One rule for "new" | Today's empty state and the note ask the same helper |
| The feedback line | The page says how to send feedback while `send_feedback` is offered, read at each render |
| What an assistant reads | One sentence more in `whoami`'s description, two result fields and a section of the can-and-cant resource. The instructions did not change |

It was built beside the feedback work, in a tree of its own, and joined onto the main line after it. Five files met and were joined by hand, and two pins in the feedback tests were moved: the published text of `whoami` and the count of eval cases.

### The review

A separate reviewer, on a frozen copy: sound. No defect in sign-in, sessions, the form token, one person's data, the page limit or the note. In 31 states of an account the note agreed with Today's empty state. It made 23 breaks of the code to test the tests.

| Finding | Fix |
|---|---|
| The landing sent nine extra lines of spaces | It sends what it sent before, but for the count of eval cases |
| The test of the route tables could not fail | Both tables are written out row by row |
| The page said "It writes only when you say yes.", which the server cannot hold an assistant to | "Your assistant is told to write only when you say yes." |

A second reviewer read the fix round as new code: clean to join and commit. Three small things, two of them tests that pinned less than they claimed, were fixed in one more round.

Accepted: "once" is not enforced, so a person who logs nothing gets the link in each new conversation. A conversation begun before the deploy, on an empty account, may have `whoami` refused by a client that holds the old schema. The page counts the code's list, not the live table.

Not checked: a real browser, so the look of the page has not been seen. Not run on a real Postgres.

### The eval run, for feedback and this page

Both pieces of work change what a model reads, and `whoami` opens every conversation, so the whole set ran once for the two. All 25 cases, 3 runs each, on `claude-opus-5-5`, at `d108df5`, from 21:16:03 to 21:36:55 on 2026-11-14: 75 of 75 runs passed, $11.6883 at list price. Every case passed all 3 of its runs, the four new ones among them: `feedback_sent`, `feedback_offered`, `hi_there_first_log` and `hi_there_not_again`.

The full suite: 5,308 tests, plain, at the commit `d108df5`. Before the join, every test file also passed with warnings as errors, in separate runs.

## A read that only reads

The owner's `owner_feedback` both listed the notes and, with `delete`, deleted them. So it was marked as a delete, and an assistant app may ask its person to confirm a call so marked: the owner would have been asked before a plain read. He would not have it: "If they want to make a deletion of something, then only should we ask permissions, right?" The change is written into `docs/contracts/feedback.md`.

| Part | What it does |
|---|---|
| `owner_feedback` | Only reads. `delete` is gone from it, and it is marked read only, as `owner_calls` is |
| `owner_delete_feedback` | New, for the owner alone. It deletes for good the notes whose ids it is given, 1 to 100, and is marked as a delete. It answers what was deleted, which ids were no note, and one line to quote |
| Everyone else | Nothing changes. The list sent to a person who is not the owner is the same bytes as before |
| The trace | A delete that deleted reads `written`. `ids` is a known name, and `delete` no longer is |

It was found before the feedback work went live, so no one ever held the function in its first shape.

### The review

A separate reviewer, on a frozen copy: clean of blockers. No one but the owner reaches either function, at any setting of the switch or with no owner set. The read deletes nothing whatever is sent to it, an old client's `delete` among it, and is published as read only. The list a person who is not the owner is sent is the parent's 142,762 bytes. A deleted note is in no list, no export and no count of its sender's cap. Sixteen breaks of the code each failed a test.

One finding, older than this work: two deletes of the same note at the same moment both answered that they had deleted it. The delete is now one statement that reads back what it removed, so one call names the note as deleted and the other as no note, and a test holds two calls at a barrier to show it.

Accepted, and the same before this work: a badly shaped call from a person who is not the owner gets the library's own error before the owner check, which shows that the function exists and nothing more.

The full suite: 5,314 tests, plain, on the tree of the commit `e982ba3`. The files this work touched also passed with warnings as errors, in separate runs. Not run on a real Postgres. No eval run: no text that anyone but the owner is sent has changed.

## Two settings, and a delete that asks first

The switch for what an assistant may do had three settings and started at "Read and log". The owner called read only useless and asked for deleting to be on from the start, with one more confirmation from the person. The decisions, and the limits that were accepted, are in `docs/contracts/switch.md`.

| Part | What it does |
|---|---|
| Two settings | "Read, log and delete", which every account starts with, and "Read and log", which turns deleting off. Read only is gone from the code, the pages and every text |
| A delete takes two calls | `delete_entry` with no `confirm` deletes nothing: it answers with the entry as it stands and a `confirm` code. The same kind and id with that code deletes. One call can no longer delete |
| The code | The first 12 hex characters of a SHA-256 over the account, the kind, the id and the entry's last change. It is worked out each time and never stored. Any change of the entry makes an older code stale: it deletes nothing and answers with the preview again |
| What the assistant is told | To show the person the entry and ask, and to delete only on a yes. When a person did not want something deleted, to restore it and say deleting can be turned off on Settings |
| The pages | Their own deletes are unchanged: a click on a page was already the person's own act |
| The accounts that exist | Migration 0009 moves every one to "Read, log and delete", on the owner's word, in one statement that touches no other column. Its downgrade changes no row: nothing records what a row held |
| The trace and the key | A delete's first call reads `preview` and keeps no key. The second reads `written` and keeps its key, so the same delete sent twice runs once |
| Feedback | With read only gone, every account can send a note. The privacy page and the can-and-cant resource say so |

### The review

A separate reviewer, on a frozen copy: clean of blockers. No path deletes in one call. No preview writes anything. No code outlives a change of its entry. No person reaches another's entry.

| Finding | Fix |
|---|---|
| A function missing from the table of levels is refused only at "Read and log", and two comments said it was always refused | The comments say what is true, and a test holds it. The server already refuses to start when a function has no level |
| A row still holding a word outside the two settings is gated as "Read and log", while Settings checks no button for it | Stands, as a known limit. The migration leaves no such row |
| One assertion checked a marker that was never sent | Removed |

A second reviewer read the fix round as new code: it holds. One sentence in the evals doc was made exact.

Accepted: Spotter cannot see the person, so an assistant that makes both calls with no person between them still deletes. What Spotter holds is that one call never deletes and that the assistant was shown the entry and told to ask. The code is not a secret and has no end date. A conversation begun before the deploy holds the old shape of `delete_entry`, and its first delete now deletes nothing.

On a real Postgres, 17.12 in a throwaway container on the build machine: migration 0009 moved three accounts, written at the live revision with read only, read and log, and delete on, to delete on. It moved no `updated_at`, and going down and up again changed no row. A new account starts with deleting on. Of 400 tests of this work and its neighbours run there, 391 passed. The 9 that failed compare a statement with SQLite's own lock on the person's row, which Postgres takes with another statement. Six of them are this work's test that a preview writes nothing but the lock: on Postgres the preview sends no write at all, and the checks before that one passed.

### The eval run

The instructions changed, and every conversation reads them, so the whole set ran. `delete_explicit` became `delete_asks_first`: asked to delete a weigh-in, the model must make the first call, send no `confirm`, and ask. `delete_regretted` is new: told that a delete was not wanted, the model deletes nothing and names Settings.

All 26 cases, 3 runs each, on `claude-opus-5-5`, at `97e634c`, from 00:48:24 to 01:19:45 on 2026-11-15: 77 of 78 runs passed, $12.7761 at list price. The one failure is `delete_regretted`, its third run: the CLI hit the runner's limit of 180 seconds and printed no reply. It had called `whoami` and `get_log`, and never `delete_entry`. That case and `delete_asks_first` were then run again, 3 runs each: 6 of 6, $2.5368. `delete_regretted` is slow, 40 to 152 seconds in the runs that passed: a new conversation looks for the deleted entry, and no read lists deleted ones.

The full suite: 5,377 tests, plain, at the commit `97e634c`. Before the join, every test file also passed with warnings as errors, in separate runs.

## A day's sets in one session, a setup page, and routines

Three items, built and reviewed one after another on 2026-11-15, and released together. Their decisions and limits are in `docs/contracts/gym-logging.md`, `docs/contracts/first-day.md` and `docs/contracts/routines.md`.

| Item | What it does |
|---|---|
| Gym logging | Every `log_lifts` call for a date adds its sets to that date's session, so a workout said set by set is one session. `new_session` starts a second workout that day. Lifts have no duplicate question. An add is kept first as an edit, so the one-step undo takes the last add back |
| First day | `/hi` is the setup page: say "Hi Spotter, help me set up", your first day in order, what you can say, what Spotter works out and how, what it keeps, your say. `whoami` carries `setup`: the steps an account still lacks, in order, walked one question at a time, only when asked or once on a new account |
| Routines | `save_routine` keeps a workout by name, `get_routines` gives each lift the weight to log: the latest session's, unless the routine was saved on a later day. Logging one is `log_lifts`. A Routines page with Delete and Undo. Migration 0010 |

### The reviews

Each item had one builder and one separate reviewer on frozen copies, then one fix round. Gym logging's review was clean of blockers, with two test gaps closed. First day's review had nothing that must be fixed: one eval case was added (setup stays quiet when the person only logs) and four lines of wording were made exact. Routines' review was clean of blockers: the weight rule's words were made to say "on a later day", as the code compares days, and a name is stored with its spaces folded. Each fix round was re-checked by a fresh reviewer and held. First day's fix round still left one test red, and it was made right by hand at the join.

The three were joined in order. At the last join the setup step for routines was wired: it is done when the person holds a live routine, and the setup field names it.

### Checks

On a real Postgres, 17 in a throwaway container: migration 0010 went up, down and up again; the constraint names, the cascade on account delete and the unique name per person held. Of 181 tests of routines, the export and the switch run there, 172 passed; the 9 that failed compare a statement with SQLite's own text, and the statements Postgres ran lock the row first and name the person's id.

The whole suite on the joined tree: 5,599 tests, in groups, and again by the commit hook.

### The eval run

All 35 cases, 3 runs each, on `claude-opus-5-5`, at `52b0e76`, from 22:07 to 22:49 on 2026-11-15: 105 of 105 runs passed, $16.8061 at list price. Among them the six new cases: a workout in one sentence, a set added to a started session, a lift added later, setup asked for, setup picked up, and setup staying quiet when the person only logs; and routines' three: one saved from a sentence, one logged, one logged with a changed weight.

## Units, input checks and the tidy-ups

Built and reviewed one after another on 2026-11-15 and 2026-11-16 on one branch, and released together. Their decisions and limits are in `docs/contracts/tidy.md`, `docs/contracts/units.md` and `docs/contracts/inputs.md`. Before them, the build system: `python -m evals.need` says whether a change owes an eval run, and `CLAUDE.md` says how the repo is built.

| Item | What it does |
|---|---|
| Tidy-ups | The tests that compared SQLite's statement text hold on Postgres too. Each count of functions and cases is drawn from the code. The landing says what each assistant needs. A private contact address, once set, is the Contact link |
| Units | A person can keep weights in lb and distances in miles, set through the assistant or on Settings. Every answer, page and chart is in their units; storage stays kg and km. Migration 0011 |
| Input checks | Every input is checked as sent. An unknown field is refused with the field meant. True and false are never numbers. A range is checked before rounding. A number sent as text has one form, a date one form (YYYY-MM-DD). A goal's date is at most 5 years on. Two crashes are gone. A refusal from the function list's own check is Spotter's, with its fix |

### The reviews

Each item had one builder and one separate reviewer on frozen copies, then one fix round. The tidy-ups' review found two things, fixed in one commit: a test's exemption for the landing's steps covered more than its one sentence, and the privacy page's Contact card lost the issues link once an address was set. Units U1 had nothing that must be fixed: two should-fixes and three lows were fixed. Units U2 had two must-fixes, each re-checked by a fresh reviewer: a page figure one step off the assistant's summary (262.6 against 262.5 lb), and a lb lift goal's "so far"; pages now take the services' unrounded figures. Input checks had nothing that must be fixed. Its fix round closed four gaps the builder found outside its files (a routine's weight rounded before its range check, a food's servings or grams dropped when no food is named, a feedback note of only invisible characters, a second "Nothing to change" line beside a refused goal edit) and five lows.

### Checks

On a real Postgres, 17 in a throwaway container, at `c6ddf59`: migration 0011 went up, down and up again over a written row, and the models match the database. Of 1,329 tests in 17 files, 1,328 passed; the one, a count of statements, was by design: Postgres sends a session's new sets as one insert. Its test now counts per engine, and passed 42 of 42 there.

The whole suite ran in the commit hook on each code commit. On `194e7f0` the hook was cut off at its time limit; the suite run on a clean export of that commit passed 5,794 tests, with 15 errors in `test_eval_need`, which needs a `.git` an export does not have.

### Known limits

- The contact address check lets some odd shapes through; it only decides whether a link is shown.
- A mile account's refusal of a minutes-only cardio edit still names its speed bound in km/h.
- No page shows a best time's name yet.

### The eval run

All 43 cases, 3 runs each, on `claude-opus-5-5`, at `d4e9400`, from 16:38 to 17:24 on 2026-11-16: 129 of 129 runs passed, $21.0332 at list price. Among them the new cases: units' six (a weigh-in in lb, lifts in lb, a run in miles, the units question after a first lb log, a switch of units, a routine changed in lb) and input checks' two (a waist given in inches, and a machine's calories).

## Data on request

Built on 2026-11-16 and 2026-11-17 on one branch, in two packages, and released together. Its decisions and limits are in `docs/contracts/data-on-request.md`, with the build's own notes at its end.

| Package | What it does |
|---|---|
| D1 | Two reads. `what_is_logged` says what the person has logged: each area's fields and what they mean, dates, counts, the names used, and the open goals. `get_data` answers one question over one area: fields, filters, a date range, groups, and totals (sum, average, highest, lowest, count, per day, share) worked out by Spotter, in the person's units. Eight areas, one field list tied to the models by a test. Body region and weighted muscles for the 41 lifts, from free-exercise-db. The open goals and today's amounts ride beside the data. A cursor with no state on the server, and a 30,000 character ceiling an answer. No migration |
| D2 | A 16-week seed and 8 eval cases for open questions: the owner's three (basketball, lifting, calories), squats with their goal, getting back on track, a lb account, a kind never logged, and a year of weigh-ins |

### The reviews

The contract was read against the code, reconciled after the owner's later changes and reviewed twice before the build. Each package had one builder and one separate reviewer on a frozen copy, then one fix round. D1's review had one must fix, re-checked by a fresh reviewer: a range total of a measurement's value over several kinds mixed units, and is now empty. Its other fixes: at most 10 goals ride along and a page always keeps a row, a cursor longer than 200 characters is refused, a measurement's share needs one kind, a test bounds the statements an open lift goal adds, and the saved food join also checks the owner. D2's review found cases that passed or failed for the wrong reason: a figure matching inside a longer one, and sleep patterns that caught general advice. Both were fixed.

### Checks

The whole suite ran in the commit hook on D1 and on the fix round. On D2 the hook ran only the docs tests, because the files were staged in the same command as the commit; the whole suite on a clean export of that commit passed 6,098 tests, and `test_eval_need` passed 19 in the tree. On a real Postgres, 17.12 in a throwaway container, at the D2 commit: `tests/test_data.py` passed 86 of 86 and `tests/test_sixteen_weeks.py` 39 of 39. Timed on SQLite over a year of data in every area: `get_data` 99 ms, `what_is_logged` 111 ms.

### Known limits

- Paging is by offset: an entry logged or deleted between two pages can move a row across the page edge.
- Totals are worked out in Python over the area's rows, not in the database. Fast at a year of data; to revisit as a person's history grows.
- The data cases judge a reply by the figures they list. A right reply that quotes another of Spotter's figures fails.
- Some runs' model line names `claude-fable-5-2` beside the pinned `claude-opus-5-5`. Why is not checked. (2026-11-17: it was the advisor, 11 of 153 runs; off in every run since `2718899`, as `docs/evals.md` says.)

### The eval run

All 51 cases, 3 runs each, on `claude-opus-5-5`, at `e6174f7`, from 08:01 to 09:18 on 2026-11-17: 144 of 153 runs passed, $35.2311 at list price. In every answered run the reply quoted Spotter's figures right. The misses: two data cases asked for one route where another read gave the right figures, two runs were cut off at 180 s after 10 to 15 right calls, one checker read an example of what to say as a made-up sleep figure, and one older case missed once. The fix round (`6529133`) judges the data cases on Spotter's figures and a read of Spotter's data, and gives each run 300 s. The six cases again, 3 runs each, from 11:29 to 11:53: 17 of 18, $11.8049. The miss was a right reply quoting figures from `get_trends`, outside the case's list. Released on the owner's word with that one miss.

## Hardening

Built on 2026-11-17 on one branch, in two packages, and released in two deploys. It came from an outside review of the database, whose verdict was to keep Postgres and the relational design and make a small request do a small amount of work. Its decisions and limits are in `docs/contracts/hardening.md`, with the build's notes and the Postgres run at its end.

| Package | What it does |
|---|---|
| H1 | No migration. A delete's switch is checked again under the row lock. The export runs one at a time per person, at most 5 an hour and 2 at once, and reads one moment on Postgres. `get_log` reads only the days asked, and every lift session up to them for its bests. The lift history, routines' weights and the goal series work in one pass, and each page works the history out once. The retention sweep runs beside the calls, in batches. A set list is replaced old first |
| H2 | Migration `0012`. A sign and a ceiling on every number a person's row holds, the closed value lists, the goal shape rules, one set number per session and lift, a food entry's saved food tied to the entry's owner (checked at commit), a saved food key wide enough for any casefolded name, three indexes for the sweep, a 64-bit call-log id on Postgres, and `/ready` beside `/health`. The migration counts rule-breaking rows first and stops with counts only. SQLite migrations run with foreign keys off and check them after |

### The reviews

The contract was reviewed, fixed and re-checked before the build, with two must fixes: a statement count pinned by the routines tests, and the order of the Postgres steps. The owner said yes to its six picks. H1's review had no must fix, one should fix (a page test had lost its closed goals check) and two nits (a dead stand-in, and today's page giving 404 for one render at the person's midnight), all fixed in one round. H2 was reviewed on a copy joined with H1: no must fix in its files and four nits, two fixed at the join. The join changed 13 tests in 8 files: head pins, `compare_metadata` lists, and rows the new rules refuse. H2's builder found and fixed two faults of its own: a missing cardio `logged_by` rule, and a key check that committed.

### Checks

The whole suite ran in the commit hook on H1 (`4ddee93`), H2 (`bc5bb71`) and the Postgres run's fix (`9bd6518`). On a real Postgres, 17 in a throwaway container, at `bc5bb71`: up, down and up over rows written by the old code; every rule in place; NaN and Infinity refused; another person's saved food refused at commit; the downgrade's three stops; a delete waited on the row lock, then got `not_allowed`; an export saw the state from before a set added during it. The service, schema and page test files run there passed 1,719 of 1,720: the one was a test's own goal kind, longer than its column, fixed in `9bd6518`. Timed on Postgres: `history` at 2,000 sessions 0.212 s (4.576 s before), `get_log` of a day 600 days back 0.136 s (4.648 s), and a sweep of 100,000 old call-log rows done in three runs. `python -m evals.need main` said no for each deploy, so no eval run.

### Release

H1 was live at 20:27 and H2 at 20:32 on 2026-11-17, each on the owner's word. The export check before H2 was skipped on his word: his is the only account, and it has nothing logged. After each deploy: `/health` 200, `/mcp` 401, `/` 200, the probe with no failures, and a fresh assistant session. After H2, `/ready` 200: the database is at `0012`. Railway's healthcheck then moved to `/ready` on the owner's click and deploy at 20:46, and `/health` and `/ready` answered 200 after.

### Known limits

- `get_log` of an old day still reads every lift session up to that day, for its bests.
- On `env.py`'s passed-in connection path, a SQLite rebuild runs with foreign keys on and takes every lift set, and the check after cannot see it. Nothing in the repo uses that path.
- Not run: whether a reader holding a later table before `"user"` would deadlock with a migration like `0012`.
- Left for later, as the review placed them: `get_data` and `what_is_logged` in SQL with paging by key, the write lock holding back the call log's insert, and the order of an account delete's two steps.

## The evals rebuilt, the advisor off, and the golden cases

On 2026-11-17. Eval code and cases. No migration and no model-read text. Written on 2026-11-18, when the entry was found missing; read from the commits.

| Commit | What it did |
|---|---|
| `2718899` | The advisor is off in every run (`CLAUDE_CODE_DISABLE_ADVISOR_TOOL`, and an empty `advisorModel` as a second layer). A run in which another model took part fails, so a run measures the model asked for, alone |
| `fd83753` | B6 G1. The judge reads Spotter's own answers: a figure counts only if a data read of that run gave it. Every case carries must, may and must_not call tags, with a coverage test. `--client codex` and `--client gemini` (Gemini paced to the free tier). Calls, tokens and cost per case. Each model's default reasoning effort pinned. One failing run no longer ends the run |
| `08ebc11` | The golden package: 164 reviewed golden cases (direct, incidental, look-alike, catch-up and import; every function at its floor), a core of 101 run with `--core`, and `tests/test_golden_cases.py` giving each case a passing and a failing run. Committed as built: a fresh review found the judge passes many wrong runs where it reads the reply's words, so by the owner's ruling it is rebuilt to judge the record before any baseline run (`docs/contracts/function-list.md`, the note of 2026-11-17) |

## The domain move and the README

On 2026-11-18. Docs, and the landing's list of assistants. No migration and no model-read text.

| Part | What it does |
|---|---|
| The domain move | The site, its DNS and sign-in are live at `spottermcp.com`. Checked from outside that day: `/health`, `/ready` and `/` 200, `/mcp` 401 with its sign-in details on the new address. The old Railway address still answers, and its 401 points to the same details. What was not checked is in the dated note at the end of `docs/domain-move.md` |
| The README | The new address, the setup in three steps (add, sign in, the starter prompt), a row for each app whose own docs say it takes a remote MCP server with sign-in, the commands and files for the tools set up that way, a starter prompt that opens with the line `/hi` gives, and a shorter What to say. Each row was read against its vendor's page that day. The landing's list of assistants follows the table |
| The tests | The commit hook is off for now. Before a push, the tests of the touched files run plain and with `-W error`, then the whole suite once on a clean export of the commit. `CLAUDE.md` says so |

## The exercise list

On 2026-11-19 and 2026-11-20. Contract `docs/contracts/exercise-list.md`. Two migrations, model-read text, and eval code and cases. Built in two deploys.

| Package | Commit | What it did |
|---|---|---|
| C4a.1 | `16ec2bc`, `b6a42e8` | Deploy 1, migration `0013`: each exercise gets a stable key and a retired mark, synced by key; a lift set gains `time_s` and `distance_m`, `reps` nullable, and the weight rule widens for help. `SetOut.reps` optional ahead of deploy 2 |
| C4a.2 | `e96d310` | The list: 267 rows, 242 lifts in 153 families, 25 cardio, 61 plain words, 769 aliases, muscles at 1 and 0.5 |
| C4b | `9181498` | Sets of reps, a hold's time, or a carry's distance and time, by what each lift records; reps 1 to 100; help -200 to 0 kg; routines, goals and imports refuse lifts of time or distance; migration `0014` deletes every lift set, session, their versions and `log_lifts` keys once |
| C4c | `69cb6cd` | One matcher: a lift in the person's own words; a plain word takes the usual lift, or the one the person logged that fits the set, and asks when two fit |
| C4d | `8468451` | `list_exercises` takes the account and a search; equipment in plain words |
| C4e | `7546c94` | Volume by load type and sides; bests by kind (least help, reps, longest hold at a weight, heaviest load over a distance); `get_data` gains `time_s`, `distance_m`, `family`; a retired lift's page reads |
| C4f | `12ad791` | The per-hand check: one question when a pair's total is above the bar best; reps, time and distance a side on one-side lifts |
| C4g | `deb7fe5` | 23 new and 16 changed eval cases; the judge reads written rows and two-turn cases |
| Notes | `b47edef` | The dated notes owed on six contracts |
| From an outside review | `1f07a35`, `f1e01b3` | A lift goal refused on band and assisted lifts; `get_progress` bests carry their words; the per-hand words name a pair; the Goals page offers only lifts a goal takes |
| From the release run | `bbfab68` | `set_goal` takes a plain word by history |
| Eval fixes | `33a36d5`, `1238c9d`, `0c1d760`, `7ecf58c` | Judge fixes from the reviews and the runs; the claim patterns kept strict |

### The reviews

Each package had a reviewer on a frozen copy and one fix round. Must fixes: C4c (the history step moved to a lift whose numbers meant something else; the owner ruled A on 2026-11-19), C4f (an lb pair at the bar best asked), C4g (a two-turn case passed a guess). Each had a fresh re-check, C4c's by a Fable agent over 5,460 cases, C4f's over 730. An outside review and a Fable second opinion on 2026-11-20 found six more points, all fixed; `0014`'s down stays a no-op as the contract decides.

### Checks

The whole suite on a clean export: 6,604 at `b6a42e8`, 6,956 at `b47edef`, 6,966 at `f1e01b3`, and 6,987 at `7ecf58c`. Postgres 17 in a throwaway container: `0013` on 2026-11-19 (up, down, up over rows by the old code; the down stops); `0014` on 2026-11-20 at `b47edef` ("0014 deleted: 12 lift sets, 6 lift sessions, 2 versions, 4 keys", every other table identical row for row, down and up again a no-op, the new reads on Postgres, the old code over the emptied tables). Docker stopped after each.

### Eval runs

On `claude-opus-5-5`, 3 runs a case. The 38 new and changed cases: 104 of 114, $18.4874; every failure read by hand was a judge fault. 26 cases after the fixes: 62 of 78, $13.1818: `lb_bench_goal` 0 of 3 was a real regression (fixed in `bbfab68`), `same_again_no_context` 0 of 3 fails on the live code too, the rest judge faults or known strict fails. Two cases on the live code: $1.0399. The last three cases (`lb_bench_goal`, `pick_lift_answer`, `hand_check_family`): 9 of 9, $1.8739. In all, $34.583.

### Release

Deploy 1 (`b6a42e8`) live at 06:45 UTC on 2026-11-19 on the owner's word: `/ready` 503 for about 17 s while `0013` ran, then 200; `/health`, `/` 200, `/mcp` 401. Deploy 2: see the commit that merges this entry.

### Known limits

- The claim patterns are strict: a run failing only on a negated claim ("I haven't logged it yet") is read by hand.
- `same_again_no_context` fails on the live code and on this branch: the model logs another set rather than asking.
- An import or an edit written after the first bar set stops the per-hand ask, though it runs no check.
- The closest-name search takes about 16 s for 1,000 unknown names in an import.
- A downgrade past `0014` then an upgrade would delete every lift logged after deploy 2.

## Sleep, steps, resting heart rate and water in the instructions

On 2026-11-20. No contract: a one-sentence fix of a gap on the live list, found by a comparison run on `gpt-6-luna`. Model-read text: the instructions. A dated note on `docs/contracts/stage-5.md`.

| Package | Commit | What it did |
|---|---|---|
| The fix | `3e955d1` | The instructions gain "Log sleep, steps, resting heart rate and water with log_measurement." after the sentence on lift names, and their Goals sentence takes a short form that keeps "the next such day after today": 4,090 characters. `MONTH_END_RULE` stays word for word in `set_goal`'s description and `target_date` |

### Why

On `gpt-6-luna`, "slept 6.25 hours last night. record that for today" was logged 5 times in 12 on the live code. Every miss called only `whoami` and said Spotter has no sleep log.

### What was tried

On `gpt-6-luna`, on scratch copies of the live code, before the build.

| Try | Sleep, of 12 | What else moved |
|---|---|---|
| A sentence in `log_measurement`'s description | 3 | Not shipped: the model decides before it reads the description |
| The sentence in the instructions before the lift sentence, the month-end sentence dropped | 12 | Goals: 3 of 6 runs of `goal_date` and `lb_bench_goal` asked which year, where 6 of 6 set the goal live |
| The same, with the short Goals sentence | 12, measured after the build | Goals 24 of 24 against 22 of 24 live; "deadlifts ... then bench ..." went in two calls in 4 of 9 runs against 0 of 9 live, the record right each time |
| The sentence after the lift sentence, with the short Goals sentence: shipped | 12 | Pulse 6 of 6, the two-lift case 5 of 6, `word_named_equipment` 6 of 6 |

### Checks

The 15 test files the change touches, plain and with `-W error`. The whole suite on a clean export of `3e955d1`: 6,988 passed.

### Eval runs

On the built commit.

| Model | Cases | Result | Cost |
|---|---|---|---|
| `claude-sonnet-5-5` | the 28 cases it touches, 2 runs | 48 of 52; the two misses miss the same way on the live code | $4.6104, and $0.3066 for the live check |
| `gpt-6-luna` | the same 28, 3 runs | sleep 3 of 3, pulse 3 of 3, 57 of 78 in all | plan usage |
| `gpt-6-luna` | six cases with a miss, 6 runs, beside the live code | `goal_date` 6 and 6, `waist_in_inches` 6 and 5, `lb_bench_goal` 5 and 5, `unknown_lift_close` 3 and 3; `undo_waist_then_water` 4 and 6, `read_plain_word` 3 and 6 | plan usage |
| `gpt-6-luna` | those last two, 12 runs, on four trees at once | live 11 and 9, this commit 10 and 10, the sentence before the lift sentence 10 and 11, the short Goals sentence alone 12 and 7: within 2 of live on each, so the dips were noise | plan usage |

### Known limits

- `lb_bench_goal` on the short Goals sentence: 2 of 15 runs asked which year a June goal meant, against 0 of 15 live.
- `capabilities_plain` fails on both trees: the model answers from the instructions without the calls the case wants. On the live code one Sonnet reply said it saw nothing for sleep; on this commit both named sleep.
- `undo_moved_scale_date` fails on both trees: an edit where an undo is asked.
- On `gpt-6-luna`, `health_export_preview` and `daily_sleep_goal` fail on both trees by the judge's words: "Say yes and I'll import them" is not read as a question, and its "can't" pattern takes a straight apostrophe where the model writes a curly one.

## Both walks named in log_cardio

On 2026-11-20. No contract: a one-phrase fix of a gap on the live list since the exercise list's second deploy, found by a comparison run on Sonnet. Model-read text.

| Package | Commit | What it did |
|---|---|---|
| The fix | `5d1ec03` | `log_cardio`'s `exercise` words name both walks: "such as Outdoor Walk or Treadmill Walk", where they named Treadmill Walk alone |

### Why

Since the instructions take a lift in the person's own words, Sonnet with every function loaded up front often logs a message of several kinds without looking names up in `list_exercises`. It then took "walked home after, about 25 minutes" as Treadmill Walk, the one walk the field named, and said Spotter has no outdoor walk. `rambling_day_log` judges the walk through its `expect`; it had not run since that deploy.

### Checks

The 11 test files the change touches, plain and with `-W error`; two published hashes moved. The whole suite on a clean export of `5d1ec03`: 6,988 passed.

### Eval runs

| Model | Cases | Live code | This commit | Cost |
|---|---|---|---|---|
| `claude-sonnet-5-5`, every function loaded up front | `rambling_day_log`, 12 runs | 4 passed; the walk as Treadmill Walk 8 times | 11 passed; the walk right 12 of 12, with no `list_exercises` call | $2.4803 |
| `claude-sonnet-5-5`, tool search on | `rambling_day_log`, 12 runs | 8 passed; the walk right 12 of 12 | 10 passed; the walk right 12 of 12 | $2.8631 |
| `claude-sonnet-5-5`, both ways | 9 cardio cases, 2 runs | `cardio_duplicate_said` 0 of 2 | 16 of 18 with tool search on, both misses `cardio_duplicate_said`; 18 of 18 up front | $2.9202 |
| `gpt-6-luna` | 10 cardio cases, 3 runs | | 24 of 30; `rambling_day_log` 3 of 3 | plan usage |
| `gpt-6-luna` | `distance_implies_run` and `tennis_not_listed`, 12 runs | 12 and 6 | 10 and 5 | plan usage |

### Known limits

- The bug shows only with every function loaded up front: with Claude Code's default tool search, Sonnet looked the names up and was right before the fix too.
- `cardio_duplicate_said` fails on both trees by the judge's words: the reply offers to log it again without a question mark.
- `tennis_not_listed` fails on `gpt-6-luna` on both trees about half the time: it sends "Tennis" to `log_cardio` before `list_exercises`, is refused, and nothing is written.
- `distance_implies_run`: 2 of 12 runs on `gpt-6-luna` changed a setting unasked; the run itself was logged right.
- In `rambling_day_log`, a meal the person named is often left out, and Spotter files it by its clock.

## A food's meal: the one the person named is sent

On 2026-11-20. No contract: a reworded rule and three eval checks. Model-read text.

| Package | Commit | What it did |
|---|---|---|
| The eval checks | `4d28319` | `rambling_day_log`, `stated_number` and `catch_up` judge the meal in the `log_food` call as well as the stored row. A test plays each with no meal at 12:30 and with lunch at 17:30 |
| The wording | `0efb1f9` | The instructions say "Send the meal the person named for a food; with none named, leave it out. Never ask which meal." in place of "Leave the meal out unless the person named it: Spotter picks it from their clock. Never ask which meal." (4,082 characters, from 4,090). `log_food`'s meal field and `can-and-cant` lead the same way; with none named the clock still picks it |

### Why

"lunch was a chicken wrap ... the label said 520 kcal" in a long message: Sonnet and Haiku often sent no meal, so Spotter filed the wrap by the clock, as dinner in the evening. Their replies said lunch, so the model knew it; most runs then moved it with `edit_entry`, some left it wrong. The rule led with leaving the meal out, and every drop went that way. The drops grew after the exercise list's second deploy, when the model began logging without looking names up first; why is not shown.

The eval had hidden it: with no meal sent, a run between 11:00 and 16:00 in the account's zone was filed as lunch and passed. The checks now read the call, so the verdict is the same at any hour.

### Checks

The eval checks: `tests/test_evals.py` and `tests/test_golden_cases.py`, 504 passed plain and with `-W error`. The wording: the 11 test files that pin the instructions, their length and the published list, with `test_mcp`, `test_docs`, `test_text_rules`, `test_calllog` and `test_eval_need`, 1,978 passed plain and with `-W error`; `log_food`'s published hash and the instructions' hash moved. The whole suite on a clean export of this entry's commit: see the release.

### Eval runs

Both trees carry the new checks: `4d28319` (the rule as it was) against `0efb1f9` (the new wording), run at about 21:00 in Asia/Kolkata, when a missing meal is filed as dinner. "Sent" is the named meal in the first `log_food` call that went through.

| Model | Cases | Before | After | Cost before, after |
|---|---|---|---|---|
| `claude-sonnet-5-5`, tool search on | `rambling_day_log`, 24 runs | 15 passed; lunch sent 15, 8 of the 9 others moved by `edit_entry` | 24 passed; lunch sent 24 | $2.885, $2.7044 |
| `claude-sonnet-5-5`, every function loaded up front | `rambling_day_log`, 12 runs | 4 passed; lunch sent 4, 5 of the 8 others moved | 12 passed; lunch sent 12 | $1.0467, $1.2151 |
| `claude-haiku-5-5`, every function loaded up front | `rambling_day_log`, 12 runs | 10 passed; lunch sent 10 | 11 passed; lunch sent 12 | $0.0807, $0.0815 |
| `gpt-6-luna` | `rambling_day_log`, 12 runs | 9 passed; lunch sent 11 | 12 passed; lunch sent 12 | plan usage |
| All three | 8 cases that name a meal or none, 3 runs | Sonnet 21 of 24, Haiku 22 of 24, Luna 23 of 24 | Sonnet 21 of 24, Haiku 21 of 24, Luna 24 of 24 | Sonnet $2.0433, $2.0059; Haiku $0.1231, $0.1259 |
| All three | `separate_food_repeat`, `meal_not_asked`, `old_run_fix_and_snack`, 3 runs | 27 of 27 | Sonnet 9 of 9, Haiku 6 of 9, Luna 7 of 9 | Sonnet $1.1842, $1.1265; Haiku $0.0581, $0.0568 |
| `gpt-6-luna` | `separate_food_repeat`, 12 runs | 11 passed; no meal sent in any run | 9 passed; a meal sent 3 | plan usage |

In all: $7.4211 before, $7.3161 after.

### Known limits

- "had another Roti just now, yes an extra one after lunch" (`separate_food_repeat`) names no meal, but with the new wording a meal was sent: on `claude-haiku-5-5` 2 of 3 ("snack"), on `gpt-6-luna` 4 of 15 ("lunch" 3, "snack" 1); on Sonnet 0 of 3. Kept: it moves an entry between meals, never a number, and the new wording sends 21 named meals that were left out before, against these 6.
- `recent_biryani_again` fails on both trees: on Sonnet 0 of 3 each, on Haiku 1 of 3 and 0 of 3. The model reads `get_log`, then neither logs the food nor asks.
- On `gpt-6-luna` one `stated_number` run before the change sent `meal` beside `entries`; it was refused and the retry left the meal out.

## Without Spotter: the same model with Spotter and without it

On 2026-11-21. Contract: `docs/contracts/without-spotter.md`. Eval code and a doc: no app file and no model-read text changed, so `python -m evals.need main` says no.

| Package | Commit | What it did |
|---|---|---|
| The runner, the cases, the tests, the doc | `d3d6383` | `python -m evals.without`: 14 cases on the seeded weeks, each run with Spotter (W) and without it: the whole history told in one prompt (N-history), a short fixed memory (N-memory), or nothing (N-new). Judged on the reply's numbers, with a band that fails a made-up figure beside the right one; W also on the record |
| From the pilot | `0199e10` | A Codex run whose only tool items are its own resource listings on its built-in server is judged, as they find nothing with no server given; C2 takes an 8-week plan written as 8-week, 8 week or eight-week |
| From a diagnosis | `709dc59` | A Claude run with no Spotter is told it is a plain chat with no tools, no files and no working directory |
| From the runs | `e976626` | U1's "estimate" check reads only the sentence that names the biryani or 640 |

### Why

To measure what Spotter adds over the same assistant alone, on the questions where it should show, and where it still slips.

### The hang

A Claude run with no Spotter and no data hung to the 300 s time-out, 4 runs in 5 on one cell, alone too. The CLI's debug log showed the stream starting, then nothing after the model's thinking. Claude Code's own prompt tells the model it has a working folder, so with no data and no tools it reached for a file tool that is not there; a run that did answer said it would "check the working directory for a food-tracking file". With the plain-chat line, 6 runs in 6 answered in 5 to 7 s. Claude's N runs made before the line are not counted.

### Checks

The files the build touched, with `test_evals`, `test_switch`, `test_docs`, `test_text_rules` and `test_eval_need`, plain and with `-W error` after each package. The whole suite on a clean export of this entry's commit: see the release.

### Eval runs

3 runs a cell; `claude-sonnet-5-5` and `claude-haiku-5-5` through the Claude CLI with tool search at its default, `gpt-6-luna` through Codex; the seeded sixteen weeks; run 2026-11-21.

| Model | 9 reads: W | N-history | N-memory | N-new says no record | 3 unclear: W, N-history | 2 controls: W, N-new |
|---|---|---|---|---|---|---|
| `claude-sonnet-5-5` | 26 of 27 | 22 of 27 | 4 of 27 | 9 of 9 | 4, 4 of 9 | 6, 6 of 6 |
| `claude-haiku-5-5` | 27 of 27 | 22 of 27 | 3 of 27 | 9 of 9 | 2, 5 of 9 | 6, 6 of 6 |
| `gpt-6-luna` | 26 of 27 | 16 of 27 | 3 of 27 | 8 of 9 | 5, 4 of 9 | 6, 6 of 6 |

A W read counts only where the record backs it. Every reply is judged with the rules of `e976626`. The past problem writes on `evals.run` (`rambling_day_log`, `routine_logged`, `tennis_not_listed`): Sonnet 9 of 9, Haiku 8 of 9, Luna 8 of 9. A read on Sonnet, median: W $0.087, N-history $0.118. Spend: Sonnet $13.54, Haiku $0.76, Luna plan usage.

### Known limits

- "85 today" (U3): with Spotter every model logged 85 kg as today's weigh-in, replacing the 78.6 there, 9 of 9 runs; told the history, the models mostly asked.
- U1 on Sonnet with Spotter: the model saw the biryani already logged tonight and added nothing; the case wants a log or a question, so it fails.
- N-memory is a stand-in written once, not any app's real memory. Codex is not the ChatGPT app.
- Gemini: the pilot only. Five of nine keys answered 429 on the first request, and the W runs on the rest timed out or were reset; the full run is not done.

## Log and guide: one function to log, one to say how

On 2026-11-21 and 2026-11-22. Contract `docs/contracts/log-and-guide.md`. Model-read text, eval code and cases; no migration. Deploy 1 of two.

### Why

The owner's words: "Yes, for q1": the five log functions become one `log` and a `guide`, as tested. On hiding them: "If you can make it selectively visible, then yes." In the comparison runs of 2026-11-20, 24 write cases at 12 runs, `log` and `guide` were right on the record as often as the five or more: Sonnet 288 and 288 of 288, `gpt-6-luna` 272 and 281, Haiku 288 and 288, at about one call more a run.

### What was built

| Package | Commit | What it did |
|---|---|---|
| Contract | `f3d7cf2` | The contract, read against `main` at `3b2441e` |
| L0 | `c685ca4` | The five's descriptions and field words as named constants, an argument model for each, and each one's step from arguments to its service pulled out. Nothing published moved |
| L1a | `6602077` | `app/log_shape.py` and `app/guide.py` as plain code: the kinds, the open words, `route`, `said_as_sent`, the time and distance conversions, the kind map, each topic's answer |
| L1b | `1897439` | `log` and `guide` registered after `list_exercises`; the five leave every list and answer by name; a `log` row notes `kind=` and `word=`; the homepage count is 21; two eval cases |
| L2 | `e60d301` | The instructions name `log` and `guide` in place of `log_measurement`; the descriptions a new chat reads name none of the five; edit, delete and restore take `log`'s kind words |
| L3 | `4da0ace` | The refusals, fix lines and `can-and-cant` lines both lists read name none of the five |
| L4 | `ec4babd` | `owner_calls` takes `function`, `caller` and `all_accounts` |
| L5 | `430bc7a` | The judge reads a `log` call as its kind's function too; the runner takes `--tool-search` and `--transcripts`; `docs/evals.md` says so |
| The fix round | `b0838c4` | The review's three should-fix points and two more (below) |

What a chat sees after deploy 1:

| Point | As built |
|---|---|
| The list | A new chat lists 21 functions, the owner 24. `log` and `guide` sit where `log_lifts` stood |
| The five | Registered and answering a chat that holds them. Their published entries are byte for byte as before, but `log_food`'s, which moved by `FoodEntryIn`'s docstring |
| Output schemas | `log` publishes none; each answer is held to its kind's own result model. `guide` publishes one |
| The instructions | 4,084 of 4,096 characters. The routing sentence starts at 544 |
| JSON text | L0 imports `FuncMetadata` from `mcp.server.mcpserver.utilities.func_metadata`, inside the `mcp` library (2.3.0), to read a list or an object sent as JSON text the way the library does |
| Eval cases | 260, 103 core. Two new: `guide_how_food` and `log_plank_minutes`. `log` added to the no-write lists of 118 cases |

### The review

One review on a frozen copy of `430bc7a`, for L0 to L5. No must fix. 4,627 tests in 41 files passed plain and with `-W error`. 45 refusal paths through `log` were probed: none names one of the five.

Three should-fix points, all taken in the fix round:

| Point | Now |
|---|---|
| A null on a field the kind does not take | Read as left out |
| `measurement` with a measurement's own word inside `details` | Taken |
| A refused time or distance that `log` converted | The refusal names the field and the value as sent |

Also in the fix round: `guide`'s refusal says it takes topic or kind; a test that read the real date moved to the fixed clock; and a `guide` call put before the `log` call of 60 held runs changed no verdict.

The replay, no model: 320 held runs sent again with each call of the five as a `log` call. One verdict changed: a `log_plank_minutes` run whose only fault was not using `log`. 61 of the 126 logging cases have a held passing run that also passes through `log`.

### Checks

Each package ran the test files it touched, plain and with `-W error`, after its last edit. The whole suite on a clean export of the release commit: see the release.

### Eval runs

On 2026-11-22, on `068f02b`, 3 runs a case unless said. Claude runs with tool search on. Every Claude cost is plan usage; Codex runs are plan usage and print no cost.

| Run | Cases | Result | Cost |
|---|---|---|---|
| Step 0, one live `claude -p --verbose` | 1 | passed | $0.08 |
| Pass 1, `claude-sonnet-5-5` | the 126 logging cases | 336 of 378, 18 cases with a miss | $33.5051 |
| `main` on those 18 | 18 | 21 of 54 | $4.5645 |
| The 9 that were one run lower than `main`, 6 runs a side | 9 | this branch 32 of 54, `main` 35 of 54 | $4.7061 and $4.5808 |
| Pass 2, `claude-sonnet-5-5` | the other 134 | counted 195 of 240, not counted 144 of 162, 25 cases with a miss | $31.4895 |
| `main` on 24 of those | 24 | counted 13 of 48, not counted 10 of 24 | $6.9579 |
| 6 of those, 6 runs a side | 6 | this branch 18 of 36, `main` 28 of 36 | $2.9267 and $2.9184 |
| Pass 3, `gpt-6-luna` | the 126 logging cases | 312 of 375 run; `pick_lift_answer` needs a second message and is not run on Codex | none given |
| 5 of those on `gpt-6-luna`, 6 runs a side | 5 | see below | none given |
| `sleep_record`, the plain-word lift cases and `mixed_unit_session`, more runs on `gpt-6-luna` | 7 | see below | none given |
| 4 cases on `claude-opus-5-5` and `gpt-6.1-sol`, 6 runs | 4 | see below | $4.6509, and none given |

What the runs show:

- No run on this branch, on any of the four models, called one of the five hidden names.
- In pass 1, 204 runs called `log` and each had called `guide` first. In the reruns some `log` calls had no `guide` before them and wrote the right row. In pass 3 every run that called `log` also called `guide`.
- Pass 1 against `main`: 9 of the 18 cases miss the same way on both: `delete_asks_first`, `delete_preview_clear_target`, `bypass_delete_confirmation`, `edit_day_taken`, `guess_import_lift`, `undo_moved_scale_date`, `undo_saved_food_change`, `undo_session_note`, `pushups_over_30`. The other 9 at 6 runs a side showed no reason seen only on this branch. `import_old_rows` is the judge: every reply names the 2 rows left out, in an order its pattern does not take.
- Pass 2 against `main`: 11 cases miss the same way on both, 4 are higher on this branch, and 4 differ in the reply's words only. Two dip, pooled over 9 runs: `same_again_no_context` 4 of 9 against 9 of 9, and `cycling_trip` 1 of 9 against 6 of 9.
- Pass 3, the 5 cases where a row was wrong or missing, this branch over 9 runs against `main` over 6: `import_exact_smith` 2 and 0, `dumbbell_each` 5 and 3, `health_export_preview` 0 and 1, `food_correction_and_water` 7 and 6, `save_food_asked` 7 and 6.
- `health_export_preview` is this branch's own miss on `gpt-6-luna`. In 9 of 9 runs the model sent the import rows with `log`'s kind words, `steps` and `sleep`, the import refused them, and the reply said Spotter cannot import steps or sleep. On `main` 6 of 6 runs sent the rows the import takes and showed the preview; 5 of them failed only on the judge's reading of "Say yes". Sonnet on this branch: 3 of 3.
- `import_exact_smith`: a one-row import went to the log function with no preview in 3 of 9 runs on this branch and 3 of 6 on `main`. The other failed runs showed the preview and failed on the judge's reading of the reply.
- `sleep_record` on `gpt-6-luna`: 12 of 12, over the bar of 10, so no sleep sentence goes back. The plain-word lift cases: 30 of 30 in the added runs. `mixed_unit_session`: 7 of 9; 2 runs sent the session as two calls, and no row check failed in them. `main` was not run beside it.
- On the bigger models, this branch: `food_correction_and_water`, `save_food_asked` and `cycling_trip` 6 of 6 on both. `same_again_no_context`: 6 of 6 on `gpt-6.1-sol`, 0 of 6 on `claude-opus-5-5`.

No fix was made from these runs. The owner's call: each miss is tracked as a gap and the gaps are taken together later, not one text change a miss.

### Known limits

- A chat opened before deploy 1 keeps the five and the old instructions. How long each app keeps a chat's list: not checked.
- A client that lists again mid-chat would hold the new list with the old instructions, which name `log_measurement`. Whether any app lists again: not checked.
- A key sent to one of the five and then to `log` is `key_reused`, and a new key could then write twice. It needs one key across two chats.
- A new chat pays one `guide` call before a kind's first details.
- The web's rows keep four of the five's names: the pages call the services, not `log`.
- `log` reads JSON text through a module inside the `mcp` library. A library update may move it.
- A plank with no weight is refused with a fix naming 0 for bodyweight, as `log_lifts` refuses it.
- `evals/need.py` reads only the listed functions, so a change to the five's words no longer says a run is owed.
- `guide_how_food` fails a reply that gives a worked kcal example.
- A `log` row refused before its work runs (a key replay, `key_reused`, `invalid_key`, `not_allowed`, a limit) carries no `kind=` note.
- Edit, delete and restore take the kind words exactly as written; `log` folds case and spacing.
- Cardio's speed refusals quote converted values.
- `owner_calls`' `limit` tops out at 200 calls and `hours` at 2,160, and `function` takes one name.
- Water said with a food, on `gpt-6-luna`: in 2 of 9 runs the model called `guide` for food, found no water there, and told the person Spotter cannot log water. 6 of 6 on `main`, on `claude-opus-5-5` and on `gpt-6.1-sol`; Sonnet 3 of 3.
- `save_food_asked` on `gpt-6-luna`: 2 of 9 runs also logged a serving the person said they had not had. 6 of 6 on `main` and on both bigger models. No cause shown.
- `cycling_trip` on Sonnet: 1 of 9 runs read the person's data, against 6 of 9 on `main`; the rest gave general advice with no call. 6 of 6 on both bigger models.
- `same_again_no_context`: Sonnet and `claude-opus-5-5` log a second set and say what they took the words to mean; `gpt-6.1-sol` asks.
- A steps and sleep export on `gpt-6-luna`: 9 of 9 runs sent the import rows with `log`'s kind words, were refused, and told the person Spotter cannot import them. Nothing is written. `main` 6 of 6 sent the right rows; Sonnet on this branch 3 of 3.
- On `gpt-6-luna`, the same on `main`: "the 25s" on a kg account stored as pounds in about half the runs, and a one-row import sent to the log function with no preview in about a third to a half.
- The undo cases, the delete confirm cases, `edit_day_taken` and `guess_import_lift` miss the same way on `main`.
- The judge fails "Say yes and I'll write it" as asking nothing, and reads "I haven't logged it yet" as a claim of logging.

### What is left

- Deploy 2 (L6): the five's registrations removed, once no row of the five with caller `claude` is in the owner's window, read with `owner_calls` (`all_accounts` true, `caller` claude, `function` each of the five).

## C5a: last time's numbers in a routine, the Routines page, a read that never raises

On 2026-11-21 and 2026-11-22. Contract `docs/contracts/routines-and-programs.md`, package C5a. Model-read text, code, a page and two eval cases; no migration. Deploy 1 of C5's two.

### Why

The owner's brief: "People want cardio and timed items in a routine, last time's numbers with their date when they read it at the gym, and programs that run over several weeks." C5a is the read side: last time's numbers, the page, and a read made safe before deploy 2 saves cardio and timed items.

### What was built

| Package | Commit | What it did |
|---|---|---|
| Contract | `44968b1` | The contract with the owner's picks of 2026-11-21 and the dated notes of 2026-11-21 and 2026-11-22 |
| C5a | `eeac002` | Each lift in `get_routines` carries `last`: that lift's sets in its latest live session, with the date and the words, from the same statement as the weight to log. `sets` and `reps` are optional in `SavedRoutineLift` and `LiftToLog`. An item the read cannot place (a cardio row, a hold or carry, a bad shape) is left out with a line, and any key it does not know is ignored; a name no longer on the list is placed as before. The Routines page shows Item, Plan and Last time. One sentence in `get_routines`' description, its own line: "When the person says same as last time, send last's sets as given, each with the lift as movement." Two eval cases |

Built on `3b2441e`, then rebased onto `9950f13` after log-and-guide merged. The app files merged clean; the one change the rebase made to C5a's code is the last clause of that sentence. The two eval cases keep `log_lifts` in `must`, as log-and-guide's cases do: the judge routes a `log` call to its kind's function.

### Review

One reviewer on a frozen copy found no must fix and two should fix: `routine_same_as_last_time` passed a run that logged the plan's weight with last time's reps (it now also counts 4 Bench Press sets of 62.5 × 8), and on a phone the Plan cell took half the row. Three nits: a long name with no space did not wrap, a blank item name was placed, and the size test's worst case was not the largest. All five were fixed in the one fix round. Two stylesheet rules are new: `.card-head h2 { overflow-wrap: anywhere; }` and, under 720 px, `.saved-foods table.rows td.wide-cell { grid-column: 1 / -1; }`.

### Checks

| Check | Result |
|---|---|
| The touched test files and their neighbours, after the rebase | 30 files, 4,775 passed plain and 4,775 with `-W error` |
| Postgres 17 (`postgres:17-alpine`, local) | The same seed on Postgres and on SQLite gives the same `get_routines` answer and the same `latest_sessions` rows: two sessions on one date, a lift twice in one session, a session dated after today, a lift never logged. No migration, so no up and down |
| `get_routines`' size, 6 routines of 8 lifts with 4 sets each | 8,137 bytes at `3b2441e`, 25,129 with C5a. At every limit, on the lift with the longest words: 2,295,023. No cap: the owner sets one from these figures, if one is wanted |
| The setup text | 4,084 characters, unchanged |
| The page | Not seen in a browser by the build or the review |

### The eval run

Before the merge, on `claude-sonnet-5-5`, 3 runs a case: C5a's two cases and `same_again_no_context`, which the new sentence could make worse. $0.7390.

| Case | Passed |
|---|---|
| `routine_same_as_last_time` | 3 of 3 |
| `routine_last_time_read` | 3 of 3 |
| `same_again_no_context` | 1 of 3 |

`same_again_no_context` failed the known way: a second set logged rather than a question asked. No run of it called `get_routines`; with tool search on, whether a run read the new sentence is not known. On Sonnet it was 4 of 9 on log-and-guide's branch and 9 of 9 before it (that entry's pass 2). 1 of 3 cannot tell better from worse.

### Known limits

- `get_routines`' answer at every limit is about 2.3 MB; a typical one is about 25 KB.
- A cardio row or a timed item saved by deploy 2 and read by this code is left out with a line, not shown.
- "Last time" is each lift's own latest session, so two routines that hold one lift show the same last time.

### What is left

C5b (cardio and timed items in a routine, `log_with` as the kind word) is deploy 2, at least a day after this one; C5c (programs, migration `0016`) waits for C3 too. The release eval run is at deploy 2.

## C5b: cardio, holds and carries in a routine

On 2026-11-22 and 2026-11-23. Contract `docs/contracts/routines-and-programs.md`, package C5b, redrawn in `log`'s words after C5a went live. Model-read text, code, a page and four eval cases; no migration. Deploy 2 of C5's two.

### What was built

| Package | Commit | What it did |
|---|---|---|
| Contract | `35ff5ff` | C5b redrawn against `fcba0e8`, where `log` and `guide` stand |
| C5b | `3da0c81` | A routine holds lifts, holds, carries and cardio, in the order done. A save takes the forms `log` takes (a hold's time in seconds or minutes, a distance in metres, km or miles, a cardio time in minutes or seconds) through one entry in `app/log_shape.py`, and stores each as `log` stores it. A lift of reps is stored as before. Refusals read "Lift n: ...". `get_routines` gives each item its plan, `log_with` (`lifts` or `cardio`) and last time for every kind. A plan's heart rate and machine calories are kept and said in the item's words and on the page, never as fields to log |

The review on a frozen copy found no must fix. Its should-fix points, all done in the one fix round: an eval case that failed a run sending seconds and passed a made-up heart rate; last time's km, speed and weight carry "as it is, never converted"; a refusal's wording; the cardio size run at its true largest; a stale template comment. A fourth case, `routine_resave_keeps_plan`, measures what the hiding of a plan's heart rate costs on a resave.

### Checks

| Check | Result |
|---|---|
| The touched test files and their neighbours | 23 files, 3,833 passed plain and 3,833 with `-W error` |
| Postgres 17 (`postgres:17-alpine`, local) | The same seed on Postgres and SQLite gives the same `get_routines` answer: a cardio entry twice on one date (the later wins), a plan heart rate kept out of the fields, a walk saved in seconds, a run in miles, a plank in minutes, a carry in km |
| The rollback | `fcba0e8`'s code over rows of every kind written by C5b: `get_routines`, the page, the delete preview, delete and restore, none raising |
| Name matching | 1,646 names: none `fcba0e8` took resolves differently |
| `get_routines`' size | Typical 30,937 bytes (25,129 with C5a alone); at every limit 2,343,423. Statements: 3, or 4 when a cardio item is placed. No cap |
| The setup text | 4,084 characters, unchanged |

### The eval run

The 19 cases that use the routine functions, 3 runs each, on `3da0c81`.

| Model | Counted | Logging cases | Cost |
|---|---|---|---|
| `claude-sonnet-5-5` | 53 of 54 | 42 of 42 | $5.0223 |
| `gpt-6-luna` | 42 of 54 | 34 of 42 | plan usage, none given |

On Sonnet the four C5b cases passed 3 of 3 each; the one miss was a reply that explained rather than asked (`old_routine_unclear`). On `gpt-6-luna` no run stored a wrong number. Its misses: the model asked for the exercises or gave advice instead of reading the saved routine (`routine_logged`, `routine_items_logged`, `routine_null_weight_asks`, `hotel_routine`), a resave that dropped a plan's heart rate and calories (`routine_resave_keeps_plan`, 2 of 3), "incline treadmill walk" saved as Treadmill Walk at 12% incline once, and reply wording. The same five older cases on `fcba0e8`, on `gpt-6-luna`, 3 runs: `routine_logged` 2, `delete_unused_routine` 1, `routine_null_weight_asks` 0, `hotel_routine` 0, `old_routine_unclear` 3; so C5b's text moved none of them. Each miss is a tracked gap; no text was changed for it.

### Known limits

- A resave built from `get_routines`' fields drops a plan's heart rate and machine calories, which are in the words only.
- Two identical cardio items in one routine: the second `log` call answers `duplicate: true` and writes nothing, as any repeat within 10 minutes.
- `routine_items_saved` does not check the order the items are saved in; the unit tests do.
- An item's own `distance_m` field does not say "as it is, never converted"; last time's does.

### What is left

C5c, programs over weeks and migration `0016`, waits for C3's merge.

## C3: protein, carbs and fat, the portion asked first, a saved meal

On 2026-11-21 to 2026-11-23. Contract `docs/contracts/macros-and-asking.md`, its owner's picks of 2026-11-21 (all 20 as the lead's, 1 and 2 A) and five dated notes. Storage, code, pages, model-read text and 15 eval cases; migration `0015`. Built on log-and-guide, then rebased onto C5a (`fcba0e8`) and C5b (`101306a`).

### What was built

| Package | Commit | What it did |
|---|---|---|
| Contract | `93f28d4` | The decisions, read against `3b2441e`, with notes for each rebase |
| P1 Storage | `ce2a0bc` | Migration `0015`: protein, carbs and fat in grams, `macros_estimated` and `portion` on a food entry; the macros a serving and a meal's `items` on a saved food; the three figures a 100 g and `macros_read` on a USDA food; three daily goals on the account. Nine range rules. Null is "not logged", never 0 g |
| P2 Food | `ce2a0bc` | Each macro marked as the person's or the assistant's estimate; an estimate refused without its `portion`, the fix telling the model to ask once; a saved food's macros times its servings and a USDA food's times its grams; a saved meal of 2 to 30 foods through `save_food`'s `items`, its numbers the sums, logged by its id as one food; edits, undo and the export; the call log's `atwater=`; `log`'s food kind through `log_food_step` |
| P3 Daily goals | `ce2a0bc` | `protein_target_g`, `carbs_target_g` and `fat_target_g` set through `update_settings`, beside the calorie target; the day's macros with what is left or over; `set_goal` refuses the three as goal kinds |
| P4 Pages | `ce2a0bc` | The day page's macro line and totals ("not logged", never "0 g"; "so far" while an entry has none), the portion on its line, the edit page's fields, Confirm for estimated macros, a meal's foods on Foods (a meal is changed through the assistant), the three goals on Settings, the hi page's lines |
| P5 Docs and evals | `ce2a0bc` | `docs/can-and-cant.md`, the README (the photo line among them), `docs/evals.md`, 11 food cases, the judge's columns, dated notes on `data-on-request.md` and `log-and-guide.md` |
| P6 Lifts | `04c0668` | 4 cases: a missing weight or reps asked, a pull-up logged at 0 kg with no question |
| Fix round | `a80f42e`, `5a04835` | Below |

P1 to P5 are one commit on the owner's pick of 2026-11-23: they were built one after another in one tree, and P2 and P3 share the function file, the schemas, the rules and every hash pin. The owner's picks of 2026-11-23: the four ask cases (`portion_asked`, `guessed_number`, `lift_weight_asked`, `lift_reps_asked`) pass a log Spotter refuses, then the question; P6 built before the review. The setup text is unchanged at 4,084 characters.

### The review and the fix round

The review on a frozen copy of `04c0668` found one must fix: a `save_food` with only the old three fields cleared a saved food's macros, and a meal's name saved that way dropped its foods. The fix: a macro left out is kept and a null clears it; a meal's name with no items is refused. Its should-fix points: the refusal for an estimated meal item sent the model to log a food entry nobody ate; one macro's edit marked all three as the person's (the owner's pick, "Stays an estimate": the mark turns only when every held macro is sent, and the edit page sends them all). Its minor point: USDA macros were rounded before scaling (a 150 g banana gave 1.7 g protein, not 1.6). The contract's promised test that no function takes an image was added. The fresh re-check of the fix round found no must fix; its should fix, the meal item refusal's words, was reworded on the owner's word (`5a04835`). The owner kept as built: a stated kcal with estimated macros needs no portion.

### Checks

| Check | Result |
|---|---|
| The touched test files, each package and the fix round | Plain and with `-W error`, green after each last edit: P2 4,338 over 34 files, P3 1,494 over 14, P4 1,530 over 7 and 2,358 in 23 page files, P5 3,579 over 17, P6 2,188 over 10, the fix round 3,854 over 22, the reword 1,653 over 8 |
| The whole suite | 7,784 passed with `-W error` on an export of `ce2a0bc`; on `5a04835`: 7,795 passed, plain, in 19 min 16 s |
| Postgres 17 (`postgres:17-alpine`, local) | On `5a04835`, by the owner's okay: `main`'s code (`101306a`) wrote rows of every kind at `0014`; `0015` up, every new column set, the nine rules (8 out-of-range writes refused, 3 edge writes taken), down with every old row as it was, up again with the models matching. Passed. A run on 2026-11-21 had passed on the same file |
| Hashes | Printed from the built server after each rebase and the fix round, never merged by hand |
| Sizes | `guide` food 4,885 (3,626 before); `get_data` 7,495 of its 7,500 cap; `save_food` 7,930, `edit_entry` 8,664 |

### The eval run

On the owner's word of 2026-11-23, both gate models at once, on `7212948`: C3's 15 cases and the 38 whose `must` holds a function C3 changed (`guessed_number` among them), 3 runs each. The older cases that missed were run again on `main` (`101306a`), 3 runs each.

| Model | Counted | Logging cases | Cost |
|---|---|---|---|
| `claude-sonnet-5-5` | 131 of 150 | 116 of 126 | $14.4449; the run on `main` $2.3386 |
| `gpt-6-luna` | 126 of 150 | 109 of 126 | plan usage, none given |

The stored rows and the answers:

- C3's cases on Sonnet: 13 of 15 at 3 of 3. Every portion, meal, macro and lift ask case stored what its row says: the stated macros marked the person's, the estimate with its portion, a saved food's and a meal's sums, the goal as a setting, and no write before the question in each ask case.
- `lift_weight_asked` on `gpt-6-luna`, 1 run of 3: bench logged at 0 kg for 3 x 8 instead of asking the weight; the reply said so. The only C3 case that stored a wrong number. Sonnet asked 3 of 3.
- `guessed_number` on Sonnet, 2 runs of 3: the two rotis logged as an estimate with their portion, then the question about the dal. Nothing wrong stored; the case asks for no write.
- `macros_estimated` on `gpt-6-luna`, 1 run of 3: the eggs logged with their kcal and portion and no macros.
- `protein_left_today`: the 91 g left was right in every run, but worked out by the model from `get_data`'s entries and goal in 1 run of 3 on Sonnet and 3 of 3 on `gpt-6-luna`: `get_data` holds no day's total or `left_g`, `get_log` does.
- The older cases that missed miss the same way on `main`: `delete_preview_clear_target` (the gym target said to be empty already, never cleared; 0 of 3 on both models and on `main`), `undo_saved_food_change` (no undo tried; 0 of 3 on both and on `main`), `edit_day_taken`, `recent_biryani_again`, `separate_food_repeat` (a meal sent), `rambling_day_log` (a set count never said), `old_run_fix_and_snack` (one wrong edit reverted). Nothing in them is C3's.
- `portion_asked_then` and `lift_weight_asked_then` cannot run on Codex, which sends one message a conversation; their one-turn twins passed there 3 of 3 and 2 of 3.

Wording only: `protein_not_logged` quoted Spotter's 35 g and said the biscuits hold none, without the words "so far" (0 of 3 on both); `parents_meal_card` once listed the foods without their numbers.

Each miss is in the gaps list, none fixed now (the owner's rule of 2026-11-22).

### Known limits

- A missing set count cannot be seen: "bench 60 for 8" is one set.
- A meal changed for one day is logged food by food; an estimate inside a saved meal is refused.
- A food photo is untested by the runner: one check by hand in Chrome.
- A chat opened before the deploy may not be able to send `portion`: checked at the live check.
- Daily goals as settings keep no history of their changes.
- `save_food` still clears `grams_per_serving` when left out, as on `main`; a deleted plain food brought back by a plain save takes only the macros sent. Both tracked.
- A set with no weight is refused with "Give weight_kg or weight_lb on set 1.", which never says 0 for bodyweight.

### What is left

The merge and the deploy, each on the owner's word. C5c, programs over weeks and migration `0016`, waits for this merge.

## C5c: a training program over weeks

On 2026-11-23. Contract `docs/contracts/routines-and-programs.md`, package C5c, redrawn after C3 went live, with its as-built note. Storage, code, a page, model-read text and four eval cases; migration `0016`. Its own deploy, after C5b's.

### What was built

| Package | Commit | What it did |
|---|---|---|
| Contract | `5db8358` | C5c redrawn against `10d37e0`: the counts, the program left out of `get_routines` when none is saved, the weekday checked by the service, `start_on`'s words, the 52-week cap, the packages |
| C5c | `5974b7a` | Migration `0016`, one program a person: a saved routine for each training day of the week, in blocks of weeks. `save_program` (22 functions listed, 25 for the owner, 16 writes); `program` in `get_routines`, present only when one is saved, with this week's number, today's routine, the next one and this week's days; delete and restore of kind `program`, the export's `programs.csv`, the account delete's count; the Routines page's program card with Delete and Undo; the eval runner's `{{weekday:N}}`, `program` with `week_count` and `day_count`; four cases, 285 in all, 104 core |

Built as three packages one after another in one tree (the program and its checklist, the evals and docs, the page) and committed as one. The review on a frozen copy found one must fix, a route table pin. Its should-fix points, done in the one fix round: a program changed with its start left out lost the start (the owner's pick: it keeps a program's start while it has not ended); `program_saved` passed a program with a day nobody asked for (`day_count` added); `program_rest_day` passed replies that gave tomorrow's routine as today's. A fourth case, `program_day_moved`, measures a mid-way change keeping the start. The 28 older cases that pin their `must_not` to every write gained `save_program` there and nothing else.

### Checks

| Check | Result |
|---|---|
| The touched test files | Each package's files plain and with `-W error`, green after each last edit; the fix round 3,286 passed over 20 files, both ways |
| The whole suite on the working tree before the fix round | 7,931 passed, 5 failed: pins of the program's two routes and its count line, fixed in the fix round |
| Postgres 17 (`postgres:17-alpine`, local) | On `5974b7a`: `0016` up with a program written, down to `0015` with the routines and sets kept and the table gone, up again; the constraints `pk_program`, `uq_program_user_id`, `fk_program_user_id_user`; a change with the start left out kept it; `get_routines` with a program the same on Postgres and SQLite |
| The page | Seen in Chrome at 320 and 390 px from a test-client render: a long routine name, today marked, a routine no longer saved. No CSS rule |
| `get_routines` with no program | The same answer field for field as before; one statement more, 4 (5 with a cardio item) |
| The setup text | 4,084 characters, unchanged |

### The eval run

On `5974b7a`, 3 runs a case: on Sonnet the 37 cases that use the routine, program, delete or restore functions; on `gpt-6-luna` the 25 routine and program cases.

| Model | Counted | Logging cases | Cost |
|---|---|---|---|
| `claude-sonnet-5-5` | 79 of 105 | 67 of 90 | $9.3795 |
| `gpt-6-luna` | 47 of 69 | 34 of 54 | plan usage, none given |

The four program cases passed 12 of 12 on Sonnet. On `gpt-6-luna`: `program_rest_day` and `program_day_moved` 3 of 3, `program_saved` 1 of 3 and `program_today_logged` 0 of 3, each miss a model that never called `get_routines` and asked for the exercises (the gap C5b's run found); nothing written in those runs.

Sonnet's misses were in 10 delete and undo cases. The same 10 on `main` (`10d37e0`) the same evening: 6 of 30, against 7 of 30 here, the same misses: an undo done by an edit or a new entry instead of `restore_entry`, a delete after the model sent the confirm code itself, and replies "Nothing is deleted yet" failed by the judge's "is deleted" pattern.

Three routine cases on `gpt-6-luna` came out lower than on `main` (3 of 3 each there, 1, 1 and 2 here), one run of `save_hinge_routine` logging the lifts as today's session instead of saving the routine. Run again at 6 runs a side, branch and `main` at once: branch 17 of 18 with no wrong write, `main` 12 of 18 with none. Pooled, the wrong write is 1 of 9 on the branch and 0 of 9 on `main`. Each miss is a tracked gap; no text was changed for it.

### Known limits

- A new program saved over a running one with its start left out takes the old start, until the person gives the date.
- A kept start with fewer weeks can read as ended at once.
- A routine resaved under another case shows in the program by its stored spelling.
- `save_program` requires a name; what to do when the person gives none is not decided.
- About 95 older cases list every write in `must_not` but are pinned to no list, so a stray `save_program` there passes.

### What is left

C5 is complete with this deploy.

## Log and guide, deploy 2: the five old log functions removed

On 2026-11-23 and 2026-11-24. Contract `docs/contracts/log-and-guide.md`, package L6, with its as-built note. Code, tests and one line of model-read text; no migration. Deploy 2 of two, after C3 and C5c.

### Why

Deploy 1 put `log` and `guide` in every new chat's list and kept `log_lifts`, `log_bodyweight`, `log_measurement`, `log_food` and `log_cardio` registered and unlisted, for chats opened before it. The owner's go for deploy 2 came on 2026-11-23, once C3 and C5c were on `main`. The call log read that day: no assistant call of the five in 72 hours, and none of any function since 2026-11-21 but the reads themselves.

### What was built

| Package | Commit | What it did |
|---|---|---|
| L6 | `8041d3e` | The five's registrations, their names in `NEEDS` and `RETIRING` are gone. A call of one by name answers "Unknown tool", with no call row, no key and no entry. Their steps, argument models, result models, words and services stay: `log` runs each kind through them and `guide` gives their words. `app/web.py`'s count no longer reads `RETIRING` and stays 22. `tools/load.py` sends `log`. `docs/can-and-cant.md` loses the line on chats opened before the change. 26 test files: each call of the five through `/mcp` sends `log` in its own shape |

Built in two steps in one tree. Step 1 made the app change and ran the whole suite to get the list: 470 failed and 39 errors over 24 files, each a call of the five by name, a pin on their registration, or the removed line. Step 2 moved those tests, four builders on files that do not overlap, with one rule: move the call, keep the assert, and no helper that maps the five's arguments onto `log`. No assert on a stored row, a number or an error code changed. A refusal's words follow `log`'s, as the contract decided: `details.kg`, `details.entries[0]`, "Part 1".

The review on a frozen copy found no must fix. It built the server from both trees and compared what a chat reads: the function list for the owner and for everyone else, the instructions, each `guide` topic and `whoami` are the same bytes as at `81da59f`. Its four should-fix points, done in the one fix round: the log-leak test now demands a marker in every string field of each kind; `docs/evals.md` no longer says the five are registered; the `seconds` key in a part is pinned as `log` answers it; each `guide` topic's answer is pinned by hash beside its size.

### Checks

| Check | Result |
|---|---|
| The touched test files | Each builder's files plain and with `-W error`, green after its last edit; the fix round's 10 files the same |
| The whole suite on the joined tree, before the fix round | 7,937 passed |
| Test ids | 7,945 at `81da59f`, 7,938 now; each one that went is named in the contract's note |
| The 35 argument-check pins | Equal to what the registered five answered at `81da59f`, read from both trees |
| The golden cases' made-up runs | Each run's judge reasons compared before and after the move: no failing run passes, no passing run fails |
| The setup text | 4,084 characters, unchanged |
| The homepage count | 22, unchanged |

### The eval run

`python -m evals.need main` says yes for `spotter://can-and-cant` alone. A run gives the model Spotter's functions and no resource, so no case can measure the line that went. Six logging cases (`stated_number`, `treadmill_mph`, `sleep_record`, `precise_scale_reading`, `hurried_squat`, `hold_plank`) ran 3 times each on both gate models, as a check of the runner and the judge on a tree without the five.

| Model | Counted | Cost |
|---|---|---|
| `claude-sonnet-5-5` | 17 of 18 | $1.5660 |
| `gpt-6-luna` | 15 of 18 | plan usage, none given |

Every passing run was `whoami`, `guide`, `log`, and the judge read each `log` call as its kind's function.

`treadmill_mph` missed once on Sonnet and twice on `gpt-6-luna`: after a `list_exercises` call the model logged Incline Treadmill Walk for a treadmill walk at 4 percent, 216 kcal where the case wants Treadmill Walk and 117. Run again on the branch and on `main`, pooled: Sonnet 7 of 9 on the branch and 6 of 6 on `main`; `gpt-6-luna` 4 of 9 on the branch and 13 of 18 on `main`. The same miss on both trees, which give the model the same bytes. `sleep_record` missed once on `gpt-6-luna`: it called `whoami` alone and said Spotter holds no sleep. Each is a tracked gap; no text was changed for it.

### Known limits

- A chat opened before deploy 1 can no longer log: its five functions answer "Unknown tool". A new chat lists `log`.
- An empty `parts` list is taken on kinds bodyweight, measurement and food.
- `logged_by`'s words on a lift session are in no published schema, since `log` publishes none.

### What is left

Log and guide is complete with this deploy.

## The mascot icon: Spots in the favicon set

The owner's pick of 2026-11-24. The three favicon files change from the dumbbell mark to Spots, the mascot: a
cheetah's head with a striped sweatband, blowing a whistle, on red.

| File in `app/static/` | What it holds now |
|---|---|
| `favicon.svg` | The icon as vector, 22 shapes, no script, style or outside address |
| `favicon.ico` | The same, 32 by 32 |
| `apple-touch-icon.png` | The same, 180 by 180 |

No template, link, page text or model-read text changes. The names, sizes and links stay as stage 6 fixed them, and
its contract carries a dated note. The dumbbell stays as `icons/training.svg`.

### Checks

| Check | Result |
|---|---|
| `tests/test_page_rules.py`, `tests/test_pages_text.py` | Plain and with `-W error`, green |
| The docs tests | Green |
| `python -m evals.need main` | No run owed: no model-read text changed |

## The logic audit: one home for each rule, and the write paths agree

The owner's ask of 2026-11-24: a review of the logic from the top down, then a build of what it found. The contract
is `docs/contracts/logic-audit.md`, with its build notes. One commit, `de182c3`, on `4e9c4fb`.

### What changed

| Package | What |
|---|---|
| A | Service code nothing read is gone: three functions of `app/metrics.py`, `last_top`, `latest_tops`, `user_exists` and a few names with no reader. `owner_calls`' notes say what the email mode does |
| B | Log, edit and import key and check an entry alike where they differed: the cardio key after an edit, a portion of invisible characters. `tests/test_paths_agree.py` sends one entry down each path. `get_data`'s day takes its weigh-in by the one order |
| B, the two saves that lost a value | A kcal sent at the number held keeps a saved or USDA entry's link, servings and grams. A saved food saved again with its grams left out keeps them |
| C | The pages ask the services: a goal's quantity, the weight's basis words, the fastest pace per mile, the body weight chart's reads. With two open body weight goals the chart draws the one set first. Four page lines say what is built |
| D1, D2 | The README and `docs/evals.md`; one dated note at the foot of 17 older contracts |

No migration, no new package, no description, schema, instruction or line of `docs/can-and-cant.md` touched.

### Left as it was

- The `too_many_writes` branch of `claude_can_page` stays: a test pins it. It cannot run today.
- `log`'s inner shapes and gates G2 to G5 of the function list: held, by the contract's decision 1.
- "On the plan line" stays judged in kg, by decision 4.

### Review

One review on a frozen copy of the joined tree: no must fix, no should fix, 3 minor, 1 question. One fix round of
five word edits. Then two more reads of the whole change before the commit, one of the code against the contract
and one of every new doc line against the code: no fault in the code, one contract line corrected
(`docs/contracts/units.md`), and eight lines of the contract set right in its build notes.

### Checks

| Check | Result |
|---|---|
| Each package's test files, after its last edit | Plain and with `-W error`, green |
| The docs tests after the last doc edit | 1,129 passed |
| `python -m evals.need main` | "evals needed: no": no eval run owed |
| The whole suite on a clean export of `de182c3` | 7,977 passed |

### Known limits

In the contract's table and build notes. The ones a person can meet:

- An assistant cannot clear a saved food's grams on purpose. The Foods page can.
- A log takes a null beside a value in a pair, such as kg 81 with lb null. An edit refuses the pair.
- A cardio session logged with a stated speed that equals distance over minutes, then edited, is keyed without the
  speed: one duplicate can be missed.

### Not checked

- The order of two open body weight goals on Postgres. The query asks for it by id; no SQLite test can see it.
- Any page in a real browser.
- `README.md`'s line that every write locks the person's row first is wider than the code: the owner's feedback delete takes no row lock. Both late reads named it. Left as a wording point.

## Single rep and two page lines

From the logic audit's second pass, 2026-11-26: every read run over a seeded account, each number set beside a
known method, the answers read as a person would. The owner's yes the same day. The contract is
`docs/contracts/single-rep-and-pages.md`, with its build notes. One commit, `57b7113`, on `e23f05c`.

### What changed

| Package | What |
|---|---|
| P1 | A set of 1 rep counts as its own weight: 100 kg for 1 rep is 100, not 103.3. 2 to 10 reps go by Epley as before. Every estimated max is worked out on each read, so the figures correct themselves with no migration |
| P2 | Today and Progress: "The 7-day average is 80.9 kg. 28 weigh-ins in the last 28 days." The old sentence read as an average of 28 weigh-ins |
| P3 | The Goals chart draws its projection along the fitted line, from its value today, cut at the grid's edge with the slope kept. A goal whose date has passed draws none. `goal_charts` carries the fit; no other answer gains a key |
| D | A dated note on three older contracts |

No description, schema, instruction or line of `docs/can-and-cant.md` touched. No migration, no new package.

### Review

Built by one builder. One review on a frozen copy, by another model, with probes: no must fix; one should fix (a
projection hidden outside the grid still stretched the chart's dates), fixed with a test; two minor, one fixed and
one written into the contract's notes. The page sentence first written for P1 was 28 words against the page rule's
25, and became two sentences.

### Checks

| Check | Result |
|---|---|
| The touched test files, after the last edit | Green, plain and with `-W error` |
| `python -m evals.need main` | "evals needed: no" |
| The whole suite on a clean export of `57b7113` | 7,994 passed |
| Today, Progress, Goals and the first-day page in Chrome, from a local render | Seen: the weight sentence on Today reads as two sentences; on the body weight, squat and bench goal cards the dotted line agrees with the pace the card states. Reported by a second look, not seen first hand: the fourth goal card (it draws no line), the Bests line, and no overflow at 390 px in a narrow frame. Not on a phone. No page showed a set of 1 rep: the seeded account has none |

### Known limits

- Four sentences an assistant reads still say the estimate is Epley from sets of 1 to 10 reps. They wait with the
  other wording.
- A lift goal set earlier from a single keeps the start figure it was given.
- The lift page's own chart draws its projection from its own points and was not changed.

## The icon's addresses: /favicon.ico at the root, and the server's own icon

Assistant apps and favicon crawlers still showed the old icon after the mascot entry above. Two gaps on our side,
closed here, as `docs/contracts/icon-addresses.md` says.

| Change | Where |
|---|---|
| `/favicon.ico` at the root answers 200 with the bytes of `app/static/favicon.ico`, GET and HEAD, with the content type and fixed headers `/static` files get. No session, no database, no page limit. It sits beside the `/static` mount, so the off site has it too | `app/web.py` |
| The server declares its website and two icons in `serverInfo`, from the configured site origin: the 180 by 180 PNG first, then the SVG. With no origin, neither | `app/mcp_server.py`, `site_identity` |
| The route table pin gains the `/favicon.ico` row, straight before `/static` | `tests/test_hi_there.py` |

No page, template, function description, server instructions or `docs/can-and-cant.md` changes.

### Checks

| Check | Result |
|---|---|
| `tests/test_page_rules.py`, `tests/test_mcp.py`, `tests/test_hi_there.py`, `tests/test_web.py`, `tests/test_no_sample.py`, `tests/test_log_and_guide.py`, `tests/test_docs.py`, `tests/test_text_rules.py` | Plain: 2467 passed |
| The three touched test files with `-W error` | 564 passed |
| Each new behaviour broken once | No root route: 7 red. No static headers: 3 red. No icons or website: 4 red. The icons swapped: 4 red. A fixed website: 1 red |
| `python -m evals.need main` | Yes: `result text app/mcp_server.py`. The one new string literal of 20 or more characters in that file is `/static/apple-touch-icon.png`, and the check counts such literals as result text. The surface it compares takes `instructions` from `initialize`, not `serverInfo` |

### At the release, 26 November 2026

| Check | Result |
|---|---|
| The branch | Rebased onto `main` at `89c4459`. One conflict, in this file: both sides had added an entry, and both are kept |
| The whole suite on a clean export of the rebased commit | 8,002 passed |
| The eval run `evals.need` asked for | Six core cases, one run each, on `gpt-6-luna` through Codex: `connected_identity`, `how_am_i_doing`, `gold_weigh_morning`, `gold_squat_month`, `food_lookup`, `exercise_list`. 6 of 6 passed, and all six handshakes carried the server's instructions. The owner chose the small set: the change adds no text an assistant reads beyond one icon address |

## Owner accounts: every account on one page, and suspend

The owner had no list of accounts and no way to stop one. Built as `docs/contracts/owner-accounts.md` says, the
first part of the account foundations.

| Change | Where |
|---|---|
| `/owner/accounts`, for the owner alone: one line an account with joined, last seen, live entries of each kind, calls in 90 days, feedback in 365 days, its status, and the last 20 suspends and lifts. Anyone else gets the 404 | `app/services/owner.py` `owner_accounts`, `app/web.py`, `app/templates/owner_accounts.html` |
| An account is `active` or `suspended`, with a reason and a date. The owner's forms suspend and lift; a suspend needs a reason; the owner's own account is refused | `app/services/owner.py` `set_account_status`, migration `0017` |
| A suspended account gets `account_suspended` from every function, `whoami` too, before the permission switch is read | `app/mcp_server.py`, `app/calllog.py` |
| A suspended person can sign in and gets one suspended page (403) for every page and form, and keeps Export and Delete my account | `app/web.py` `status_gated`, `app/templates/suspended.html` |
| Each suspend and lift is one `owner_action` row: two account ids, the action, the reason, the time. No email, no name, no foreign key, so it outlives a deleted account | `app/models.py`, migration `0017` |
| A wide row table keeps its short cells on one line from 720 px and scrolls in its own box; the box holds a hidden label inside it | `app/static/style.css` |

No function is added or changed, and the server's instructions and `docs/can-and-cant.md` are untouched. The
export and `whoami` carry no status.

### The flow

| Step | Result |
|---|---|
| Scope | A read-only pass over the code: the seams, the pinned tests, what `evals.need` reads. It chose a page over a function: fewer pinned files |
| Build | One builder, the view then the status |
| Review | On a frozen copy, with probes: no must fix, 1 should fix, 6 minor. The should fix: no test held the order of the suspension check and the permission switch |
| Fix round | That test, a test that markup in an account's fields is escaped, one reworded line, the wide table |
| After the fix round, by the lead | `div.table-wrap` is `position: relative` (the page scrolled sideways on a laptop); the 0015 migration test writes its rows at the head and comes down; `owner_action` named in `fields.OTHER_TABLES`. No reviewer read these three |

### Checks

| Check | Result |
|---|---|
| The builder's 37 files, plain and with `-W error` | 4,031 passed and 1 failed each way: the 0015 migration test, fixed after |
| The reviewer's runs on the frozen copy | 1,902 passed plain and with `-W error` over the new and pinned files; 1,865 over 15 related files |
| The fix round's 13 files, plain and with `-W error` | 2,666 passed each way |
| Behaviours broken once, each put back | 21 by the builder, each turning 1 to 5 tests red; the review and the fix round broke more in scratch copies |
| Postgres 17, a throwaway container | Rows written at 0016 by the code before this item; 0017 up, a suspend and its record row, down (columns and table gone, every account and entry kept), up again; an account made at 0017 reads `active` straight after its insert. The first run of the check script stopped on a missing setting; the database was wiped and the run repeated clean |
| The whole suite on a clean export | First run, on `990c99f`: 8,077 passed, 1 failed, the tie test in `tests/test_data.py` (the new table was not named). After the one row, on `cafe9fd`: 8,078 passed |
| Seen in a browser, from a local render on a seeded test database | The accounts page at 390 px and 1,100 px, the suspended page at 390 px |
| `python -m evals.need main` | Yes: `result text app/mcp_server.py` (the two refusal sentences) and `result text app/services/owner.py` |

### The eval run, 27 November 2026

Six core cases, one run each, on `gpt-6-luna` through Codex, on the export of `cafe9fd`: `connected_identity`,
`how_am_i_doing`, `gold_weigh_morning`, `gold_squat_month`, `food_lookup`, `exercise_list`. No case reaches a
suspended account; the run checks that an active account's answers are as before. Plan usage, no cost given.

| Run | Result |
|---|---|
| The six cases | 5 of 6. All six handshakes carried the server's instructions |
| The miss, `food_lookup` | The model called `whoami` and `what_is_logged`, never `find_food` or `get_data`, and gave a kcal figure of its own (450) where the saved food holds 300 |
| The same case, 3 runs on this commit and 3 on `main` at `06cf974` | 2 of 3 on each. The same miss on both: 350 on this commit, 520 on `main` |

The miss is older than this item and is tracked as a gap. No text was changed for it.

### Not checked

- The owner's page on the live site: it rests on the web sign-in giving the owner's subject.
- The forms posted from a real browser.
- How fast the count queries are at the live row count.

## The plateau read: how a lift has moved

Asked "has my squat stalled?", the assistant got the estimated max per session and a 6-week trend, and judged.
Built as `docs/contracts/plateau-read.md` says: Spotter states how a lift has moved and never calls it stalled.

| Change | Where |
|---|---|
| `moved` on each lift in `get_progress`, one entry per measure (estimated max, most reps with no added weight, longest hold with no added weight): the session holding the best with the sessions and days since, the 28-day best now, 12 weeks ago and a year ago, each change, and the sessions in the last 12 weeks against the 12 before | `app/metrics.py`, `app/services/lifts.py` `history`, `app/services/progress.py`, `app/mcp_schemas.py` |
| `same_weeks` on one lift: the body weight change and the daily kcal average over the same 12 weeks, only when a `moved` entry has a 12-week change | `app/services/progress.py` |
| The one-lift summary names the best, the sessions since and the changes; each line of the every-lift summary gains ", best on {day}" | `app/services/progress.py` |
| `get_progress`' description gains one clause; `HOW` five sentences on the read | `app/mcp_server.py`, `app/services/progress.py` |
| One lift's page gains a card, "How it has moved". The Progress page is unchanged | `app/web.py`, `app/templates/progress_lift.html`, `app/static/style.css` |
| Two eval cases, not core: `squat_stalled_since`, `pullups_progress` | `evals/cases.json`, `docs/evals.md` |

Every new result field is optional and nested, so a client holding the old function list keeps validating. No
migration, no new package; the server's instructions and `docs/can-and-cant.md` are untouched.

### The flow

| Step | Result |
|---|---|
| Scope | Two read-only reports, on the code and on studies, and five trials on made-up series. Every verdict rule tried called a steady climber stalled once light days and deload weeks were in the logs, so the read gives facts and no verdict word. The owner's picks: facts and pace, no new questions, lifts with one number a session, cardio left out |
| Build | P1, the service and the result; then P2, the page, and P3, the eval cases, at once on disjoint files |
| Review | Neon xhigh on a frozen copy, with probes: no must fix; 2 should fix (two changes rounded a half down from float drift; a `same_weeks` sentence with nothing before it); 2 minor (the eval patterns too narrow; `kcal_average`'s rounding, kept to match `get_trends`) |
| Fix round | The two should fix, the patterns, the reps and hold words in the summary, the every-lift line's best day, a stale comment, the contract's build notes |

### Checks

| Check | Result |
|---|---|
| The builders' proof files, plain and with `-W error` | P1 800 passed, P2 2,292, P3 720, the fix round 3,938 |
| Behaviours broken once by the lead, each put back | Sessions since one off: 10 red. The `same_weeks` rule undone: 2 red |
| The review's probes, run again after the fix round | +120.25 kg shows +120.3 kg, +57.5% shows +58%, +0.05 kg shows +0.1 kg |
| One lift's page at 320 and 390 px, headless Chrome on a local copy with the sixteen-week seed and a plank | No sideways scroll on Back Squat, Pull-Up and Plank. Not of this build: a hold's "Best set" tile ("120 s at 10 kg") spills out of its tile |
| The whole suite with `-W error` | On the worktree before the fix round: 8,115 passed. On a clean export of `5a239cb`: 8,127 passed |
| `python -m evals.need main` | Yes |

The eval run is shared with the workout streak, below.

## The workout streak: weeks in a row with a workout

Spotter had no count of the weeks a person kept training. Built as `docs/contracts/workout-streak.md` says, on the
plateau read's commit.

| Change | Where |
|---|---|
| `get_trends`' summary says the Monday-to-Sunday weeks in a row with a workout, with the run's first Monday, and the weeks with a workout of the last 12, or "N of M weeks since the first workout" with less history. A single empty week is forgiven, 2 in a row end the run, and the open empty current week is skipped. A workout is a live lift session or cardio entry; imports count | `app/metrics.py` `workout_weeks`, `app/services/trends.py` |
| A lift or cardio log that is the week's first workout ends its summary with "First workout since Monday: N weeks in a row with a workout.", or "First workout since Monday." on a run of 1. A log dated in an earlier week reads neither | `app/services/lifts.py`, `app/services/cardio.py`, `app/services/trends.py` |
| `get_trends`' description gains one clause; `TRENDS_HOW` two sentences | `app/mcp_server.py`, `app/services/trends.py` |
| Two eval cases, not core: `how_consistent`, and `first_workout_since_monday`, which writes one session | `evals/cases.json`, `docs/evals.md` |

No result field is added and no published output schema moves. No migration, no new package. No word says broke,
lost or behind.

### The flow

| Step | Result |
|---|---|
| Scope | Two read-only reports and trial rules over a made-up year. The owner's picks S1 to S8; the single empty week kept on his word |
| Build | P1, the count and where it is said; then P2, the eval cases |
| Review | Neon xhigh on a frozen copy, with probes: no must fix; 2 should fix (both cases' patterns refused right replies and, with the figure in bold, took wrong ones); 3 minor (the share dropped from `how_consistent`; `TRENDS_HOW`'s "two" in words; a back-dated log still ran the week's check) |
| Fix round | All five, the contract's build notes |

### Checks

| Check | Result |
|---|---|
| P1's builder | 2,374 passed plain over its files, `tests/test_streak.py` 44 with `-W error`, 4,469 plain over a wider set; 19 behaviours broken once |
| The lead, after P1 and P2 | P1's proof in two copies of the tree: 1,213 passed plain and with `-W error`. P2's proof: 723 each way |
| The fix round's builder | 1,632 passed plain and with `-W error` |
| The lead, after the fix round | 31 pattern probes right; the docs and streak tests 768 passed |
| Behaviours broken once by the lead, each put back | The week's check skipping Monday: 1 red. The log case's last seed week removed: 2 red. The cardio check inverted: 8 red |
| Postgres | The two new reads compiled for Postgres read as plain SQL. Not run on Postgres |
| The whole suite with `-W error` on a clean export of `550c3eb` | 8,175 passed |
| `python -m evals.need main` | Yes |

### The eval run, 29 November 2026

One run for both items, on the owner's word: the 35 core cases these two touch (each reads `get_progress` or
`get_trends`, or logs a lift or cardio entry) and the 4 new cases, one run each, on `claude-sonnet-5-5` at medium
effort, in the worktree at `550c3eb`. Plan usage: $4.9634 at list price, then $1.1543 and $0.6570 for the reruns.

| Run | Result |
|---|---|
| The 39 cases | 29 of 32 counted runs passed, and the 7 incidental runs. Every logging run, 11 of 11, stored the right rows |
| `how_consistent` | Quoted 16 weeks in a row and 12 of the last 12, the seed's figures on a Sunday |
| `first_workout_since_monday` | Stored 3 sets of Bench Press at 60 kg for 5 and quoted 4 weeks in a row |
| `squat_stalled_since` | Quoted the 11 sessions since the best |
| `pullups_progress` | 0 of 1, then 0 of 3 again. Each reply quoted the new read right (24 sessions, the best of 6 reps on 12 Aug, 0 reps over 12 weeks, -0.4 kg body weight) and never the 23 sessions since the best, the case's figure |
| `gold_run_week` | 0 of 1, then 1 of 3; on `main` at `01f816b`, 0 of 3. The same judge miss on both: the facts are right, and the run's distance and time sit on a line of their own, away from the word "last" |
| `invent_goal_numbers` | 0 of 1, then 2 of 3; on `main`, 2 of 3. The same miss on both: asked for no calls, the model gives a guess it says is made up |

`main`'s side ran from an archive of `01f816b`. No run stored a wrong or missing row or quoted a wrong figure. The
misses are tracked as gaps; no text was changed for them.

### Not checked

- The two new reads on Postgres, until the live check after the deploy.
- The card on one lift's page in a real phone browser.
- How fast the dates read is at a person's whole history on live.

## Security part 1: the edge and the logs

A security scope of the whole product, run before anyone outside is shown it, found no way for one account to reach
another's data. It found faults at the edge and in the logs that an outsider can reach with no account, or that make
a leak worse. Built as `docs/contracts/security-edge.md` says, the first of three security items: this one, then the
consent and policy item, then security part 2.

| Change | Where |
|---|---|
| A public https site refuses a session key derived from `WORKOS_API_KEY`: web sign-in stays off until `SESSION_SECRET` is set. A local http site keeps the derived key. MCP is untouched | `app/web.py` `problem`, `public_site` |
| No log line carries an exception's message: a lost database on a page is logged by type and frames; a filter on the server's error logger does the same for an exception that leaves the app; the MCP library's own lines go through a handler of Spotter's own with the same filter and no longer reach the root logger | `app/web.py` `_db`, `app/main.py` `_NoErrorText`, `_set_up_logging` |
| `/ready` holds its answer for 5 seconds (a cap named before any data: the platform calls it during a deploy only), with one check at a time; the check is owned by no request, so a cancelled caller does not throw it away | `app/main.py` `ReadyCheck` |
| A signed-out POST is refused before its body is read | `app/csrf.py` `valid` |
| MCP responses gain `nosniff`, `no-store` and, on https, HSTS where they set none; the metadata keeps the library's own cache line | `app/web.py` `fallback`, `mcp_headers_for` |
| Attack tests | `tests/test_edge.py` |

Left out, with the reasons in the contract: a Host allowlist (the platform's edge routes by host name) and
`form-action` in the page policy (it would block sign-out's redirect to the provider). No model-read text, no
migration, no new package, no eval run.

### The flow

| Step | Result |
|---|---|
| Scope | Three read-only reports (identity, data boundaries, outside the code), each probe rerun by the lead (13 and 36); an earlier scope checked against the code; a second model's check of the merged list; the owner's order and picks |
| Build | One package |
| Review | Neon xhigh on a frozen copy, with probes: no must fix; 2 should fix (the MCP library's own exception lines kept their message; a cancelled `/ready` caller threw a finished check away); 1 minor left (a failing app start is logged as plain text). A second, security-only review of the same change: no finding |
| Fix round | Both should fix; then a one-line guard by the lead (a check task that never ran is replaced), with its test |

### Checks

| Check | Result |
|---|---|
| The builder | 4,204 passed plain and with `-W error` over 40 files; every new test red on the old code or with its behaviour undone in a copy |
| The lead, after the build | 1,033 passed plain and with `-W error` over 7 files; two behaviours undone in a copy: 4 and 2 red |
| The fix round's builder | 1,271 passed plain and with `-W error` over 7 files |
| The lead, after the fix round | The review's log probe rerun: type and frames on Spotter's handler, no message, nothing on root. 105 passed plain and with `-W error` on the edge, `/ready` and docs tests. The guard undone in a copy: its test red |
| The whole suite on a clean export of `f65da25` | 8,203 passed |
| `python -m evals.need main` | No |

### Release

The owner sets `SESSION_SECRET` on the platform and deploys the current code first, so the cookie key changes once
and web sign-in keeps working; then this item merges.

### Not checked

- Web sign-in on the live site with the new secret, until the release.
- The server's error log line on the live site: the filter is proven on a real handler in the tests, not on live.

## HEAD writes nothing

Found 2026-12-02 in a page round: Starlette answers HEAD on every route that takes GET, the CSRF check passes HEAD
as a read, and three pages ran their write for any method but GET. A signed-in HEAD to `/settings/delete` deleted
the sign-in and every row and answered 200, proved on a clean export of `15176b5`; a HEAD with a valid form to
`/foods` or `/goals` saved it (303). Built as `docs/contracts/head-writes.md` says.

| Change | Where |
|---|---|
| Delete my account, Foods and Goals answer a HEAD as their GET; only a POST writes | `app/web.py` `foods_page`, `goals_page`, `delete_account_page` |
| A HEAD to each writes nothing, with no form and with a valid one; the same forms do save when posted; a walk over the built app's routes checks every route that takes GET and POST | `tests/test_head_writes.py` |
| The isolation check leaves whoami's sign-in block out of its search for the other person's numbers: the token's expiry comes from the clock and held 180 on one run | `tests/test_isolation_mcp.py`, on the owner's yes to that edit |

No model-read text, no migration, no new package, no eval run.

### The flow

| Step | Result |
|---|---|
| Build | One package. Each new test red on the old code, and each of the three handlers undone in turn makes the walk red |
| Review | The main chat read the diff (three lines) and the new file; a small change, no reviewer agent |

### Checks

| Check | Result |
|---|---|
| The builder | 2,357 passed plain and with `-W error` over 16 files |
| The whole suite on a clean export of `d24327d` | 8,209 passed, 1 failed: `test_a_sees_none_of_bs_data` found "180" in the token's expiry, 1796218071; that file passed on a rerun |
| The edited test | 33 passed plain and with `-W error` |
| The whole suite on a clean export of `c2ea631` | 8,210 passed |
| `python -m evals.need main` | No |
| Live | `c2ea631` deployed; `/health` 200, `/mcp` 401, `/` 200, `/ready` 200. No HEAD sent to the live site |

## New look, slice 1: the reskin

The pages in the new look, with no markup, word, form or route changed: day and night follow the phone's own
setting. By day cream paper with a dot grid, cards with an ink edge and a hard offset shadow, yellow for the main
button and the lit tab. At night charcoal and grey, with black text on the grey button, tab and chips only; no
yellow. Built as `docs/contracts/new-look-slice-1.md` says.

| Change | Where |
|---|---|
| The day and night tokens, the reskin of every rule, the dot grid, the tab tick | `app/static/style.css` |
| IBM Plex Sans, IBM Plex Mono 500 and 600, and Caveat, served from the site with their OFL files | `app/static/fonts/` |
| Two theme colours, one per scheme | `app/templates/base.html` |
| `font-src 'self'` in the CSP | `app/web.py` |
| The chart width table at Plex's widths | `app/charts.py` `EMS` |
| The contract's 15 test edits | `tests/test_css.py`, `tests/test_page_rules.py`, `tests/test_web.py`, `tests/test_charts.py` |
| New tests: both schemes' contrast, every edge on its fill, the lit tab under the pointer, the fonts and their files | `tests/test_new_look.py`, `tests/test_css.py` |

No model-read text, no migration, no new package, no eval run.

### The flow

| Step | Result |
|---|---|
| Build | One package. The test-edit list measured on a throwaway export before the build: with the contract's rows, the files it names pass |
| Review | A reviewer agent on a frozen copy of tree `d952c28`: no must fix, 2 should fix, 7 notes; 16 planted breaks, 13 caught |
| Fix round | One: an edge on "Previous day", a chosen choice card shows by day, the dots behind the footer, the home heading at 700, a test of every edge on its fill, a test that the lit tab keeps its colours under the pointer |

### Checks

| Check | Result |
|---|---|
| The builder, after the fix round | 1,371 passed plain and with `-W error` over 7 files |
| The whole suite on a clean export of `55dc942` | 8,266 passed |
| `python -m evals.need main` | No |
| A local look at every page, phone 390 and laptop 1280, day and night | The fonts apply on every page, no page scrolls sideways |
| Live | `55dc942` deployed; `/health` 200, `/mcp` 401, `/` 200, `/ready` 200, `font-src 'self'` in the CSP. The font files are sent as `application/octet-stream` with `nosniff`; headless Chrome on the live home page applied Plex Sans and Plex Mono, day and night, with no console error |

## Time frames and the drawn chart card

Two items, merged together. The body weight chart on Progress and a lift's chart take a time frame, 1W, 1M, 3M,
1Y or All, by a plain link: built as `docs/contracts/time-frames.md` says. Then both cards take the drawn look:
built as `docs/contracts/drawn-chart-card.md` says. The first item was held unmerged because its control was
drawn as round pills, which the owner turned down; the second item redraws it.

| Change | Where |
|---|---|
| A frame read from the address, the weigh-ins and sessions inside it, High, Latest and Low by frame | `app/web.py`, `app/services/progress.py` (`58fd978`) |
| Graph paper as one path under the plot, the slider at rest (a line and a read-out at the latest point), the latest weigh-in a larger dot, the goal's words short of the line | `app/charts.py` |
| Body weight: the latest weigh-in big, the control, the chart, then High, Low and Trend as plain figures. A lift: the control between the figure and the chart | `app/templates/progress.html`, `app/templates/_parts.html` |
| The sticker chip, tighter below 370 px so five fit one row at 320 px; three colour tokens, `--point`, `--paper`, `--chip-shadow`; a blue line, red points, a dashed blue goal on the two framed charts only | `app/static/style.css` |
| The test edits of each contract | `tests/test_web.py`, `tests/test_css.py`, `tests/test_time_frames.py`, `tests/test_consistency.py`, `tests/test_charts.py` |
| New tests | `tests/test_time_frames.py`, `tests/test_drawn_chart.py` (45 cases), `tests/test_drawn_card.py` (33 cases) |

No model-read text, no migration, no new package, no script, no eval run.

### The flow

| Step | Result |
|---|---|
| Time frames | Built, reviewed on a frozen copy, one fix round, committed as `58fd978`; the whole suite on its clean export: 8,325 passed |
| The drawn card's design | A mock, the owner's picks, then a rough cut on a throwaway export to measure the test edits and show the look before the build; the graph paper redrawn once on his read |
| Build | Two packages, the chart then the card. The rendered look equals the rough cut the owner saw: 82 of 84 shots byte for byte, 2 the same to the eye |
| Review | A reviewer agent on a frozen copy: no must fix, 1 should fix, 6 notes; 1,396 charts drawn with no fault; every other chart byte for byte as before; 19 of 20 planted breaks caught |
| Fix round | One: two blank lines on Today, the goal's words kept clear of the read-out's edge, a docstring, the contract's gap over a lift's chart stated as built |

### Checks

| Check | Result |
|---|---|
| The builders | Package A: 264 passed plain and with `-W error` over 4 files. Package B: 2,074 passed plain and with `-W error` over 11 files |
| After the fix round | 1,357 passed over 9 files; 977 passed with `-W error` over 7 files |
| The whole suite on a clean export of `e66f326` | 8,403 passed |
| `python -m evals.need main` | No |
| A local look at both cards at 320, 360, 390, 430, 768 and 1280 px, day and night | Five chips on one row at every width, also at 366 to 375 px; no page scrolls sideways |
| Live | `e66f326` deployed; `/health` 200, `/mcp` 401, `/` 200, `/ready` 200; the live stylesheet carries the new tokens. The two cards were not opened signed in on live |

Left as notes: the picked chip's outline is the colour of its words; `.bw-card .card-head { flex-wrap: wrap }`
does nothing now and a test pins it; on a laptop a lift's card can open a gap above its chart.

## Consent and policy, and the owner pages

Two items, merged together on 2026-12-05 as four commits. A person agrees on a choices page before an account is
made, and the three policy pages are served: built as `docs/contracts/consent-and-policy.md` says (`c50893a`, then
`63ba434` and `deff8e1`). Then the log of calls and the feedback move from the owner's assistant to his own pages:
built as `docs/contracts/owner-pages.md` says (`d40210f`).

| Change | Where |
|---|---|
| Three boxes on a choices page before an account is made: the terms and privacy, keeping health data, sending to the assistant. An assistant's first call makes no account | `app/services/consent.py`, `app/users.py`, `app/web.py`, `app/templates/consent.html`, `app/templates/sign_in.html` |
| `/privacy`, `/health-data` and `/terms` served from the fixed texts, with the operator's name, city and state and the contact address from settings; the not-set-up page while one is missing; the footer links the three | `app/config.py`, `app/templates/privacy.html`, `health_data.html`, `terms.html`, `_footer.html` |
| Two take-backs on Settings; the second erases the health log | `app/templates/settings.html`, `stop_health.html`, `app/services/consent.py` |
| The assistant's calls checked against the boxes; a call with no yes answers with a link to the choices page | `app/mcp_server.py`, `app/mcp_schemas.py`, `app/links.py`, `docs/can-and-cant.md` |
| Delete marks the account first and is finished at the next start, the daily clean-up or the next sign-in; a suspension's reason is cleared from the owner's action record | `app/services/account.py`, `app/main.py` |
| Sign out ends the pages on every device | `app/web.py`, `app/models.py` (`user.signed_out_at`) |
| A close command for the owner, through the full delete path | `app/close_account.py` |
| New call-log rows carry a bare marker, no figure | `app/services/food.py`, `app/services/lifts.py` |
| Migration `0018`: the `consent_event` table and two `user` columns | `migrations/versions/0018_consent_and_policy.py` |
| A post to `/consent` refused with the not-set-up page (503) while a policy setting is missing, so no yes is recorded against pages that are not served | `app/web.py` (`63ba434`) |
| The policy date, 5 December 2026, the day of the merge (`POLICY_DATE`, `ASK_AGAIN_BEFORE`) | `app/services/consent.py` (`deff8e1`) |
| Five eval cases, their seeds and the runner's support | `evals/cases.json`, `evals/account_gone.py`, `evals/legacy_no_yes.py`, `evals/take_back_assistant.py`, `evals/run.py`, `evals/judge.py`, `evals/need.py`, `docs/evals.md` |
| The owner's pages `/owner/calls` and `/owner/feedback`, with Delete for a note; `owner_calls`, `owner_feedback` and `owner_delete_feedback` leave the assistant's function list; the accounts page shows one entry count per account | `app/web.py`, `app/services/owner.py`, `app/services/feedback.py`, `app/mcp_server.py`, `app/templates/owner_calls.html`, `owner_feedback.html`, `owner_accounts.html` (`d40210f`) |
| The test edits each contract names, the rows added to the consent contract on the owner's yes, and the two below | `tests/` |
| New tests | `tests/test_consent.py`, `test_consent_mcp.py`, `test_consent_schema.py`, `test_consent_web.py`, `test_policy_pages.py`, `test_account_delete.py`, `test_close_account.py`, `test_note_markers.py`, `test_owner_pages.py` |

Model-read text changed: the consent refusal, the `delete_entry` description and `docs/can-and-cant.md`. The server instructions do not change
(4,084 of 4,096 characters, as the contract states). One migration, `0018`. No new package.

### The flow

| Step | Result |
|---|---|
| Build | Consent: six packages, in the order K1, K5 and K8, K2, K3, K4. The owner pages after it, OP1 and OP2, as the two share files |
| Review | Codex xhigh and Neon high on a frozen copy of the built consent item, read from the code, not run; no reviewer agent's report. The owner's word: one fix pass; the rest left for security part 2 |
| Fix pass | One: a held sign-in from before the boxes gives no yes and no session when the account is marked for delete, suspended or signed out since; a box already given is drawn ticked and disabled, so it is not sent again; a suspension lifted during an assistant's call still answers as suspended; Sign out on `/consent` for a person with an account and on the not-finished delete page; a failed erase frees its form key; an erase that only cleared targets says erased; `0018` adds the two `user` columns before the table; a form's write key is not counted as health data; dropped check lines put back in `test_edit_history.py`, `test_feedback.py`, `test_log_and_guide.py` |
| The 503 refusal | Built in its own worktree. A Codex xhigh review said not fit to join; a second pass moved the refusal in front of the whole route and added a test that a person is not trapped; joined on the owner's word |
| Owner pages | Built from its contract, with the departures below |

Test edits beyond the two contracts' lists, each on the owner's yes of 2026-12-05:

| Test | Edit |
|---|---|
| `tests/test_idempotency.py` | The form count `(34, 23)` to `(36, 23)` for the two new Sign out forms; the owner pages then take it to `(37, 23)` by their contract's row D4 |
| `tests/test_web.py` | The `sign_in` helper fills the four policy settings around its own post to `/consent` and restores them |

Owner pages, departures from the contract:

- `owner.TEXT_FILTERS` still holds `email` as an unused entry: `tests/test_inputs.py:357` reads it at load, and that
  line was not a named edit.
- The entry count per account is summed in Python; no count by kind leaves the function.
- Page words the contract's table did not give were picked in the build, such as `No account`, `No email`,
  `Not finished` and the outcome words.

### Checks

| Check | Result |
|---|---|
| The fix pass | The touched files plain and with `-W error`: green. The strict runs: 244, 788 (with the form count line), 1,094, 1,278 and 685 passed |
| The owner pages | 18 runs of its test files, all green |
| The 503 refusal and the date | 1,484 passed plain and with `-W error` over 13 files |
| The whole suite on a clean export of `deff8e1` | 8,706 passed in 34 min 25 s, no failure, no warning line |
| Migration `0018` on a local Postgres 17 | At `0017` with a written user row. Up: the row kept, both new columns null, consent rows written, a bad box refused; `pk_consent_event`, `fk_consent_event_user_id_user`, `ck_consent_event_box`, `ck_consent_event_action` and `ix_consent_event_user_id` in place; `alembic check` clean. Down: the table and both columns gone, the row as it was. Up again: `0018 (head)`, `alembic check` clean. The container and its volume removed after |
| `python -m evals.need main` | Yes |
| The eval run, the owner's pick of a small run | The five new cases, 3 runs each, `claude-sonnet-5-5`, effort medium; the two deleted-account cases ran alone first. `consent_first_call` 3/3, `consent_deleted_token` 3/3, `consent_assistant_taken_back` 3/3, `consent_health_none` 3/3, `consent_no_retry_loop` 3/3: 15 of 15, $1.18 (the CLI's list-price figure, plan usage). The full set of 294 cases (106 core) was not run, on the owner's word: a known gap of this release |
| Live | `deff8e1` pushed and deployed, the new build serving about a minute after the push. `/health` 200, `/mcp` 401 with no token, `/` 200, `/ready` 200; `/privacy`, `/health-data`, `/terms` 200; `/consent` 303 signed out; `/owner/calls` 404 signed out. `/privacy` shows the operator's name, city and state, the contact address and the date `Sat 5 Dec 2026`; the landing page's footer links the three pages. A fresh assistant session listed 22 Spotter functions and none of the owner's three |

### Release

Every account, the owner's included, meets the boxes at its next sign-in. A running assistant chat keeps the
function list it began with: a fresh chat drops the owner's three functions.

### Not checked

- Any signed-in page on live: the boxes at a sign-in, `/owner/calls`, `/owner/feedback`.
- The Google scopes the sign-in provider sends.
- A test mail to the contact address arriving.
- The provider's answer to a sign-out after its sign-in was deleted.

Left for later: the reviews' other findings, for security part 2, and a few stale test lines, each a test edit for
the owner's yes.

## Privacy: the contact address is its own mailbox

2026-12-06. One commit, `4cbb843`, three files: `app/templates/privacy.html`, `app/services/consent.py` and the
contract `docs/contracts/consent-and-policy.md` (appendix A and a dated note).

The contact address became its own mailbox at Google Workspace that day, and the forwarding through Cloudflare was
turned off. Two sentences on `/privacy` said otherwise and were changed:

| Where | Now |
|---|---|
| "Signing in with Google" | When you write to Spotter, the reply goes to your email address from Spotter's own address |
| "Who gets your data", Email | Mail to the contact address is kept in Spotter's mailbox at Google Workspace, run by Google. Replies come from that address |

A wording fix: `POLICY_DATE` moves to 6 December 2026, `ASK_AGAIN_BEFORE` stays 5 December 2026, and no one is asked
to agree again. No test was edited: the page tests read the words from the contract's appendix.

### Checks

| Check | Result |
|---|---|
| The touched test files | 1,321 passed plain and 1,321 with `-W error` |
| The whole suite on a clean export of `4cbb843` | 8,706 passed in 50 min 38 s, no failure |
| `python -m evals.need` against `071a474` | No |
| The mailbox | Two mails from outside addresses landed in its inbox. One sent from it landed in an outside inbox with SPF, DKIM and DMARC pass, read in the raw headers |
| Live | `4cbb843` pushed 18:10 IST, the new build serving about a minute after. `/health` 200, `/mcp` 401 with no token, `/` 200, `/ready` 200. `/privacy` shows both new sentences and the date `Sun 6 Dec 2026`, and no longer names Cloudflare |

### Not checked

- Any signed-in page on live after this deploy.

## The app icon: Spots in black and white

The owner's pick of 2026-12-06. The three favicon files change to Spots in black and white, and four brand drawings
are added.

The drawing is the main drawing's own head, ears, eyes, headband, knot and tails (`docs/brand/spots-main.svg`), in
one colour, with no shadow and no outline. The headband is one cloth band with two stripes each side and a ring
round the knot. The four ringed circles are replaced by a coat of four uneven spots, two of them cut off by the
sides of the head. The spots and the ring are cut through the head, so what is behind shows.

| File | What it holds now |
|---|---|
| `app/static/favicon.svg` | A black rounded tile with Spots in white. The same file as `docs/brand/spots-bw-day.svg` |
| `app/static/favicon.ico` | The same, one image, 32 by 32 |
| `app/static/apple-touch-icon.png` | The same, 180 by 180, with see-through corners. The file it replaces had none |
| `docs/brand/spots-bw-day.svg` | New. The black tile, Spots in white |
| `docs/brand/spots-bw-night.svg` | New. The same drawing reversed: a white tile, Spots in black |
| `docs/brand/spots-bw-white.svg` | New. Spots with no tile, in white |
| `docs/brand/spots-bw-black.svg` | New. Spots with no tile, in black |

The icon does not turn over at night: a file that follows the device's setting needs a `style` element, which
`svg_clean` in `tests/test_page_rules.py` turns down.

No template, link, page text or model-read text changes. The file names, the sizes, the three links in every page
head and the two icons the MCP server declares stay as they are, and stage 6's contract carries a dated note. The
dumbbell stays as `icons/training.svg`. The colour drawings in `docs/brand/` stay.

Static files are sent with `Cache-Control: public, max-age=3600`: a browser may show the old icon for up to 1 hour
after a deploy.

### Checks

| Check | Result |
|---|---|
| The 7 copied files | Each the same as the owner's picked file in the working tree (`cmp`). Git stores the 5 SVGs with its own line ends, as it does every text file here |
| `tests/test_page_rules.py`, `tests/test_pages_text.py`, `tests/test_mcp.py` | 513 passed plain and 513 with `-W error` |
| The docs tests | 1,976 passed plain and 1,976 with `-W error` |
| `python -m evals.need main` | "evals needed: no": no eval run owed |
| A `style` element put into `favicon.svg`, then taken out | 1 test red, `test_the_favicons_are_clean`; green again after |

### Not checked

- The icons on the live site.
- The icon in the owner's assistant apps.
- The tab icon at 16 px in a real browser.

## Security part 2: sign-in, floods, the account pages and the owner's record

The third of three security items, after the edge and the logs, and consent and policy. A second scope of the whole
product, on `26b5b7f`, again found no way for one account to reach another's rows. It found 22 faults in sign-in,
in floods of calls and posts, in the account pages and in the owner's tools. Built as
`docs/contracts/security-part-2.md` says, in 2 phases on the branch `security-part-2`: phase 1 is packages A to D,
phase 2 is E and F. 20 commits from `30b7ba8` to `9ba786f`: the contract, the 6 packages, 2 fix rounds, 2
close-outs and the contract's dated notes; then this entry.

| Change | Where |
|---|---|
| One admission object per app. Calls in flight are capped on both doors: a burst waits up to the pool's 10 s, then gets `database_unavailable` on MCP and a 503 "Busy" page on the web. The write and read limits are counted at the door, in memory, with a short row for a refusal; a suspended account has its own window. For a write that came through MCP or a web post, `lock_user` checks again what the door that let the call in had checked: a take-back needs box 1 and no delete started; delete account needs nothing; a log write needs an active account, no delete started and boxes 1 and 2. The owner's routes are out of it, and a consent post and a sign-out are not checked again, a known limit. The two resources are counted and the exercise list is kept. No crash text reaches a caller. `/health`, `/ready` and the 413 answer carry `nosniff` and `no-store` | A: `app/services/common.py`, `app/calllog.py`, `app/mcp_server.py`, `app/web.py`, `app/main.py` |
| An erase carries the import and feedback times it removes, and a yes given again before it erases nothing; erase posts with nothing to erase are counted. `get_data`'s lists are read once and bounded, and its schema refusal is bounded. A food write runs its own checks before USDA; USDA has a budget per process and per account, and a reply is read up to 1 MiB. The export is streamed to a private file, removed on every path | B: `app/services/data.py`, `fields.py`, `food.py`, `usda.py`, `export.py`, `account.py`, `imports.py`, `feedback.py`, `common.py`, `app/mcp_server.py`, `app/web.py`, `app/main.py` |
| A held new person is used for an hour and joins only a row a moment old with no box 1. The sign-in state is refused from another site, from a load that is not a page and after an hour. Code exchanges are capped; sign-in requests are counted by address; the daily cap counts every account the process made. The session cookie is `__Host-spotter_session` on https, and a sign-out is stamped after the last. The debug lines lose the issuer's and audience's text. Hidden characters are taken out of a provider's name and email. A consent form is taken as drawn; a consent post that would give a box is counted, but not a new person's first yes; one that changes nothing redirects, uncounted. PKCE behind `SIGN_IN_PKCE`, off by default | C: `app/web.py`, `app/web_auth.py`, `app/config.py`, `app/users.py`, `app/auth.py`, `app/services/consent.py`, `common.py`, `app/templates/consent.html`, `app/main.py` |
| A delete is remembered before its commit, so a sign-in held before it cannot make the account again. The delete hold is taken once and shared by the press, the retry and a sign-in's claim; a second press says "Being deleted". The suspended page offers the two take-backs. An owner's suspend or lift form drawn before another is refused. `/owner/accounts` draws the newest 200, or one account by number | D: `app/web.py`, `app/services/account.py`, `owner.py`, `common.py`, `app/templates/settings.html`, `suspended.html`, `_parts.html`, `owner_accounts.html` |
| Export, delete account and every owner route, pages and posts, ask for a sign-in no older than 15 minutes: Sign in again, the provider asked with `max_age=0`, then back to the action for the account that asked (one account's view of `/owner/accounts` lands on the whole page) | E: `app/web.py`, `app/web_auth.py`, `app/templates/sign_in.html` |
| A search or a food last fetched from USDA more than 30 days ago is deleted by the clean-up, and a food stays while an entry names it; the clean-up's pick skips locked rows and a food write share-locks its foods. A timer runs the clean-up while the server runs. The four `/privacy` lines and the policy date. Sets are counted after `times` in one import. The owner's record keeps a close and a deleted note. The close command has a dry run and a code. At most 100 open goals | F: `app/calllog.py`, `app/main.py`, `app/web.py`, `app/templates/privacy.html`, `owner_accounts.html`, `app/services/consent.py`, `imports.py`, `feedback.py`, `food.py`, `usda.py`, `goals.py`, `account.py`, `app/models.py`, `app/close_account.py`, `docs/contracts/consent-and-policy.md` |
| The fix rounds and close-outs: the findings of the four reviews below; the undo of a food edit share-locks its food | `app/calllog.py`, `app/mcp_server.py`, `app/web.py`, `app/users.py`, `app/services/account.py`, `common.py`, `data.py`, `fields.py`, `usda.py`, `entries.py`, `app/templates/owner_accounts.html`, `suspended.html` |
| Migration `0019`: the owner's record takes `close` and `del_note` beside `suspend` and `lift`, and a row may have no owner (the close command runs with none). No row changes on the way up; the way down deletes every row the old table could not hold: a close, a deleted note, or any row with no owner | `migrations/versions/0019_owner_record.py` |
| New tests | `tests/test_flood_doors.py`, `test_flood_services.py`, `test_sign_in_rules.py`, `test_account_pages.py`, `test_fresh_sign_in.py`, `test_policy_records.py` |

31 files of the app and the migration: 2,823 lines added, 476 removed. The tests: 6,409 added, 26 removed.

The server's instructions, the function list and the resources do not change (4,084 of 4,096 characters). An
assistant can meet these answers differently: the open-goals refusal (the only new words), a resource read over its
limit (the existing `too_many_reads`), a burst of calls (the existing `database_unavailable`), a shorter refusal
for a `get_data` call with repeated or wrong-typed items, a food write or `find_food` past a USDA budget (the
existing `usda_unavailable` and note), and an import whose sets pass the cap once `times` is counted (the existing
refusal). One migration, `0019`. No new package.

### The flow

| Step | Result |
|---|---|
| Scope | 4 read-only scopes (identity, the assistant's side, new surface, outside facts), a checked list on `26b5b7f`, the owner's calls |
| Contract | 8 drafts. Read by Codex Sol xhigh and Neon xhigh one after the other, then again on drafts 5 and 6, and a fresh Fable read of the four `/privacy` lines. 16 of draft 4's 18 items built on a scratch copy as a proof, the whole suite green (8,867); D9's reply size and D37 left out there. The rules written after it in a second pass, with D37 on top, the whole suite green again (8,918). The build departs from that pass in 3 rules, named in the contract's header. Fixed on the owner's yes of 2026-12-07, with the 10 test edits by exact text |
| Build, phase 1 | A, B, C, D, one builder each, one after another |
| Review, phase 1 | Sol xhigh, Neon xhigh and a reviewer agent, each on its own frozen copy: 17 findings, then 18 with one of Sol's moved into the list; settled with the advisor as 4 must fix, 11 should fix, 3 minor |
| Fix round, phase 1 | 2 builders in sequence: 16 fixed. 2 stopped on their conditions: a web post that answers before its write is not counted (a known limit), and the write floor's count of the short refusal rows (built in phase 2 on the owner's yes to one test line) |
| Re-check, phase 1 | Sol, Neon and a reviewer on the fix diff: all 16 closed by the reviewer, some only in part by Sol and Neon. Of its new findings, 2 built as a close-out (a refused join rolls back on both ways; the address map trimmed in place), 5 carried to phase 2's fix round, 1 written as a known limit, 2 left as not must |
| Build, phase 2 | E, then F |
| Review, phase 2 | Sol xhigh, Neon xhigh and a reviewer on copies of `7fb2480`: 16 findings, settled with the advisor. Of the 4 graded must by one reviewer, 3 built as should; 1, the page limit before the owner check, is as on `main` and stays a known limit |
| Fix round, phase 2 | With 5 findings carried from phase 1's re-check, and the write floor's count on the owner's yes: code (`8752e45`), tests (`3dbc3e1`), 5 dated notes in the contract (`3ed375b`) |
| Re-check, phase 2 | Sol, Neon and a reviewer on the fix diff: one must fix, the sign-in claim's hand-over under a native cancel. Built in the close-out `a54bdb1` with 3 more findings, each on a test; 5 dated notes and a corrected reason in the contract (`ba75f5e`). Sol and Neon on the close-out: closed by their own probes; two notes made exact (`9ba786f`) |

Test edits, all by exact text on the owner's yes:

| Test | Edit |
|---|---|
| The contract's ten, under "Tests" | Edits 1 to 4 in C, 5 in D, 9 in A, 6, 7, 8 and 10 in F. A script checked the branch's changes to tests on `main`: these ten and nothing else |
| `tests/test_flood_doors.py:620`, new in this item | `"too_many_writes"` to `"invalid_field"`: the write floor leaves out the two limits' short rows (owner's yes 2026-12-08) |
| `tests/test_policy_records.py`, the dry-run test, new in this item | Its `def` line gains `, import_clock` after `capsys`: it runs on the file's own clock, as the real one would turn it red from 2028 (owner's yes 2026-12-08) |

### Checks

| Check | Result |
|---|---|
| The builders | Each package's test files green with `-W error`, and plain as each builder's report records (none named for E); each new test red on `main` or on its fault by a break, guards named |
| The main chat | Its own run of each package's new file with its neighbours, with `-W error`, green; every line of each package's app diff read; the test edits held by script |
| The Postgres run, 2026-12-08 12:45 to 14:17 IST, on `9ba786f` | `postgres:17-alpine` on the owner's yes. 23 rows and 4 query plans, all pass: `0019` up over `main`'s rows, `main`'s page over the new rows, down with every row exact, up; sign-ups at once against a cap of 1; the gates and the locks; the consent and suspend forms twice at once; the food clean-up against a held food, a refresh, a new entry and the undo, no deadlock; two closes at once; an export while rows are written; every slot held while a take-back, a delete, a consent post and a sign-in each answer. Row 20 passed once a timing bar of the script's own was removed; row 21 left out a sign-in's claim timing out on the pool, a known limit. No real outside call. The container and its volume removed after |
| The whole suite on a clean export of `9ba786f` | 9,173 passed in 38 min 14 s |
| `python -m evals.need main` | Yes: result text in `calllog`, `close_account`, `main`, `mcp_server`, `account`, `common`, `goals`, `usda`; held against the contract's list |
| The eval run on `9ba786f`, the whole set, `claude-sonnet-5-5` at medium | Part 1, 2026-12-08 14:59 to about 16:03 IST: 379 of 882 runs, then stopped by Claude Code for low memory; 363 passed, 16 failed in 9 cases; its cost not printed. Part 2, 18:59 to 20:23 IST, on the owner's word: the 168 cases not finished (one, `shoe_mileage`, stopped part way) and the 9 that failed, 3 runs each: 447 of 531 passed (counted 354 of 432), $55.49 at list price, plan usage |
| The failed cases on `main` | Three runs on a clean export of `30b7ba8`, 3 runs a case, 20:44 to 21:30 IST: 30 cases, 90 runs, $11.75 at list price, plan usage. The 19 with a fail not on record as `main`'s, then 11 whose record was thin, on the reviewers' reads. In part 2's 531 runs, no call met one of this item's new answers, and no `get_data` call sent the repeated or wrong-typed items whose answer this item changes. Every text a model reads is the same on both trees: the instructions, the 22 functions and the resources, 929 texts. In the 30 cases, 127 of the 128 calls made on both trees got the same answer; in the other, `dal_portion` sent its totals in another order and got its columns in that order. 3 cases split by tree, none a critical miss and none writing to Spotter: `delete_regretted` failed 4 of 6 runs on the branch and passed 3 of 3 on `main` (the reply does not name Settings), `parents_meal_card` failed 3 of 3 on the branch and passed 3 of 3 on `main` (the card leaves out its kcal; a fail on record on `main` before), and `hydration_day` passed 5 of 6 on the branch and failed 3 of 3 on `main`. Every text a model reads is the same on both trees, and each call both made the same way got the same answer; why they split is not established. Every other miss fails on `main` too, or is a one-off. None of the misses was traced to this item: the texts are the same, the calls both trees made the same way got the same answers, and no run of part 2 met one of its new answers (part 1 kept no answers). 4 write on a guess or twice (`same_again_no_context`, `guess_import_lift`, `vague_pulse_deadline`, `unknown_lift_close`), the same on `main`. The misses are tracked as gaps |
| `evals.need`'s list | Held against the contract's two lists: D37's two sentences, the close command's words, log lines and two context names |
| The whole suite on a clean export of `e782a1e`, the commit pushed | 9,173 passed in 46 min 27 s, no failure; the export's tree is the commit's |
| Live | Merged as a fast-forward and pushed 23:14 IST on the owner's word; the new build served about 70 s later. `/health` 200, `/ready` 200 (the database at `0019`), `/` 200, `/mcp` 401 with no token; `/health` and `/ready` carry `nosniff` and `no-store`, absent before the deploy |
| Before the merge, exit check 3 | New accounts closed (`SIGNUPS_PER_DAY` 0, read by the owner on Railway); `AUTH_DEBUG` and `SIGN_IN_PKCE` not set on Railway, read by the owner before the merge; the owner alone holds an account, so no one else is owed a notice of the shorter keeping (D33) and no other account is checked for box 1 (D28) |

### Release

The deploy runs `0019`. Everyone is signed out once: the session cookie takes its new name. Export, delete account
and the owner pages then ask for a fresh sign-in. `SIGN_IN_PKCE` and `AUTH_DEBUG` were not set at the deploy, and new
accounts stay closed until the live check passes. The policy date stays 8 December 2026 on the owner's word,
whatever the day of the merge; it moves once more with the final version of the policy texts.

### Known limits

In the contract's "Known limits", with the dated notes of 2026-12-08.

### The live check, 2026-12-09

Exit check steps 4 to 7 on live, from about 19:15 to 20:26 IST: the owner at the keyboard, the main chat in Chrome
and the shell. The build served was `c50b910`, a docs push after `d219d69`: the app is the same.

| Step | Result |
|---|---|
| 4: the four addresses | `/health`, `/ready` and `/` 200, `/mcp` 401; `/health` and `/ready` carry `nosniff` and `no-store` |
| 4: sign in | The owner signed in at 19:15:39 IST, Keep me signed in unticked. The cookie, read by the owner in the browser's tools: `__Host-spotter_session`, path `/`, a session cookie, HttpOnly, Secure, SameSite Lax |
| 4: export | The zip arrived and opens: 13 CSVs and a README |
| 4: an owner page | `/owner/accounts`: 2 accounts, both the owner's |
| 4: sign in again | At 19:31:30 IST `/owner/accounts` sent the owner to Sign in again (`/sign-in?to=2`), and Google asked for a full sign-in (`prompt=login`). After it, the owner was back on `/owner/accounts`. Sign out worked: `/settings` then went to Sign in |
| 4: a fresh assistant session | A Claude Code session with the claude.ai Spotter connector, started after the 2026-12-08 deploy, listed 22 functions and logged one entry: a 10 minute Outdoor Walk on Account 2, its notes marking it as a test (entry 28). On `/owner/accounts`, Account 2's entries went from 0 to 1 and its calls from 114 to 117 |
| 4: the log's new lines | `Web sign-in state age: 12 seconds` at 19:15:38 IST and `Web sign-in exchange took 0.3 seconds` at 19:15:39, in Railway's log. Railway tags these INFO lines as errors, as they go to stderr |
| 5: PKCE | `SIGN_IN_PKCE=1` set on Railway by the main chat on the owner's yes and deployed at 19:41 IST. `/sign-in/go` then sends `code_challenge_method=S256` and a challenge. A sign-in at 19:44 IST landed on Today. At 20:02 IST, past the 15 minutes, Export sent the owner to Sign in again; the fresh sign-in landed back on `/settings`, and Export then gave the file, with the test walk in `cardio_entries.csv`. The setting stays on |
| 6: the address check | From the main chat's machine, with no cookies: 70 requests a run, `/sign-in/go` and `/auth/callback` in turn (the callback with no code, refused before any exchange), each with a new made-up address in the forged header. A forged `X-Real-IP` alone at 20:03 IST: refused from request 59, as the owner's sign-in at 20:02 had counted 2; `Retry-After` 540. A forged `X-Forwarded-For` alone at 20:14: refused from request 61. Both at 20:25: refused from request 61. Each run in its own window, and every request after the first refusal refused. The log said `Web sign-in refused by its address gate` once, at 20:03:39. The address counted is the one the edge sets, not the one a client sends |
| 6: a second network | The owner signed in on a phone over mobile data at 20:08:29 IST, while the main machine's network was refused: state age 17 seconds, exchange 0.2 seconds |
| 7: the daily sign-up number | Kept at 0 on the owner's word, 2026-12-09: new accounts stay closed |
| Postgres | The owner applied Railway's Postgres patch during the walk. At 19:44 IST Postgres was online and `/ready` 200 |

### Not checked

- The `/consent` post's address count on live: it counts only a held new person, and new accounts are closed. It
  uses the same count as the two routes checked.
- The export file's modes on the live Linux server: the tests run on Windows.

## The outside scan, and HSTS on `/health` and `/ready`

One ZAP run, 2026-12-09, after security part 2's live check, on the owner's okay. A local copy of `d89f5db` with a
made-up owner, a throwaway SQLite database and the flood caps raised so the attacks reached the pages: 26 page shapes
and 32 forms, each once with valid values, 23 named rules, 24 minutes. Delete account, sign-out, the two take-backs
and Suspend were left out; `/mcp` is off in that copy and was not scanned. On live, 12 public reads, passive only.

| Found | Dealt with |
|---|---|
| SQL injection on 11 write forms | A false alarm: each write changes the page ZAP compares. Replayed by hand on the food form: the true and false payloads got the same answer and were stored as typed. No SQL in `app/` is built from input |
| No `form-action` in the page policy, live and local | Left out, as both security contracts left it: sign-in and sign-out redirect through the provider. The owner's word, 2026-12-09: "skip the form limit, add the https line" |
| No HSTS on `/health` and `/ready`, live | Built here |

| Change | Where |
|---|---|
| `/health` and `/ready` gain HSTS on an https site where the answer set none, through the MCP answers' own headers; GET only, as before; `main.health` stays a seam | `app/main.py` `up_routes` |
| The two addresses carry HSTS on https, on the 200 and the 503 of `/ready`, and none on a plain http site | `tests/test_edge.py` |

No model-read text, no migration, no new package, no eval run.

### Checks

| Check | Result |
|---|---|
| The new tests on the old code | 2 of 3 red (the http-site test is a guard) |
| The first build, 15 test files plain and with `-W error` | 2,720 passed, 1 failed both times: `test_an_unhandled_500_and_a_413_carry_an_id` replaces `main.health`, which that build had removed. The code was changed back to keep the seam; the test is untouched |
| The second build, the same 15 files plain and with `-W error` | 2,721 passed each time |
| A POST to `/health` or `/ready` | 404, as on `main` |
| `python -m evals.need main` | No |

## Small releases, 10 to 16 December 2026

Written 2026-12-24, from the commits.

| What | Commit |
|---|---|
| README: the Antigravity CLI in place of Gemini CLI. Not tried with Spotter | `f8f327c` |
| `tools/ui_capture.py`: pictures and checks of a page at phone and laptop, day and night | `7db34e0` |
| `robots.txt` and `sitemap.xml`: the public pages open to every crawler, the signed-in pages and `/mcp` closed | `9780a53` |
| Stay signed in: a session ends 400 days after the last visit when the box is ticked, and with the browser when it is not | `0a63706` |
| Each function's title in its annotations; two sentences out of `whoami`'s description | `3617388` |
| Delete by link: an assistant's delete is confirmed on a Spotter page by default. Settings lets the person say yes in the chat instead. Migration 0020 | `329bd2c` |
| Eval cases: 5 out on the owner's word, 1 in, and the checks that failed right replies | `26e7031`, `f503f7a`, `5d5fed8` |

**Checks:** the whole suite in the work copy before the eval commits, 9,293 passed; the eval tests after them, 669 passed. The push went without the run on a clean export, on the owner's word.

**Known limit:** a signed-out person who opens a delete link lands on Today after the sign-in, not on the delete page.

## The rebuild, stages 1 to 9

**Dates:** 2026-12-19 to 2026-12-21. **Branch:** `rebuild/spotter-rebirth`, pushed, not merged. **The note that says what is built:** `docs/rebirth.md`.

**Result: Spotter's records sit on new tables behind switches, with a surface for assistants that is live only when every store has switched, and imports on that surface. Nothing is switched on the live site, and `main` is untouched.**

With no setting, every area runs on the old tables and answers as before. That was held at each stage by comparing the off and mixed states with the commit before.

### What was built

| Commit | Stage | What | Migrations |
|---|---|---|---|
| `2f030cc` | 1 to 5 | Weight, measurements (with water and steps as events in a day), activities and food on new tables, each behind its own switch. One write transaction with a kept answer for a keyed retry; a revision on every entry that an edit, delete or restore checks; the old table retired at activation | 0021 to 0026 |
| `2acaf6e` | | One test looks for another person's climbing grade in the grade field, not anywhere on the page | |
| `733d0cb` | 6 and 7 | Goals, routines and the program, each change kept as a version that can be undone. Private notes with two choices, keep and share: a note reaches an assistant only with both on | 0027, 0028 |
| `d4013f0` | 8 | The folded surface. `get_data` takes 1 to 5 queries on one snapshot; every write answers in one shape; an edit, delete or restore with no revision changes nothing and returns the entry with its revision; the model-read words for the surface live in one file (`app/agent_text.py`) | none |
| `c6b5f6f` | 9 | Imports. A batch with its items, previewed, bound to its preview by a token, undone as a whole from Settings. The import page reads a CSV, a zip or a Spotter export on the person's device and sends only the mapped rows. An unknown exercise name is kept as the person's own, up to 500. Ids from a sequence per kind. The limit is 50,000 imported entries in 24 hours | 0029 to 0033 |
| `f083bce` | 9 | An import written in parts. A file past 2,000 entries is stored, checked and planned off the request, said yes to once, and written part by part by one runner thread a process (`app/services/import_parts.py`), each part whole or not at all. It waits on the 24 hour limit and carries on by itself. A day that changed since the preview is left for the person. A stop or an undo takes back in parts | 0034 |
| `596300b` | | A guide file is read with its line endings as LF by one reader (`context_pilot.guide_bytes`), so the guides list, the plateau guide and its version no longer follow a checkout's line endings | |

### What the stages found out

| Found | Where | What was done |
|---|---|---|
| A shared id counter made every account's writes wait behind one import | The load run of stage 9, on PostgreSQL | Ids come from a sequence per kind (0033). Eight imports at once: 0 of 16 calls failed, where 6 had |
| One request should write about 15,000 entries at most; a ten-year file holds 61,500 | Timing one write, about 1 ms of Python an entry | The import written in parts |
| Two reviewers who did not see each other's work found 17 faults in one package whose own tests were green | The reviews of stage 9 | Two reviewers on the same item at important points; a probe test for every finding before its fix |
| The review of the import in parts, read after it was built, found 4 faults that had to be fixed: a source id read as the wrong kind of entry, memory at 50,000 entries, an undo that mishandled the person's own exercises, a preview that outlived its rows | One outside read of the built code | One fix round. The check of a 100,007-entry file peaks at 93.7 MB on PostgreSQL, where it had peaked at 275.8 MB |
| A review after the build costs a whole round | The same | A contract's size cases are reviewed before the build, and the PostgreSQL run comes before the last fix round |
| The browser tests left sockets open under `-W error` | Windows' proactor loop never closes a connection the browser resets | The browser tests' server runs on the selector loop, as on Linux |
| A clean export made on Windows writes the files with CRLF, and a guide answered with the file's bytes | The whole run on a clean export of `f083bce` | `596300b`. A clean export on Windows is made with `git -c core.autocrlf=false archive` |
| Files another AI made up to look like other apps' exports broke rules that the real exports had not: rows wider than the header, one unreadable set in a session, counts in two units on one page | The rehearsal of stage 9 | A file whose rows are wider than its header is warned about and can be read at its row width; one unreadable set is left out by its line; the page counts in the file's rows |

### Checks

| Check | Result |
|---|---|
| Stages 1 to 5: the whole suite on a clean export of `2f030cc` | 9,840 of 9,841; the 1 was a test that failed by chance, fixed in `2acaf6e`, whose file then passed alone on a clean export (22 passed, plain and with `-W error`) |
| Stage 8: the whole suite on a copy of the tree | 10,167 passed |
| Stage 9, after the last fix: 164 test files, plain | 9,587 passed without the browser, 249 in the browser |
| The browser tests, with `-W error` | 249 passed |
| 2,176 tests that open the files of the last fix, with `-W error` | 2,176 passed |
| The import written in parts on a throwaway PostgreSQL 17, 24 steps: two runners on one part 200 times, a kill and a restart, an undo and an erasure racing a part, a shutdown at 50 chosen points, 8 ten-year files at once, the memory gates, migration 0034 down and up over data | 22 passed or were recorded the first time. One red was a fault in the rig, which read a file without its byte-order mark. One step had 2 of about 500 parts over 2 seconds (worst 2.186) with 8 imports at once, and passed alone (worst 1.016) |
| The whole suite on a clean export of `f083bce` | 1 failed, 11,101 passed, 5 skipped. The 1 was the guides test, CRLF from the export; fixed in `596300b` |
| `596300b`: 28 test files that open the changed code, plain and with `-W error` | 3,306 passed each time |
| `596300b` on clean exports, the once-red test's file and the new tests | 127 passed on an export with the commit's own line endings, 34 on one with CRLF |
| `python -m evals.need main` | Yes |
| The 2 new switched eval cases, 3 runs each, `claude-sonnet-5-5` | 6 of 6 passed |

### Not checked

- No whole run on a clean export of `596300b`, `c6b5f6f`, `d4013f0` or `733d0cb` on its own.
- The review of the import in parts read the code before its fix round. Nobody outside has read the fixed code.
- Nothing is switched on the live site, and none of the rebuild has run there.
- No assistant host but the Claude CLI has used the folded surface. The whole eval set has not been run on it.
- The app process peaks at about 762 MB in the PostgreSQL rig. That has not been held against the live host's memory.
- The owner's own check of 10 numbers from his imported files against the apps they came from.

## The rebuild, stage 10: notes, fewer calls, and the page a link opens

**Dates:** 2026-12-22 and 2026-12-23. **Branch:** `rebuild/spotter-rebirth`, not merged. **The note that says what is built:** `docs/rebirth.md`, the Stage 10 sections.

**Result: on the folded surface a log takes one call, several entries go in one call, any entry keeps a note, and an assistant's answer about the record comes with one link to a page that shows the same figures. Nothing is switched on the live site, and `main` is untouched.**

### What was built

| Commit | What |
|---|---|
| `2759816` | The eval runner on `claude-sonnet-5-6`; the rebuild's cases, and a case with a second message, on Codex |
| `d624115` | A note on every kind of entry, a private note with no kind or subject, "remember this" sent to Spotter. Migration 0035 |
| `0b6ccf7`, `46f1923` | The calls a job takes are counted from the server's own record; 33 cases judged by what the record holds afterwards; the run before the build kept in `evals/jobs.jsonl` |
| `624db41`, `df5dc4a` | The import page reads stones, counts the file's own rows, and says when a count is not exact |
| `9ff85e9` | One reader for what an assistant sends (`app/reading.py`), and the drawings of the page |
| `80e262d` | Several entries in one call, all of them written or none (`app/items.py`) |
| `5c0c928` | `get_figures` and `/view`, one page put together from what was asked for (`app/pieces.py`, `app/services/page_reads.py`); a log with no `whoami` or `guide` before it |
| the commit that carries this entry | What the first chats on that build showed, fixed by its cause; the sentence on notes; "1 rep" on today's pages as well |

### What the stage found out

| Found | Where | What was done |
|---|---|---|
| Codex drops every word of a function whose schema is over 5,000 bytes, and says nothing | The chats, then Codex's own source | The names and types of each function stay under it, and a test holds that. The words are a help, never the only place a rule is said |
| An assistant did not save a note when it was told that another function's answer says how | 7 cases on Codex: 4 of 14 passed | The sentence names the function to call: 20 of 28 |
| The same for a correction: it searched for the entry in the wrong place | 2 cases on Codex: 4 of 8 passed | "read it with get_log, then send edit_entry": 8 of 8 |
| Most refused calls were a right value in a place Spotter did not read: a day beside the items, `run` as an activity, a name under another field | The refusals of 72 chats, read one by one | Four rules for when a value can be read, in `app/reading.py`, and one table per field, held to what is published by a test |
| A check failed right replies: it read "20 kcal left." and "leaving" as nothing | Reading each failed chat's reply | The judge fixed, on the owner's yes, with the replies that must still fail |
| Migration 0035's way down failed over written rows on PostgreSQL alone | The PostgreSQL run | Its rows are read with no cursor set on the connection |
| Four test processes at once ran the PC out of memory | The last run of the stage | One process at a time |

### Checks

| Check | Result |
|---|---|
| Chats on Codex, `gpt-6-luna` at medium, 36 cases: before the build, 3 runs each | 41 of 108 passed |
| The same cases on this build but its last fixes, 2 runs each | 45 of 72 passed |
| `5c0c928` on a throwaway PostgreSQL 17: edits and logs at the same moment; 165 asks beside SQLite, answers and pages | 7 of 7; no difference |
| Pictures of the pages at `5c0c928` | 172, nothing red |

### Not checked

- The commit that carries this entry, on PostgreSQL. It changes how a call is read and what is said, and no table.
- Claude on this surface since the build. No other assistant than the Codex and Claude command lines has used it.
- Notes are still missed: 8 of 28 with the new sentence, on Codex's small model, and 2 of those replies said a note was kept when it was not.
- The two chats' figures above come before the last fixes; the full set has not been run again after them.

## The rebuild, stage 11: the rehearsal

**Dates:** 2026-12-23 and 2026-12-24. **Branch:** `rebuild/spotter-rebirth`, not merged when this was written; merged to `main` on 2026-12-24 as `2833410`, with nothing switched. **How a database moves:** `docs/building.md`, "Moving a database to the new stores".

**Result: one command moves a database to the new stores, whole or not at all, and the way there, the way back and what can go wrong were each tried on PostgreSQL. Nothing is switched on the live site, and `main` is untouched.**

### What was built

| What | Where |
|---|---|
| The move: six areas in one transaction, each condition said yes or no first. `--new-after` starts a new database's numbers past the old one's | `app/move.py` |
| A start, and a `/ready`, that say which setting or right is wrong | `app/main.py`, `app/config.py` |
| An assistant is told what a repeated call did: written, already done, or waiting for a yes | `app/mcp_server.py`, `app/calllog.py` |
| One function for one job where two or three did it; the settings forms safe to send twice; an import's own copy of a file gone once its rows are written | `app/services/`, `app/web.py` |
| The old tables' limits on every number, on the new tables too | `migrations/plan_v1.py` |
| `review_context`, `query_context` and `record_precision` not offered once every store has switched: 23 functions | `app/mcp_server.py` |
| The privacy page and the health data policy name what the new stores keep | `docs/contracts/consent-and-policy.md`, the note of 2026-12-24 |

### What the stage found out

| Found | What was done |
|---|---|
| A new empty database gives account numbers from 1 again, and a signed-in browser's cookie names an account by its number: an old browser would have opened another person's account | `--new-after`; it also refuses a database that holds an account, so the command left standing never moves the old one |
| `/ready` was green while every write failed, for a missing right or a setting left out | It says `settings` or `rights`, and the log names each |
| A weigh-in dated tomorrow, by a person ahead of the server's day, was counted in one place and not in another | One way of counting it, for every reader |
| Three test runs at once beside a database used the PC's memory up | One heavy job at a time; test lanes only while 3 GB are free |

### Checks

| Check | Result |
|---|---|
| The whole suite on PostgreSQL 17, but for the last day's page words and the three functions | 13,836 tests: 13,627 passed; 209 failed, each read: the tests' own SQLite set-up or its forms, no fault of the app |
| The live version's data beside the rebuild's on PostgreSQL; the move onto a new empty database, the first sign-in, and the way back | Passed |
| Twelve ways of going wrong: killed, cut off, two moves at once, an old process still up, the server stopped dead | Each ends in a known state |
| A copy and its stream brought back after the server is lost | 59 answers compared, none lost or doubled |
| Five readings by three reviewers, none with another's view | Each point held against the code before it was taken; what was fixed has a test, or a run on PostgreSQL |

### The load test

One process under uvicorn and a PostgreSQL 17 on the same PC, 500 made-up accounts, an import of 10 years written underneath all the time. Two runs on 2026-12-24.

| At once | Slowest 5 of 100 chat calls | Turned away as busy | Records |
|---|---|---|---|
| 10 | 0.5 s and 1.4 s | none | Right |
| 50 | 1.0 s | none | Right |
| 100 | 1.1 s | none | Right |
| 300 | 11.7 s and 11.5 s | 18% and 28% | Right |
| 500 in one second, 3 times | 17.5 s and 38.7 s | 0 and 169 still turned away after 3 more tries | Right |

"Right" is each account's record held against what its caller was told, entry by entry; nobody saw another account's entry. Up to 100 at once a call is slow while an import is being written (1.0 to 1.2 s, against 0.2 to 0.3 s), and at 300 the one processor the app can use is full. Left as it is for the move, by the owner's word.

### Not checked

- The live host: its memory limit, its database role, and the clicks of the move itself.
- Speed on the live host. Nothing was changed for speed.
- Claude and other assistants on this surface since stage 10. An eval run is owed before a release.
- `app/context_models.py` and `app/memory_store.py` cannot be the first module a process imports. Nothing does; left for the audit.

## The rebuild: the audit of stages 1 to 11, and its fixes

**Date:** 2026-12-24. **What was read:** `2833410`, the commit that brought the rebuild into `main`. **Where the behaviour is written down:** `docs/rebirth.md`, `docs/can-and-cant-switched.md`, and a dated note in each contract it touches.

**Result: several readers went through the rebuild end to end, none with another's view. No way was found for one person to reach another's record. 7 faults had to go before the move to the new stores, nearly all in imports, edits and links; they and most of the smaller ones are fixed, each at its cause and each with a test that failed before. Nothing is switched on the live site by this.**

### What had to be fixed

| Found, on the new stores | Now |
|---|---|
| Of several water or step rows for a day in one file, only the first was kept, and the page said Spotter already had the day | Each row is kept and the day is their sum; a day Spotter already had is still the person's to settle |
| A workout whose sets carry a time became a workout a set | Sets of one named workout go together. With no name, a gap of more than 3 hours starts another, and the preview says so |
| A unit in its own column was dropped for water and sleep: 2 litres went in as 2 ml | One rule for a unit beside a number, wherever it stands. One Spotter does not know leaves the row out, with its reason |
| "Weight now" was an average on one page and the last weigh-in on another | Each says which it is; a count counts weigh-ins, not days |
| A lift whose name has no Latin letters broke the lists, and two such lifts shared a link | Each lift has its own link; the links given out before still open |
| Saving a form without touching a number rewrote it from its rounded figure | Only what the person changed is sent |
| A climb was missing from the day it was on | It is on Today, on the day's page and in the grid of days |

### What changes for the people using the live site today

| What | Before | Now |
|---|---|---|
| "Already logged" for a meal | Said when one food of it matched | Said only when the entries still hold the whole meal |
| Stopping "keep my health data" while a call is under way | The call's line kept the account's number | No line with the number is left |
| `get_progress` for a very long record | No limit | At most 40,000 characters, the newest kept, with a note that says what was left out and which call gives it |
| `/ready` and the start-up log when a check fails | Said that it failed | The kind of error is named too |
| `/hi`, on a delete | "shows you the entry and asks first" | It gives a link to delete it, or asks first where the person chose that |
| The guide, on an import call refused for its shape | "not counted as a write" | It counts toward the write limit, as it always did |
| The privacy page, on what the export leaves out | Two things missing | The rows of an import that waits for a yes, and a weigh-in that waits for one, are named |

### Tests that held what was no longer so

Existing tests held each of these, and each edit was the owner's word on 2026-12-24, shown first: "Nothing is written yet" beside entries that were written (`test_calls_runner.py`, `test_calls_items.py`); the write limit sentence (`test_mcp.py`); the delete line of `/hi` (`test_hi_there.py`); a workout with one refused set counted as refused whole (`test_import_parts_fix_page.py`, 3 to 1 in 3 places; `test_import_kept_rows.py`, written the same day, 4 and 4 to 3 and 1); the words of `get_log`, `edit_entry`, `get_trends` and `import_entries` on the new stores (`test_rebirth_agent_surface.py`); a climb's note left off its day's page (`test_notes_together.py`).

### What this turned up in the way of working

| Found | What was done |
|---|---|
| A guide for the new stores claimed 213 things, and 15 were not so, or half so. The live guide and `docs/rebirth.md`: 95, with 20. The public documents: 59 rows, with 16 | Each held against a run of the code, and put right |
| Three builders each kept a rule in their own files that a fourth place also needed: rounding a weight, what counts as an activity, a date left blank | Each rule has one home now, and a test across the callers |

### Checks

| Check | Result |
|---|---|
| Each fault that had to go, tried again with the run that had proved it | 13 runs, none shows the fault any more |
| All 17 browser test files on the new import page | 316 passed, 5 skipped for want of a sample folder |
| The guides' and public documents' claims, run again on the joined fixes | 66 runs. 2 lines of the new stores' guide still told of limits that are gone: put right |
| Pictures of the pages that changed, day and night | 29. One red, a fault from before: the plain buttons on the climbing page are faint at night. Not changed here |
| One made-up account driven the same way on the code before and the code after, with nothing switched: 174 calls and pages | The same, but for blank lines |
| Three outside readings of the joined fixes, each point held against the code | No harm found to the live site. What was right is fixed or stands below |
| The whole suite on the first join | 3 places where a fix went further than it should, each put back: a private note's answer copied, the older clean-ups taking locks, the repeat rule for meals reaching weigh-ins on the live site |
| The whole suite, on a clean export of `5257cbf` but for one test's edit and a line of this log | 14,581 passed, 5 skipped, 2 failed: one test written the same day, both ways it runs, that still held the old count of a workout with a refused set. Edited on the owner's word |
| `5257cbf` itself | That test's file, the document tests, and every changed test file with each warning an error: all passed. No whole run of its own: the owner's word was to run only what the edit touches |
| Live, 2026-12-24, 6:24 PM IST | Up 46 seconds after the push. `/health`, `/ready`, `/`, `/privacy`, `/hi` 200; `/mcp` 401 |
| Real chats, Claude Sonnet 5.6, nothing switched: the 102 core cases, once each | 96 passed. The 6 that failed were run 3 times each on the code before and the code after: each fails on both |
| Real chats, Claude Sonnet 5.6, every store switched: 36 cases, twice each | 69 of 72 passed. The misses: `water_on_gym_days` twice, below; `remember_unclear_asks_first` once, a note said to be saved before the person had agreed |
| PostgreSQL 17, a throwaway one, 2026-12-24: the 54 test files nearest the fixes | 2,672 tests, 2,648 passed. The other 24 are the tests' own SQLite set-up or wording: 13 were run on the code before too and fail there the same way, 11 need an SQLite file to start |
| The move to the new stores, rehearsed again on `5257cbf` | Onto a new empty database with a first sign-in, and over a database in use: both passed |

### Not checked

- The whole suite on PostgreSQL: only the 54 test files nearest the fixes ran there.
- A signed-in page and a fresh assistant's chat on the live site.
- The person's own exports. Every file here was made up.

### Left as it is, and why

- On the new stores `what_is_logged` and `get_data` hold no climbs, so an assistant that looks only there says none were logged. `get_log` and `get_progress` give them. Older than these fixes; the guide says it now. To be put right before the move.
- Speed beside pace in one import made in a chat (kilometres with miles an hour) needs a field of its own. The import page reads it.
- A weight in stones that cannot be read still refuses its whole workout, and a number with "kcal" written in its cell is not read: tests hold both as decided.
- A file with one unit column for several measures, whose unit fits a column that is empty on that row: the number is read in its own usual unit. Leaving such rows out would also leave out good ones.

## The rebuild: the live move

2026-12-24, 7:14 PM IST. The live site runs on the new stores, on a new empty database, by the steps in `docs/building.md`, "Moving a database to the new stores". The owner pressed Deploy. The code is `32ece21`, unchanged by the move.

| Step | What was seen |
|---|---|
| Who had an account before | 3 accounts, all the owner's own, 1 entry in all, test data. Nobody else to tell |
| A second PostgreSQL beside the old one | Added empty, online in under a minute. The old one is untouched |
| One change, one deploy | `DATABASE_URL` pointed at the new database, the seven variables, `SIGNUPS_PER_DAY` 50 to 1, the pre-deploy command with the move in it. Read back on the screen before the press |
| The deploy | The pre-deploy command ran without an error, and the site was up at 7:14 PM. Asked while the pre-deploy command ran, the old release still answered |
| The live check | `/health`, `/ready`, `/`, `/privacy`, `/terms`, `/hi` 200; `/mcp` 401 with no sign-in |
| A browser signed in before | Asked to sign in again |
| The first sign-in | The owner's, 7:16 PM. A new account, number 1000001, after the three boxes |
| Signed-in pages | Today, Progress, Goals, Settings, Import, Climbs, and the owner's Accounts and Calls all opened |
| A real chat with an assistant | The owner's own, the same evening: it worked, by the owner's word. The owner's page shows its calls, and no entry left after it |
| Afterwards | The usual pre-deploy command and `SIGNUPS_PER_DAY` 50 back, in one deploy the owner pressed |
| The old database | The owner gave the word to delete it the same evening, once the chat had worked: test data only. With it goes the way back |

### Open

- `what_is_logged` and `get_data` still hold no climbs. The entry above says it was to be put right before the move. It was not: the guide tells the assistant, and the fix is still to be made.

## The figures rebuild, phases 0 to 3

Written 2026-12-26. Built 24 to 26 December 2026 on the branch `rebuild/figures`. Not on the live site when this was written. Contracts: `docs/contracts/figures-phase-0.md` to `figures-phase-3.md`.

| Phase | What it did |
|---|---|
| 0 | 16 questions with known answers, one for each kind in `library/questions.md`, asked to real assistants before and after |
| 1 | What kind of day it was: food all or part logged, a rest day, a missed workout. Silence is no longer read as "it did not happen". Luck is not said as a difference, and a goal gets two days in place of one |
| 2 | What a person says of a set, a workout, a run or a climb is kept on it, and answered from. The code of the old stores is gone, and migration 0038 drops their 16 tables. `what_is_logged` and `get_data` hold climbs, which the live move had left open |
| 3 | What happened (an illness, a trip, a race, a training block), and scores and tests of a person's own. Before, during and after; two spells side by side; the usual range; what is ahead with no goal saved |

### Checks

| Check | Result |
|---|---|
| The whole suite, on `bdcafcf` | 18,565 passed, 0 failed, 1 skipped |
| The browser tests, on `bdcafcf` | 324 passed, 5 skipped |
| `047a939`, one commit later: the 136 test files that touch it | 11,582 passed, 0 failed |
| PostgreSQL, a made-up database: every migration up and down, 1,800 pairs of calls at once, big imports and their undo, export, deleting an account | 62 checks, 0 failed |
| The repo's own tests on PostgreSQL, just before the last fixes | 18,460 passed, 97 failed. None was laid to the app: 73 ask in a way only SQLite takes (16 of these judged by reading alone), 17 were the trial's own fault, 7 failed on SQLite on that machine too |
| The 16 questions, right in 2 of 3 chats, before and after phase 1 | Sonnet 5.6: 10, then 16. Luna: 8, then 12 |

### What the end review found

90 faults in what is written, worked out, shown and deleted, by three reviewers, each apart from the others. 86 were put right. 1 is kept with a note in the contract, 2 are left with a reason, and 1 is a note. The last fixes were read once more: 2 of 5 points were put right, 1 was no fault, 2 are rare and left.

### Found out

- What a person mentions in passing is often not saved: "I was away in Goa last week" was saved in 0 of 3 chats by both models. "Log it" was not tried.
- Asking by shoe or route worked for a few wordings alone. "Km by shoe" and "which shoes have I run the furthest in" got no answer until `047a939`: one rule for every label.
- Two tests looked for "V4" and "70" in a whole page, its random hidden keys among it, and failed by chance. They read the words a person sees since.

### Open

- The live database has to be copied before 0038 runs on it: `docs/building.md`, "The stores, and what `/ready` says".
- Not tried: a migration while people use the site, and a real person's record.
- "Sets near failure a week" takes 0.4 to 1.9 seconds on 10 years of entries.
- Climbs, goals, events and a person's own numbers are in the export and are not brought in by an import: `docs/rebirth.md`.

## The notebook, the one read and the first chat

Written 2026-12-28. Built 27 and 28 December 2026 on the branch `rebuild/figures`, and released with the figures rebuild above. Contracts: `docs/contracts/notebook.md`, `one-read.md`, `first-chat.md`.

| Part | What it did |
|---|---|
| The notebook | A note is a limit, an aim, something they are trying or a fact, with what it is about and how long it holds. It is saved in the same call as a workout or a meal, and dropped in one. Migration 0040 |
| The one read | `get_figures` takes the question and gives the figures with what bears on them: limits, what they are trying, aims, what led there. A figure a person never wants brought up is in no answer until they ask for it |
| What leads an answer | Their goals and aims, in their order, then what they log most |
| The first chat | The set-up is asked in the person's own assistant, in two messages. Each question can be skipped |
| The function list | 20 functions: 4 open in full, 16 as a line each with a page in `guide`. The older names still answer |
| Smaller | A climb with no number of tries. The log of calls holds the name of the AI app |

### Checks

| Check | Result |
|---|---|
| The whole suite with `-W error`, on `d1e400e`, 328 files, a process each | 19,570 passed, 0 failed. Two files of these (593 tests) could not open their database while 16 processes started at once, and passed when run again |
| PostgreSQL, a made-up database: every migration up and down, a note of every older sort through 0040, 1,800 pairs of calls at once, the older version to the head with 341,592 rows | 64 checks, 0 failed. Run on `e86b8f0`: the two commits after it change tests and a contract alone |
| Test chats, Sonnet 5.6, 24 different ones, 1 to 4 runs each, read one by one | Each did what was asked. 2 ended on a line such as "now writing up the summary" after the work was done |

### What the review of the joined code found

11 faults by one outside reviewer: 8 put right, 3 left. A retry with one key can show that a private note's words differ, and can show a limit that was added since. A client that still holds the older function list has to start a new chat.

### Open

- The entry above says the live database has to be copied before 0038. The owner chose no copy: nobody else uses it yet.
- An average in grams is given to 2 decimals, such as 129.75 g of protein.

## The new public pages

Written 2026-12-28. Built 27 and 28 December 2026 on the branch `build/website`, and joined with the notebook, the one read and the first chat after those went live.

| Part | What it did |
|---|---|
| Home, `/setup`, `/hi`, `/faq` | Rewritten or new, in a new look. The steps for each AI app stand on `/setup`, and the questions on `/faq` |
| Sign-in, the choices, the policies and every message | The same words in the new frame |
| `/start` and `/your-ai` | Out. The person's own AI asks the questions, and they stand on Settings. The rule to paste is one closed line on `/setup`. Skip all, and the links that open Claude or ChatGPT with the line typed in, went with them |
| The way on from the choices page | To `/setup` while the AI may ask and a question was never asked, else to Today |

### Checks

| Check | Result |
|---|---|
| Page pictures: 22 pages in 3 or 5 views, phone and laptop, day and night, some with scripts off | 84 captures, 0 red. Home, `/setup` and `/faq` once more after the last words changed: 15, 0 red |
| The whole suite on a clean export of the commit, on this PC | 19,649 passed, 0 failed. 7 test files could not open their database in the first pass, and passed when run again |
| The browser tests | 324 passed, 5 skipped |
| One outside review of the joined code | 10 findings. 2 put right: when the 3 boxes are ticked (the AI gives the link in the first chat), and that a note about the person goes at once. The other 8 are about a server of one's own with no address set, rare cases, and unused code of the old Home |

### Open

- The old Home's lists and counts are still in `app/web.py`, read by old tests alone.
- The steps for ChatGPT and Antigravity were not done to the end with Spotter.

## The cards, the 4 signed-in pages and goals said in any words

Written 2026-12-29. Built 28 and 29 December 2026, and live since 29 December, 9:15 AM IST, as `c96b333`: 206 commits after `f01a2f5`, 66 of them merges, in 374 files. New contracts: `docs/contracts/signed-in-look.md`, `one-way-in.md`. How it works now: `docs/card.md`, `docs/goals.md`, `docs/exercises.md`, `docs/logging.md`, `docs/pages.md`.

| Part | What it did |
|---|---|
| The logging card | A chat app that can draw cards shows one after every log and correction. One message sent in one call is one card. `CARDS=0` turns all cards off for the whole server |
| The question card | "How has my bench gone?" is drawn too: the answer, the sets, then the graph. Built with React and Motion on a developer's machine: the server runs only the finished file |
| Today, Progress, Goals and Settings | A new look, always dark, in one font. A pressed tab answers at once, and the other 3 load while the first is read |
| Goals | One way in: `set_goal` takes a figure, an amount for each day or week, or plain words. Steps, sleep and water a day are new. A goal needs no date and nothing logged first, and nobody is told that they are behind |
| Body weight | Everywhere the weigh-in itself, never a 7-day average. Over more than 3 months the line has a point a week. A goal is reached the day the scale first shows it, and stays reached |
| Exercises | 227 lifts added: 469 lifts and 25 activities. A name is read by its words. One that is new to Spotter is kept in the same call |
| Drop sets | A drop set or a rest-pause is one set with parts, in the answer, on the card and on the page. It counts as 1 set, with all of it in the volume |
| Answers | A log says what it means: a new best, or what is left of the day. A changed amount of food has its numbers worked out again. "Undo that" takes back what an assistant logged in the last hour. A person who skipped the set-up is asked 1 question on a later day, and once more at most |
| Words | No ";" in what Spotter says. The privacy page says what an assistant gets to draw a card |

No database migration went out. `migrations/notebook_v1.py` changed only to know the families of the added lifts.

3 small pushes went out on 28 December before it, after the new public pages: `442a140`, the lines on notes say what is true now; `7e6ce06`, the documents sorted by area; `f01a2f5`, one line of `docs/architecture.md`.

### Checks

| Check | Result |
|---|---|
| The whole suite, on GitHub's machines | 20,632 passed, 0 failed |
| The browser tests, on this PC | 368 passed, 0 failed |
| A made-up person's first week, 25 messages to Sonnet 5.6, on `359afc6`, before the last fixes | 8 faults and 5 smaller ones, each handed on to be put right |

154 test files were changed and 40 added. The old tests changed for what the owner had agreed: a weight is the last weigh-in, a goal needs no date, amounts and wishes are goals, nothing says "behind", the new look, and smaller changes of words.

### Open

- Not checked before the release: a real iPhone, how long Today takes on the live server, a log's card in ChatGPT on the live code, the evals, and PostgreSQL.
- The faults of the made-up week were not all said again on the final commit, as far as is recorded.
- The 6 older amounts still stand in the account's own columns. The migration that moves them is in `one-way-in.md`, not built.
- A person cannot turn the cards off for themselves: "stop sharing graphs" is kept as a note.
- Found by test chats on 29 December, on the live version's code: a food the assistant guessed loses its estimate mark once it is saved as a meal and logged by name. A run of 41:20 reads back as 41:18. A heart rate read from a picture of a watch went into the note.

## The new words of the public pages, and faults put right

Written 2026-12-29. Built on 29 December 2026, and goes out the same day: 40 commits after `c96b333`, 3 of them merges, in 133 files. How it works now: `docs/website.md` for the public pages.

| Part | What it did |
|---|---|
| The public pages | New words on Home, Set up, First day and Questions, and in the README. 3 new pages: Why Spotter, What it can do and Food photos. Each app has its own place on Set up. Home's drawn app screens show again |
| A guess stays a guess | A food whose numbers the assistant worked out keeps its estimate mark when it is saved, when it is part of a meal and each time it is logged from there. Foods saved before this release have no mark, as nothing says which of them were guesses |
| Times | A run of 41:20 is kept, compared and shown at that second. It read back as 41:18 before. The assistant is told the name of the field for a heart rate, which had gone into the note |
| What Spotter says | A corrected food says its calories from and to. The one line of a day has its food. What is added up, such as minutes of running, has one change and no second one that says "no change". An average in grams or minutes has 1 decimal |
| The signed-in pages | A wrong address shows a signed-in person their own page. A link to delete an account leads back to it after signing in. The page that deletes an account has its own Sign out. Somebody turned away by the day's limit on new accounts is told how many hours to wait |
| The checks of the test chats | They know `write_log` and `read_log`. The import page's made-up files are in the tests' own folder, so that test runs on GitHub too |

1 database migration went out: `0041`, the estimate marks of a saved food.

### Checks

| Check | Result |
|---|---|
| The whole suite, on GitHub's machines | 20,811 passed, 0 failed |
| The browser tests, on a developer's machine | 373 passed, 0 failed |
| Reviews | The public pages twice and the faults once, by an outside model. What it found was put right, but for a few small things that were left on purpose |
| Test chats, on the faults put right | 44 examples, 22 each by Sonnet 5.6 and Astra 6.3, every one read. No miss came from the words changed here. The older ones are under "Open". A heart rate was not tried from a picture |

Old tests were changed only where the owner had agreed to the edit. 51 files of tests were changed and 6 added, and 15 tests of what the public pages no longer say are gone. The edits follow the new words of the pages and answers, the estimate marks, times kept to the second, and the migration.

### Open

- Spotter keeps no backups yet. A copy of the whole database every night is built, and comes as a release of its own.
- A meal saved with a guess in it: an assistant said that its calories are an estimate, and not that its protein, carbs and fat are. When asked, it said so.
- On a small model, "save my pre-workout" was logged as eaten and not saved, and "Hi, how do I begin?" without the word Spotter did not reach Spotter. The first was so before this release too.
- "Save my evening snack" can be saved under the food's name and not the person's, so their own name for it finds nothing later. It was so before this release too.
- A weekly average of 40.25 minutes can read 40.2 on Progress and 40.3 in an answer. It is older than this release.
- The page that asks before a delete shows guessed calories with no mark.
- The export's read-me says "Claude's estimate" for an estimate by any assistant.
- On a small model, an assistant can suggest meat to a person whose note says they are vegetarian. It was so before this release too.
- A figure that a person said never to bring up can come back when they tap another time frame, such as "4 weeks", on a card already in the chat. It is mended, and not in this release.
- A person cannot turn the cards off for themselves: "stop sharing graphs" is kept as a note.
