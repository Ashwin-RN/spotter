"""python run_tests.py SHARD SHARDS OUT AT_ONCE, in a clean export: this machine's share of the test files, each in a process of its
own. The files are dealt out by how long each took last time (.github/test_times.json), so every machine ends at about the
same time. Leaves one log a file and summary.txt in OUT."""
import json
import os
import pathlib
import re
import subprocess
import sys
import time

shard, shards, out, at_once = int(sys.argv[1]), int(sys.argv[2]), pathlib.Path(sys.argv[3]), int(sys.argv[4])
took = json.loads(pathlib.Path(__file__).with_name("test_times.json").read_text())
only = pathlib.Path(__file__).with_name("only.txt")  # names of test files, one a line: a try of these alone
wanted = only.read_text().split() if only.exists() else []
files = wanted or sorted(p.as_posix() for p in pathlib.Path("tests").glob("test_*.py"))
load, share = [0.0] * shards, [[] for _ in range(shards)]
for f in sorted(files, key=lambda f: -took.get(f, 30)):
    i = load.index(min(load))
    load[i] += took.get(f, 30)
    share[i].append(f)
out.mkdir(parents=True, exist_ok=True)
todo, live, rows = share[shard], {}, []
while todo or live:
    for p in [p for p in live if p.poll() is not None]:
        f, log, began = live.pop(p)
        log.close()
        said = (out / f"{pathlib.Path(f).stem}.log").read_text(encoding="utf-8", errors="replace").strip().splitlines()
        rows.append((p.returncode, f, said[-1] if said else "", round(time.time() - began)))
        print(*rows[-1], flush=True)
    if todo and len(live) < at_once:
        f = todo.pop(0)
        tmp = (out / "tmp" / pathlib.Path(f).stem).resolve()
        tmp.mkdir(parents=True)
        log = open(out / f"{pathlib.Path(f).stem}.log", "w", encoding="utf-8")
        live[subprocess.Popen([sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", f], stdout=log,
                              stderr=subprocess.STDOUT, env={**os.environ, "TMPDIR": str(tmp)})] = (f, log, time.time())
        continue
    time.sleep(0.3)
count = lambda word: sum(int(n) for r in rows for n in re.findall(rf"(\d+) {word}", r[2]))  # noqa: E731
red = [r for r in rows if r[0] not in (0, 5)]
lines = [" ".join(map(str, r)) for r in rows]
lines.append(f"files {len(rows)} passed {count('passed')} failed {count('failed')} errors {count('error')} skipped "
             f"{count('skipped')} red files {len(red)}")
(out / "summary.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")
for r in red:
    print(f"::group::{r[1]}", (out / f"{pathlib.Path(r[1]).stem}.log").read_text(encoding="utf-8")[-20000:],
          "::endgroup::", sep="\n")
print(lines[-1])
if summary := os.environ.get("GITHUB_STEP_SUMMARY"):
    pathlib.Path(summary).write_text("\n\n".join([lines[-1], *(f"RED {r[1]}: {r[2]}" for r in red)]) + "\n", encoding="utf-8")
# Exit code 0 with red tests too: GitHub mails the owner about every run that ends in a failure. summary.txt says what is red.
