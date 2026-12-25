"""What an assistant is told to do with "remember this", T13: whoami's notes_note by the Keep choice alone, the link to
the page that holds the switch, and the setup step for notes. Only with every store switched; any other surface has none
of it. The rule for the person's own AI is one constant, read by the setup words and by the evals. Synthetic data only;
SQLite files of the test's own; no network; in-process clients only."""

import json
import re
from pathlib import Path
from urllib.parse import urlsplit

import pytest

from app import agent_text, links, services
from app.services import account, memory
from evals import codex_client, run, switched as switched_evals
from tests.test_rebirth_activity_surfaces import call, page_of
from tests.test_rebirth_agent_surface import MIXED, initialized, mixed  # noqa: F401 - a fixture
from tests.test_rebirth_memory import choose, ok, person, raw, site, switched  # noqa: F401 - fixtures
from tests.test_web import only_user, seam, sign_in, web_client  # noqa: F401 - fixtures

ON = ("The person keeps their fitness notes in Spotter: it is the one record for them. When they ask to remember "
      "something lasting about their training, food or body, save it with log, kind context, and say it was saved in "
      "Spotter once the call succeeds. When their words name no training, food or body matter, ask what it is about "
      "before saving.")
OFF = ("Spotter can keep notes about the person's training, food and body, such as a sore shoulder. That is off for this "
       "account. When they ask to remember such a thing, ask if they want Spotter to keep it. On a yes, they turn on Keep "
       "my notes on Private notes, under Settings (links.notes), then say it again.")
RULE = ("Use Spotter as my fitness record, goals included. When I ask you to remember something about my training, food or "
        "body, save it as a Spotter note, not in your own memory. If my words name none of those, ask me what it is about "
        "before you save it. Tell me whether Spotter confirmed the save.")
ASK = (" For notes, ask if they want Spotter to keep their notes about training, food and body. On a yes, give them "
       "links.notes to turn on Keep my notes, and this rule to save in their own AI's instructions themselves: ")
OFFERED = ("save_routine",)


def who(uid) -> dict:
    return ok(services.whoami(uid, OFFERED))


def finish_setup(uid) -> None:
    """Every setup step done but notes and import."""
    ok(services.log_bodyweight(uid, {"kg": 80}, "claude"))
    ok(services.log_lifts(uid, {"sets": [{"exercise": "Back Squat", "weight_kg": 100, "reps": 5}]}, "claude"))
    ok(services.set_goal(uid, {"kind": "bodyweight", "target_value": 75, "target_date": "2027-06-30"}, "claude"))
    ok(services.save_food(uid, {"name": "Roti", "serving_label": "1 roti", "kcal_per_serving": 120}, "claude"))
    ok(services.save_routine(uid, {"name": "Leg day", "lifts": [{"exercise": "Back Squat", "sets": 3, "reps": 5}]},
                             "claude"))
    ok(services.update_settings(uid, {"calorie_target_kcal": 2000, "target_sessions_per_week": 3,
                                      "target_cardio_minutes_per_week": 90}, "web"))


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


@pytest.mark.parametrize("mixed", sorted(MIXED), indirect=True)
def test_a_surface_not_folded_has_none_of_it(mixed):
    client, token, _ = mixed
    out = ok(call(client, token, "whoami"))
    assert "notes_note" not in out and "notes" not in out["links"]
    assert "notes" not in out["setup"]["missing"] and out["setup"]["how"] == account.SETUP_HOW
    assert RULE not in json.dumps(out)


@pytest.mark.old_side
def test_with_nothing_switched_whoami_has_none_of_it(make_user):
    out = who(make_user(time_zone="UTC").id)
    assert "notes_note" not in out and set(out["links"]) == {"settings", "home", "hi_there"}
    assert "notes" not in out["setup"]["missing"] and out["setup"]["how"] == account.SETUP_HOW


# ---------------------------------------------------------------- the setup step

def test_with_keep_off_notes_is_a_step_just_before_import_and_its_words_end_how(person):
    setup = who(person)["setup"]
    assert setup["missing"][-2:] == ["notes", "import"] and setup["missing"].count("notes") == 1
    assert setup["how"] == account.SETUP_HOW + ASK + RULE


def test_with_keep_on_there_is_no_notes_step(person):
    choose(person, True, False)
    setup = who(person)["setup"]
    assert "notes" not in setup["missing"] and setup["missing"][-1] == "import"
    assert setup["how"] == account.SETUP_HOW


@pytest.mark.parametrize("keep", [False, True])
def test_notes_never_keeps_setup_alive(person, keep):
    if keep:
        choose(person, True, False)
    finish_setup(person)
    assert "setup" not in who(person)


def test_the_hi_there_pages_steps_do_not_name_notes(person):
    assert "notes" not in account.SETUP_STEPS and "notes" not in account.setup_steps(OFFERED)


# ---------------------------------------------------------------- one rule, one home

def test_the_rule_is_one_constant_read_by_setup_and_by_the_evals(person, tmp_path):
    assert agent_text.REMEMBER_RULE == RULE and agent_text.SETUP_NOTES == ASK + RULE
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
