"""Calls per job (docs/evals.md, "Calls per job"): how many calls, steps, seconds and tokens a job takes, so a
change of Spotter can be set beside the run before it.

A switched case may name the job it is a sample of, from the closed list JOBS (evals/switched.py). evals/run.py prints a
block of these figures under its table, and adds one line to jobs.jsonl, only when a case has a job.

- A call is a tools/call Spotter's server received (evals/recorder.py). A refused call counts. The client's own tool
  search never reaches the server, so it is left out, and Claude and Codex are counted the same way.
- A step is one or more calls that overlap in time: each sent before an earlier one was answered.
- Each figure is the median of the job's runs. A run whose conversation never ended (a client that fell over or was cut
  off, so it reported no tokens) made no job: it is counted as unfinished and left out of the medians.

A line of jobs.jsonl: date, commit, clean (nothing in the tree but what is committed, this file apart), client, model,
effort, tool_search, n, and for each job its figures and its cases. Never a reply, an argument, an answer or a token.

  python -m evals.jobs compare <line> <line>     two lines of the file, by number: 1 is the first, -1 the last
"""

import argparse
import datetime as dt
import json
import statistics
import subprocess
import sys
from pathlib import Path

JOBS = ("log_lift", "log_weight", "log_food", "log_cardio", "log_day", "remember", "wind_up", "fix_entry", "progress",
        "delete", "show_page", "fix_several")
FILE = Path(__file__).resolve().parent / "jobs.jsonl"
MEASURES = ("calls", "refused", "steps", "seconds", "tokens", "cost")  # cost: only when the client gives one
ALIKE = ("client", "model", "effort", "tool_search")  # what two lines must share for a difference to mean anything


def steps(calls: list[dict]) -> int | None:
    """How many steps these calls were, or None when a call carries no times."""
    if any(c.get("started") is None or c.get("ended") is None for c in calls):
        return None
    count, until = 0, None
    for start, end in sorted((c["started"], c["ended"]) for c in calls):
        if until is None or start >= until:
            count, until = count + 1, end
        else:
            until = max(until, end)
    return count


def _measured(run: dict) -> dict:
    calls = run.get("calls") or []
    return {"calls": len(calls), "refused": sum(1 for c in calls if c.get("is_error")), "steps": steps(calls),
            "seconds": run.get("seconds"), "tokens": run.get("tokens"), "cost": run.get("cost_usd")}


def _median(values: list) -> float | None:
    known = [v for v in values if v is not None]
    return round(statistics.median(known), 4) if known else None


def figures(results: list[dict]) -> dict:
    """{job: {cases, runs, passed, calls, refused, steps, seconds, tokens[, cost][, unfinished]}} in JOBS' order, from
    evals/run.py's results. A result with no job is in none."""
    found = {}
    for job in JOBS:
        mine = [r for r in results if r.get("job") == job]
        if not mine:
            continue
        runs = [x for r in mine for x in r["runs"]]
        ended = [_measured(x) for x in runs if x.get("tokens")]
        row = {"cases": [r["id"] for r in mine], "runs": len(runs), "passed": sum(1 for x in runs if x["passed"]),
               **{m: _median([x[m] for x in ended]) for m in MEASURES}}
        if row["cost"] is None:
            del row["cost"]
        if len(ended) < len(runs):
            row["unfinished"] = len(runs) - len(ended)
        found[job] = row
    return found


def _shown(measure: str, value) -> str:
    if value is None:
        return "-"
    if measure == "cost":
        return f"${value:.4f}"
    return f"{value:,.0f}" if measure == "tokens" else f"{value:g}"


def block(results: list[dict]) -> str:
    """The lines under the table, or "" when no case has a job."""
    found = figures(results)
    if not found:
        return ""
    measures = [m for m in MEASURES if m != "cost" or any("cost" in row for row in found.values())]
    lines = ["a job, median of its runs:",
             f"{'job':<12} {'passes':>7}" + "".join(f" {m:>9}" for m in measures)]
    for job, row in found.items():
        passes = f"{row['passed']}/{row['runs']}"
        lines.append(f"{job:<12} {passes:>7}" + "".join(f" {_shown(m, row.get(m)):>9}" for m in measures)
                     + (f"  {row['unfinished']} unfinished, left out" if row.get("unfinished") else ""))
    return "\n".join(lines)


# ---------------------------------------------------------------- the file

def tree() -> tuple[str | None, bool | None]:
    """(the commit, whether the tree holds nothing else), this file apart: a run adds to it. (None, None) when git
    cannot say."""
    here = Path(__file__).resolve().parent.parent

    def git(*words: str) -> str:
        return subprocess.run(["git", *words], cwd=here, stdin=subprocess.DEVNULL, capture_output=True, check=True,
                              encoding="utf-8", errors="replace", timeout=30).stdout.strip()
    try:
        return git("rev-parse", "--short", "HEAD"), not git("status", "--porcelain", "--", ".",
                                                            ":(exclude)evals/jobs.jsonl")
    except (OSError, subprocess.SubprocessError):
        return None, None


def line(results: list[dict], *, client: str, model: str | None, effort: str | None, tool_search: str | None, n: int,
         tree: tuple[str | None, bool | None], date: dt.date) -> dict | None:
    """The run's line, or None when no conversation of a case with a job ended: there is nothing to say of a job."""
    found = figures(results)
    if all(row["runs"] == row.get("unfinished") for row in found.values()):
        return None
    commit, clean = tree
    return {"date": date.isoformat(), "commit": commit, "clean": clean, "client": client, "model": model or None,
            "effort": effort or None, "tool_search": tool_search, "n": n, "jobs": found}


def append(row: dict) -> None:
    with FILE.open("a", encoding="utf-8", newline="\n") as f:
        f.write(json.dumps(row) + "\n")


# ---------------------------------------------------------------- compare

def _title(row: dict) -> str:
    clean = {True: "clean tree", False: "tree not clean", None: "tree not known"}[row.get("clean")]
    return (f"{row.get('date')}, commit {row.get('commit')} ({clean}), {row.get('client')} {row.get('model')}, effort "
            f"{row.get('effort')}, tool search {row.get('tool_search')}, n = {row.get('n')}")


def unlike(before: dict, after: dict) -> list[str]:
    """What the two runs do not share, so that no difference of theirs is Spotter's own."""
    return [f"the {key.replace('_', ' ')} is not the same ({before.get(key)}, {after.get(key)})"
            for key in ALIKE if before.get(key) != after.get(key)]


def compare(before: dict, after: dict) -> str:
    """The two lines side by side, job by job. The difference is given only when the client, the model, the effort and
    the tool search are the same in both, and for a job only when its cases are too."""
    apart = unlike(before, after)
    lines = [f"before: {_title(before)}", f"after:  {_title(after)}",
             *([f"No difference is given: {'; '.join(apart)}."] if apart else []),
             "", f"{'job':<12} {'':<8} {'before':>10} {'after':>10}" + ("" if apart else f" {'change':>10}")]
    old, new = before.get("jobs") or {}, after.get("jobs") or {}
    for job in [j for j in JOBS if j in old or j in new]:
        a, b = old.get(job) or {}, new.get(job) or {}
        same = a.get("cases") == b.get("cases")
        lines.append(f"{job:<12} {'passes':<8} {_passes(a):>10} {_passes(b):>10}"
                     + ("" if same or apart else "  not the same cases, so no change is given"))
        for m in MEASURES:
            x, y = a.get(m), b.get(m)
            if x is None and y is None:
                continue
            change = "" if apart or not same or x is None or y is None else f" {_change(m, y - x):>10}"
            lines.append(f"{job:<12} {m:<8} {_shown(m, x):>10} {_shown(m, y):>10}{change}")
    return "\n".join(lines)


def _passes(row: dict) -> str:
    return f"{row['passed']}/{row['runs']}" if row else "-"


def _change(measure: str, by: float) -> str:
    by = round(by, 4)
    return ("+" if by > 0 else "-" if by < 0 else "") + _shown(measure, abs(by))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m evals.jobs", description="Calls per job, from evals/jobs.jsonl.")
    commands = parser.add_subparsers(dest="command", required=True)
    two = commands.add_parser("compare", help="two lines side by side")
    two.add_argument("before", type=int, help="the line's number: 1 is the first, -1 the last")
    two.add_argument("after", type=int)
    args = parser.parse_args(argv)
    rows = FILE.read_text(encoding="utf-8").splitlines() if FILE.exists() else []
    chosen = []
    for number in (args.before, args.after):
        if number == 0 or abs(number) > len(rows):
            print(f"there is no line {number}: {FILE.name} has {len(rows)}")
            return 2
        chosen.append(json.loads(rows[number - 1 if number > 0 else number]))
    print(compare(*chosen))
    return 1 if unlike(*chosen) else 0


if __name__ == "__main__":
    sys.exit(main())
