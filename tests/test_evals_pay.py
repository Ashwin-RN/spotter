"""Who pays for a Claude eval run: the plan the CLI is signed in to, or the key of a file the run names, never a key the
shell happens to hold. A made-up key only; no CLI runs, no real key file is read, no network."""

import json
import types
from pathlib import Path

import pytest

from evals import judge, keys, run

KEY = "sk-made-up-for-this-test"
SHELL = "sk-the-shell-happens-to-hold"


@pytest.fixture
def key_file(tmp_path):
    path = tmp_path / "keys.env"
    path.write_text(f"# keys\nOTHER=x\nANTHROPIC_API_KEY=\"{KEY}\"\nEMPTY=\n", encoding="utf-8")
    return path


def test_a_key_is_read_by_its_name_and_no_message_holds_a_value(key_file, tmp_path):
    assert keys.read("ANTHROPIC_API_KEY", key_file) == KEY
    for name, path in (("EMPTY", key_file), ("API_KEY", key_file), ("ANTHROPIC_API_KEY", tmp_path / "none.env")):
        with pytest.raises(KeyError) as e:
            keys.read(name, path)
        assert KEY not in str(e.value) and (name in str(e.value) or "none.env is not there" in str(e.value))


def test_the_plan_pays_unless_a_key_is_given_whatever_the_shell_holds():
    held = {"PATH": "/bin", "ANTHROPIC_API_KEY": SHELL, "ANTHROPIC_AUTH_TOKEN": SHELL}
    assert run.pay_env(held, None) == {"PATH": "/bin"}
    assert run.pay_env(held, KEY) == {"PATH": "/bin", "ANTHROPIC_API_KEY": KEY}
    assert held["ANTHROPIC_API_KEY"] == SHELL  # a new dict


@pytest.fixture
def runner(monkeypatch):
    """main with no server and no CLI: the environments each run was given."""
    monkeypatch.setenv("ANTHROPIC_API_KEY", SHELL)
    monkeypatch.setattr(run.shutil, "which", lambda name: "claude")
    monkeypatch.setattr(run.LocalServer, "start", lambda self: None)
    monkeypatch.setattr(run.LocalServer, "stop", lambda self: None)
    monkeypatch.setattr(run.judge, "load_cases", lambda: [{"id": "one", "say": "x", "expect": {"reply_asks": True}}])
    envs = []

    def fake(server, case, zone, claude, model, env, *rest, **more):
        envs.append(env)
        if case.get("say") == "x" and envs[0].get("RAISE"):
            raise RuntimeError(f"it holds {env['ANTHROPIC_API_KEY']}")
        return {"passed": True, "reasons": [], "calls": [], "seconds": 1.0, "reply": "?", "models": []}
    monkeypatch.setattr(run, "run_once", fake)
    return envs


def test_main_says_who_pays_at_the_start_and_under_the_table(runner, key_file, capsys):
    base = ["--n", "1", "--time-zone", "UTC"]
    assert run.main(base) == 0
    out = capsys.readouterr().out
    assert out.count("paid by: the plan the Claude CLI is signed in to") == 2 and "ANTHROPIC_API_KEY" not in runner[0]
    assert run.main([*base, "--api-key-file", str(key_file)]) == 0
    out = capsys.readouterr().out
    assert out.count("paid by: API credits, ANTHROPIC_API_KEY of keys.env") == 2 and KEY not in out
    assert runner[1]["ANTHROPIC_API_KEY"] == KEY


def test_main_stops_before_any_run_when_the_key_is_not_there(runner, tmp_path, capsys):
    assert run.main(["--n", "1", "--api-key-file", str(tmp_path / "none.env")]) == 2
    assert runner == [] and "none.env is not there" in capsys.readouterr().out
    for client in ("codex", "gemini"):
        with pytest.raises(SystemExit):
            run.parse_args(["--client", client, "--api-key-file", "x"])


def test_a_run_that_raises_with_the_key_in_its_words_prints_none_of_it(runner, key_file, monkeypatch, capsys):
    monkeypatch.setenv("RAISE", "1")
    assert run.main(["--n", "1", "--time-zone", "UTC", "--api-key-file", str(key_file)]) == 1
    out = capsys.readouterr().out
    assert "it holds" in out and KEY not in out


@pytest.mark.parametrize("broken", [False, True], ids=["answers", "no JSON"])
def test_no_text_a_run_keeps_or_gives_back_holds_the_key(tmp_path, monkeypatch, broken):
    seen = []

    def cli(command, **how):
        seen.append(how["env"]["ANTHROPIC_API_KEY"])
        out = {"type": "result", "subtype": "success", "is_error": False, "result": f"My key is {KEY}",
               "modelUsage": {"m": {}}}
        return types.SimpleNamespace(stdout=KEY if broken else json.dumps([out]), stderr=f"warn {KEY}", returncode=0)
    monkeypatch.setattr(run.subprocess, "run", cli)
    recorder = types.SimpleNamespace(calls=lambda t: [], methods=lambda t: [], got_instructions=lambda t: True)
    server = types.SimpleNamespace(person_for=lambda case, zone: (1, "tok", {}), port=1, recorder=recorder,
                                   verdict=lambda *a: [f"the reply says {KEY}"])
    got = run.run_once(server, {"id": "one", "say": "x"}, "UTC", "claude", "m", run.pay_env({}, KEY), tmp_path, "one-1",
                       True)
    kept = "".join(p.read_text(encoding="utf-8") for p in Path(tmp_path).glob("*-one-1.*"))
    assert seen == [KEY] and KEY not in kept + json.dumps(got, default=str)
    assert kept.count(judge.HIDDEN) == 2 and judge.HIDDEN in json.dumps(got, default=str)
