"""What an assistant is told to do with "remember this", T13: whoami's notes_note by the Keep choice alone, and the link to
the page that holds the switch. The rule for the person's own AI is one constant, read by the evals and handed over by no
answer (first-time-set-up.md, piece 6). Synthetic data only;
SQLite files of the test's own; no network; in-process clients only."""

import re
from pathlib import Path
from urllib.parse import urlsplit

import pytest

from app import agent_text, links, services
from app.services import account, memory
from evals import codex_client, run, switched as switched_evals
from tests.test_rebirth_activity_surfaces import call, page_of
from tests.test_rebirth_agent_surface import initialized
from tests.test_rebirth_memory import choose, ok, person, raw, site, switched  # noqa: F401 - fixtures
from tests.test_web import only_user, seam, sign_in, web_client  # noqa: F401 - fixtures

ON = ("The person keeps their fitness notes in Spotter: it is the one record for them. When they ask to remember "
      "something lasting about their training, food or body, save it with write_log, kind context, and say it was saved in "
      "Spotter once the call succeeds. When their words name no training, food or body matter, ask what it is about "
      "before saving.")
OFF = ("Spotter can keep notes about the person's training, food and body, such as a sore shoulder. That is off for this "
       "account. When they ask to remember such a thing, ask if they want Spotter to keep it. On a yes, they turn on Keep "
       "my notes on Private notes, under Settings (links.notes), then say it again.")
RULE = ("My own fitness record is in Spotter. When I tell you about my own training, food, body weight, sleep or a goal, log "
        "it there in the same reply, and say it is saved only once Spotter says so. What other people did is not mine to "
        "log. When I ask about any of these, look in Spotter before you answer, and quote its numbers instead of working "
        "out your own. When I ask you to remember something about my training, food or body, save it as a Spotter note, not "
        "in your own memory. General questions need no look-up.")
OFFERED = ("save_routine",)


# ---------------------------------------------------------------- notes_note

@pytest.mark.parametrize("keep, share, said", [(None, None, OFF), (False, False, OFF), (True, False, ON),
                                               (True, True, ON)])
def test_notes_note_goes_by_the_keep_choice_alone(site, keep, share, said):
    client, token, uid, _ = site
    if keep is not None:
        choose(uid, True, True)
        choose(uid, keep, share)
    assert call(client, token, "whoami")["notes_note"] == said


def test_notes_note_is_the_same_with_no_note_and_with_50(site):
    client, token, uid, _ = site
    choose(uid, True, True)
    before = raw(client, token, "whoami")
    for i in range(50):
        ok(memory.save(uid, {"text": f"Note {i}", "kind": "fact", "subject": "training"}, "web"))
    assert raw(client, token, "whoami") == before


def test_links_notes_opens_the_page_with_the_switch(site):
    client, token, _, _ = site
    out = call(client, token, "whoami")
    assert out["links"]["notes"] == links.notes_page()
    page = page_of(client, urlsplit(out["links"]["notes"]).path)
    assert re.search(r'<input[^>]*name="keep"', page)


# ---------------------------------------------------------------- setup

@pytest.mark.parametrize("keep", [False, True])
def test_notes_are_no_step_of_setup_and_it_hands_over_the_page_and_not_the_rule(person, keep):
    if keep:
        choose(person, True, False)
    me = ok(services.whoami(person))
    assert "notes" not in me["setup"]["missing"] and RULE not in str(me)
    assert me["links"]["your_ai"] == links.page("your_ai") and "links.your_ai" in me["setup"]["how"]


def test_the_hi_there_pages_steps_do_not_name_notes(person):
    assert "notes" not in account.SETUP_STEPS and "notes" not in account.setup_steps(OFFERED)


# ---------------------------------------------------------------- one rule, one home

def test_the_rule_is_one_constant_read_by_the_evals(tmp_path):
    assert agent_text.PASTE_RULE == RULE
    app = Path(agent_text.__file__).parent
    evals = Path(run.__file__).parent
    words = "save it as a Spotter note, not in your own memory"
    held = [p.name for folder in (app, evals) for p in folder.rglob("*")
            if p.suffix in (".py", ".html", ".json") and words in re.sub(r'"\s*\n\s*"', "", p.read_text("utf-8"))]
    assert held == ["agent_text.py"]
    for name in ("CLAUDE.md", "AGENTS.md"):
        folder = tmp_path / name[:-3]
        folder.mkdir()
        switched_evals.write_rule({"rule": True}, folder, name)
        assert [p.name for p in folder.iterdir()] == [name]
        assert (folder / name).read_text("utf-8").strip() == RULE
    quiet = tmp_path / "none"
    quiet.mkdir()
    switched_evals.write_rule({"id": "x"}, quiet, "CLAUDE.md")
    assert list(quiet.iterdir()) == []


@pytest.mark.parametrize("rule", [True, False], ids=["rule", "no rule"])
@pytest.mark.parametrize("client, name", [("claude", "CLAUDE.md"), ("codex", "AGENTS.md")])
def test_each_client_finds_the_rule_in_its_own_runs_folder_and_nowhere_else(client, name, rule, tmp_path, monkeypatch):
    """What the client's process sees when it starts. No process is started: the seam looks at the folder and stops."""
    from types import SimpleNamespace
    seen = []

    class Stop(Exception):
        pass

    def look(*args, cwd, **more):
        seen.append({p.name: p.read_text("utf-8").strip() for p in Path(cwd).iterdir()})
        raise Stop
    server = SimpleNamespace(port=1, person_for=lambda case, zone: (1, "t.o.k", {}),
                             recorder=SimpleNamespace(calls=lambda token: []))
    case = {"id": "x", "say": "Hello.", "expect": {"reply_has": ["hi"]}, **({"rule": True} if rule else {})}
    with pytest.raises(Stop):
        if client == "claude":
            monkeypatch.setattr(run.subprocess, "run", look)
            run.run_once(server, case, "Asia/Kolkata", "claude", None, {}, tmp_path, "c-1", False)
        else:
            codex_client.run_once_codex(server, case, "Asia/Kolkata", "codex", None, None, {}, tmp_path, "c-1", False,
                                        popen=look)
    assert seen == [{name: RULE} if rule else {}]
    assert not (tmp_path / name).exists()


def test_the_settings_rule_forbids_an_export_and_a_deletion_and_not_the_notes(site):
    client, token, _, _ = site
    rule = agent_text.SETTINGS_RULE
    never, notes = rule.split("never offer them.")
    assert "Exporting data and deleting the account" in never and "notes" not in never
    assert "Only they turn notes on or off, on Private notes under Settings." in notes and "never" not in notes
    assert rule in initialized(client, token)["instructions"]
