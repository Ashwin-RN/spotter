"""The Codex client of the evals: python -m evals.run --client codex [--model M] [--effort E]

The same local server, fake issuer, throwaway person, recorder and judge as the Claude runs (evals/run.py). Only the
client differs: `codex exec --json`, with the server and its bearer token given by -c overrides, and the token only
in the environment of that one process, under TOKEN_VARIABLE. The calls judged are the server's record, as with
Claude; the JSONL events give the reply, the usage, the turns and the client's own view of each call.

Built from the trial of 2026-11-17 on codex-cli 0.169.0 (contract function-list.md, G1, "--client codex"):
- the vendor codex.exe, not the npm shim, so a run that is cut off can be stopped with its whole tree;
- exec --json --ephemeral --skip-git-repo-check --ignore-user-config -s read-only: no saved session, none of the
  owner's own Codex settings or MCP servers (auth still works with it), nothing written;
- the features that are not Spotter's turned off, and web search off, so a run is Spotter's functions alone;
- mcp_servers.spotter.url, .bearer_token_env_var and .default_tools_approval_mode="approve": a write runs with no
  prompt (seen working on log_food in the trial);
- -m pinned, since --ignore-user-config drops the config's model line, and -c model_reasoning_effort pinned, the
  config key Codex 0.169.0 reads (its own config struct names it; the owner's config.toml sets it).

A case with a second message (then) is two processes of one conversation: the first leaves --ephemeral out, so Codex
saves the session; the second is `codex exec resume <its id>`, in the same folder; then `codex delete --force <its id>`
removes that session and no other. Tried on codex-cli 0.179.0, 2026-12-22. resume takes no -s and no -C: the sandbox
goes by -c, the folder is the process's own.

What Codex does not say: which model ran (no event names one), and what a run costs (signed in with ChatGPT, it is
plan usage, not a bill). So a Codex outcome carries the model asked for, no models, and cost_usd None.
"""

import json
import os
import shutil
import subprocess
import sys
import time
import uuid
from pathlib import Path

from evals import judge

TOKEN_VARIABLE = "SPOTTER_EVAL_TOKEN"
# Codex tools that are not Spotter's, turned off so a run is the MCP functions alone (as --allowedTools
# mcp__spotter__* is for Claude). apps and plugins also keep any ChatGPT connector out of the run. The trial saw
# that multi_agent off still left the collaboration.* tools listed: a known limit.
DISABLED_FEATURES = ("apps", "plugins", "remote_plugin", "shell_tool", "unified_exec", "browser_use",
                     "browser_use_external", "computer_use", "image_generation", "multi_agent", "hooks", "goals")
APPROVAL = "approve"  # one of auto, prompt, writes, approve, by Codex's own parse error in the trial
# Where npm puts the vendor binary on Windows, under %APPDATA%.
VENDOR_EXE = Path("npm/node_modules/@openai/codex/node_modules/@openai/codex-win32-x64/vendor/"
                  "x86_64-pc-windows-msvc/bin/codex.exe")


def find_codex(environ: dict[str, str] | None = None) -> str | None:
    """The vendor codex.exe under %APPDATA% when it is there, else codex on the PATH, else None."""
    environ = os.environ if environ is None else environ
    appdata = environ.get("APPDATA")
    if appdata and (Path(appdata) / VENDOR_EXE).is_file():
        return str(Path(appdata) / VENDOR_EXE)
    return shutil.which("codex")


def codex_command(codex: str, say: str, port: int, cwd: Path, model: str | None, effort: str | None,
                  saved: bool = False, session: str | None = None) -> list[str]:
    """The command for one message. The token is never in it: Codex reads it from TOKEN_VARIABLE. saved: keep the
    session, so a second message can follow. session: this is that second message."""
    if session is None:
        command = [codex, "exec", "--json", *([] if saved else ["--ephemeral"]), "--skip-git-repo-check",
                   "--ignore-user-config", "-s", "read-only", "-C", str(cwd)]
    else:
        command = [codex, "exec", "resume", "--json", "--skip-git-repo-check", "--ignore-user-config",
                   "-c", 'sandbox_mode="read-only"', "-c", 'approval_policy="never"']  # as exec's first turn has them
    if model:
        command += ["-m", model]
    for feature in DISABLED_FEATURES:
        command += ["--disable", feature]
    command += ["-c", 'web_search="disabled"']
    if effort:
        command += ["-c", f'model_reasoning_effort="{effort}"']
    command += ["-c", f'mcp_servers.spotter.url="http://127.0.0.1:{port}/mcp"',
                "-c", f'mcp_servers.spotter.bearer_token_env_var="{TOKEN_VARIABLE}"',
                "-c", f'mcp_servers.spotter.default_tools_approval_mode="{APPROVAL}"']
    return command + ([say] if session is None else [session, say])


def forget_codex_session(codex: str, session: str, env: dict[str, str]) -> list[str]:
    """Deletes the one session a two-message run saved, by its id, with Codex's own command. session must be a UUID as
    written: a name could match another. Returns [] when it is gone, else why it is not."""
    if str(uuid.UUID(session)) != session:
        raise ValueError(f"not a session id as Codex writes one: {session!r}")
    try:
        done = subprocess.run([codex, "delete", "--force", session], env=env, stdin=subprocess.DEVNULL,
                              capture_output=True, encoding="utf-8", errors="replace", timeout=60, shell=False)
    except (OSError, subprocess.TimeoutExpired) as e:
        return [f"codex delete: {type(e).__name__}"]
    return [] if done.returncode == 0 else [f"codex delete ended with {done.returncode}"]


def parse_codex_jsonl(stdout: str) -> dict:
    """The parts of `codex exec --json` the report uses: the last agent message as the reply, the usage of every
    turn.completed summed field by field, the MCP call items as Codex saw them, and any error events.

    Returns {session, reply, num_turns, usage, tokens, input_tokens, cached_tokens, output_tokens, reasoning_tokens,
    item_types, tool_items, errors, completed}. num_turns counts turn.completed events: one an exec prompt, not
    Claude's count of model steps. tokens is input_tokens + output_tokens: the cached part is inside input_tokens,
    OpenAI's convention, so it is not added again (judge.token_split). Raises judge.CliOutputError when there is no
    JSON event at all."""
    events = []
    for line in (stdout or "").splitlines():
        line = line.strip()
        if line.startswith("{"):
            try:
                event = json.loads(line)
            except ValueError:
                continue
            if isinstance(event, dict):
                events.append(event)
    if not events:
        raise judge.CliOutputError("codex printed no JSON events")
    items = [e["item"] for e in events if e.get("type") == "item.completed" and isinstance(e.get("item"), dict)]
    messages = [i.get("text") or "" for i in items if i.get("type") == "agent_message"]
    usage: dict[str, int] = {}
    turns = 0
    for e in events:
        if e.get("type") == "turn.completed":
            turns += 1
            for key, value in (e.get("usage") or {}).items():
                if isinstance(value, int) and not isinstance(value, bool):
                    usage[key] = usage.get(key, 0) + value
    tool_items = [{"server": i.get("server"), "tool": i.get("tool"), "arguments": i.get("arguments"),
                   "status": i.get("status"),
                   "is_error": bool((i.get("result") or {}).get("is_error") or i.get("error")
                                    or i.get("status") == "failed")}
                  for i in items if i.get("type") == "mcp_tool_call"]
    errors = [e for e in events if e.get("type") in ("error", "turn.failed")]
    return {
        "session": next((e.get("thread_id") for e in events if e.get("type") == "thread.started"), None),
        "reply": messages[-1] if messages else "",
        "num_turns": turns,
        "usage": usage,
        "tokens": usage.get("input_tokens", 0) + usage.get("output_tokens", 0),
        **judge.token_split("codex", usage),
        "reasoning_tokens": usage.get("reasoning_output_tokens", 0),
        "item_types": [i.get("type") for i in items],
        "tool_items": tool_items,
        "errors": errors,
        "completed": turns > 0,
    }


def _stop_tree(process: subprocess.Popen) -> None:
    """Stops a run that is cut off, with every process it started."""
    if sys.platform == "win32":
        subprocess.run(["taskkill", "/T", "/F", "/PID", str(process.pid)], capture_output=True, shell=False)
    else:
        process.kill()


def _one_message(process: subprocess.Popen) -> tuple[str, str, bool]:
    """(stdout, stderr, timed out) of one Codex process, stopped with its whole tree at RUN_TIMEOUT."""
    from evals.run import RUN_TIMEOUT
    try:
        stdout, stderr = process.communicate(timeout=RUN_TIMEOUT)
        return stdout or "", stderr or "", False
    except subprocess.TimeoutExpired:
        _stop_tree(process)
        stdout, stderr = process.communicate()
        return stdout or "", (stderr or "") + f"\ntimed out after {RUN_TIMEOUT} s", True


def _joined(turns: list[dict]) -> dict:
    """The turns' fields as one run's: numbers added, lists put together, the last turn's reply."""
    if len(turns) == 1:
        return turns[0]
    out = {**turns[-1]}
    for key in ("num_turns", "tokens", "input_tokens", "cached_tokens", "output_tokens", "reasoning_tokens"):
        out[key] = sum(t[key] for t in turns)
    for key in ("item_types", "tool_items"):
        out[key] = [x for t in turns for x in t[key]]
    out["usage"] = {k: sum(t["usage"].get(k, 0) for t in turns) for k in dict.fromkeys(k for t in turns for k in t["usage"])}
    return out


def run_once_codex(server, case: dict, zone: str, codex: str, model: str | None, effort: str | None,
                   env: dict[str, str], workdir: Path, label: str, keep: bool, popen=subprocess.Popen) -> dict:
    """One Codex run of a case, of one message or two (then): the same outcome as evals/run.py's run_once, with the
    client's own fields beside it. popen is the seam the tests replace: nothing here starts Codex in a test
    (forget_codex_session, which a run of two messages calls, is replaced beside it)."""
    from evals.run import RUN_TIMEOUT, blank_outcome, dates_for
    from evals.switched import write_rule

    user_id, token, seeded = server.person_for(case, zone)
    resolved = judge.resolve(case, {**dates_for(zone), **{f"seed.{k}": v for k, v in seeded.items()}})
    cwd = workdir / f"cwd-{label}"
    cwd.mkdir()
    write_rule(case, cwd, "AGENTS.md")  # read there with --ignore-user-config too
    child = {**env, TOKEN_VARIABLE: token}  # this run's own processes only
    outcome = blank_outcome("codex", model, effort)
    says = [case["say"]] + ([case["then"]] if case.get("then") else [])
    two = len(says) > 1
    turns: list[dict] = []
    failed: list[str] = []  # why the run ended before its last message was answered
    session = None
    first_turn = 0  # how many calls the recorder held when the first message's turn ended
    timed_out = False
    started = time.monotonic()
    for i, say in enumerate(says):
        at = f"turn {i + 1}: " if i else ""
        process = popen(codex_command(codex, say, server.port, cwd, model, effort, saved=two, session=session), cwd=cwd,
                        env=child, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                        encoding="utf-8", errors="replace", shell=False)
        stdout, stderr, timed_out = _one_message(process)
        outcome["exit_code"] = process.returncode
        if i == 0:
            first_turn = len(server.recorder.calls(token))
        if keep:  # the JSONL holds every answer in full: the throwaway person's data, masked for the token
            name = label if i == 0 else f"{label}-turn{i + 1}"
            (workdir / f"out-{name}.jsonl").write_text(judge.masked(stdout, token), encoding="utf-8")
            if stderr:
                (workdir / f"err-{name}.txt").write_text(judge.masked(stderr, token), encoding="utf-8")
        try:
            turn = parse_codex_jsonl(stdout)
        except judge.CliOutputError as e:
            failed = [f"{at}codex: {e}; stderr: {judge.masked(stderr.strip()[-500:], token) or 'none'}"]
            break
        turns.append(turn)
        session = session or turn["session"]
        if two and i == 0 and (not turn["completed"] or turn["errors"] or timed_out or not turn["session"]):
            failed = ["the first turn did not finish, so the second was not sent"]
            break
    del child
    outcome["seconds"] = round(time.monotonic() - started, 1)
    outcome["timed_out"] = timed_out
    shutil.rmtree(cwd, ignore_errors=True)
    if two and session is not None:
        left = forget_codex_session(codex, session, env)
        if left:  # a delete failed: the summary names the session, so it can be removed by hand
            outcome["session_id"], outcome["session_left"] = session, left

    outcome["calls"] = server.recorder.calls(token)
    if two:  # each call's turn, so judge_turns can tell a write made before the second line
        for n, c in enumerate(outcome["calls"]):
            c["turn"] = 1 if n < first_turn else 2
    outcome["methods"] = server.recorder.methods(token)
    outcome["instructions"] = server.recorder.got_instructions(token)
    reasons = list(failed)
    if turns:
        parsed = _joined(turns)
        outcome.update({k: parsed[k] for k in ("reply", "num_turns", "usage", "tokens", "input_tokens", "cached_tokens",
                                               "output_tokens", "reasoning_tokens", "item_types", "tool_items")})
        for i, turn in enumerate(turns):
            if not turn["completed"] or turn["errors"]:
                reasons.append(f"{f'turn {i + 1}: ' if i else ''}codex did not complete the turn: "
                               f"{json.dumps(turn['errors'])[:300]}")
    if timed_out:
        reasons.append(f"timed out after {RUN_TIMEOUT} s")
    if not failed:
        reasons += server.verdict(resolved, outcome["calls"], outcome["reply"], user_id, turns[0]["reply"] if two else None)
    if two:
        outcome["replies"] = [judge.masked(t["reply"], token) for t in turns]
    outcome["reasons"] = [judge.masked(r, token) for r in reasons]
    outcome["reply"] = judge.masked(outcome["reply"], token)
    outcome["passed"] = not outcome["reasons"]
    return outcome
