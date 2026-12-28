"""What a person wants of Spotter (contract first-time-set-up.md, pieces 1 and 2): the table of questions holds together,
the three states of a question, and migration 0039 up, down and up again over a written row."""
from datetime import date

import pytest
from alembic import command
from sqlalchemy.exc import IntegrityError

from app import agent_text, db, wants
from app.db import make_engine
from app.models import User
from app.services import account, review, wants as kept
from app.services.towards import NOTE, Toward
from app.want_store import PersonWant
from tests.conftest import alembic_config, new_database

NOW = "2026-12-26 08:00:00.000000"
TODAY = date(2026, 12, 26)
SENTENCE = 110  # the most characters of a wish
PARTS = {"body", "food", "sessions", "cardio", "weeks", "maintenance", "lifts", "muscles"}


def test_every_question_has_its_words_and_every_choice_its_wish():
    assert len(wants.BY_NAME) == len(wants.QUESTIONS)
    for question in wants.QUESTIONS:
        assert question.asks.endswith("?") and question.changes.endswith(".") and len(question.name) <= 32
        assert len({c.value for c in question.choices}) == len({c.words.casefold() for c in question.choices}) == len(question.choices)
        assert question.of(question.skipped) is not None
        for choice in question.choices:
            assert len(choice.value) <= 32 and choice.does.endswith(".") and not choice.words.endswith(".")
            assert choice.wish.endswith(".") and len(choice.wish) <= SENTENCE, choice.wish


@pytest.fixture
def person(make_user):
    return make_user().id


@pytest.fixture
def other(make_user):
    return make_user().id


def test_whatever_they_work_towards_has_an_order_and_there_is_one_first_goal(person):
    """What a part is about puts it first, and every part has one place, whatever comes first."""
    figures = [(part.name, name) for part in review.PARTS.values() for name in part.about if name.startswith("figure:")]
    assert {part for part, _ in figures} == PARTS - {"weeks", "maintenance", "lifts"}  # no figure is what those are about
    with db.new_session() as s:
        user = s.get(User, person)
        for first, about in ((None, ()), *((part, (name,)) for part, name in figures)):
            aims = [Toward(NOTE, 1, None, about)] if about else []
            order = review.Lead(s, user, TODAY, kept.of(s, person), aims, TODAY, TODAY, "").order
            assert len(order) == len(PARTS) and set(order) == PARTS and order[0] == (first or "body"), about
    assert account._first_goal() == agent_text.FIRST_GOAL_OFFER.format(goal="any goal with a date, in their own words")


def test_not_asked_skipped_and_answered_are_three_states(person):
    with db.session_scope() as s:
        assert kept.of(s, person).unasked == tuple(q.name for q in wants.QUESTIONS)
        assert kept.of(s, person).to_ask == ("towards", *(q.name for q in wants.QUESTIONS))
        kept.keep(s, person, {"next_step": "always", "missed": None})
    with db.session_scope() as s:
        held = kept.of(s, person)
        assert held.unasked == ("detail",) and held.to_ask == ("towards", "detail")
        assert kept.answered(held) == {"next_step": "Yes, without waiting"}
        assert (held.acts("next_step"), held.acts("missed"), held.acts("detail")) == ("always", "briefly", "full")
        assert kept.wishes(held) == "They want the next step given here, without asking for it."
        kept.keep(s, person, {"next_step": None, "detail": "takeaway", "towards": None})
    with db.session_scope() as s:
        held = kept.of(s, person)
        assert held.acts("next_step") == "no" and kept.answered(held) == {"detail": "Only the takeaway"}
        assert held.to_ask == () and s.query(PersonWant).filter_by(user_id=person).count() == 4  # changed in place


def test_nobody_reads_the_answers_of_another(person, other):
    with db.session_scope() as s:
        kept.keep(s, person, {"next_step": "always"})
        assert kept.of(s, other).held == {} and kept.wishes(kept.of(s, other)) is None


def test_an_answer_that_left_the_table_reads_as_a_skip(person):
    with db.session_scope() as s:
        kept.keep(s, person, {"detail": "a word of before", "gone": "yes"})
        held = kept.of(s, person)
        assert held.held == {"detail": None} and held.acts("detail") == "full"


def test_update_settings_keeps_an_answer_by_its_value_or_its_words_and_null_is_a_skip(person):
    done = account.update_settings(person, {"missed": "push me", "next_step": "ALWAYS", "detail": None}, "claude")
    assert done["changed"] == ["missed", "next_step", "detail"], done
    assert "If you miss a target, how should it come up? Push me." in done["summary"] and "Skipped." in done["summary"]
    again = account.update_settings(person, {"missed": "push", "detail": ""}, "web")
    assert again["changed"] == []
    with db.session_scope() as s:
        held = kept.of(s, person)
        assert held.to_ask == ("towards",) and (held.acts("missed"), held.acts("next_step")) == ("push", "always")


@pytest.mark.parametrize("sent", ["quickly", 3, ["push"], True])
def test_an_answer_that_is_none_of_them_is_refused_with_those_there_are_and_nothing_is_kept(person, sent):
    refused = account.update_settings(person, {"next_step": "always", "missed": sent}, "claude")
    assert refused["error"] == "invalid_field" and "when_asked, briefly, straight, push" in refused["fix"]
    with db.session_scope() as s:
        assert kept.of(s, person).held == {}


def _insert(c, table: str, **values) -> None:
    c.exec_driver_sql(f'INSERT INTO "{table}" ({", ".join(values)}) VALUES ({", ".join("?" * len(values))})', tuple(values.values()))


def _dump(engine) -> dict:
    """The whole database: its schema as written, and every row of every table but the number it stands at."""
    with engine.connect() as c:
        schema = c.exec_driver_sql("SELECT type, name, sql FROM sqlite_master ORDER BY type, name").all()
        return {"schema": schema, **{name: sorted(map(repr, c.exec_driver_sql(f'SELECT * FROM "{name}"').all()))
                                     for kind, name, _ in schema if kind == "table" and name != "alembic_version"}}


def test_the_migration_goes_up_down_and_up_and_touches_nothing_else(tmp_path):
    url = "sqlite:///" + (tmp_path / "wants.db").as_posix()
    new_database(url, "0038")
    engine, cfg = make_engine(url), alembic_config(url)
    try:
        with engine.begin() as c:
            _insert(c, "user", id=1, provider="workos", subject="s1", claude_can="log", add_back_exercise_kcal=0,
                    created_at=NOW, updated_at=NOW, last_seen_at=NOW)
            _insert(c, "weight_reading", id=11, user_id=1, revision=1, created_at=NOW, updated_at=NOW, date="2026-12-20",
                    zone="UTC", logged_by="web", dedupe_key="k", kg=80, original_value="80", original_unit="kg")
        before = _dump(engine)
        for _ in range(2):
            command.upgrade(cfg, "0039")
            with engine.begin() as c:
                _insert(c, "person_want", user_id=1, name="focus", answer=None, at=NOW)
                with pytest.raises(IntegrityError), c.begin_nested():
                    _insert(c, "person_want", user_id=1, name="focus", answer="lose_weight", at=NOW)
            after = _dump(engine)
            assert {name for _, name, _ in after["schema"]} - {name for _, name, _ in before["schema"]} == {
                "person_want", "uq_person_want_name"}
            assert {t: rows for t, rows in after.items() if t not in ("schema", "person_want")} == {
                t: rows for t, rows in before.items() if t != "schema"}
            command.downgrade(cfg, "0038")
            assert _dump(engine) == before
    finally:
        engine.dispose()
