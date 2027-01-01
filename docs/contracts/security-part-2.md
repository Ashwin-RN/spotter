# Security part 2: sign-in, floods, the account pages and the owner's record

Note, 2027-01-01: `users.user_for_identity` and `web.export_zip` are gone: no app code called them. The export is written by `web._zip_files`.

Fixed 2026-12-07 on the owner's yes ("For the owner's yes", at the end). Read on `main` at `26b5b7f` (`main`
has since moved to `30b7ba8`: two commits for the app icon, none in a file of this item). The item was built
twice on a scratch copy of `26b5b7f` as a proof. The build starts again from this contract.

| Proof | What it built | How far it is proven |
|---|---|---|
| First pass | Every rule of draft 4 | The whole suite passed: 8,867 tests |
| Second pass | The rules written after it, from the last two reads | Every test file a change touches passed, plain and with `-W error` (3,215 tests). Its first whole-suite run was stopped by the machine at 8,754 of 8,914 tests with one failure, in a test that can fail by chance on `main` too (see "Tests"). Repeated on the owner's word with D37 on top: the whole suite passed, 8,918 tests |
| D37, on the second pass | The open-goals cap with its two test edits | The files it can reach passed (3,578 tests), and the whole suite with the second pass, 8,918 tests |

Three rules of this draft differ from what the second pass ended with, each named where it stands.

- D31, the asking account is always needed: built and run in the pass on the files it touches (1,534 passed;
  the 2 that failed were the proof's own new cases), then loosened there.
- D32, only the two food caches' deletes change: each half ran, the one-statement delete in the first pass and
  the pick-then-delete in the second; the two side by side did not.
- Edit 8: the two new close-command tests go in the new file.

The third of three security items: the edge and the logs (`security-edge.md`), consent and policy
(`consent-and-policy.md`), then this one. One release, built in two phases, one eval run, one migration, one
move of the policy date. New accounts stay closed until its live check passes.

## What it is for

A second scope of the whole product, on `26b5b7f`, again found no way for one account to reach another's rows.
It found these, each read or probed in the code:

**Sign-in and sessions**

1. A copied cookie of a new person, taken between sign-in and the first box, works for 14 days: it makes an
   account, or joins the one the person made, and gives any box it sends ticked.
2. A sign-in state stays usable for 14 days. A request from another site can end a sign-in under way. Calls
   to the sign-in provider have no cap. The code exchange carries no proof that the same browser began it.
3. No limit by client address on the signed-out sign-in routes.
4. The daily sign-up cap counts accounts that still exist, so make, delete, make again stays under it, and two
   sign-ups at the same moment can both pass it.
5. The session cookie has no `__Host-` name. Two sign-outs in one second leave a copied session valid.
6. With `AUTH_DEBUG` on, a refused token's issuer and audience text is logged.
7. A name or email from the provider keeps hidden direction marks and control characters.
8. A consent form drawn earlier can be posted after the pages or the person's choices changed.
9. Export, delete account and the owner's pages never ask for a fresh sign-in.

**Calls and floods**

10. No cap on calls in flight. The write limit is counted inside each service, so calls that never reach a
    service skip it. A refused call writes a full row each time. A suspended account's calls each write a row
    and refresh its details, with no bound.
11. An erase ("Stop keeping my health data") resets every limit, the import and feedback caps included.
12. A call already past its gate still writes after the account is suspended, a delete starts or a yes is taken
    back. A new yes between a take-back and its erase lets the erase remove entries logged under the new yes.
13. One `get_data` call with repeated list items can run for minutes. A food write asks USDA before its own
    checks, and the shared USDA key has no budget. A USDA reply is read whole, whatever its size.
14. A keyed write whose answer is too large to keep holds each retry for 2 seconds. The export is built whole in
    memory. Open goals have no cap, and each is worked out on every read.
15. `POST /consent` takes the account lock on every post; a no-op erase post runs up to 13 reads; neither is
    limited. The two MCP resources answer any valid token with no limit, and the exercise list opens a database
    session each read.
16. One import call can write 12,000 sets: `times` is not counted in the 1,000-set cap.
17. A crash's own text can reach the caller from one thin path. `/health`, `/ready` and the 413 answer carry no
    `nosniff` or `no-store`.

**The account pages and the owner's tools**

18. A second Delete press while the first runs gets a false "Not finished" and releases the first press's hold.
19. A suspended person cannot use either take-back.
20. An old suspend form sent after a lift suspends the account again. `/owner/accounts` reads every account.
21. The feedback delete and the close command leave no record. The close command takes one bare number.
22. Food search words are kept with no end date. Clean-up runs only on traffic.

## Decisions

A cap's value is in "Caps". "Existing words" means a refusal or page text that is in the code today, unchanged.

### One object per app

D1. One object holds every in-memory count of this item: the slots, the windows, the USDA budgets, the carried
    times, the sign-in gates and the sign-up book. `create_app` builds it once and hands it to `web.routes`,
    `build_server`, the lifespan and the clean-up. Nothing new is module-level (the delete hold in
    `account.py` is, today, and stays). A web or MCP request wrapper that cannot find the object raises. A
    direct service call (a test, the close command) runs without it: no budget, no carried times, as today.
    In-memory counts start empty at a restart: see "Known limits".

### Phase 1: calls and floods

D2. **Calls in flight (10).** A call takes a slot before any of its work.
    - An MCP call's slot is keyed on the token's subject and taken before the schema check and the gate's
      first database read. A refusal returns before any call-log row is written.
    - A web post's slot is keyed on the account id as the cookie holds it, inside the forgery check: no read,
      nothing cleared. A person's web posts get `WEB_SLOTS` of their own. A person's two kinds of slot
      together are fewer than the app's, so one person cannot hold every slot. If the pool is ever set
      smaller, a person's slots are cut to keep that true, never below 1 a door: the web's to at most the
      app's less 2, then MCP's to at most the app's less 1 less the web's. With fewer than 3 app slots it
      cannot be kept, and the start-up log says so.
    - The app's slots are pool plus overflow, less the exports that may run at once (each holds a
      connection while its file is written), less `RESERVED_SLOTS`; never fewer than 1.
    - A call with no free slot waits, then is refused: on MCP with the existing `database_unavailable`; on
      the web with a new 503 page and `Retry-After`: "Busy", "Spotter is handling too many requests right
      now, so nothing was saved.", "Try again in a minute." A slot refusal writes no row: it is counted in
      memory and logged in one warning line a minute.
    - These take no slot, so this limit can never refuse them: the two take-backs, delete account,
      `/consent`, sign-out, the export (it has its own gate) and the owner's routes (a person who is not the
      owner keeps getting the 404). Which routes those are is read from the routes table, before any
      wrapping.
D3. **Limits counted in memory (10).** A sliding window per account, shared by MCP and the web, counts writes
    and reads after the gate has found the account and before the call's row is started, so every call of an
    account is counted, the ones that never reach a service included. `find_food`'s own limit is counted the
    same way, before its row. The database counts in the services stay as the floor after a restart. A call
    over a limit gets the existing `too_many_writes` or `too_many_reads`. A keyed send over the limit is
    first looked up, read only, for its kept answer. Refused calls write a sparse row: one a minute per
    account, function and error code at each door, so two a minute at most. A caller with no account keeps
    its existing answer whatever the count.
D4. **A suspended account's calls (10).** No userinfo lookup, the existing suspended answer whatever the count,
    and the sparse row of D3. They are counted in a window of their own, so a lift does not find the account
    over its limits; its sparse rows are left out of the database counts for the same reason.
    `users.refresh_user` stays, and runs only while that window is under the read limit.
D5. **The erase resets nothing (11).** The windows are keyed by account and end only by time. The erase
    carries the times of the erased imported rows and feedback notes into memory before its transaction
    commits, and the import and feedback caps count them. Their refusals keep their words.
D6. **The re-check under the lock (12).** For a write that came through MCP or a web post, `lock_user` checks
    again what the door that let the call in had checked. It runs after the look-up of an existing key (a
    repeat keeps its answer) and before a new key row is made. The needs are not listed by hand: an MCP write
    carries what the MCP gate needs, and a web post carries what the gates wrapped round its route in
    `routes()` need. The assistant's delete switch is not carried: `delete_entry`, the only write the switch
    can refuse, checks it today on the row `lock_user` returned, in the same transaction
    (`app/services/entries.py:236-246`), and a new test pins that. Checking
    it in `lock_user` as well was built and changes the answer an existing test holds
    (`tests/test_hardening.py:352`): not taken. So a take-back needs box 1 and no delete started; delete account needs nothing (the
    delete mark is its own doing); a log write needs an active account, no delete started and boxes 1 and 2.
    The owner's routes are out of it: they lock the account acted on, not the owner's. A direct service call
    re-checks nothing. A call that fails writes nothing: MCP answers the existing suspended or consent
    refusal, the web sends the person to `/today`, and the erase page lets that failure through, never
    drawing Settings over it. The call's context is reset in a `finally` on both paths. A test walks every
    POST route and holds its needs against its gates. A read, and a kept answer sent again, are not
    re-checked: see "Considered and left out".
    **Note, 2026-12-25.** "A direct service call re-checks nothing" was so of the stores of before the move. The
    stores the site uses ask on every write whether the account is active and has given its consents, so such a call
    for a suspended account is refused and writes nothing. The owner's yes to the test's change: the same day.
D7. **A yes that came back (12).** After a take-back, the erase checks under the lock whether box 2 is given
    again. If it is, nothing is erased: the call is logged as refused, its form key is freed, and the person
    sees the existing "Your health log was not erased. Press Stop keeping my health data again." with a 409,
    on Settings, or on the suspended page for a suspended person.
D8. **`get_data` lists (13).** Each list is read once in the order sent: an exact repeat is dropped. A repeated
    problem is reported once. A list stops checking once its bad items reach the number of values that list
    can name; `group_by` stops the same way, and at its first repeat, with its existing refusal. No number is
    added there: every bound is the length of a list the code already has. A list of values of the wrong type
    is refused by the schema before any of this, and that refusal, unknown names included, stops listing
    problems at the count the
    import preview already uses, `PROBLEMS_SHOWN`. Measured on the scratch copy with a 1 MiB list of numbers:
    before, the call took 4.7 s and its answer was 139 MB; after, 0.5 s and 1,325 bytes.
D9. **USDA (13).** A food write runs every check that needs no lookup first, and asks USDA nothing when one
    fails. Requests are counted before they are sent, for the process and per account. Over a budget the write
    answers the existing `usda_unavailable` and `find_food` its existing note, with no request made, and the
    call's row notes which budget. A reply is read up to a byte cap; a longer one is the existing `bad_reply`.
    The size of each reply that is read goes in an INFO line, a reply over the cap as "over cap", on a
    logger of its own, `spotter.usda.size`: an existing test reads every line of `spotter.usda`. A reply
    that is an error status has no body read and no line. The size is never on the call's row: the row's
    note is pinned by seven existing assertions. The process's budget is looked at before the
    account's, so a refusal by the first spends nothing of the second.
D10. **A kept answer too large to keep (14).** When `settle` cannot keep an answer, the key row's time moves
    back by `ANSWER_LOST` (60 seconds of the key's day), so the next send answers at once.
D11. **The export (14).** Rows are read in batches inside one transaction (on Postgres read only and
    repeatable read, so every batch sees one snapshot while the person keeps logging) and written as read, into
    a zip in a folder of the app's own; nothing holds a whole table or a whole file in memory. The file is served from disk and removed when sending ends, fails or the reader goes away;
    anything left in that folder is removed at start. Only the server's own user can read the folder
    (mode 0700, set each time) and its files (each made new with 0600), and a file is removed on every path
    after it is made, a failed look at its size included. The export
    gate is held until the file is written.
    `web.export_zip` keeps its signature, and the page keeps reading through `services.export_data`.
    Measured on the scratch copy with 40,000 food rows and 40,000 sets: 82 MB at peak before, 5 MB after.
D12. **No-op posts (15).** A `/consent` post from an account whose ticked boxes are all given already redirects
    with no lock and no write. A post that would give a box (a stale one of D24 included), and an erase post
    with box 2 not given, are counted per account in a window of their own with the write limit's numbers,
    and refused past it with the existing "Too many changes" page. An erase post with box 2 given is never
    counted and never refused. A new person's first yes is not counted by this limit.
D13. **The two resources (15).** They stay open to any valid token. The exercise list is cached per server
    after the first good read. Each read is counted per token subject with the read limit's numbers; over it
    the read fails with the existing `too_many_reads` words. `tools/list` is untouched.
D14. **Crash text (17).** `SpotterServer.call_tool` answers the existing `internal_error` for an error raised
    by the library's unexpected-error class and for one raised by Spotter's own steps before the wrapper; a
    test plants an error with a sentinel at each step. "Unknown tool" stays.
D15. **Headers (17).** `/health`, `/ready` and the 413 carry `nosniff` and `no-store`.

### Phase 1: sign-in and sessions

D16. **The held new person (1).** Five rules.
    - The hold ends `HELD_SECONDS` after the sign-in.
    - A held post joins an existing account only when that account is younger than `JOIN_SECONDS` (a double
      post of box 1 must keep working).
    - A held post that joins records choices only when the account has no box 1 yet; otherwise it only signs
      in.
    - A hold is refused when the person's account was deleted by this process at or after the hold's sign-in
      time. A delete is remembered before its transaction commits and forgotten again if the commit fails;
      the hold is checked under the lock that makes the account, and again just before the account's own
      commit. A sign-in after a delete is stamped later than that delete, as a sign-in after a sign-out is
      today. The remembered deletes are dropped once older than `HELD_SECONDS`.
    - The keep-me-signed-in tick is taken from the sign-in itself, never from the form: the form can drop it
      and cannot add it.
D17. **The sign-in state (2).** In this order, before the address count of D19:
    - A request to `/sign-in/go` from another site (`Sec-Fetch-Site` of `cross-site` or `same-site`) is sent
      to `/sign-in` and writes nothing.
    - A callback that is not a page load (`Sec-Fetch-Dest` sent and not `document`) fails and leaves the
      pending state where it is. Any other callback uses the state once, as today.
    - A HEAD on either route is answered without running it.
    Then the callback refuses, before any exchange, a state older than `STATE_SECONDS`. The age is measured
    from the start time a signed-in start (D31) stores beside the state, and, where there is none, from the
    time the cookie holding the state was signed. The stored start time goes when the state goes.
D18. **Exchanges (2).** At most `EXCHANGES_AT_ONCE` in flight and `EXCHANGES_A_MINUTE` started a minute, failed
    ones counted. Over either: the existing sign-in failed page, no call to the provider, and one warning
    line a minute.
D19. **By address (3).** Every start of a sign-in (a fresh one of D31 included), every callback, and a held
    person's `/consent` post are counted per client address. Over the limit: 429 with the sign-in failed
    words and `Retry-After`, and one warning line a minute. The address is the one the platform's edge
    reports, an IPv6 address by its /64. No address is logged or stored. When the oldest addresses are
    forgotten to keep the map small, one warning line says so. The limit is on from the deploy; accounts
    stay closed until the live check of "Exit check" has shown it counts the right address.
D20. **The daily cap (4).** Under one lock: find the person, count, make. The count is every account this
    process made today, deleted or not, plus the accounts still there that were made today by anything else
    (a row is matched to a creation by its number and creation time together). A person who makes, deletes
    and makes again counts twice, and a delete cannot lower the count. The day is the UTC day of the
    account's own creation time. `create_user` keeps its signature, and `users._signups_today` stays the
    seam existing tests replace. A sign-up the cap refuses writes one INFO line.
D21. **The cookie (5).** `__Host-spotter_session` on an https site, `spotter_session` on plain http. Everyone
    is signed out once at the deploy. A sign-out is stamped no earlier than one second after the last one; a
    burst of sign-outs can push the stamp ahead and make that person's own next sign-in fail for about a
    minute.
D22. **`AUTH_DEBUG` (6).** The two debug lines say `absent`, `matches` or `differs` for issuer and audience,
    never their text. Scope and client id stay.
D23. **Hidden characters (7).** A provider's name and email lose every control character and the direction and
    invisible marks (U+061C, U+200B, U+200E, U+200F, U+202A to U+202E, U+2060, U+2066 to U+2069, U+FEFF).
    U+200C and U+200D stay: real names use them. Text typed in the app is not part of this.
D24. **The form as drawn (8).** The consent form carries a hidden `drawn` field: the policy date it was drawn
    with and, for an account, the id of its newest choice, read in one query with the
    choices the form shows.
    - For an account the comparison runs inside `consent.agree`, after its lock. A form whose ticked boxes
      are all given already is never stale: it is the no-op of D12, so a double press still lands as before.
      Otherwise a form that is behind records nothing, and the page draws the form again with a 409 and one
      line: "This page is out of date. Check your choices and save again."
    - For a held new person the policy date is compared before the account is made: the same 409 and line,
      and the hold stays.
    - A post with no `drawn` field is taken as before: the fallback for a form drawn before the deploy.
D25. **Measure lines.** INFO lines are always written, to set the caps from: the state's age at the callback,
    the hold's age at box 1, the age of a row a held post joined, each exchange's duration. None holds an
    address, a token, a state, an email or a name.
D26. **PKCE (2).** Built behind a setting, `SIGN_IN_PKCE`, read in `app/config.py`, off unless set. When on,
    `/sign-in/go` makes a verifier, keeps it in the session beside the state and sends its S256 challenge;
    the callback sends the verifier with the code. It is turned on at the live check, while accounts are
    closed. If the owner's sign-in then fails, it is turned off again and noted; if it works, it stays on.
    It is built against the pinned SDK's own parameters, with tests for both settings.

### Phase 1: the account pages

D27. **Delete, pressed twice (18).** The hold is test-and-set: only the first press releases it. While an
    account's delete runs, a second press, the delete gate and a sign-in for that account all get a page with
    a 409: "Being deleted", "Your account is being deleted now.", "Nothing more to do here.
    Once it is done, everything you logged is gone." Sign out is on it where there is a session to end.
    `finish_deletes` claims the same hold around each account
    it finishes, so the callback, the start and the clean-up go through one claim. A sign-in makes that one
    claim and reads the account again under it, never a look and then a claim; for an account that is not
    marked it lets the claim go before the sign-in goes on. At a sign-in the page has no Sign out: the
    session is ended already. The hold is looked at
    before the fresh sign-in check of D31, so a second press is told the truth whatever its sign-in's age.
    The close command runs in its own process: see "Known limits".
D28. **Take-backs while suspended (19).** Both take-backs work for a suspended account, and the suspended page
    shows them. Accounts from before consent: no code; that none is left without a yes is verified before
    accounts open.
D29. **The old suspend form (20).** The form carries `drawn`, the id of the account's newest suspend or lift
    record, read in the same query as the status the form shows. It is compared under the account's lock. A
    form that is behind changes nothing and says so. No `drawn` field: taken as before.
D30. **`/owner/accounts` (20).** It shows the newest `ACCOUNTS_SHOWN` accounts and says so; the totals come
    from counts; `?account=N` shows one account and its form.

### Phase 2

D31. **A fresh sign-in (9).** Export, delete account and every owner route, pages and posts, need a sign-in no
    older than `FRESH_SIGN_IN_SECONDS`, by Spotter's own sign-in time.
    - A stale one is sent to `/sign-in?to=N`. For a signed-in person that page says "Sign in again", "For
      this, Spotter asks you to sign in again." and "Tick Keep me signed in again if you want it on this
      device."; for anyone else it is the plain sign-in page.
    - Then the provider, asked with `max_age=0` through a function of its own (`sign_in_url` is unchanged),
      then back to the action: the Delete page for a delete, whatever the account's boxes or status; the page
      Export is on for an export (Settings, the suspended page, or the consent page for a person with no box
      1 yet). A post is never replayed.
    - The account that asked is kept beside the state and goes when the state goes. A sign-in that comes
      back for another account, for a new person, or with no asking account kept, is an ordinary sign-in:
      the action is dropped and it lands where any sign-in would, the consent page included. (The second
      pass let a state with no asking account keep its action, to pass two cases of the proof's own test
      that plant a state by hand; the build's tests plant the asking account with it.)
    - The check runs when the Delete page is opened as well as when it is posted, so Delete is pressed once;
      and outside the export's own gate, so a stale press costs none of the hourly exports.
    - On owner routes the owner check runs first, before the consent gates as well. The two take-backs ask for none: a take-back stays one
      press.
    - Each time a fresh sign-in is asked for, one INFO line names the action.
    Whether Google itself asks again is outside Spotter's control and is said in "Known limits".
D32. **Food search words (22).** A search or a food last fetched from USDA more than `usda.CACHE_DAYS` ago is
    deleted in the hourly clean-up. A food stays while any entry names it, and a food fetched again or named
    by a new entry while the clean-up runs stays too. On Postgres that takes three things, each in the
    Postgres run: the clean-up picks its rows under a lock that skips rows in use; in the same transaction it
    deletes them with the age and the entries checked again on each row; and a food write (`log_food`, the
    only write that puts a USDA food's id on an entry, and `save_food`) holds a share lock
    on the cached food it uses until it commits. A write that finds its food gone under that lock rolls
    back, fetches the food again outside the lock and runs once more, going on with whatever the second
    fetch gives; that fetch is a second USDA request and counts in both budgets of D9. (Putting the food
    back from the write's first read was built and breaks an existing migration test: not taken.) A row
    the pick skipped is taken at a later clean-up. The delete statement runs even when the pick is empty.
    Only the two food caches' deletes change: the clean-up's other four deletes keep their one statement
    (the second pass changed all six through a shared helper; the build does not). A timer runs
    the clean-up every `SWEEP_RETRY_MINUTES` while the server runs, traffic or not. At shutdown the timer is
    stopped; a clean-up already running ends with the process and its open transaction is rolled back by the
    database.
D33. **The policy words.** The four `/privacy` lines of "Policy words" change, the policy date moves to the day
    of the merge, and no choice is asked again: the change shortens what is kept. The 30 is passed to the
    page beside `POLICY_NUMBERS`, not in it. `/privacy` promises a notice before a change to what Spotter
    keeps: who must be told is checked before the merge and said in the build log.
D34. **Sets in one import (16).** Sets are counted after `times`. The cap and its words do not change. The
    description's "send times for sets that repeat" stays: it costs a refused call and a retry, no data.
D35. **The owner's record (21).** A feedback delete leaves one `del_note` row per note. The close command
    leaves one `close` row per account, with no owner on it, shown as "The close command", written in the
    same transaction as the delete mark, or by itself when the account was marked already and has no such
    row; never a second one. Migration `0019`
    widens the action rule and lets `by_account_id` be empty. Views are not recorded. `/privacy` already
    says such a record is kept, with the account number, the action and the date.
D36. **The close command (21).** A bare number is a dry run: it prints the account's number, joined date, last
    seen, entry count and status, "Nothing done.", and the command with a code made from that account. Closing
    needs `N --confirm CODE`. A wrong code closes nothing and exits 2.
D37. **Open goals (14).** `set_goal` refuses a new goal, and a reopen, when `GOALS_OPEN` are open already:
    "100 goals are open, the most an account keeps. Nothing was set." with the fix "Mark a goal hit or dropped
    (goal_id and status), then set this one." Its code is `too_many_goals`, built by a helper of that name
    in `goals.py` (the test's table reads the name). The Goals page says, for a new goal and for a reopen:
    "100 goals are open, the most an account keeps: mark one hit or dropped, then set this one." The
    description does
    not change. This is the item's only new text for an assistant: without it one account's Goals page can
    hold a worker for seconds on every read. It needs two edits to `tests/test_web_goals.py` (see "Tests").

### Considered and left out

Each is tracked for a later item.

- **`form-action` in the page policy.** The sign-in and sign-out forms redirect to the provider; the later hops
  need a browser trace. A miss breaks sign-out, and no way to inject markup into a page was found.
- **Signing out also stopping the assistant.** By design today, and Settings and `/privacy` say so.
- **Stopping the stored name or email.** The email is how the promised notices are sent.
- **Re-checking a read, or a kept answer sent again, before it is sent.** A call let in a moment before a
  suspension or a take-back still answers once.
- **Checking the provider's own sign-in time** after a fresh sign-in is asked for.
- **A marker that ends sessions by count, not by time, and a stored sign-up counter.** Each is a column or a
  table; the second is the answer once there is a second process.
- **The address limit on every route**, a cap on the list of closed goals, and an in-flight limit on page
  reads.
- **SQLite reusing a deleted account's number.** Live is Postgres, whose numbers are not reused.
- **`users.user_for_identity`.** No app code calls it; many tests do.
- **Hidden characters in text typed in the app.** A refusal there is new text an assistant reads.
- **Recording the owner's page views. An invite list.**
- **The consent reviews' leftovers** and the clean-up group (`calllog.room`, `calllog.unnote`).

## Caps

None is measured from real use: there is none yet. Each is a named constant with its reason, starts loose, and
is revisited from the line named.

| Cap | Start | Why this value | Revisited from |
|---|---|---|---|
| Slots per person, MCP | 4 | 5 calls in one turn is the most seen in 500 recorded runs: the fifth waits its turn, it is not refused. 4 and 1 stay under the app's 6 | The slot warning of D2 |
| `WEB_SLOTS` per person | 1 | A person's writes already run one at a time under the account's lock; a second post waits | The same |
| Slots for the app | 6 | Pool plus overflow (10), less `EXPORTS_AT_ONCE` (2), less `RESERVED_SLOTS`: all existing settings but the last | The same |
| `RESERVED_SLOTS` | 2 | Connections no call or post can take. The take-backs, delete, consent, sign-in, sign-out, the owner's routes, the clean-up and page reads share them: shared, not one each. A request that finds both busy waits the pool's 10 s | The same |
| Wait for a slot | 10 s | `db.POOL_TIMEOUT`, an existing setting | The same |
| `STATE_SECONDS` | 3,600 | A sign-in with a second step takes minutes; an hour is loose and ends the 14 days | The state-age line of D25 |
| `HELD_SECONDS` | 3,600 | The three policy pages hold about 5,040 words: an hour is 84 words a minute | The hold-age line of D25 |
| `JOIN_SECONDS` | 15 | A double press lands within the slowest account write, bounded by the 10 s pool wait | The joined-row line of D25 |
| `EXCHANGES_AT_ONCE` | 8 | Attack only. Each lasts at most 15 s. The provider allows 6,000 requests a minute | The duration line of D25 |
| `EXCHANGES_A_MINUTE` | 60 | Attack only. Far above any day's sign-ups while the daily cap is small | The warning of D18 |
| `ADDRESS_LIMIT` in `ADDRESS_WINDOW` | 60 in 10 minutes | A sign-in costs 2 or 3 counts, so 20 sign-ins from one address; phone carriers share addresses | The warning of D19 |
| `ADDRESSES_TRACKED` | 10,000 | Memory only: the oldest are forgotten | The forgetting line of D19 |
| `REFUSAL_LOG_SECONDS` | 60 | Log volume, not a security cap | Not revisited |
| `WINDOWS_SWEEP_AT` | 1,000 | Memory only: once this many accounts' windows are held, the ones with nothing recent are dropped | Not revisited |
| USDA requests, process | 950 an hour | USDA's own limit per key is 1,000; the rest is headroom below it | The budget note of D9 |
| USDA requests, account | 90 an hour | One largest food write: 30 foods, 3 tries each | The same |
| `READ_MOST` | 1 MiB | The size of Spotter's own largest request; test replies are about 6 KB | The reply-size line of D9 |
| `FRESH_SIGN_IN_SECONDS` | 900 | Long enough to finish an export or a delete after signing in | The line of D31 |
| `ACCOUNTS_SHOWN` | 200 | A page size | The page's own total |
| `GOALS_OPEN` | 100 | At 100 open goals `get_goals` takes 0.06 s and the Goals page 0.44 s. The most a test makes is 11 | The count of `too_many_goals` in the call log |
| Daily sign-ups | The owner's number | Set by him when accounts open | The line of D20 |

Existing numbers reused, unchanged: the write limit (120 in 10 minutes) for D12, the read limit (300 in 10
minutes) for D4 and D13, the import and feedback caps for D5, the 1,000-set cap for D34, `usda.CACHE_DAYS`
(30) for D32, `PROBLEMS_SHOWN` (3) for D8.

## Policy words

`app/templates/privacy.html` and appendix A of `consent-and-policy.md`, with a dated note there (one against
its decision 18, "No timer").

| Line | Now | New |
|---|---|---|
| 132 | The search words are kept with no end date. | The search words and the foods that came back are removed at the first clean-up after 30 days have passed since Spotter last looked them up at USDA. A food stays while an entry in any account uses it, hidden entries included. |
| 147 | Food search words: with no end date. | Food search words and the foods that came back: until the first clean-up after 30 days have passed since Spotter last looked them up at USDA. A food stays while an entry in any account uses it, hidden entries included. |
| 153 | Clean-up runs only while Spotter is in use. If no one uses Spotter for a while, a row stays past its limit until the next clean-up. | Clean-up runs by itself while Spotter's server runs. If the server is stopped, or a clean-up fails or does not finish, a row stays past its limit until a later clean-up removes it. |
| 186 | Food search words, which never had an account on them. | Food search words and the foods that came back, which never had an account on them, until the first clean-up after 30 days have passed since Spotter last looked them up at USDA. A food stays while another account's entry uses it, hidden entries included. |

The 30 is filled from `usda.CACHE_DAYS`, never typed. Line 153 is true of every clean-up on the page: the timer
runs the whole sweep. The date at the top of `/privacy` and the same date on `/terms` move with it.

`ASK_AGAIN_BEFORE` stays 2026-12-05.

## What exists (read on `26b5b7f`)

- Sign-in: `app/web.py:281` `SESSION_COOKIE`; `:287` `SIGNED_IN_AT`; `:1645-1657` `sign_in_go`; `:1660-1711`
  `callback`; `:1714-1720` `mark_signed_out`; `:1941-1947` `held_identity`; `:1980-1984` `held_too_late`;
  `:1987-2011` `make_account`; `:2021-2060` `consent_page`. `app/users.py:44-51` `_clean`; `:167-179`
  `signups_closed`; `:212-226` `_create`. `app/auth.py:220-228`, `:263-268` the debug lines.
  `app/web_auth.py:64` `sign_in_url`, `:106-113` the exchange, `:121` `delete_identity`.
- Limits: `app/services/common.py:17-25`, `:372-427` the write and read limits and their words; `:228-231`
  `lock_user`; `:291-369` the kept answers and `settle`; `:89-92` `ANSWER_MAX`, `ANSWER_LOST`.
  `app/mcp_server.py:343` `database_unavailable`; `:577-595` the schema refusal; `:648` `SpotterServer.call_tool`;
  `:734-802` the wrapper and its gate; `:953`, `:973` `build_server`; `:1614-1652` the resources.
  `app/calllog.py:65` `NOTES_MAX`; `:126-196` `start`, `refused_row`, `finish`; `:209-229` `start_sweep`;
  `:257`, `:277` the clean-up. `app/db.py` the pool: 5, overflow 5, wait 10 s.
- Services: `app/services/data.py:295-423` the list checks; `app/services/fields.py:185-239` `_each`;
  `app/services/food.py:432-446`, `:524-534`, `:704-740`; `app/services/usda.py:60` `CACHE_DAYS`, `:115-125`
  `_open`, `:204-214` the cache; `app/services/account.py:457-495` `deleting`, `finish_deletes`, `:499-531`
  `purge`; `app/services/consent.py:98-113` `agree`; `app/services/imports.py:91-92`, `:577-584`, `:638`,
  `:834-842`; `app/services/feedback.py:81-89`; `app/services/export.py:147-231`;
  `app/services/goals.py:789`, `:870-909`; `app/services/owner.py:197-221` `set_account_status`.
- Pages: `app/web.py:1051-1056` `too_many`; `:1128-1198` the export gate; `:2063-2122` the erase; `:3864`
  `export_zip`; `:3921` `delete_account_page`; `:4090` `suspended_page`; `:4176` `OPEN_WHEN_SUSPENDED`;
  `:4179-4187` `delete_gated`; `:4249-4335` `routes`. `app/main.py:164-169` `_too_large`; `:226` the logging
  docstring; `:253-254`, `:335-339` `/health`, `/ready`; `:376-418` the lifespan; `:421` `create_app`.
- `app/close_account.py:45` (it calls `account.finish_one`). `app/models.py:505` `usda_fdc_id` (no foreign
  key), `:563-570` `usda_search`. The migration head is `0018`.

## What changes

30 files on the scratch copy after its second pass: 2,140 lines added, 437 removed, outside the tests. A star marks a file more than
one package touches; `app/web.py` is touched by all six.

| Package | Files |
|---|---|
| A | `app/services/common.py`*, `app/calllog.py`*, `app/mcp_server.py`*, `app/web.py`*, `app/main.py`* |
| B | `app/services/data.py`, `fields.py`, `food.py`*, `usda.py`*, `export.py`, `account.py`*, `imports.py`*, `feedback.py`*, `common.py`*, `app/mcp_server.py`*, `app/web.py`* |
| C | `app/web.py`*, `app/web_auth.py`*, `app/config.py`, `app/users.py`, `app/auth.py`, `app/services/consent.py`*, `common.py`*, `app/templates/consent.html`, `app/main.py`* |
| D | `app/web.py`*, `app/services/account.py`*, `owner.py`, `app/templates/settings.html`, `suspended.html`, `_parts.html`, `owner_accounts.html`* |
| E | `app/web.py`*, `app/web_auth.py`*, `app/templates/sign_in.html` |
| F | `app/calllog.py`*, `app/main.py`*, `app/web.py`*, `app/templates/privacy.html`, `owner_accounts.html`*, `app/services/consent.py`*, `imports.py`*, `feedback.py`*, `food.py`*, `usda.py`*, `goals.py`, `app/models.py`, `app/close_account.py`, `migrations/versions/0019_owner_record.py`, `docs/contracts/consent-and-policy.md` |

## Packages and build order

One builder a package, one after another: almost every package touches `app/web.py`. A commit a package.

| Phase | Package | Decisions | Main files |
|---|---|---|---|
| 1 | A. Calls and floods, the doors | D1 to D4, D6, D10, D13 to D15 | `app/services/common.py`, `app/calllog.py`, `app/mcp_server.py`, `app/web.py`, `app/main.py` |
| 1 | B. Calls and floods, the services | D5, D7, the erase half of D12, D8, D9, D11 | `app/services/data.py`, `fields.py`, `food.py`, `usda.py`, `account.py`, `imports.py`, `feedback.py`, `export.py`, `common.py`, `app/mcp_server.py` (the schema refusal), the erase and export routes in `app/web.py` |
| 1 | C. Sign-in | D16 to D26, the consent half of D12 | `app/web.py`, `app/web_auth.py`, `app/config.py`, `app/users.py`, `app/auth.py`, `app/services/consent.py`, `app/services/common.py`, `app/templates/consent.html`, `app/main.py` (a docstring) |
| 1 | D. The account pages | D27 to D30, and the remembered deletes of D16 | `app/web.py`, `app/services/account.py`, `app/services/owner.py`, four templates |
| 2 | E. A fresh sign-in | D31 | `app/web.py`, `app/web_auth.py`, `app/templates/sign_in.html` |
| 2 | F. Policy and records | D32 to D37 | `app/calllog.py`, `app/main.py`, `app/web.py`, `app/templates/privacy.html`, `owner_accounts.html`, `app/services/consent.py`, `imports.py`, `feedback.py`, `food.py`, `usda.py`, `goals.py`, `app/models.py`, `app/close_account.py`, `migrations/versions/0019_owner_record.py`, `docs/contracts/consent-and-policy.md` |

After each phase: a review on a frozen copy, then one fix round. Every builder and reviewer replaces the
outside world at the existing seams: `web_auth.delete_identity`, the code exchange, USDA's `urlopen`.

## Tests

New tests, one file a package, each test red on `26b5b7f` where its fault exists (a guard that is green there
says so in its name or docstring). The scratch copy holds 206 of them, in eight files of its own.

| File | Package | What it proves |
|---|---|---|
| `tests/test_flood_doors.py` | A | Slots on both doors and who takes none; one person cannot hold every slot; the windows count every call; sparse refused rows; a suspended account's window; the re-check under the lock from each route's gates, walked over every POST route; the aged key row; the resource limit; no crash text; the three headers |
| `tests/test_flood_services.py` | B | The erase resets nothing; a yes that came back; list repeats and the schema refusal's bound; USDA checks first, the two budgets, the byte cap; the export in batches, its file gone after every ending; no-op erase posts |
| `tests/test_sign_in_rules.py` | C | The hold's five rules; the state's age and the three request checks before the address count; exchanges; the address limit; the daily cap with a make, delete, make; the cookie name and the sign-out stamp; the debug lines; hidden characters; the form as drawn, a double press included; the measure lines; PKCE on and off |
| `tests/test_account_pages.py` | D | Delete pressed twice, the gate and a sign-in meanwhile; take-backs while suspended; the old suspend form; the accounts page's limit |
| `tests/test_fresh_sign_in.py` | E | Each route that asks, the landings, no export spent, the owner check first, the take-backs never asked |
| `tests/test_policy_records.py` | F | The clean-up of old foods and the timer; the four lines; sets after `times`; the two record rows; the close command's dry run and code; the open-goals cap |

Edits to existing tests. Each needs the owner's yes by this exact text. How far the list is proven complete:
by two whole-suite runs with these and no other, the first pass's (8,867 passed, edit 10 apart) and the
second pass's with D37 on top (8,918 passed). The second pass needed no further edit. On the scratch copy
edits 8 and 9 differ from the text below only in a comment, one test's name and the file two new tests sit in.

1. `tests/test_web.py:828` (D21: the test lowercases the header and the name now has a capital)
   - Now: `    assert header.startswith(web.SESSION_COOKIE + "=")`
   - New: `    assert header.startswith(web.SESSION_COOKIE.lower() + "=")`
2. `tests/test_auth.py:481` (D22 forbids the text the line asked for)
   - Now: `    assert ISSUER in message and RESOURCE in message and "openid profile email" in message`
   - New, two lines: `    assert "iss=matches aud=matches" in message and "openid profile email" in message` and
     `    assert ISSUER not in message and RESOURCE not in message`
3. `tests/test_auth.py:495` (the same)
   - Now: `    assert "InvalidAudienceError" in logs.text and "https://other.example/mcp" in logs.text`
   - New: `    assert "InvalidAudienceError (iss=matches aud=differs)" in logs.text and "https://other.example/mcp" not in logs.text`
4. `tests/test_auth.py:502` (no value is logged, so nothing is cut)
   - Now: `    assert "a" * 200 not in line and "b" * 200 not in line and "(cut)" in line`
   - New: `    assert "a" * 8 not in line and "b" * 8 not in line and line.endswith("(iss=differs aud=differs)")`
5. `tests/test_account_status.py:263` (D28 opens two routes to a suspended person)
   - Now: `OPEN = {"/settings/export", "/settings/delete"}  # decision 16`
   - New: `OPEN = {"/settings/export", "/settings/delete", "/settings/stop-assistant", "/settings/stop-health"}  # decision 16, and 13e`
6. The migration head, `"0018"` to `"0019"`, in ten lines of nine files (the new migration):
   `tests/test_consent_schema.py:58` and `:164` (there `== UP` becomes `== "0019"`), `test_edit_history.py:1425`,
   `test_feedback.py:213`, `test_hardening_schema.py:38`, `test_macros_schema.py:119`, `test_routines.py:1348`,
   `test_schema.py:603`, `test_switch.py:522`, `test_units.py:837`.
7. `tests/test_hardening_schema.py:998` (the revisions before `0019` must not count its change)
   - Now: `    return [d for d in diffs if not is_0018(d)]`
   - New: `    return [d for d in before_0019(diffs) if not is_0018(d)]`, and a new helper `before_0019` under it.
     It drops one entry and nothing else, `owner_action.by_account_id` going from required to may be empty,
     and holds that there is exactly one such entry while the `owner_action` table exists and none at a
     revision before `0018`, where the whole table is still to add:

     ```python
     def before_0019(diffs: list) -> list:
         """compare_metadata's list at a revision before 0019, less 0019's own entry and nothing else: owner_action.
         by_account_id going from not nullable (the database) to nullable (the models). Exactly one such entry while
         owner_action exists (0018); none before 0018, where the whole table is still to add."""
         def is_0019(d) -> bool:
             return (isinstance(d, list) and len(d) == 1 and d[0][0] == "modify_nullable"
                     and d[0][2:4] == ("owner_action", "by_account_id") and d[0][5] is False and d[0][6] is True)
         table_to_add = any(not isinstance(d, list) and d[0] == "add_table" and d[1].name == "owner_action" for d in diffs)
         found = [d for d in diffs if is_0019(d)]
         assert len(found) == (0 if table_to_add else 1), diffs
         return [d for d in diffs if not is_0019(d)]
     ```
8. `tests/test_close_account.py` (D35 and D36 change what the command does)
   - A new helper `confirmed(user_id)` that returns the number, `--confirm` and the code:

     ```python
     def confirmed(user_id: int) -> tuple[str, str, str]:
         """The close command's three words for this account: its number, --confirm and the code its look shows (13h)."""
         with db.session_scope() as s:
             return str(user_id), close_account.CONFIRM, close_account.confirm_code(s.get(User, user_id))
     ```
   - Seven calls, lines 67, 83, 107, 123, 135, 144 and 152: `run(capsys, str(person.id))` becomes
     `run(capsys, *confirmed(person.id))`.
   - Line 155. Now: `    assert record == [("suspend", person.id, None)]`.
     New: `    assert record == [("suspend", person.id, None), ("close", person.id, None)]`.
   - The same test's name ends `..._and_no_record_row_is_written`. New ending: `..._and_one_close_row_is_written`.
   - Nothing else in this file changes: the new tests of the dry run and of a wrong code go in
     `tests/test_policy_records.py` (the scratch copy had added them here).
9. `tests/test_inputs.py`, one line added as the first line of `test_the_sweep_through_mcp` (after line 476) and
   of `test_the_sweep_through_every_form` (after line 692). The two sweeps reset the write limit between
   steps by emptying the call log; D3's count is in memory and is not emptied with it, so without the line
   the first sweep is refused about 2,200 times with `too_many_writes` and the second about 240 times with a
   429. Run on the scratch copy without the two lines, each fails:
   `AssertionError: log parts.0.distance_km=[1]: code too_many_writes` and
   `AssertionError: /entries/food_entry/1/edit fat_g='1_0': taken (429 )`.
   - New: `    monkeypatch.setattr(common, "WRITE_LIMIT", 10 ** 6)  # the window in memory is not emptied with the call log`
10. `tests/test_web_goals.py`, two edits (D37: the file's own rule is that a refusal `set_goal` gains gets a
    line in its table; a form row cannot first make 100 open goals, so a new test drives the page's line)
    - A line added as the first entry of `SERVICE_REFUSALS` (after line 671):
      `    ("too_many_goals", "too_many_goals", None): [("too_many_goals", None)],`
    - Line 565. Now: `    assert {key for key, _ in driven} == set(web.GOAL_ERROR_WORDS)`.
      New: `    assert {key for key, _ in driven} | {("too_many_goals", None)} == set(web.GOAL_ERROR_WORDS)`.

Faults of the first proof copy, each fixed and tested in the second, and not to be built again: a web write
skipped D3's look-up of a kept answer and its sparse row; the close row for an account already marked was
written outside the account's lock; a sign-in could fall between the look at the delete hold and the
clean-up's claim; the list checks of D8 turned every item to text before the repeat check; the owner check ran
after the consent gates. Each gets a test. So do an export by a suspended person and by one with no box 1,
each after a fresh sign-in, and the warning line when addresses are forgotten.

Existing tests the two proofs ran into, none of them edited, each a rule above:

| Existing test | What it holds | The rule |
|---|---|---|
| `tests/test_hardening.py:352` | A delete with the service's own check dropped answers `internal_error` | D6: no switch check in `lock_user` |
| `tests/test_usda.py:273` | It reads every line of the `spotter.usda` logger | D9: the size line has its own logger |
| `tests/test_usda.py`, `tests/test_trace.py` (seven assertions) | The whole note on a call's row | D9: no size on the row |
| `tests/test_trace.py:455-464` | A broken delete in the clean-up gives its warning | D32: the delete runs on an empty pick |
| `tests/test_hardening_schema.py`, the `0012` up, down, up test | It adds a cached food itself after a write | D32: a gone food is fetched again, never put back |
| `tests/test_consent_web.py:181-188` and the tests that replace `users._signups_today` | The cap checked again at box 1 | D20: the seam stays |
| `tests/test_consent_web.py:774` | A form drawn before a take-back, posted after it, gives nothing back and answers 303 | D12, D24: the no-op is looked at before the stale check |
| `tests/test_owner_accounts.py:101` | One account's line, exactly | D29: `drawn` travels beside the lines, not in them |
| `tests/test_web.py:704-720` | A wrong state uses the state up | D17, and "Known limits" |

One existing test can fail by chance, on `main` as on the scratch copy: `tests/test_web_account.py:640` holds
that no page of four contains "321", and each page carries the session's random form token. On the unchanged
base copy the test fails whenever that token holds 321, about once in several thousand runs by the token's
length. The second pass's first whole-suite run had one failure, in this test, and was stopped before its text was
printed; alone the test then passed 60 times of 60, and the repeated whole suite passed. It is not edited here: that is an edit to an existing
test, and the owner's call.

Without a yes to 10, D37 is left out and tracked. Without a yes to 9, D3 cannot be built as written.

## Eval

One run of the whole set (294 cases, 3 runs each) on the release's last commit, at the gate tier. No new case.
Nothing in the instructions, the function list or the resources changes (4,084 of 4,096). What an assistant
can meet differently: the open-goals refusal (D37, the only new words); a resource read over its limit fails
with the existing `too_many_reads` words (D13); a burst of calls waits, then gets the existing
`database_unavailable` (D2); a `get_data` call with repeated or wrong-typed items gets a shorter refusal (D8).
`python -m evals.need main` says yes. Its list of differences is held against the named changes: D37's two
sentences, and the words no assistant reads that it also counts (log lines, the close command's words), each
named in the build notes. Anything else on its list stops the release. `evals/need.py` is not edited.

## The Postgres run

The tests run on SQLite. Before the merge, on a local `postgres:17-alpine`, by the owner's okay, with scripts
that set the database address and drive the app's own functions:

1. `0019`: rows written at `0018` by `main`'s code; up; the build before this one draws `/owner/accounts` on
   that database; a `close` and a `del_note` row written and the same page drawn by that older build, the
   result recorded; an account with such rows deleted; down, with every old row as it was; up.
2. Two sign-ups at the same moment against a cap of 1: one account. Make, delete, make against a cap of 2:
   the cap is reached (D20).
3. A suspend, a delete mark and a take-back landing between a call's gate and its lock: nothing written (D6).
4. A yes given again between a take-back and its erase: nothing erased (D7). Two posts of one consent form,
   and of one suspend form, at the same moment: one takes effect, neither is told it is out of date wrongly
   (D24, D29).
5. A provider name with a NUL and each stripped mark: stored clean, no error (D23).
6. The clean-up's delete of old foods with an entry naming one: the named one stays; the query's plan read.
   A food fetched again, and a new entry naming a food, each landing while the delete runs: the food stays.
   A write whose food went under it fetches it again and lands. The statements are read as Postgres gets them.
7. An export while rows are written: one snapshot, read in batches (D11).
8. The joined app under pressure: every slot held and two exports being written, while a take-back, a
   delete, a consent post and a sign-in run, each finishing within the pool's wait.

## Exit check

1. Each package: its test files, plain and with `-W error`.
2. The Postgres run. Then, on the last commit after any fix: `evals.need` held against its two lists, the
   eval run, and the whole suite once on a clean export.
3. Before the merge: accounts are closed, `AUTH_DEBUG` and `SIGN_IN_PKCE` are unset, and who holds an
   account is checked for D28 and D33. Merge on the owner's word. The deploy runs `0019` and signs everyone
   out once.
4. Live, in this order: `/health`, `/ready`, `/` 200 and `/mcp` 401; `/health` and `/ready` carry `nosniff`
   and `no-store`; the owner signs in (the cookie is `__Host-spotter_session`), exports (the file arrives),
   opens an owner page, is asked to sign in again once the window has passed and lands back on it, signs
   out; a fresh assistant session lists 22 functions and logs one entry; the log shows the state-age and
   duration lines.
5. PKCE: the owner sets `SIGN_IN_PKCE`, deploys, signs in, and asks for an export once the window has
   passed (a fresh sign-in). If either fails, the setting is removed and the sign-in repeated.
6. The address check, on each of the three counted routes: the limit is reached from one machine with forged forwarding headers, alone and
   together, each in its own window, and a second network is not refused meanwhile. If a run is not refused,
   it shows which header the edge sets: the rule is fixed and the check repeated. Opening accounts without
   the address limit is the owner's call.
7. Only then the owner sets the daily sign-up number.

## Known limits

- In-memory counts reset at a restart and are kept per server process; the database counts are the floor for
  the write and read limits only. The way the server is started stays as it is until the counts are stored.
- Page reads keep their existing rate limit and the pool's own wait.
- A copied session may keep its access until it ends or is ended by a sign-out on every device.
- An erase pressed again after a failed one is counted with the no-op posts of D12.
- Spotter asks the provider for a fresh sign-in; whether Google asks for the password again is Google's choice.
  Tried by the owner on live, 2026-12-07, signed in to Google: Google asked only to pick the account, no
  password. So the fresh sign-in stops a copied cookie used on another machine, not a person at a computer
  still signed in to Google.
- The close command runs in its own process: the delete hold of D27 and the remembered deletes of D16 do not
  see it.
- Many people behind one shared address share one address count.
- Calls waiting for a slot are not counted or capped; each waits at most the pool's 10 s.
- The export folder is one folder, emptied at start: a second server process would remove the first's files.
  Its modes are set as asked; the tests run on Windows, which has no such modes, so the real ones on the
  live Linux server are not read back.
- A sign-in that passes its look at the delete hold a moment before a Delete press is told "Being deleted"
  on its next request, not at once.
- A cached food or search that a write holds while the clean-up runs is left for a later clean-up.
- A link opened from another site can still end a sign-in under way, and the person starts again: a wrong
  state uses the state up, as an existing test requires.
- A copied cookie of a new person can still sign in for `JOIN_SECONDS` after that person's account is made.
- A post already in flight when its person signs out on every device still lands.
- A consent or suspend post with no `drawn` field is taken as before.
- A consent post and a sign-out are not re-checked under the lock: a choice or a sign-out stamp can land a
  moment after a suspension or a delete starts. Neither opens anything.
- The two kept-back connections are shared, not one each: while a flood holds every slot, a burst of page
  reads can make a take-back wait the pool's 10 s.
- A suspended account that never gave box 1 is shown the suspended page in place of the consent page, so it
  cannot use the erase. No such account can be made since consent.
- The build before this one may fail to draw the owner's record once it holds a row of a new kind.
- Added 2026-12-08, after the review of the first phase: a signed-in web post that answers before its write
  (a 404 for a missing entry, a change to nothing) is not counted in the account's window of D3. Counting it
  before the page runs would need the write's own arguments to find a keyed form's kept answer, and some
  pages work those out only after reading the row. On a page that takes a slot (D2) such a post is one read
  of the person's own data at a time. On the pages D2 leaves out of the slots, the posts that change nothing
  and that D12 does not count (Stop sending to my assistant with box 3 not given; a `/consent` post whose
  ticked boxes are all given already) are one read of the person's own row each, bounded only by the pool's
  wait. Each such post needs a session and a form token, and writes nothing.
- Added 2026-12-08, with the fresh sign-in of D31: a person kept signed in who starts Sign in again and leaves it
  at the provider keeps a sign-in that ends when the browser closes, as the start rewrites the cookie without
  the keep. Finishing it with the box ticked keeps it again, as the page says.
- Added 2026-12-08, after the review of the second phase: on the owner routes the page limit is looked at before
  the owner check, as on `main` before this item. A signed-in non-owner past the page limit is answered "too many"
  there, where an address no route answers says "not found", and a non-owner's look at an owner page counts in
  that person's page limit. The page limit reads the signed-in account before it counts, so the order costs no
  read either way; it stays as on `main`. The owner pages' addresses are in the public source.
- Added 2026-12-08, after the review of the second phase: D32 names `log_food` as the only write that puts a USDA
  food's id on an entry; the undo of a food edit puts one back too. The undo takes the same share lock on the food
  while it is cached, and goes on without it when it is gone: an entry whose food the clean-up removed between the
  edit and the undo keeps its own numbers, and `get_data` shows no USDA name for it. A saved meal keeps its items'
  USDA ids in its own list, which the clean-up does not look at: a meal's item can name a food the clean-up
  removed, and the meal keeps its own numbers.
- Added 2026-12-08, after the review of the second phase: a stale owner on one account's view of `/owner/accounts`
  (`?account=N`), or posting from it, lands on the whole page after Sign in again.
- Added 2026-12-08, after the review of the second phase: with `SIGN_IN_PKCE` on, `max_age=0` is asked through
  `challenged_sign_in_url(..., fresh=True)`, not a function of its own; with it off, through `fresh_sign_in_url`.
  `sign_in_url` is unchanged either way, which is what D31's words keep.
- Added 2026-12-08, with the owner's yes to one edit of a test new in this item: the database count of D3 leaves
  out the sparse rows of the two limit refusals (`too_many_writes` and `too_many_reads`, the rows
  `calllog.refused_row` writes with no caller), as D4 leaves out a suspended account's. A call refused in memory
  then never lengthens the throttle after a restart. A whole call refused by a limit keeps its caller and still
  counts.
- Added 2026-12-08, after the re-check of the second phase's fixes: a web sign-in takes its claim on the delete
  hold before its database call waits for a worker thread, and holds it while it waits. When every worker thread is
  busy for longer than the pool's wait, that account's second sign-in or Delete press gets the Busy page.
- Added 2026-12-08, after the re-check of the second phase's fixes: `get_data`'s `totals` keeps two bounds of D8, the
  unknown names at the fields the area has and the lists of the wrong type at `PROBLEMS_SHOWN`, so a call that sends
  both can list more than `PROBLEMS_SHOWN` problems: the unknown names up to the area's fields, the lists of the
  wrong type up to three, and in each list of the right type its bad totals up to what that list can name.
- Added 2026-12-08, after the re-check of the second phase's fixes: a refused value is cut as it is written, but one
  long text inside a list or as a key is written whole before the cut, and the MCP schema refusal writes the whole
  value, as on `main`. Both are bounded by the request body limit of 1 MiB.
- Added 2026-12-08, after the re-check of the second phase's fixes: a keyed web form over the limit whose key holds
  no kept answer is refused with `key_reused` or `already_done`, and that sparse row still counts in the database
  floor of D3: one row a minute per account, function and code.
- Added 2026-12-08, after the re-check of the second phase's fixes: the Delete press takes the account's hold on the
  event loop and lets it go when its request ends. A native cancel of the request (asyncio's own, which uvicorn sends
  only past a graceful-shutdown timeout, unset by default, or at a forced shutdown) would let it go while the delete's
  database work still runs in its thread. Both happen only as the process stops, after it has stopped taking
  requests. Spotter sends no such cancel; the sign-in's hand-over is built to withstand one.
- Added 2026-12-08, on the owner's word before the merge: the policy date stays 8 December 2026 whatever the day
  of the merge, and D33's "the day of the merge" gives way. It moves once more with the final version of the
  policy texts. The owner alone holds an account on the live site, so no one else is owed the notice of D33 and
  no other account is checked for box 1 (D28).

## For the owner's yes

Given 2026-12-07, to each point below as listed, the ten test edits by their exact text included. The eval is
the whole set.

1. What is left out: the list under "Considered and left out". PKCE is in, behind a setting, tried on live
   while accounts are closed.
2. Each edit to an existing test, by exact text: the ten entries under "Tests".
3. Each cap's starting value: the table under "Caps".
4. What people will notice: everyone is signed out once; export, delete account and the owner pages ask for a
   sign-in no older than 15 minutes, and Keep me signed in must be ticked again there; a second Delete press
   says "Being deleted"; a stale consent or suspend form says it is out of date; the suspended page offers
   the two take-backs; a flood of posts gets a "Busy" page; a 101st open goal is refused.
5. The four `/privacy` lines and the policy date.
6. The costs, each said again before it starts: Docker for the Postgres run; the eval run.
7. His own steps at the live check: the sign-in, export and owner-page walk; setting `SIGN_IN_PKCE` and
   deploying; the daily sign-up number.
