"""What a person said of a day on the pages, and what becomes of it and of the two tables beside it when the record is erased
or cleaned up (contract figures-phase-1, 1a and C). Every store switched, synthetic data, no network."""
import html
import re
from datetime import timedelta

import pytest
from sqlalchemy import func, select

from app import calllog, db, fitness_store, services, shape_store, shapes, web
from app.services import account, day_facts
from tests import signed_in
from tests.test_rebirth_memory import DAY, NOW, ok, person, site, switched  # noqa: F401 - fixtures
from tests.test_web import post, seam, web_client  # noqa: F401 - fixtures

ON = (DAY - timedelta(days=1)).isoformat()
TABLES = (shape_store.DayFact, shape_store.TargetChange, shape_store.QuestionAsked)


def say(uid, state, on=ON, **more):
    return ok(day_facts.log_day(uid, {"state": state, "date": on, **more}, "claude"))


def count(model, uid):
    with db.new_session() as s:
        return s.scalar(select(func.count()).select_from(model).where(model.user_id == uid))


def versions(uid):
    with db.new_session() as s:
        kept = fitness_store.revisions
        return s.scalar(select(func.count()).select_from(kept).where(kept.c.user_id == uid, kept.c.kind == day_facts.KIND))


def words(answer):
    return " ".join(re.sub(r"<[^>]+>", " ", html.unescape(answer.text)).split())


# ---------------------------------------------------------------- the pages

def test_the_day_page_has_what_was_said_with_a_delete_and_no_form(site):
    client, _, uid, _ = site
    assert signed_in.panels(client.get(f"/day/{ON}").text) == ["Eaten", "More"]
    entry = say(uid, "rest", notes="sore legs")
    said = signed_in.panel(client.get(f"/day/{ON}").text, "Also logged")
    assert signed_in.rows(said) == {"Training": "rest day"}
    assert [signed_in.text(p) for p in said.find_all("p", "entry-note")] == ["Notes sore legs"]
    assert [(signed_in.text(a), a.attrs["href"]) for a in said.find_all("a")] == [
        ("Delete", f"/entries/day/{entry['id']}/delete")] and said.find_all("form") == []
    assert client.get(f"/entries/day/{entry['id']}/edit").status_code == 404


def test_delete_on_its_page_takes_it_out_and_undo_brings_it_back(site):
    client, _, uid, _ = site
    entry = say(uid, "rest")
    asked = client.get(f"/entries/day/{entry['id']}/delete")
    assert asked.status_code == 200 and "Rest day" in words(asked)
    assert count(shape_store.DayFact, uid) == 1 and "kind_of_day" in ok(services.get_log(uid, ON))["days"][0]
    gone = post(client, f"/entries/day/{entry['id']}/delete", revision=entry["entry"]["revision"])
    assert gone.status_code in (302, 303)
    day = client.get(gone.headers["location"])
    assert "Kind of day deleted." in words(day) and signed_in.panels(day.text) == ["Eaten", "More"]
    revision = re.search(r'name="revision" value="(\d+)"', day.text)[1]
    back = post(client, f"/entries/day/{entry['id']}/restore", revision=revision)
    again = client.get(back.headers["location"]).text
    assert signed_in.rows(signed_in.panel(again, "Also logged")) == {"Training": "rest day"}


def test_an_old_form_and_another_persons_entry_delete_nothing(site, make_user):
    client, _, uid, _ = site
    entry = say(uid, "rest")
    ok(services.edit_entry(uid, "day", entry["id"], {"state": "missed"}, "claude", entry["entry"]["revision"]))
    assert post(client, f"/entries/day/{entry['id']}/delete", revision=entry["entry"]["revision"]).status_code == 409
    other = say(make_user(time_zone="UTC").id, "rest")
    assert client.get(f"/entries/day/{other['id']}/delete").status_code == 404
    assert post(client, f"/entries/day/{other['id']}/delete", revision=1).status_code == 404
    with db.new_session() as s:
        assert s.scalar(select(func.count()).select_from(shape_store.DayFact).where(
            shape_store.DayFact.deleted_at.is_not(None))) == 0


def test_the_pages_name_every_kind_of_day_by_its_label(site):
    client, _, uid, _ = site
    for kind in shapes.of(shapes.DAY):
        say(uid, kind.states[0].word, about=kind.name)
    held = words(client.get(f"/day/{ON}"))
    assert all(f"{kind.label} {kind.states[0].shown}" in held for kind in shapes.of(shapes.DAY))


def test_view_draws_what_was_said_over_a_period_and_of_one_day(site):
    client, _, uid, _ = site
    say(uid, "rest"), say(uid, "missed", (DAY - timedelta(days=3)).isoformat())
    held = client.get("/view?show=days-said&over=1w")
    assert held.status_code == 200
    assert "rest day on 1 day" in words(held) and "Nothing said of the other 5 days" in words(held)
    assert "Rest day." in words(client.get(f"/view?show=days-said:{ON}"))


# ---------------------------------------------------------------- erased, and cleaned up

def fill(uid):
    first = say(uid, "rest")
    ok(services.edit_entry(uid, "day", first["id"], {"state": "missed"}, "claude", first["entry"]["revision"]))
    ok(services.update_settings(uid, {"calorie_target_kcal": 2000}, "web"))
    with db.session_scope() as s:
        s.add(shape_store.QuestionAsked(user_id=uid, name="food", about_date=DAY, asked_on=DAY, created_at=db.utcnow()))


@pytest.fixture
def two(person, make_user):
    other = make_user(time_zone="UTC").id
    fill(person), fill(other)
    return person, other


def held(uid):
    return [count(model, uid) for model in TABLES] + [versions(uid)]


@pytest.mark.parametrize("erase", [account.purge, account.delete_account])
def test_stop_keeping_and_delete_my_account_take_all_three_and_the_versions_and_no_one_elses(two, erase):
    me, other = two
    before = held(other)
    assert all(before) and held(me) == before
    assert web.holds_health_data(me) is True
    rows = erase(me)["rows"]
    assert rows["day_fact"] == 1
    if erase is account.purge:  # the delete's answer counts entries alone
        assert rows["target_change"] == 2 and rows["question_asked"] == 1
    assert held(me) == [0, 0, 0, 0] and held(other) == before


def test_the_page_that_deletes_the_account_counts_what_was_said(person):
    fill(person)
    assert dict(web._delete_counts(person))["What you said of a day, events and numbers"] == 1


@pytest.mark.parametrize("model", TABLES, ids=lambda model: model.__tablename__)
def test_each_alone_is_health_data_stop_keeping_has_to_erase(person, model):
    assert web.holds_health_data(person) is False
    fill(person)
    with db.session_scope() as s:
        for other in {*TABLES} - {model}:
            s.execute(other.__table__.delete())
        s.execute(fitness_store.revisions.delete())
        from app.models import User
        s.get(User, person).calorie_target_kcal = None
    assert web.holds_health_data(person) is True


def test_the_clean_up_takes_versions_after_90_days_and_never_what_was_said(two, switched, monkeypatch):
    me, _ = two
    switched[1][0] = NOW + timedelta(days=calllog.VERSION_DAYS + 1)
    monkeypatch.setattr(calllog, "_swept_keys", None)
    calllog.sweep()
    assert held(me) == [1, 2, 1, 0]
