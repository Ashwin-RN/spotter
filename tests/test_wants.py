"""What a person wants of Spotter (contract first-time-set-up.md, pieces 1 and 2): the table of questions holds together,
the three states of a question, and migration 0039 up, down and up again over a written row."""
import pytest
from alembic import command
from sqlalchemy.exc import IntegrityError

from app import db, wants
from app.db import make_engine
from app.services import account, wants as kept
from app.want_store import PersonWant
from tests.conftest import alembic_config, new_database

NOW = "2026-12-26 08:00:00.000000"
SENTENCE = 110  # the most characters of a wish
PARTS = {"body", "food", "sessions", "cardio", "weeks", "maintenance", "lifts", "muscles"}


def test_every_question_has_its_words_and_every_choice_its_wish():
    assert len(wants.BY_NAME) == len(wants.QUESTIONS)
    for question in wants.QUESTIONS:
        assert question.asks.endswith("?") and question.changes.endswith(".") and len(question.name) <= 32
        assert len({c.value for c in question.choices}) == len({c.words.casefold() for c in question.choices}) == len(question.choices)
        assert question.skipped is None or question.of(question.skipped) is not None
        for choice in question.choices:
            assert len(choice.value) <= 32 and choice.does.endswith(".") and not choice.words.endswith(".")
            assert choice.wish.endswith(".") and len(choice.wish) <= SENTENCE, choice.wish


def test_every_focus_has_an_order_and_a_first_goal():
    focuses = {None, *(c.value for c in wants.BY_NAME[wants.FOCUS].choices)}
    assert set(wants.ORDER) == set(wants.FIRST_GOAL) == focuses
    for order in wants.ORDER.values():
        named = [*order.starts, *order.then]
        assert order.starts and len(set(named)) == len(named) and set(named) <= PARTS
        assert PARTS - {"muscles"} <= set(named)  # every part of today's review, whatever comes first


@pytest.fixture
def person(make_user):
    return make_user().id


@pytest.fixture
def other(make_user):
    return make_user().id


def test_not_asked_skipped_and_answered_are_three_states(person):
    with db.session_scope() as s:
        assert kept.of(s, person).unasked == tuple(q.name for q in wants.QUESTIONS)
        kept.keep(s, person, {"focus": "lose_weight", "missed": None})
    with db.session_scope() as s:
        held = kept.of(s, person)
        assert held.unasked == ("next_step", "detail")
        assert kept.answered(held) == {"focus": "Lose weight"}
        assert (held.acts("focus"), held.acts("missed"), held.acts("detail")) == ("lose_weight", "briefly", "full")
        assert kept.wishes(held) == ("What matters most to them now: lose weight. In how they are doing, their body weight comes "
                                     "first.")
        kept.keep(s, person, {"focus": None, "next_step": "always"})
    with db.session_scope() as s:
        held = kept.of(s, person)
        assert held.acts("focus") is None and kept.answered(held) == {"next_step": "Yes, without waiting"}
        assert s.query(PersonWant).filter_by(user_id=person).count() == 3  # changed in place


def test_nobody_reads_the_answers_of_another(person, other):
    with db.session_scope() as s:
        kept.keep(s, person, {"focus": "lose_weight"})
        assert kept.of(s, other).held == {} and kept.wishes(kept.of(s, other)) is None


def test_an_answer_that_left_the_table_reads_as_a_skip(person):
    with db.session_scope() as s:
        kept.keep(s, person, {"detail": "a word of before", "gone": "yes"})
        held = kept.of(s, person)
        assert held.held == {"detail": None} and held.acts("detail") == "full"


def test_update_settings_keeps_an_answer_by_its_value_or_its_words_and_null_is_a_skip(person):
    done = account.update_settings(person, {"focus": "lose weight", "next_step": "ALWAYS", "detail": None}, "claude")
    assert done["changed"] == ["focus", "next_step", "detail"], done
    assert "What matters most to you right now? Lose weight." in done["summary"] and "Skipped." in done["summary"]
    again = account.update_settings(person, {"focus": "lose_weight", "detail": ""}, "web")
    assert again["changed"] == []
    with db.session_scope() as s:
        held = kept.of(s, person)
        assert held.unasked == ("missed",) and held.acts("next_step") == "always"


@pytest.mark.parametrize("sent", ["quickly", 3, ["push"], True])
def test_an_answer_that_is_none_of_them_is_refused_with_those_there_are_and_nothing_is_kept(person, sent):
    refused = account.update_settings(person, {"focus": "lose_weight", "missed": sent}, "claude")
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
