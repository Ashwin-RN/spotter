"""The switched weight contract, on a fresh independently migrated database."""

from datetime import datetime, timedelta, timezone
from concurrent.futures import ThreadPoolExecutor

from alembic import command
import pytest
from sqlalchemy import select

from app import config, db, exercises, services
from app.services import account, consent, export
from app import weight_store as store
from app.models import Bodyweight
from tests.conftest import alembic_config, claims, new_database, sign, rpc, settings
from tests.test_rebirth_plans import EVERY_WRITER, _switch_every
from tests.test_web import only_user, post, seam, sign_in, web_client

NOW = datetime(2026, 12, 17, 12, tzinfo=timezone.utc)
DAY = "2026-12-17"
YESTERDAY = "2026-12-16"


@pytest.fixture
def switched(tmp_path, monkeypatch):
    previous = config.get_settings()
    url = "sqlite:///" + (tmp_path / "generation.db").as_posix()
    new_database(url)
    _switch_every(url)
    options = dict(database_url=url, rebuild_enabled=True, **EVERY_WRITER)
    config.use_settings(settings(**options))
    clock = [NOW]
    monkeypatch.setattr(db, "utcnow", lambda: clock[0])
    with db.session_scope() as s:
        exercises.sync(s)
    try:
        yield options, clock
    finally:
        db.dispose()
        config.use_settings(previous)


@pytest.fixture
def person(switched, make_user):
    return make_user(time_zone="Asia/Kolkata").id


def weigh(uid, kg, on=DAY, **extra):
    return services.log_bodyweight(uid, dict(kg=kg, date=on, mode="reading", **extra), "claude")


def test_raw_daily_trend_and_legacy_safety(person):
    assert weigh(person, 79, YESTERDAY)["id"] > 500
    first = weigh(person, 80)
    from app.services.weight import resolve
    held = weigh(person, 82)
    assert held["error"] == "ask_first"
    last = resolve(person, held["proposal"], "confirm", "claude")
    assert last["id"] != first["id"] and last["replaced"] is None
    assert last["trend"]["now_avg"] == 80 and last["trend"]["weigh_ins"] == 3
    assert last["trend"]["latest"]["kg"] == 82
    log = services.get_log(person, days=2)
    day = log["days"][0]
    assert log["totals"]["weigh_ins"] == 3
    assert day["weigh_in"]["kg"] == 82 and day["mean_kg"] == 81
    assert [r["kg"] for r in day["readings"]] == [80, 82]
    trend = services.get_trends(person)["bodyweight"]
    assert [p["kg"] for p in trend["series"]] == [79, 81]
    assert trend["weigh_ins_28d"] == 3
    assert services.log_bodyweight(person, {"kg": 81}, "claude")["error"] == "ambiguous_weight"
    assert weigh(person, 82)["duplicate"]
    assert not weigh(person, 82, allow_repeat=True)["duplicate"]
    assert len(services.get_data(person, {"area": "weigh_ins"})["rows"]) == 4
    rows = services.get_data(person, {"area": "days", "fields": ["date", "weight_kg"]})["rows"]
    assert rows[:2] == [[DAY, 81.33], [YESTERDAY, 79]]


def test_stale_edit_undo_delete_restore_and_owner(person, make_user):
    other = make_user(time_zone="UTC").id
    item = weigh(person, 80)["id"]
    assert services.edit_entry(other, "bodyweight", item, {"kg": 81}, "web")["error"] == "not_found"
    edit = services.edit_entry(person, "bodyweight", item, {"kg": 81, "revision": 1}, "web")
    assert edit["after"]["revision"] == 2
    assert services.edit_entry(person, "bodyweight", item, {"kg": 82, "revision": 1}, "web")["error"] == "stale_revision"
    assert services.restore_entry(person, "bodyweight", item, "web", undo_edit=True, revision=2)["entry"]["kg"] == 80
    assert services.delete_entry(person, "bodyweight", item, "web", revision=3)["deleted"]
    assert services.restore_entry(person, "bodyweight", item, "web", revision=4)["entry"]["revision"] == 5
    assert services.entry_to_delete(person, "bodyweight", 500)["error"] == "not_found"
    assert "weight_revisions.csv" in export.export_data(person)["files"]


def test_baseline_boundaries_expiry_and_evidence(switched, person):
    _, clock = switched
    weigh(person, 80, YESTERDAY)
    assert "id" in weigh(person, 82.4)
    hold = weigh(person, 90)
    assert hold["error"] == "ask_first"
    assert services.get_log(person)["totals"]["weigh_ins"] == 1
    from app.services.weight import resolve
    assert resolve(person, hold["proposal"], "cancel", "claude")["cancelled"]
    assert "error" in resolve(person, hold["proposal"], "confirm", "claude")
    hold = weigh(person, 90)
    weigh(person, 81)
    assert "error" in resolve(person, hold["proposal"], "confirm", "claude")
    hold = weigh(person, 90)
    clock[0] += timedelta(seconds=301)
    assert resolve(person, hold["proposal"], "confirm", "claude")["error"] == "proposal_expired"


def test_committed_only_and_rollback_does_not_consume(person):
    from app.services import weight
    weigh(person, 80)
    hold = weigh(person, 90)
    def broken(value):
        raise ValueError("malformed answer")
    confirm = lambda: weight.resolve(person, hold["proposal"], "confirm", "claude")
    with pytest.raises(ValueError, match="malformed answer"):
        weight.atomic(person, "log", "confirm-01", {"action": "confirm"}, confirm, validate=broken)
    assert services.get_log(person)["totals"]["weigh_ins"] == 1
    result = weight.atomic(person, "log", "confirm-01", {"action": "confirm"}, confirm)
    assert result["weigh_in"]["kg"] == 90
    assert weight.atomic(person, "log", "confirm-01", {"action": "confirm"}, confirm) == result
    assert services.get_log(person)["totals"]["weigh_ins"] == 2


def test_retry_race_and_purge(person, make_user):
    from app.services.weight import atomic
    other = make_user(time_zone="UTC").id
    weigh(other, 65)
    def request():
        return atomic(person, "log", "stable-key", {"kg": 80}, lambda: weigh(person, 80, allow_repeat=True))
    with ThreadPoolExecutor(max_workers=2) as pool:
        a, b = list(pool.map(lambda _: request(), range(2)))
    assert a == b and "id" in a
    assert services.get_log(person)["totals"]["weigh_ins"] == 1
    assert atomic(person, "edit_entry", "stable-key", {"kg": 80}, lambda: {})["error"] == "key_reused"
    assert account.purge(person)["purged"]
    assert request()["error"] == "already_done"
    assert services.get_log(person)["totals"]["weigh_ins"] == 0
    assert services.get_log(other)["days"][0]["weigh_in"]["kg"] == 65
    assert "80" not in export.export_data(person)["files"]["bodyweight.csv"]


def test_zone_and_authority(switched, make_user):
    from app.services.weight import resolve
    uid = make_user(time_zone=None).id
    assert weigh(uid, 80)["error"] == "time_zone_not_set"
    services.update_settings(uid, {"time_zone": "UTC"}, "web")
    weigh(uid, 80)
    hold = weigh(uid, 90)
    consent.take_back(uid, "assistant")
    assert "error" in weigh(uid, 80)
    consent.agree(uid, consent.BOXES)
    assert "error" in resolve(uid, hold["proposal"], "confirm", "claude")


def test_an_old_weigh_in_stays_in_its_table_and_a_stale_writer_is_refused(tmp_path, monkeypatch):
    url = "sqlite:///" + (tmp_path / "populated.db").as_posix()
    cfg = alembic_config(url)
    command.upgrade(cfg, "0022")
    engine = db.make_engine(url)
    with engine.begin() as c:
        c.exec_driver_sql("""INSERT INTO user (provider,subject,time_zone,created_at,updated_at,last_seen_at)
            VALUES ('workos','before','UTC',CURRENT_TIMESTAMP,CURRENT_TIMESTAMP,CURRENT_TIMESTAMP)""")
        c.exec_driver_sql("""INSERT INTO bodyweight(user_id,date,kg,logged_by,dedupe_key,created_at,updated_at)
            VALUES (1,'2026-12-12',75,'web','old',CURRENT_TIMESTAMP,CURRENT_TIMESTAMP)""")
    command.upgrade(cfg, "head")
    store.activate(engine, writer="first", historical_max=900)
    with pytest.raises(store.WrongWriter):
        store.activate(engine, writer="second", historical_max=900)
    engine.dispose()
    prev = config.get_settings()
    try:
        config.use_settings(settings(database_url=url, rebuild_enabled=True, weight_writer="first"))
        assert services.get_log(1)["totals"]["weigh_ins"] == 0
        with db.new_session() as s:
            assert s.scalar(select(Bodyweight.kg)) == 75
        assert "75" not in export.export_data(1)["files"]["bodyweight.csv"]
        config.use_settings(settings(database_url=url))
        with pytest.raises(store.WrongWriter):
            services.log_bodyweight(1, {"kg": 78}, "web")
    finally:
        db.dispose()
        config.use_settings(prev)


def test_protocol_and_page(switched, web_client):
    options, _ = switched
    client = web_client(**options)
    sign_in(client)
    u = only_user()
    services.update_settings(u.id, {"time_zone": "UTC"}, "web")
    token = sign(claims(sub=u.subject), seed=False)
    def call(tool, **args):
        r = rpc(client, "tools/call", {"name": tool, "arguments": args}, token=token)
        assert r.status_code == 200
        return r.json()["result"]["structuredContent"]
    assert post(client, f"/day/{DAY}/weigh-in", kg="80", mode="reading").status_code == 303
    args = dict(kind="bodyweight", details={"kg": 90, "mode": "reading"}, key="weight-90")
    held = call("log", **args)
    assert held["error"] == "ask_first" and call("log", **args) == held
    confirm = dict(kind="bodyweight", details={"action": "confirm", "proposal": held["proposal"]}, key="approve-90")
    reply = call("log", **confirm)
    assert reply["weigh_in"]["kg"] == 90 and call("log", **confirm) == reply
    assert call("get_log")["days"][0]["mean_kg"] == 85
    page = client.get(f"/day/{DAY}")
    assert page.status_code == 200
    for r in call("get_log")["days"][0]["readings"]:
        assert f'/entries/bodyweight/{r["id"]}/edit' in page.text



def test_a_kept_answer_is_given_back_before_the_account_is_asked_about_again(person):
    """security-part-2.md D6: a call sent again has written what it wrote. A new one is asked first, and leaves no key."""
    from app.models import User
    from app.services import common, weight
    send = lambda key: weight.atomic(person, "log", key, {"kg": 80}, lambda: weigh(person, 80))  # noqa: E731
    first = send("first-key")
    with db.session_scope() as s:
        s.get(User, person).status = common.SUSPENDED_STATUS
    again = send("first-key")
    assert isinstance(again, weight.Kept) and again == first
    assert send("second-key")["error"] == "consent_required"
    with db.session_scope() as s:
        s.get(User, person).status = "active"
    assert send("second-key")["duplicate"] is True  # the refused call left no key behind


def test_a_weigh_in_sent_twice_says_so_in_the_words_of_every_kind(person):
    from app.services import common
    assert "note" not in weigh(person, 80)
    assert weigh(person, 80)["note"] == common.duplicate_note("weigh-in")


def test_an_edit_over_3_percent_off_waits_for_a_yes(person):
    from app.services import weight
    weigh(person, 80)
    item = weigh(person, 80.5)["id"]
    edit = lambda **change: services.edit_entry(person, "bodyweight", item, change, "claude")  # noqa: E731
    asked = edit(lb=200)
    assert asked["error"] == "ask_first" and asked["change"]["entry_id"] == item
    assert services.get_entry(person, "bodyweight", item)["entry"]["revision"] == 1  # nothing written yet
    done = weight.resolve(person, asked["proposal"], "confirm", "claude")
    assert done["changed"] == ["kg"] and done["after"]["kg"] == pytest.approx(90.718474)
    assert (done["after"]["original_value"], done["after"]["original_unit"]) == ("200", "lb")
    assert "error" not in edit(kg=85)  # near the average, which this weigh-in is part of
    back = services.restore_entry(person, "bodyweight", item, "claude", undo_edit=True)
    assert back["undone"] is True and back["entry"]["original_value"] == "200"
