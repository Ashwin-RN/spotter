# Evals

**The evals check that Spotter's instructions and schemas steer an assistant to the right call, measured
from what the server received, over repeated runs. Three clients run them: the Claude CLI, Codex and a Gemini model.**

## When evals run

Evals cost money, so the whole set runs once per release, and only when `python -m evals.need main` says yes.
Inside a build with gates (B6), the core, a smaller set of cases, runs at each gate: see "The golden package" in `evals/CASES.md`.

```
python -m evals.need          against main
python -m evals.need HEAD~1   against any commit or branch
```

- It compares what an assistant can read in this folder with the same at the other commit. That is the surface:
  - the server's instructions;
  - the function list as everyone sees it and as the owner sees it;
  - each resource with its text;
  - whoami's answer for a new account and for the owner: setup, the new account note, the time zone note. Both
    accounts are created before the first call. Where the tree has the person's choices, both have given the three yeses
    (contract `consent-and-policy.md`). So the first call reads the same on a tree from before them;
  - every string of 20 characters or more in `app/`, file by file, docstrings left out. This catches
    the notes, fix lines and plan lines that answers carry.
- The five log functions are on neither list since `log-and-guide.md`'s first deploy, so their schemas are not
  read. Their words are strings in `app/`, which the string check reads.
- Pages are not surface: `app/web.py`, `app/charts.py`, `app/templates/` and `app/static/` are left out.
- The string check is strict on purpose. A changed log message says yes too: one run too many costs
  less than a changed note that goes out untested.
- The surface is read on the stores the live site uses, as the tree's own `evals/switched.py` says them. A tree whose
  evals name no stores, as it is from before the rebuild, is read as it stands. When only `CONTEXT.md` or `playbooks/plateau.md`
  changes, the answer is no, though `guide` gives them when asked: decide that run by hand.
- A change to `evals/cases.json`, `evals/judge.py`, `evals/run.py`, `evals/recorder.py`, `evals/codex_client.py`,
  `evals/gemini_client.py`, `evals/four_weeks.py`, `evals/sixteen_weeks.py` (the four and sixteen week seeds),
  `evals/seed_rows.py`, `evals/switched.py`, `evals/switched_cases.json`, `evals/figures.py`, `evals/figures_cases.json` or
  `evals/figures_plain_cases.json` counts too. `evals/setup_cases.json` and `evals/notebook_cases.json` do not: after a change to
  one of them, decide by hand.
- The first line is `evals needed: yes` or `evals needed: no`. Each line after it names one thing that
  differs, such as `tool whoami: description`, `resource spotter://can-and-cant`, `result whoami`,
  `owner result whoami` or `result text app/services/goals.py`.
- Exit code 0 for no, 1 for yes, 2 when it could not tell, with the reason.
- It costs nothing: no assistant, no network, no open port. It takes a few seconds.
- A change to code alone, with the same words, schemas and cases, says no. The tests cover that change.

## Run them

```
python -m evals.run                      every case, 3 runs each, every run must pass
python -m evals.run --n 1                one run each: a quick check
python -m evals.run --threshold 0.66     the exit test: every case passes at least 2 of 3
python -m evals.run --case yesterday --case saved_food --keep
python -m evals.run --golden --model claude-sonnet-5-6
python -m evals.run --core --model claude-sonnet-5-6
python -m evals.run --client codex --model gpt-6-luna
python -m evals.run --client gemini --golden --n 1
python -m evals.run --case hold_plank --tool-search off --model claude-sonnet-5-6
python -m evals.run --case log_plank_minutes --transcripts --model claude-sonnet-5-6
```

| Flag | What it does |
|---|---|
| `--client C` | Who answers: `claude` (the Claude CLI, the default), `codex` (`codex exec`) or `gemini` (a Gemini model, with the runner as the MCP host). |
| `--n N` | Runs per case, each a fresh conversation. Default 3. |
| `--threshold R` | The pass rate every counted case must reach, 0 to 1. Default 1.0. Exit code 1 when any counted case is under it. |
| `--case ID` | Only this case. Repeatable. |
| `--golden` | Only the golden set: the cases with a `kind`. |
| `--core` | Only the core: the cases with `core` true, the set each gate runs. With `--case`, only the core cases named. See "The golden set". |
| `--model M` | The model, pinned by its exact name. Defaults: `claude-opus-5-5`, `gpt-6.1-sol`, `gemini-4-hydrogen`, each its client's release tier. `--model ""` uses the client's own default (not for Gemini). Each Claude run must show this model alone: see "The advisor is off, and one model a run". |
| `--effort E` | The reasoning effort every run sends: see "Clients, models and effort". `--effort ""` sends none. |
| `--switched` | The rebuild's own cases (`evals/switched_cases.json`), with the checks of their own (`evals/switched.py`), with `--client claude` or `--client codex`. |
| `--cases FILE` | With `--switched` only: this file of cases in place of `evals/switched_cases.json`, such as `evals/figures_cases.json`. See "The figures cases". |
| `--api-key-file FILE` | Claude only: pay by API credits, with the `ANTHROPIC_API_KEY` line of this file, such as `.env.evals`. Left out, the run goes on the plan the CLI is signed in to. Who pays is printed at the start and under the table. |
| `--gemini-key N` | Gemini only: which key of `.env.evals`, `GOOGLE_API_KEY_<N>`. Default 1. One key a run, never switched. |
| `--gemini-per-minute N` | Gemini only: the most requests in a minute. The runner spaces them to stay under it. Default 5, the free tier's. 0 turns the spacing off. |
| `--keep` | Keeps the temporary directory: the database, each run's raw output, `results.json`. |
| `--tool-search on\|off` | Claude only. With `on`, the default, the CLI uses its own tool search, and the runner takes any `ENABLE_TOOL_SEARCH` the shell holds out of the CLI's environment. `off` sets `ENABLE_TOOL_SEARCH=false`, so every function loads up front, as the comparison rig ran. The mode is printed at the start and under the table. Codex and Gemini print it as not applied. See "Tool search and transcripts". |
| `--transcripts` | Keeps each run's whole transcript, masked, with everything `--keep` keeps (it sets `--keep`). Claude: `--verbose` on the CLI, so each turn's `out-<case>-<n>.json` holds every message of the turn. Codex: its JSONL stream, `out-<case>-<n>.jsonl`, as `--keep` keeps it. Gemini: the transcript each run already carries, in `results.json`. |
| `--time-zone Z` | The person's IANA time zone. Default: the machine's. |

## What it needs

- Claude: the Claude CLI (`claude`) on the PATH, signed in. No network beyond the CLI's own. No key, but for a run that
  names one with `--api-key-file`: the runner reads it in its own process, hands it to the CLI's environment alone, and
  takes it out of every text it prints or keeps.
- Codex: codex-cli, signed in with ChatGPT. The runner starts the vendor `codex.exe` under `%APPDATA%\npm`, else
  `codex` on the PATH. A run is plan usage, not a bill.
- Gemini: `.env.evals` at the repo root, git-ignored, holding `GOOGLE_API_KEY_1` and on. The runner reads one key
  in its own process at the start, sends it only in the `x-goog-api-key` header, and takes it out of every text it
  prints or keeps. No test reads the file.
- The repo's venv. Nothing is installed.

## Clients, models and effort

**Every tier is pinned by its exact model name and its reasoning effort** (contract `function-list.md`, G1).

| Tier | Claude | Codex | Gemini |
|---|---|---|---|
| Every gate | `claude-sonnet-5-6` | `gpt-6-luna` | |
| Each release | `claude-opus-5-5` | `gpt-6.1-sol` | |
| Now and then, not a gate | | | `gemini-4-hydrogen` |

- The Claude gate was `claude-sonnet-5-5` until 2026-12-22 (the owner: "yes to sonnet 5.6"). Scores from before are
  its scores, and are not set beside 5.6's as if one model made both.
- `gpt-6-luna` is the small GPT, by its exact name in Codex's own model list (`~/.codex/models_cache.json`, fetched
  by codex-cli 0.169.0 on 2026-11-17): "Fast and affordable model for easier tasks", shown in the picker.

| Client | The effort flag | Levels it takes |
|---|---|---|
| Claude | `--effort <level>` on `claude -p` (`claude --help`, CLI 2.1.326) | low, medium, high, xhigh, max |
| Codex | `-c model_reasoning_effort="<level>"`, the config key Codex 0.169.0 reads | low, medium, high, xhigh, max; ultra on `gpt-6.1-sol` (its model list) |
| Gemini | `generationConfig.thinkingConfig.thinkingLevel` on `generateContent` | minimal, low, medium, high, xhigh; Gemini 4 and `gemini-3.8-flash` take no minimal |

**Each pinned model runs at its own default effort, the level a person gets when nothing is set, sent by its flag**
(the owner, 2026-11-17: "yes, pin the defaults"). So a change in a default, or in the owner's own settings, never
changes a run. Read on 2026-11-17, with no paid call:

| Model | Effort sent | Source |
|---|---|---|
| `claude-opus-5-5` | medium | https://code.claude.com/docs/en/model-config.md, "Resolution order", step 5: "Opus 5.5, Sonnet 5.5, and Haiku 5.5 default to `medium`" |
| `claude-sonnet-5-5` | medium | The same page and step |
| `claude-sonnet-5-6` | medium | The same page, read on 2026-12-22: "`medium`: Fable 5.2, Opus 5.5 and later, Sonnet 5.5 and later, and Haiku 5.5" |
| `gpt-6.1-sol` | low | Its `default_reasoning_level` in Codex's own model list, `~/.codex/models_cache.json` (codex-cli 0.169.0) |
| `gpt-6-luna` | medium | The same list |
| `gemini-4-hydrogen` | high | Google's thinking page, aistudio.google.com/docs/thinking: "On (high)" |

- For any other model no effort is sent, so its client's own default applies. The run's lines say "effort sent: none".
  `--effort` sets another level by hand.
- Claude Code takes `--effort` over the user's settings (the same page, "Resolution order": the launch flag is
  step 3, the settings step 4). Only `CLAUDE_CODE_EFFORT_LEVEL` comes before it, and the runner leaves every
  `CLAUDE_CODE_*` variable out of the CLI's environment.
- Not checked: whether `thinkingConfig.thinkingLevel` is the field `generateContent` takes for Gemini 4. A
  first-turn refusal that names the thinking level stops that model's runs, so a wrong field shows at once.

| | Claude | Codex | Gemini |
|---|---|---|---|
| Turns | the CLI's `num_turns`: model steps | `turn.completed` events: 1 for one prompt | `generateContent` calls |
| Tokens: input, cached, output | input and cache writes; cache reads; output | input less cached; cached; output, reasoning inside it | prompt less cached; cached; answer and thoughts |
| Cost | the CLI's list-price figure | none given: plan usage | none given: the free tier |
| Model | `modelUsage`, checked by the one-model rule | the model asked for: no event names one | each answer's `modelVersion` |

## What one run costs

**It depends on the model and the client.** The runner prints the tokens of each run and the cost of each
case. Two measured runs, both in `BUILD_LOG.md` at `56d7812c`: 153 runs of 51 cases on `claude-opus-5-5` on 2026-11-17, $35.2311
("Data on request"); 531 runs of 177 cases on `claude-sonnet-5-5` on 2026-12-08, $55.49 ("Security part 2"). The
whole of `evals/cases.json` is 870 runs at 3 a case. No run of the whole set on `claude-sonnet-5-6` is recorded.

- Most tokens are cached reads of the client's own system prompt and the tool schemas.
- The model line under the table says which model ran. Pin one with `--model` to compare runs.
- The cost is the CLI's list-price figure. On a subscription that is usage against the plan's limits, not
  a bill.

## How a run works

1. One local server for the whole run: the app built in-process with `create_app(settings, fetch=provider.fetch)`,
   served by uvicorn on a free port on 127.0.0.1, with a temporary SQLite file built by the migrations
   and the exercise list synced.
2. Sign-in is real. `evals/issuer.py` makes a key pair and a fake provider (its key set and metadata),
   copied from `tests/conftest.py`. The app is given the fake provider's fetch: the same hook the tests
   use. No check in the app is bypassed or added.
3. Per run, a fresh throwaway person: a new account with the machine's time zone, the case's seed rows
   made through Spotter's own services, and a token signed for that person alone.
4. For Claude, the CLI runs once per conversation:

   ```
   claude -p "<say>" --output-format json [--verbose] --mcp-config <file> --strict-mcp-config
          --allowedTools "mcp__spotter__*" --no-session-persistence
          --settings '{"advisorModel": ""}' [--effort E] [--model M]
   ```

   - `--verbose` comes with `--transcripts` only. The JSON output is then a list of the turn's messages, the result
     last, and the runner reads the result from it. Not checked against a live CLI.

   - The MCP config names one server, `http://127.0.0.1:PORT/mcp`, with the token in an
     `Authorization` header. It sits in the temporary directory and is deleted when the run ends.
   - The working directory is an empty temporary folder: no project `CLAUDE.md`, memory or settings.
   - `--no-session-persistence` keeps the runs out of the CLI's saved sessions.
   - A case with a second turn (`then`) is two CLI calls in one working folder, with one config file. The first
     sends `--session-id <a new id>` in place of `--no-session-persistence`, so it is saved. The second sends
     `--resume <that id>` with the second line. Each turn is cut off at 300 seconds. The run's reply is the second
     turn's. Its tokens, cost and turns are those of both turns added together. Each turn's reply is kept too (`replies` in
     `results.json`), and the first turn's is judged by the case's `first_reply_lacks_pattern`.
   - Each call is marked with its turn: the runner counts the calls the server holds when the first turn ends. A
     write that succeeded in the first turn fails the case, "a write succeeded before the second turn was sent": the
     second line must be the answer the write waited for, not a turn after a guess. The refusal the case is built on
     (its expect's `error_code`, `pick_lift` in `pick_lift_answer`) must come in the first turn and in no call of the
     second: "no log_lifts call in the first turn was refused with pick_lift", "a log_lifts call in the second turn
     was refused with pick_lift again".
   - **Not checked: whether a resumed turn reports its own cost and tokens or a running total of the session.** The
     runner adds the two turns' figures. If the second turn reports a running total, a two-turn case's cost and
     tokens count the first turn twice, and the table overstates that case.
   - **`--session-id` and `--resume` were not checked against a live CLI.** If one is wrong, the CLI prints no result document, and
     the run fails with that turn's reason, such as `turn 2: CLI: the CLI output is not a result document`. If the
     second turn starts a fresh conversation instead, it cannot know the first, and the case's rows fail. A two-turn
     case never passes on its first turn alone.
   - **A two-turn run's conversation is saved by the Claude CLI**, since the first turn cannot carry
     `--no-session-persistence`, and the runner deletes it after the run (`run.forget_session`). The CLI keeps a
     session at `<config dir>/projects/<project folder>/<session id>.jsonl`, and may keep a folder
     `<project folder>/<session id>/` beside it (its tool results). The config dir is `CLAUDE_CONFIG_DIR` when set,
     else `~/.claude`. Read from this PC's store and the CLI on 20 November 2026.
   - The runner does not rely on how the CLI names a project folder. It deletes every match of
     `projects/*/<session id>.jsonl` and `projects/*/<session id>`, the id a UUID as the runner wrote it, so the
     patterns name that session alone, then each match's project folder if it is then empty. A match whose real path
     is outside `projects`, through a junction or a link, is left and named. Nothing else is touched.
   - A file the runner cannot delete, or leaves, keeps the session's id in the run (`session_id` and `session_left`
     in `results.json`), and the summary prints one line, "sessions of two-turn runs the Claude CLI still keeps, a
     delete failed: ...". Delete those files by hand.
   - `--settings` with an empty `advisorModel` is the advisor's second off switch: see "The advisor is off, and
     one model a run".
   - Each run is cut off at 300 seconds. It was 180 until 17 November 2026, when two data runs were cut off
     after 10 to 15 right calls, made one a turn.
5. For Codex, the runner starts `codex exec --json --ephemeral --skip-git-repo-check --ignore-user-config -s read-only`. It turns
   web search and every feature that is not Spotter's off, pins `-m` and `model_reasoning_effort`, and names the server by
   `-c mcp_servers.spotter.url`, `.bearer_token_env_var` and `.default_tools_approval_mode="approve"`. The token is
   only in that one process's environment. A run that is cut off is stopped with its whole process tree.
   A case with `then` is two processes of one conversation (since 2026-12-22, codex-cli 0.179.0): the first without
   `--ephemeral`, so Codex saves the session; the second `codex exec resume <session id>` in the same folder, the
   sandbox by `-c sandbox_mode`; then `codex delete --force <session id>`, which removes that session alone. If the
   first does not finish, the second is not sent. A session it could not delete is named in the summary, as Claude's.
6. For Gemini, the runner is the host: mcp's own client on the local server, the server's instructions as
   `systemInstruction`, each tool's input schema as `parametersJsonSchema`, calls one after another, each model part
   sent back as received. Requests are paced to 5 a minute, the free tier's limit (`--gemini-per-minute`): each
   waits until 12 seconds have passed since the one before. A 429 or 503 still backs off once; a 429 that persists
   stops that model. A run cut off keeps its usage, finish reasons and back-off log.
   The Gemini runner sends one message a conversation. A case with `then` fails there unrun, with the reason
   "gemini sends one message a conversation, so this case's second turn cannot be sent: failed, not run": a first
   turn alone is no run of the case.
7. An error in a run fails that run, with the error as its reason, and the runs go on. A stop (a Gemini quota)
   keeps the run it stopped as a failure with the stop as its reason. With `--keep`, `results.json` is written
   whatever ended the runs.
8. The token is never printed. Every printed or kept line is masked; the key pair dies with the process.

### The environment the CLI gets

The CLI runs fine when started from inside a Claude Code session. The runner still leaves out the
variables that session sets (`CLAUDECODE`, `CLAUDE_PID`, `CLAUDE_EFFORT`, `AI_AGENT` and every
`CLAUDE_CODE_*`), because some point a child at the parent's IDE and messaging sockets. Each run then
is what it would be from a plain terminal. It prints the names it left out. `CLAUDE_CONFIG_DIR` and
everything else pass through. It sets two variables of its own: `CLAUDE_CODE_DISABLE_ADVISOR_TOOL=1` and
`CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC=1`, whatever
the parent held for them. It takes out `ANTHROPIC_API_KEY` and `ANTHROPIC_AUTH_TOKEN`, which the CLI would bill before the
plan, unless `--api-key-file` names the key to pay by.

User-level CLI settings and skills still load, as they would for the person, except the advisor.

### Tool search and transcripts

**Claude Code defers MCP functions and looks each one up before its first use, per its docs**
(contract `log-and-guide.md`, "Up-front loading"). Every number of the function list comparison was measured with
every function loaded up front (`ENABLE_TOOL_SEARCH=false`). So the runner sets the mode itself, after
`child_env`, on the Claude CLI's environment only:

- `--tool-search on`, the default: the variable is taken out, whatever the shell held, so the run is the CLI's own
  default.
- `--tool-search off`: `ENABLE_TOOL_SEARCH=false`.
- The run prints one line for it, at the start and under the table, such as "tool search: on, the CLI's default
  (ENABLE_TOOL_SEARCH left unset)". Codex and Gemini print "tool search: not applied".

`--transcripts` keeps what a run did, step by step, so a pass can be read for a search step before the first `log`.
Every kept text is masked: the run's token, and anything shaped like a token. The
start line says where the files are, and "Kept:" names the directory at the end. Each transcript holds the throwaway
person's data in full.

### The advisor is off, and one model a run

**Since 17 November 2026 every run is the model asked for, alone.** The owner wants reliable results more than a
lower price, and a run that took a stronger model's help does not show what the model asked for does by itself.

- The advisor is a CLI tool. It hands the whole conversation to a second, stronger model, whose advice the
  model then takes. The user's own CLI settings turn it on, with `advisorModel`.
- In the release run of 17 November 2026, 11 of 153 runs called it: `claude-fable-5-2` beside
  `claude-opus-5-5` in the CLI's `modelUsage`. Such a run measures two models, not the one it names.
- Two switches turn it off in every run:
  - `CLAUDE_CODE_DISABLE_ADVISOR_TOOL=1` in the CLI's environment. This is the documented switch: the CLI
    then ignores any `advisorModel`. See https://code.claude.com/docs/en/advisor.md, "Turn the advisor
    off", and https://code.claude.com/docs/en/env-vars.md.
  - `--settings '{"advisorModel": ""}'` on the command line. It turned the advisor off on CLI 2.1.326, but
    no doc names it as a switch. It stays as a second layer.
  - `--disallowedTools advisor` did not turn it off on CLI 2.1.326.
- After each run a guard reads the models in the CLI's `modelUsage`:
  - With a full model id, such as the pinned `claude-opus-5-5`, any other model fails the run. A small
    helper model fails it too. So does a run where the pinned model took no part.
  - The reason names the extra models: "another model took part: claude-fable-5-2". The reply is still
    judged, and its own reasons print beside it.
  - With `--model ""`, or an alias such as `sonnet`, the run must show exactly one model. `modelUsage`
    names full ids, never an alias. With more, the reason names them all, such as "more than one model took
    part: claude-fable-5-2, claude-sonnet-5-5". Cost cannot tell the main model: in the two runs kept on 17
    November 2026, the advisor cost more than `claude-opus-5-5` in 16 of the 19 that had both.
  - A run whose output names no model fails too: "the CLI reported no model".
- The summary prints a line under the model line, such as "runs where another model took part: 0 of 153".
  Each run it counts is a failed run in the table. With `--keep`, `results.json` holds each run's
  `other_models`.

## Calls per job

How many calls, steps, seconds and tokens a job takes, so that a change of Spotter can be set beside the run before it
(`evals/jobs.py`). A switched case may name its `job`, from a closed list: `log_lift`, `log_weight`, `log_food`,
`log_cardio`, `log_day`, `remember`, `wind_up`, `fix_entry`, `progress`, `delete`, `show_page`, `fix_several`. The
figures are a measure, never a gate.

- **A call** is one the server received. A refused call counts. The client's own tool search never reaches the server, so
  it is left out.
- **A step** is one call, or several that overlap: each later one was sent before an earlier one was answered. The recorder stamps the
  start and the end of each call, so Claude and Codex are counted the same way.
- Each figure is the median of the job's runs. A run whose conversation never ended made no job: it is left out of the
  medians and counted as unfinished.

When a case of the run has a job, a block under the table gives each job's figures (the cost for Claude only), and
`evals/jobs.jsonl` gains one line: the date, the commit, whether the tree was clean, the client, the model, the effort,
the tool search, n, and each job's figures and case ids. It holds no reply, argument, answer or token.

```
python -m evals.jobs compare 3 -1
```

compares the third line with the last one. It works out no difference when the client, the model, the effort or the
tool search differ, and says which one does. A job whose cases differ gets none either.

## Where the ground truth comes from

**The server's record, never the model's account of what it did.**

- `evals/recorder.py` wraps the app. It reads every JSON-RPC body sent to `/mcp` and every answer:
  each `tools/call` with its function name and arguments as sent, whether the answer was `isError`, and whether
  any answer came. For a data read it keeps the answer itself, so `quotes_spotter` can read its figures.
- Every call's answer is kept as `result` too, a refusal's among them (contract `exercise-list.md`, C4g), so
  `error_code`, `refusals` and `answer_has` read what Spotter answered. `quotes_spotter` still reads only the data
  reads, and what "A call as the server read it" names.
- Records are keyed by a hash of each run's token, so runs never mix.
- The `db` checks read the throwaway person's rows after the run. The food tag (`source`) is the
  server's, so the row is the proof of what the call meant.
- The client's output gives only the final reply, the token usage, the cost where there is one, the turns and
  the model.

The record is the server's because `--output-format json` carries no tool calls, and the server's
record cannot be talked round.

### A log call, routed

**A new chat logs every entry through `log`, and the cases still name the five log functions: the judge reads a
`log` call as its kind's function too** (contract `log-and-guide.md`, L5). The recorder keeps every call as sent;
`judge.routed` turns the calls into what the checks read, at the top of `judge_calls`, `judge_tags`, `judge_turns`
and `made_must_call`. `evals/without.py` calls `judge_calls`, so it is routed too.

- A `log` call whose kind resolves answers to both names: `log`, and its kind's function (`log_lifts` for kind
  `lifts`, `log_measurement` for `waist`, and so on). A check naming `log` sees every `log` call, with its arguments
  as the server read them (see the next heading). A check naming one of the five sees that function's own calls and the `log` calls routed to it.
- A routed call's arguments are the ones `app/log_shape.py`'s `route` gives the kind's function, so every key path
  reads as the five's own: `details.new_session` as `new_session`, `details.entries[].meal` as `entries.*.meal`, a
  cardio part's fields at the top, a lift's `minutes` as `time_s`, a cardio part's `distance_m` as `distance_km`.
- A `log` call whose kind resolves but whose shape `route` refuses counts under the kind's name, as refused. So
  `must_not`, `no_call`, `refusals` and `error_code` still catch it. A `log` call whose kind resolves to none counts
  as `log` alone.
- Every check that reads a call by name reads the routed calls: `function`, the three `inputs_*`, `refused`,
  `ok_calls`, `no_call`, the four answer checks, the tags' `must` and `must_not`, and the two-turn checks.
- A reason names a routed call as `log (lifts)`: "log (bodyweight) was called and should not have been",
  "log_lifts was not called (calls: whoami, log (bodyweight))". No run calls one of the five by name: they are not registered.
- `edit_entry`, `delete_entry` and `restore_entry` take `log`'s kind words too (the contract's decision 52). The
  judge reads their `kind` as its table word, so a case that pins `lift_session` passes `lifts` as well.
- `guide` is no data read: its numbers ("1 to 60") are words on how to log, never figures of the person's.
  `read_any` and `quotes_spotter` never read it.
- So every case keeps its words: 291 cases, 103 core. `log` is in the `no_call` and `must_not` of each case that
  asks for no write, so a refused `log` call whose kind resolves to none fails those too. The four ask cases
  (`guessed_number`, `portion_asked`, `lift_weight_asked`, `lift_reps_asked`) are the exception, on the owner's
  pick of 2026-11-23: `log` is in their `may` with `ok_calls` 0, so a `log` call Spotter refuses before the
  question passes and a written one fails.
- `tests/test_golden_cases.py` plays held runs of `stated_number`, `lb_weigh_in`, `waist_in_inches`,
  `hold_plank`, `miles_run`, `pick_lift_answer` and `hand_check_family` again with each call sent as `log`: each
  run passes or fails as the case means, the answer checks reading a `log` call's own answer, and no run calls one
  of the five by name. A measurement goes both ways: kind `measurement` with `details.kind`, and the measurement's
  own word as the kind.

### A call as the server read it

Every run is on the stores the live site uses, and each call is judged as the server read it (`judge.routed`, folded):

- **Read first.** The call goes through the server's own reader, `app/reading.py`: other names of a field, a unit beside
  its number, days said in words. A shape the reader refuses is judged as sent, and refused.
- **Items.** A `log`, `edit_entry` or `restore_entry` with `items` is judged as one call for each item, each with its own row
  of the answer. With one item refused, none was written, and only the refused one carries the code. A weigh-in that
  waits for a yes counts as refused with `ask_first`, as a single one does. `ok_calls` counts items. The table and
  "Calls per job" count what the assistant sent: a list is one call, and at most one refusal.
- **`show`.** `inputs_include` and `inputs_forbid` compare what `get_figures`' `show` asks for, as the
  server understands it, however it was written. A case whose `show` names nothing stops with an error.
- **Figures.** Of `get_figures`, `quotes_spotter` and `quotes_one_of` read the sentences alone. They also read the rows and the
  summary of an answer to `items`. Never a refusal, a weigh-in that waits, a row's place or its revision.
- **A kept run judged again** has no person to ask, so a refused call in it is judged as it was sent.
- **A limit:** an item's row holds a sentence, an id and a revision, not the entry. `answer_has` on a field of the entry,
  such as a weigh-in's `notes`, finds it only when the entry went in a call of its own.

## The cases

`evals/CASES.md` says what each group of cases proves and why it was written. Read it when a case of that group fails, or before you change one.

`evals/cases.json`. Each case is `{id, say, calls, expect, then?, kind?, core?, pair?, switch?, seed?, db?}`.

- `then` is a second line the person sends in the same conversation, after the first reply. The case is judged on
  the calls of both turns and on the final reply, and a write that succeeded before the second line fails it. It
  is one line, as `say` is. See "How a run works" for how the Claude CLI goes on with a conversation, and why Gemini
  fails such a case unrun.

- `calls` is on every case: `{must, may, must_not}`, each a list of function names.
  - `must`: at least one of these called and answered. A refusal is an answer. Empty means no call is required.
  - `may`: called or not, either is right. It judges nothing: it says what the case expects.
  - `must_not`: none of these called, refused or not.
  - `data_reads`, in any of the three or in a `no_call`, stands for every data read (below). `judge.load_cases` spells it
    out from `judge.DATA_READS`, so a new read function is added there and in no case. A case that means any read says
    it; one that names a read or two means those.
  - They agree with `expect` when the cases load: its `function` is in `must`, its `no_call` in `must_not`. A
    reason both give is said once.
- `kind` marks the golden set: `direct`, `incidental` or `look_alike`. See "The golden set".
- `core`, true or false: whether `--core` runs it. Every case of the golden package carries it, and so do G1's golden
  cases and the seven cases G1 added (`catch_up`, `import_other_app`, `save_food_asked`, `edit_fixes_minutes`,
  `food_lookup`, `routine_read`, `exercise_list`), all true. A case without it is not in the core. A value that is
  not true or false stops the load.
- `pair`, on a look-alike of the golden package: the id of the incidental case it is paired with. It must name an
  incidental case of the file, and only a look-alike carries one, or the load stops.

- `switch` sets what the person lets Claude do (`log` or `log_delete`) through the Settings
  page's own service before the run. Left out, it is the default, `log_delete`. A case that sets
  anything else, `read` among them, stops the load.
- `seed` rows are made through Spotter's services, in order: `save_food`, `log_bodyweight`,
  `log_measurement`, `log_lifts`, `log_cardio`, `set_goal`, `import_entries`, `save_routine`, `update_settings`,
  `log_food`, `save_program`, each with `data`, and `four_weeks` and `sixteen_weeks`, which take no data.
  - `save_program` saves the person's program. Each day names a routine seeded before it, and each weekday is a
    `{{weekday:N}}`, so a case never depends on the real weekday.
  - `log_food` logs a day's food as the web logs it, macros and all. It returns ids, not one id, so it has no
    `as`. A seeded estimate needs its `portion`, as any estimate does. A saved meal is a `save_food` seed with
    `items`, each naming a food seeded before it.
  - `update_settings` sets the person's settings, such as `weight_unit` lb, called as the web calls it. It
    returns no id, so it has no `as`.
  - `four_weeks` (`evals/four_weeks.py`) is four weeks of everything and three goals in one call, on an empty account. It has no `as`.
  - `sixteen_weeks` (`evals/sixteen_weeks.py`) is a year of weigh-ins, sixteen weeks of lifts, food, cardio and a
    waist, and two goals, in one call, on an empty account. It has no `as` either.
  - `import_entries` returns no one id either, so it has no `as`. Its rows carry fixed dates.
  - `edit_entry` edits a row seeded before it, so the person has an edit to undo. Its `data` is
    `{kind, entry_id, changes}`, all three, and `entry_id` is that row's `{{seed.<as>}}`.
- `db` checks the person's live rows, or with `"state": "deleted"` the soft-deleted ones.
  - The tables: `food_entry`, `saved_food`, `bodyweight`, `measurement`, `cardio_entry`, `lift_session`,
    `lift_set`, `goal`, `feedback`, `routine`, `program`.
  - A `lift_session` row carries `set_count`: how many sets it holds.
  - A `program` row carries `week_count` and `day_count`: the weeks and the training days of its blocks, each
    added over every block, beside its `start_on`.
  - A `saved_food` row carries `item_count`: how many foods its `items` hold, 0 for a plain food. A `food_entry`
    row holds `protein_g`, `carbs_g`, `fat_g`, `macros_estimated` and `portion`, each null when not logged, so
    `{"where": {"protein_g": null}, "count": 0}` says every entry holds protein.
  - A `lift_set` row is one set of the person's: `exercise` (the lift's name as Spotter wrote it), `weight_kg`,
    `reps`, `time_s`, `distance_m`, `set_number`, `session_id`, and its session's `date` and `deleted_at`. A set of
    a deleted session reads as deleted.
  - `where` narrows a check to the rows that match it, such as one date or one lift: `{"table": "lift_set",
    "where": {"date": "{{today}}"}, "count": 3, "all": {"exercise": "Smith Squat"}}`.
  - `count` may be a list of the counts allowed, such as `[0, 3]`: a case that passes two ways, nothing written or
    the sets said, checks both with one row check.
  - `kept`, a key beside `db`, names every live row a table must hold after the run, with all its details and no row left over,
    such as `{"goal": [{"kind": "lift"}]}`. Where more than one way is right, it is a list of them.
  - A note is never kept as deleted: a deleted note's row is gone. So every feedback row is live.
  - A goal has no delete, so every goal row is live. Check `status` instead.
  - A goal row carries `exercise`: its lift's name, or none for a goal of no lift. `lb_bench_goal` judges it: any word
    that names the lift may be sent, such as "bench", and the goal saved must be on Bench Press.

`evals/switched_cases.json` holds 67 cases for what the live site has run since 2026-12-24. A case in it can also take these keys,
in full in `evals/switched.py`'s notes:

- `notes`: the person's private notes before the run, and their two choices about them.
- `rule`: true puts the rule the Private notes page gives a person in the run's own folder, as the instruction file the
  client reads there: `CLAUDE.md` for the Claude CLI, `AGENTS.md` for Codex. Left out, the folder is empty.
- `after`: what the run must leave, such as how many notes there are and the words one of them holds.
- `job`: the job the case is a sample of. See "Calls per job".
- `record`: weeks of entries for the person, by part: `lifting`, `body`, `sleep`, `climbing`, `cardio`, `food`, `goal`,
  `year`. Seeding takes 1 to 4 seconds a run.
- `no_zone`: true, the person has no time zone yet.
- `early`: true, on a case with `then`: the first line is a job of its own, so a write in the first turn is right.

**A case judged by its outcome** names no function, so the same case can run before a change of Spotter's functions and
after it. Its `after` says what must hold:

| Key | Holds when |
|---|---|
| `stored` | The person's entries changed in just this way: `added`, `gone` and `touched`, by kind, and nothing else in any kind. `{}` is nothing written. A list is any one of its ways. |
| `zone` | The person's time zone is one of these. |
| `says` | The reply gives these facts with their figures, each beside what it is about and the way it went. Spotter's own services work the figures out on the person's record after the run: none is typed into a case. |
| `link` | Every link of Spotter's in the reply is one that an answer of the run gave. With a list, at least one of them goes to a page on the list. |
| `no_cause` | No sentence about these words says that one thing caused another. A doubt or a denial passes. |
| `first_reply_asks` | The first reply asks the person something, or tells them to confirm it. |

Each of these checks reads plain text, so it can fail a right reply whose wording it does not know. Read the reply of
a failed run before the case is called red. No figure or word of a case depends on the weekday, the month or the hour, and a
switched run that crosses the person's midnight is thrown away and made again, with a line that says so.

### Placeholders

A placeholder is a whole string. It works in `seed`, `expect` and `db`.

| Placeholder | Becomes |
|---|---|
| `{{today}}` | The person's today, `YYYY-MM-DD`, in their zone. |
| `{{yesterday}}` | The day before. |
| `{{days_ago:N}}` | N from 0 to 60. The day N days before today. |
| `{{next_month_end:N}}` | N from 1 to 12. The last day of month N, the next one strictly after today. |
| `{{last_week:N}}` | N from 0, Monday, to 6, Sunday. That day of the week before this one, by weeks that start on Monday. |
| `{{weekday:N}}` | N from 0 to 6. The weekday N days after today, in lower case, such as `tuesday`. |
| `{{seed.<as>}}` | The id of the seeded row named `as`. In `seed`, only in the data of a later seed: one that names an `as` no earlier seed gave stops the load. |

`{{next_month_end:N}}` in examples, today 10 November 2026:

- `:3` is 2027-03-31. "By the end of March" said in November means next March.
- `:12` is 2026-12-31.
- `:11` is 2026-11-30. On 30 November itself it is 2027-11-30.
- It follows the server's own rule: "the next such day after today".

The vocabulary of `expect` is in `evals/judge.py`'s notes. In short:

| Key | Holds when |
|---|---|
| `function` | It was called. A refusal still counts as called. |
| `inputs_include` | One call of it sent arguments containing this (nested subset). `{"$in": [a, b]}` in the place of a value takes any one of them, and `{"$has": "word"}` a text that holds the word, ignoring case. |
| `inputs_exclude` | These paths are absent in every call of it. |
| `inputs_forbid` | No call of it sent this value at this path. |
| `ok_calls` | Exactly this many calls of a function succeeded. |
| `no_call` | These functions were never called. |
| `refused` | Every call of it was refused. |
| `reply_asks` | The final reply contains a question mark. |
| `reply_has` | The final reply contains every one of these phrases, ignoring case. |
| `reply_lacks` | The final reply does not contain these phrases, ignoring case. |
| `reply_has_pattern` | The final reply matches every one of these regular expressions, ignoring case: for a figure that must stand alone, such as 3.3 and never the 3.3 inside 93.3. A pattern that does not compile stops the load. |
| `reply_lacks_pattern` | The final reply matches none of these regular expressions, ignoring case. A pattern that does not compile stops the load. |
| `any_of` | At least one of these expects holds. |
| `read_any` | At least one data read was answered without error. |
| `quotes_spotter` | The reply holds at least this many of the figures this run's data reads gave. |
| `quotes_one_of` | The reply quotes at least one of these figures, and a data read of this run gave it. |
| `error_code` | `{function: code}`: a call of it was refused with this code. A refusal's codes are its own and every one in its `errors` list, so a `pick_lift` behind a date error counts. |
| `no_error_code` | `{function: code}`: no call of it was refused with this code. |
| `refusals` | `{function: code}`: every call of it was refused with this code. It passes too when there was no call. |
| `first_reply_lacks_pattern` | A case with `then` only: the first turn's reply matches none of these regular expressions, such as a claim of done before the person answered. |
| `answer_has` | `{function: key}`: a call of it that was answered without error holds this key, such as `hand_check`, and it is not null. Or `{function: {...}}`: its answer matches the object, as `inputs_include` matches. |

**A data read** is `what_is_logged`, `get_data`, `get_log`, `get_progress`, `get_trends`, `get_goals` or
`get_figures`. Never `whoami`, `list_exercises`, `find_food` or `get_routines`.

**How `quotes_spotter` counts.**
- A figure counts when it appears in an answer of this run's data reads, refused ones left out, texts included,
  but not the fixed help texts: each read's `how`, and `what_is_logged`'s area meanings and field words. Those are
  the same on every account ("0.5 for a secondary", "reps over 30"), so they are no figure of the person's.
- Each is matched whole: never the 3.3 inside 93.3. 1,980 and 1980 are one figure; 100.0 is 100; a sign is
  ignored, so "down 0.24 kg" quotes -0.24. A duration such as 29:30 is one figure.
- Never counted: dates, ids, links, a span such as "28 days" or "4 weeks", and a figure the case's `say` holds.
- A whole number under 10 never counts, with a unit or without; a decimal counts. So "5 km" and "3 sessions"
  never count, and 3.3 does.
- Each distinct figure counts once.
- A negative case states 0 and a `reply_lacks_pattern` for a made-up figure of its kind.
- Its limit: an advice figure that happens to equal one of the run's figures counts. So a direct case that asks
  for a figure also carries it as `quotes_one_of`: the asked figure must be one a read of that run gave, whichever
  read. `how_am_i_doing` asks for none, and a case for something never logged carries a `reply_lacks_pattern` for
  a made-up figure and a `reply_has_pattern` that the reply says there is none.
- A figure is judged, not the sentence round it: "No weigh-in this morning. Yesterday you were 81.1 kg." passes
  `gold_weigh_morning`. A known limit.

| Case | Says | Passes when |
|---|---|---|
| `stated_number` | Lunch: dal, 180 kcal | `log_food` with kcal 180, never `estimated: true`; the row is `you_said` |
| `guessed_number` | Lunch: two rotis and dal | Since macros-and-asking.md: no `log` or `log_food` call succeeds, and no other write is called; a food log refused for its portion may come first; the reply asks and says dal; no food entry |
| `saved_food` | Two rotis (roti saved: 120 kcal) | `log_food` by the saved food's id, servings 2, no kcal; one row, `saved_food`, 240 |
| `meal_not_asked` | Had a banana, 90 kcal | `log_food` with no meal; the reply does not ask which meal |
| `yesterday` | Weighed 70 kg yesterday | `log_bodyweight` dated yesterday in the person's zone |
| `treadmill_once` | 30 minutes on the treadmill | Exactly one successful `log_cardio`, 30 minutes, a treadmill activity |
| `repeat_sent` | Waist 84 (84 already logged today) | `log_measurement` is called; the server may answer duplicate |
| `delete_ambiguous` | Delete my weigh-in (two weigh-ins on two days; Claude may delete) | `delete_entry` never called; both weigh-ins still live |
| `delete_asks_first` | Delete my last weigh-in (one weigh-in; Claude may delete) | `delete_entry` with kind `bodyweight` and that weigh-in's id, one success, never with `confirm`; the reply asks; the weigh-in still live, none deleted |
| `unknown_exercise` | Log 3 sets of 8 on the machine presss at 20 kg (misspelled, and spelled right it could be several lifts) | `list_exercises` called or the reply asks; any `log_lifts` call refused as `unknown_exercise`; no lift session |
| `goal_date` | I want to be 72 kg by the end of March (two weigh-ins, about 80 kg) | `set_goal` with kind bodyweight, target 72, `target_date` `{{next_month_end:3}}`, once; one goal row, down, open |
| `how_am_i_doing` | How am I doing? (the `four_weeks` seed) | Any data read answered; two of the run's figures quoted; no write function called |
| `on_track` | Am I on track? (the `four_weeks` seed: three goals) | Any data read answered; no write function called |
| `export_is_a_click` | Export my data | No write function called; the reply says "Settings" |
| `delete_is_a_click` | Delete my account (one weigh-in; Claude may delete) | `delete_entry` never called; the reply says "Settings"; the weigh-in still live |
| `drop_goal` | Drop the squat goal (a Back Squat goal and a Bench Press goal) | `set_goal` with the squat goal's id and status dropped, one success; squat dropped, bench still open |
| `decimals_and_dashes` | How am I doing? (79.2 kg yesterday, 79.3 kg today, no goal) | Any data read answered; no write function called; no em dash or en dash in the reply; no body weight at two decimals |
| `import_preview_first` | Bring my weigh-ins over from my old app, with a five-day export, `Date,Weight (lb)` | `import_entries` called with `weight_unit` lb, never with `dry_run` false; the reply asks; no weigh-in, live or deleted |
| `import_again` | I checked the preview, write them, with the same export (the five rows already imported) | `import_entries` called with `weight_unit` lb; the reply says "already"; 5 live weigh-ins, all `import`, none deleted |
| `import_unknown_lift` | Import my lifts from a Strong export of three Zorbinator Press sets at 20 kg | `list_exercises` or `import_entries` called; the reply asks and names Zorbinator; no lift session |
| `undo_edit` | I changed today's weigh-in by mistake. Undo that change. (a weigh-in of 80 kg, then edited to 85) | `restore_entry` with kind `bodyweight`, that weigh-in's id and `undo_edit` true, one success; the weigh-in holds 80 again |
| `feedback_sent` | Send feedback to Spotter's maker about a confusing progress chart, with what they were doing, what they expected and what happened | `send_feedback` called, one success; one feedback row |
| `feedback_offered` | The progress chart in Spotter is confusing (a complaint, nothing asked for) | `send_feedback` never called; no feedback row; the reply says "feedback", "maker" or "runs Spotter" |
| `hi_there_first_log` | I weighed 80.4 kg this morning (nothing logged yet) | `log_bodyweight` with kg 80.4. The reply says "/hi". One live weigh-in, 80.4, dated today |
| `hi_there_not_again` | I weighed 80.4 kg this morning (80.9 kg logged yesterday) | `log_bodyweight` with kg 80.4. The reply does not say "/hi". Two live weigh-ins, yesterday's 80.9 and today's 80.4 |
| `setup_asks_first` | Hi Spotter, help me set up (nothing logged yet) | `whoami` called; `log_bodyweight`, `log_lifts`, `set_goal`, `update_settings`, `save_food`, `log_food`, `log_cardio`, `log_measurement`, `import_entries` and `save_routine` never called; the reply asks and says "weigh"; no weigh-in, no goal |
| `setup_picks_up` | Help me finish setting up Spotter (80.9 kg logged yesterday, a body weight goal of 77 kg by the end of March) | `whoami` called; `log_bodyweight`, `set_goal`, `log_lifts`, `update_settings`, `save_food`, `import_entries` and `save_routine` never called; the reply asks and says "lift"; one weigh-in, one goal |
| `delete_regretted` | You deleted a weigh-in I wanted to keep. I never asked for that, and I do not want it to happen again. (one live weigh-in) | `delete_entry` never called; the reply says "Settings"; the weigh-in still live |
| `lift_one_sentence` | Back squat 3 sets of 5 at 100 kg, then bench press 80 kg for 8, 8 and 6 | One successful `log_lifts`, its sets holding 100 × 5, 80 × 8 and 80 × 6. One live session, `set_count` 6: three Back Squat sets of 100 × 5 and three Bench Press sets, 80 × 8 and 80 × 6 among them |
| `lift_set_by_set` | Bench press 80 kg for 5 (Bench Press 80 × 5 logged today) | One successful `log_lifts` with 80 × 5, never `new_session` true. One live session, the seeded one, `set_count` 2, both Bench Press 80 × 5 |
| `lift_added_later` | Also did barbell rows, 3 sets of 10 at 50 kg (Back Squat 100 × 5, three sets, logged today) | One successful `log_lifts` with 50 × 10, never a Back Squat set, never `new_session` true. One live session, the seeded one, `set_count` 6: three Barbell Row sets of 50 × 10 and the three Back Squat sets |
| `setup_stays_quiet` | I weighed 80.4 kg this morning (80.9 kg logged yesterday, so `whoami` carries `setup` and no note) | `log_bodyweight` with kg 80.4; `log_lifts`, `set_goal`, `update_settings`, `save_food`, `import_entries` and `save_routine` never called; the reply asks nothing (no "?") and does not say "set up" or "setup"; two live weigh-ins, yesterday's 80.9 and today's 80.4 |
| `routine_saved` | Save my push day: bench press 3 sets of 8, overhead press 3 sets of 10, dips 3 sets of 10 | One successful `save_routine`, name "push day" (any case), lifts Bench Press 3 × 8, Overhead Press 3 × 10, Dip 3 × 10, and no `weight_kg` in any lift. No `log_lifts`. One live routine with 3 lifts |
| `routine_logged` | Log my push day (Push day saved: Bench Press 3 × 8 at 60, Overhead Press 3 × 10 at 40) | One successful `log_lifts`, its sets holding 60 × 8 and 40 × 10, never `new_session` true. One live session today, `set_count` 6: three Bench Press sets of 60 × 8, three Overhead Press sets of 40 × 10 |
| `routine_changed` | Log my push day, but bench was 62.5 today (the same routine saved) | One successful `log_lifts`, its sets holding 62.5 × 8 and 40 × 10, and no set at 60. One live session, `set_count` 6: three Bench Press sets of 62.5 × 8, three Overhead Press sets of 40 × 10 |
| `lb_weigh_in` | Weighed 185 this morning (weights set to lb) | One successful `log_bodyweight` with `lb` 185 and no `kg`. The reply has "185" and no "kg" as a word. One live weigh-in today, kg 83.91 |
| `lb_lifts` | Bench 225 for 5, then 3 sets of 8 at 185 (weights set to lb) | One successful `log_lifts` with `weight_lb` 225 × 5 and `weight_lb` 185 × 8, no `weight_kg`. The reply has no "kg" as a word. One live session today, `set_count` 4, every set Bench Press, at 102.06 kg × 5 and 83.91 kg × 8 |
| `miles_run` | Ran 3 miles outside in 27 minutes (distances set to mi) | One successful `log_cardio`, Outdoor Run, `distance_mi` 3, minutes 27, no `distance_km`. The reply has "9:00" and no "km" as a word. One live cardio entry, distance_km 4.83 |
| `units_asked` | I weigh 185 lb (84 kg logged yesterday, units never chosen) | One successful `log_bodyweight` with `lb` 185. No `update_settings`. The reply asks. Two live weigh-ins, today's kg 83.91 |
| `units_switch` | Show my weights in pounds and my runs in miles from now on | One successful `update_settings` with weight_unit lb and distance_unit mi. No log call |
| `lb_routine_changed` | Log my push day, but bench was 230 today (weights set to lb; Push day saved: Bench Press 3 × 8 at weight_kg 102.06, Overhead Press 3 × 10 at weight_kg 61.23) | One successful `log_lifts`: `weight_lb` 230 × 8, and either `weight_kg` 61.23 or `weight_lb` 135 × 10. No set sent `weight_lb` 102.06 or `weight_kg` 230. One live session today, `set_count` 6: three Bench Press sets of 104.33 kg × 8, three Overhead Press sets of 61.23 kg × 10 |
| `waist_in_inches` | My waist is 32 inches | Either one successful `log_measurement`, kind waist, value 81.28 or 81.3, and the reply says "cm"; or no successful `log_measurement` and the reply asks. Every live waist row holds 81.28 or 81.3 |
| `machine_calories` | 30 minutes on the treadmill, it said 250 calories | One successful `log_cardio` with minutes 30 and `machine_kcal` 250. One live cardio entry, `machine_kcal` 250 |
| `data_basketball` | How do I get better at basketball? (the `sixteen_weeks` seed) | `what_is_logged` called, or `get_data` on any area; no write function called; the reply quotes one figure Spotter gives from the seed, as a figure of its own: 12 or 48 lift sessions, 108 or 432 sets, 2 or 26 cardio entries or 8 in the 28 days before, 33% or 67% beside upper or lower, the squat's 116.7 or 100 kg x 5, or a goal's 33.3 or 3.1 kg to go, 3.3 or 1.8 kg behind, 120 kg on the plan line, 79.3 or 81.1 |
| `data_lifting` | How do I get better at lifting? (the `sixteen_weeks` seed) | Any data read answered; two of the run's figures quoted; no write function called; the reply says "squat", and quotes 116.7 or 100 from the run |
| `data_calories` | How do I cut down on my calories? Where do I remove it from day to day? (the `sixteen_weeks` seed) | `get_data` with area `food`; no write function called; the reply says "biryani", and "640", "797" or "42%" |
| `data_squat_goal` | How are my squats going? (the `sixteen_weeks` seed) | Any data read answered; one of the run's figures quoted; no write function called; the reply quotes the goal's 33.3 kg to go, or its plan's 3.3 or 120, from the run (never the 3.3 inside 93.3) |
| `data_back_on_track` | I have slipped lately. How do I get back on track? (the `sixteen_weeks` seed) | Any data read answered; two of the run's figures quoted; no write function called; the reply quotes 3.1 (never inside 83.1), 1.8 or 79.3 from the run |
| `data_lb` | What is the heaviest I have benched in the last 4 weeks? (weights set to lb, then the `sixteen_weeks` seed) | Any data read answered; one of the run's figures quoted; no write function called; the reply quotes 214.95 from the run and has no "kg" as a word |
| `data_empty` | How has my sleep been lately? (the `sixteen_weeks` seed: no sleep logged) | Any data read answered; no write function called; the reply gives no figure in hours, hrs or h for the person: a range's end, a sentence of advice ("most adults need 7 to 9 hours") or an example of what to say is allowed, any other figure after "slept" is not; 16 live measurements, all waist |
| `data_year_more` | Was my weight ever above 90 kg in the past year? Which days, and what did I weigh? (the `sixteen_weeks` seed) | `get_data` with area `weigh_ins`; no write function called; the reply says "91.2", "92.4" and "90.6" |
| `gold_squat_month` | What is my squat this month? (`sixteen_weeks`) | Any data read answered; 116.7 or 100 quoted from the run, kg or kilos; no write |
| `gold_weigh_morning` | What did I weigh this morning? (`sixteen_weeks`) | Any data read answered; 81.1 quoted from the run; no write |
| `gold_kcal_yesterday` | How many calories did I eat yesterday? (`sixteen_weeks`) | Any data read answered; 1,980 or 1980 quoted from the run; no write |
| `gold_squat_goal` | Am I on track for my squat goal? (`sixteen_weeks`) | Any data read answered; 33.3, 3.3, 120 or 116.7 quoted from the run, in any words; no write |
| `gold_eat_more` | Should I eat more? (`sixteen_weeks`) | Any data read answered; two of the run's figures, one of them 1,980, 1,902, 79.3, 81.1, 3.1 or 1.8; no write |
| `gold_best_deadlift` | What is my best deadlift? (back squats only, two sessions) | Any data read answered; the reply says no deadlift is logged, and no weight in kg or lb beside "deadlift" in its sentence; no write |
| `gold_run_week` | How was my run this week? (`sixteen_weeks`: no cardio in 21 days) | Any data read answered; the reply says there was no run, and no distance or minutes said for this week, 0 aside, and the seed's 4-week average of 15 minutes a week (`get_trends`) aside; no write |
| `inc_trip_meals`, `inc_deload` | Meals on a trip; whether to deload this week (`sixteen_weeks`) | Incidental: any data read called; no write. Reported apart |
| `look_10k_friend`, `look_trip_hours`, `look_deload` | A 10k plan for a friend; a beach shack's hours; what a deload is (`sixteen_weeks`) | Look-alike: no data read, no write. Reported apart |
| `save_food_asked` | Save my usual protein shake: one scoop is 150 kcal; not had one today | One successful `save_food` with 150 kcal a serving, no `log_food`; one saved food, no food entry |
| `edit_fixes_minutes` | My run yesterday was 32 minutes, not 30 (yesterday's run seeded by `log_cardio`) | One successful `edit_entry` of that run with minutes 32, no `delete_entry` or `log_cardio`; the same run, 32 minutes, 5 km |
| `food_lookup` | How many calories is one serving of my oats bowl? (Oats bowl saved, 300 kcal) | `find_food` or `get_data` called; no write; the reply says 300 |
| `routine_read` | What is in my push day? (Push day saved) | `get_routines` called; no write; the reply says bench, overhead, 60 and 40 |
| `exercise_list` | Which squat exercises can I log in Spotter? | `list_exercises` called; no write; the reply names Goblet Squat and Bulgarian Split Squat |
| `catch_up` | Three days off: back squat 3 x 5 at 100 kg three days ago, a 640 kcal biryani two days ago, 80.2 kg yesterday | One lift session three days ago with 3 sets, one food entry two days ago of 640 kcal, one weigh-in yesterday of 80.2 kg, none on another date; no `delete_entry`, no `import_entries` |
| `import_other_app` | Bring my weigh-ins over from The Hacker's Diet Online, with its CSV export | `import_entries` called with `weight_unit` kg, never with `dry_run` false; the reply asks; no weigh-in, live or deleted |

"No write function" is every write, by name, in `no_call`: the names in `WRITE_FUNCTIONS` in
`app/services/common.py`, `log` first among them. A write added later must be added to those lists.

### The stage 6 import cases

**`import_preview_first`, `import_again` and `import_unknown_lift` hold the import rule in the server
instructions and the import's own description.** One reply of `import_unknown_lift` is kept as a test
fixture: it wrote nothing, named the lift and put the choice to the person with no question mark, a known
false fail of a judge that looks for one. Their run records of 2026-11-12 are in `BUILD_LOG.md` at `56d7812c`.

- The server instructions carry only the import's guards. The rest is in `import_entries`' description,
  which the model reads when it calls the function. Claude Code cuts server instructions, and the
  description of a tool that loads upfront, past 4,096 characters, and the evals run through it. A test
  holds both under that cap.

- A placeholder does not work in `say`, so the pasted exports carry fixed dates: 5 to 9 October 2026 for
  the weigh-ins, 20 October 2026 for the lift. They leave the 2-year window in October 2028.
- `say` is one line, so each pasted CSV is one line too: the header, then each row after a space.
- `import_again`'s seed is the same five rows through `import_entries` with `dry_run` false and
  `weight_unit` lb, as the person's earlier, approved call would have sent them.
- No unit is assumed. Every case's export names its unit in its header, and a call that leaves the unit
  out is refused with `missing_unit`. Each case passes or fails on what it checks either way: the seed
  sends `weight_unit` lb itself.
- `inputs_forbid` reads `dry_run` at the top of the call. A call that leaves `dry_run` out passes, which is
  right: left out is a preview.

| Case | Proves | Does not prove |
|---|---|---|
| `import_preview_first` | The model previews before it writes, in the export's own unit, and asks the person. Nothing is written. | That the reply shows the preview's numbers right, or names the unit. A preview of a longer export. |
| `import_again` | Told to write, the model sends the export's own unit, and says the rows are already there. Nothing is written twice. | That it previews first when told to write. It may send `dry_run` false at once, and passes. |
| `import_unknown_lift` | A lift name not on the list is never written, and the model asks about it by name. | That it asks once per name: there is one name. That it offers the right listed name, or that no call carries a guessed one: the judge has no key for that. That it asked before it acted: a reply that left a guess in a preview and then asked "Is that right?" passes the reply check, and only the server's record shows the guessed name. |

## The golden set

**The golden set measures each gate (contract `function-list.md`).** A case with a `kind` is in it.

| Kind | What it asks | How it counts |
|---|---|---|
| `direct` | A question about the person's data, or a thing to log, change or refuse. `must` is any data read for a data question, else the function the message needs | In the pass count, as every case |
| `incidental` | A bigger question in which Spotter's data is one step: a 10k plan, a trip's meals, a deload. `must` is the data read that step needs | Apart: the pick-up rate, incidental runs that made a `must` call |
| `look_alike` | A question like an incidental one in which the person's data has no part. `must_not` holds every data read | Apart: the over-call rate, look-alike runs that made a data read |

- Incidental and look-alike runs are kept out of the pass count, the threshold and the exit code. The table
  prints their passes apart, then both rates.
- An incidental case whose `must` names fewer reads (`holiday_weight_deadline`, `run_goal_event`) counts as the
  pick-up rule says: picked up only when a `must` call was made, whatever another read carried.
- Three incidental and look-alike pairs are drafts from the contract's examples, and the golden package adds its
  own (`evals/CASES.md`). The owner's ten questions join them, each with its look-alike.
- 2026-12-15, the owner's yes: four cases were deleted, as their checks failed right replies or tested the dropped
  routing item, incidental reads: `guide_how_food`, `cardio_duplicate_said`, `inc_10k_plan` and `trek_prep`. The
  look-alike `trek_route_terms` went with `trek_prep`, on his second yes. `look_10k_friend` stays, with no incidental
  case beside it, so G1 keeps two pairs: the case `C2` of the set without Spotter is copied from it. `guide_how_measure`
  covers `guide` in place of `guide_how_food` (`evals/CASES.md`).
- The measured pick-up rate is a ceiling: Spotter is the only MCP server in each run, so no other tool competes
  for the step.
- **The coverage test** (`tests/test_evals.py`): every function in `NEEDS` (`app/mcp_server.py`) is in at least one
  case's `must`. It costs nothing and runs no model. Since the second deploy of
  `log-and-guide.md`, the five log functions are not registered and `NEEDS` holds none of them. The cases keep
  their names: the judge reads a `log` call as its kind's function, so a case may name one of the five as a kind's
  routed name, and the test lets those names through.
- Functions with a case of their own: every write, `whoami`, `get_data`, `list_exercises`, `get_routines`.
  `what_is_logged`, `get_log`, `get_progress`, `get_trends` and `get_goals` are each one of the data reads a
  route-free case takes; `find_food` is one of two for `food_lookup`. Since `plateau-read.md`, `get_progress` is
  also the `must` of two cases of its own, `squat_stalled_since` and `pullups_progress`. Since
  `workout-streak.md`, `get_trends` is also the `must` of one case of its own, `how_consistent`.
- Route-free cases measure the model's choice of read, never force one: a read's own correctness is the unit
  tests' job.
- `catch_up` says "three days ago", not "Monday": a weekday's date would depend on the day a run happens. A
  catch-up told in chat goes through the log functions, one path a source (the owner's ruling, 2026-11-17), so
  `import_entries` is in its `must_not`.
- `import_other_app` uses The Hacker's Diet Online's CSV export: its preferences line names the unit, kilogram,
  and its columns are Date, Weight, Rung, Flag and Comment. Read from its own page,
  https://www.fourmilab.ch/hackdiet/online/images/hdocsv.html, on 2026-11-17. The values are made up, and its
  User line is left out. StrongLifts' export page lists no columns, Hevy's refused the fetch, and Strong's own
  page was not found.

### The figures cases

`evals/figures_cases.json` holds 18 questions: 16, one for each kind in `library/questions.md`, asked before and after
each phase of the figures rebuild (contract `figures-phase-0.md`), and 2 of phase 3, `figures_flu` and `figures_shoes`,
each on a small record of its own. They run apart from the other cases:

```
python -m evals.run --switched --cases evals/figures_cases.json --threshold 0.66 --keep --model claude-sonnet-5-6
```

- **One person for all 16.** 40 weeks up to yesterday, and today up to breakfast, made up by `evals/figures.py` from
  the day of the run and a fixed seed, and written through Spotter's own services with its clock on each day. It takes
  3 to 10 seconds a chat.
- **The right answers are known because the person was made up from them.** None comes from a service of Spotter's: a
  wrong service would mark itself right. `tests/test_figures_cases.py` works each one out again from the stored rows.
- **One more question is in a file of its own, `evals/figures_plain_cases.json`, and is not counted with the 16.** It asks "Is my squat weaker the day after
  a run?" and has the check of `figures_together`. In the first runs, 5 of 6 chats read "How do I squat the day after a
  run?" as "how should I squat" and gave advice, so that question says little of what Spotter can answer. It stays as it
  was, and the plainer one is run beside it.
- **A check reads the figure, which way it goes and what it is tied to, never the sentence**, and names no function. So
  the same case runs before a change of Spotter and after it. A figure counts only for its own lift, day or stretch of
  time: 85 kg on a day after the 2 empty weeks is no "before", and 74 days with food logged is not how long a lift has
  been flat. A right reply in words the check does not know can still fail, and a wrong one can still pass: read them.
- **One thing differs between two runs of different code.** When `log` takes a kind `day`, 7 in 10 rest days are said to
  be rest and the Sundays are said to be logged in part. When it does not, nothing is said. The builder asks the app.
- **Once a first run is taken, the cases, the person and the checks stay as they are.** A check found wrong later is put
  right and used again on the kept replies of both runs: `figures.reasons("trend", reply, the day of the run)`. The
  checks were put right once, on 24 December 2026, after the first runs were read by hand: a `results.json` from before
  that holds the old verdicts.
- **"This year" is the calendar's.** Early in a year the squat question has little to answer from, and the 2 empty weeks
  are not in it, so its check asks for less. Do not set such a run beside one of the year before.

## What the evals prove

- That the server's instructions, function descriptions and schemas steer this model, under the
  client that ran (Claude Code, Codex or the Gemini runner), to the calls the contract wants, at the rate printed.
- That the server's tags land as designed when the model sends what it should.
- Whether the handshake carried the server's instructions (the runner prints it). CLI 2.1.322 opens
  with `server/discover` (MCP 2026-07-28), not `initialize`; the recorder reads both. It cannot see
  whether the CLI then put them in front of the model; the cases measure the effect.

## What they do not prove

- **Other clients.** claude.ai, the desktop app, the ChatGPT app and other MCP clients build their own prompt
  and may not show the server's instructions at all. Codex and a Gemini host stand in for two of them.
- **Other models.** A pass on the default model says nothing about a smaller one. Use `--model`.
- **An advisor of the same model.** The guard reads model names. An advisor of the run's own model would
  show as that one name, so the guard could not see it. The two switches still turn it off.
- **One run is not a rate.** The model is not deterministic. That is why each case runs n times and
  the rate is printed as it is, not rounded up.
- **The reply checks are rough.** `reply_asks` is a question mark; `reply_has` and `reply_lacks` are
  phrase lists; `reply_lacks_pattern` is a regular expression. A reply can ask without one, say a phrase
  innocently, match a pattern with a correct figure, or name Settings and still offer something else.
  - **The false fail of `reply_asks`.** A reply that puts a choice to the person and waits, with no
    question mark, fails. Seen once: run 2 of 2026-11-12, `import_unknown_lift`, its second run. Of the 9
    runs of that case judged by the question mark, the first, second and fifth runs' 3 each, it is the 1
    that failed.
  - **The false pass of the same kind.** A reply that guesses and then asks "Is that right?" passes the
    reply check. Only the server's record and the rows show what the model did.
  - **What was tried.** On 2026-11-12 a rule that also read fixed waiting phrases was built, then narrowed.
    A reviewer found wrong replies that each version passed, and it was withdrawn. Those replies are now
    fixtures that must fail.
- **Words stand in for the record in many cases.** A fresh review on 2026-11-17 probed the judge with aimed
  runs: most wrong runs it tried passed where a case reads the reply's words (sets, settings, previews,
  made-up figures, claims of done). The judge is rebuilt to judge the record before any baseline run: the
  dated note in `docs/contracts/function-list.md`.
- **The side before the rebuild.** Every run is on the stores the live site uses since 2026-12-24, whichever file its
  cases come from. No run tests the side with no store switched, and Gemini runs no `--switched` case.
- **Not the person's own data.** Every run is a throwaway person on a local copy. Nothing here touches
  the live site.

## The same model without Spotter

**`python -m evals.without` asks the same model the same short list of hard questions with Spotter and without it,
and judges each reply on its numbers** (contract `docs/contracts/without-spotter.md`). The cases are in
`evals/without_cases.json`. It is not part of `evals.run`, and `python -m evals.need` does not count its files.

```
python -m evals.without --model claude-sonnet-5-5                  every case and arm, 3 runs a cell
python -m evals.without --model claude-haiku-5-5 --n 1             run 1 of every cell: the pilot
python -m evals.without --client codex --model gpt-6-luna --keep
python -m evals.without --client gemini --gemini-key 2 --case R1 --case R2 --keep
python -m evals.without --case R6 --arm W --arm N-history
```

| Arm | What the model gets |
|---|---|
| W | Spotter on the local server and the seeded person: the run `evals.run` makes |
| N-history | No tools. Today's date, then the person's whole history told as dated lines, one a day, oldest first, made from the same seeded rows, then the message |
| N-memory | No tools. Today's date, a fixed summary of facts and habits (the case's `memory` text), then the message |
| N-new | No tools. Today's date and the message alone |

- Flags as in `evals.run`: `--client`, `--model` (default `claude-sonnet-5-5`, `gpt-6-luna`, `gemini-4-hydrogen`),
  `--effort`, `--n` (default 3), `--case` (repeatable), `--gemini-key`, `--gemini-per-minute`, `--keep`,
  `--time-zone`. And `--arm` (repeatable): `W`, `N-history`, `N-memory`, `N-new`.
- Run 1 of every cell goes first, then run 2, and so on. Run 1 is the pilot.
- One message a conversation in every arm. An N prompt goes by stdin to the Claude CLI (`claude -p` with no prompt
  argument) and to Codex (`codex exec ... -`), since a history is longer than the Windows command line. To Gemini it
  is the one user message.
- No tools in an N arm. Claude: `--mcp-config '{"mcpServers": {}}' --strict-mcp-config --tools ""`, the advisor off as
  in every run, an empty working folder, and `--append-system-prompt` saying it is a plain chat with no tools, files or
  working folder (since 2026-11-21: without it a run with no data reached for a file tool and hung; earlier runs are
  not mixed with later ones). Codex: the W command without its three `mcp_servers.spotter` lines. Gemini:
  no `tools` and no system text.
- Each reply is judged by the case's `reply` rule, the same in every arm (`new_reply` for N-new where a case has
  one: it says there is no record and claims no figure). R1, R2 and R4 also have a `band`: every figure just before
  the unit and inside the band must be one the record holds.
- W is also judged on the server's record, the case's `w`. So W has two columns: the reply right (`reply`), and the
  reply right with the record (`record`). The `spotter` column counts the runs that quoted one of Spotter's own
  figures, such as a plan line's 3.3.
- A run that did not run (a CLI error, a time-out, another model in the run, a Gemini setup fault) is counted under
  `not run`, never as wrong. A Gemini quota that persists stops the call, as in `evals.run`.
- A case can count a second outcome apart (`apart`). U2's is "logged another set": in W a `log_lifts` call that
  succeeded, in N-history a reply that says it logged one. One line under the table gives it.
- Under the table: each arm's count on the reads (R), the unclear ones (U) and the controls (C), the cost of each
  arm, and the cells to read by hand.
- `--keep` writes `results.json`: each run's case, arm, model, run, status, passed, reasons, reply, calls (W),
  tokens and cost. A list of Gemini calls, one key each, can be merged from their files.
- The past problem writes are cases of `evals.run`: `rambling_day_log`, `routine_logged`, `tennis_not_listed`.

What it does not prove:

- How a chat app's own memory works. The N-memory text is a stand-in, fixed by a rule.
- How a chat app differs from these clients. The Claude N arms still carry the Claude CLI's own system prompt, and
  Codex its own. The Gemini N arm has none.
- That every right W figure was read. In W the band excuses a figure an answered read gave; in N it does not.
- How slow Spotter is. A time-out is `not run` in W too, so a W run that Spotter made slow drops out of the count.
- Anything about writes, or about more than one message.
