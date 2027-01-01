"""P6, package B: the import page and its door for an import written in parts. Synthetic data only; no network;
in-process clients only; the clock is frozen at the neighbours' NOW.

The page runs against package A's real engine (app/services/import_parts.py); the runner is advanced only by
import_parts.run_until_idle or run_once (Engine.check), never by a thread of its own but in the lifespan tests."""

import asyncio
import json
import re
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import delete, func, select
from starlette.testclient import TestClient

from app import calllog, db, import_store, main, web
from app import weight_store as store
from app.main import create_app
from app.services import exercises_own, import_file, import_history, import_parts, imports
from tests.conftest import settings
from tests.test_rebirth_import_batch import batches, food, imported, live, proposals, run, waist, weigh  # noqa: F401
from tests.test_rebirth_memory import NOW, ok, person, site, switched  # noqa: F401 - fixtures
from tests.test_web import WEB, only_user, seam, session_of, sign_in, web_client  # noqa: F401 - fixtures

PAGE = "/settings/import"
UNITS = {"weight_unit": "kg", "length_unit": "cm", "distance_unit": "km"}


def sent(*rows, units=None, source=None, left_out=None, mappings=None) -> str:
    """The rows field as the page's script posts it."""
    return json.dumps({"rows": list(rows), "units": UNITS if units is None else units, "source": source,
                       "left_out": left_out or [], "mappings": mappings or []}, separators=(",", ":"))


def post(client, **fields):
    return client.post(PAGE, data={"csrf_token": session_of(client)["csrf"], **fields})


def lift(on):
    return {"kind": "lift_session", "date": on, "sets": [{"exercise": "Back Squat", "weight": 100, "reps": 5}]}


HIDDEN = re.compile(r'(name="(?:csrf_token|key|version|code)" value=")[^"]*(")')
NONCE = re.compile(r'(nonce=")[^"]*(")')
ASSET = re.compile(r'(\?v=)[0-9A-Za-z_-]+')
HEX = re.compile(r"\b[0-9a-f]{64}\b")


def _page(text: str) -> str:
    """A page's HTML with what changes from run to run (the form's secrets, the CSP nonce, an asset's version, a
    preview's version hash) put to one placeholder."""
    main = re.search(r"<main\b.*?</main>", text, re.S)
    text = main.group(0) if main else text
    for pattern in (HIDDEN, NONCE):
        text = pattern.sub(r"\1*\2", text)
    return HEX.sub("*", ASSET.sub(r"\1*", text))


def _plain(value) -> object:
    """A service's answer as JSON text would carry it, with each preview's version hash put to one placeholder."""
    return json.loads(HEX.sub("*", json.dumps(value, default=str, sort_keys=True)))


def _small_answers(site) -> dict:
    """Every answer a small import gives through the page and its service, in the order a person meets them: the send,
    the preview and its review, a choice, the yes and the published page."""
    client, _, uid, _ = site
    imported(uid, weigh("2026-12-14", 80))
    rows = sent(weigh("2026-12-14", 82), weigh("2026-12-15", 81), lift("2026-12-15"), food("2026-12-15"),
                run("2026-12-15"), waist("2026-12-15", 82), left_out=[{"reason": "Warm-up sets", "rows": 2}])
    out = {"posted": _plain(import_file.posted(rows))}
    r = post(client, action="stage", rows=rows)
    out["stage"] = [r.status_code, r.headers.get("location")]
    batch = int(re.search(r"batch=(\d+)", r.headers["location"]).group(1))
    out["view"] = _plain(import_file.view(uid, batch))
    out["view_review"] = _plain(import_file.view(uid, batch, True))
    out["page"] = _page(client.get(f"{PAGE}?batch={batch}").text)
    out["page_review"] = _page(client.get(f"{PAGE}?batch={batch}&review=1").text)
    version = import_file.view(uid, batch)["version"]
    r = post(client, action="choose", batch=str(batch), version=version, scope="day", on="2026-12-14",
             kind="bodyweight", choice="file", back="review")
    out["choose"] = [r.status_code, r.headers.get("location")]
    out["view_chosen"] = _plain(import_file.view(uid, batch))
    version = import_file.view(uid, batch)["version"]
    r = post(client, action="confirm", batch=str(batch), version=version)
    out["confirm"] = [r.status_code, r.headers.get("location")]
    out["view_published"] = _plain(import_file.view(uid, batch))
    out["page_published"] = _page(client.get(f"{PAGE}?batch={batch}").text)
    out["confirm_again"] = _plain(import_file.confirm(uid, batch, version))
    return out


def test_small_page_answers_equal_golden(site):
    """A small import (6 rows, one held day, a choice, the yes) answers as it did on the tree before P6, through the
    page and its service, every word: GOLDEN was recorded on that tree, before any of package B's changes."""
    assert _small_answers(site) == GOLDEN


# ---------------------------------------------------------------- package A's engine, the real one

class Engine:
    """The real engine (app/services/import_parts.py), every function its own. Two spies only, each calling the real
    function: wake counts its calls, and start keeps each runner it started, for the lifespan tests to see it closed."""

    def __init__(self, monkeypatch):
        self.woken, self.started = 0, []
        real_wake, real_start = import_parts.wake, import_parts.start

        def wake(s=None):
            self.woken += 1
            return real_wake(s)

        def start(admission):
            self.started.append(real_start(admission))
            return self.started[-1]

        monkeypatch.setattr(import_parts, "wake", wake)
        monkeypatch.setattr(import_parts, "start", start)

    def check(self) -> int:
        """The runner's turns until nothing is due (import_parts.run_until_idle): the runs checking when called."""
        with db.new_session() as s:
            due = s.scalar(select(func.count()).select_from(import_store.Run).where(
                import_store.Run.state == "checking"))
        import_parts.run_until_idle()
        return due


@pytest.fixture
def engine(monkeypatch):
    return Engine(monkeypatch)


# ---------------------------------------------------------------- helpers

def days_of(n, first="2016-01-03"):
    start = datetime.fromisoformat(first).date()
    return [(start + timedelta(days=k)).isoformat() for k in range(n)]


def many(n, **extra) -> str:
    """n daily weigh-ins from 3 Jan 2016, as the page posts them."""
    return sent(*[weigh(on, 80) for on in days_of(n)], **extra)


def batch_of(response) -> int:
    assert response.status_code == 303, response.text[-800:]
    return int(re.search(r"batch=(\d+)", response.headers["location"]).group(1))


def run_of(uid, batch):
    with db.new_session() as s:
        return s.scalar(select(import_store.Run).where(import_store.Run.user_id == uid,
                                                       import_store.Run.batch_id == batch))


def chunks(uid, batch) -> list[int]:
    with db.new_session() as s:
        return list(s.scalars(select(import_store.Rows.rows).where(
            import_store.Rows.user_id == uid, import_store.Rows.batch_id == batch).order_by(import_store.Rows.chunk)))


def staged_count(uid) -> int:
    with db.new_session() as s:
        return s.scalar(select(func.count()).select_from(import_store.Stage).where(import_store.Stage.user_id == uid))


def set_run(uid, batch, **values):
    with db.session_scope() as s:
        s.execute(import_store.runs.update().where(import_store.runs.c.user_id == uid,
                                                   import_store.runs.c.batch_id == batch).values(**values))


def set_batch(uid, batch, **values):
    with db.session_scope() as s:
        s.execute(import_store.batches.update().where(import_store.batches.c.user_id == uid,
                                                      import_store.batches.c.id == batch).values(**values))


def text_of(html: str) -> str:
    """A page's words, tags dropped and spaces joined, as a person reads them."""
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", html)).replace("&#39;", "'").replace("&amp;", "&")


def planned(client, uid, engine, n=2500, **extra) -> int:
    """A send of n weigh-ins on the plan path, checked by the runner: its batch, ready, with a live token."""
    batch = batch_of(post(client, action="stage", rows=many(n, **extra)))
    assert engine.check() == 1
    return batch


def accepted(client, uid, engine, n=2500) -> int:
    batch = planned(client, uid, engine, n)
    version = import_file.view(uid, batch)["version"]
    assert batch_of(post(client, action="confirm", batch=str(batch), version=version)) == batch
    return batch


# ---------------------------------------------------------------- the door (6.9)

def test_import_route_takes_8_MiB_other_routes_1_MiB(site, engine):
    """A 3 MiB send in the page's multipart form is read and stored on the plan path; the same body to any other
    route is 413 naming 1 MiB; a body past 8 MiB and 64 KiB to the import page is 413 naming 8 MiB."""
    client, _, uid, _ = site
    assert web.IMPORT_PART_BYTES == import_parts.ROWS_BYTES + 64 * 1024
    body = sent(*[{**weigh(on, 80), "notes": "n" * 400} for on in days_of(7000)])
    assert 3 * 1024 * 1024 < len(body.encode()) < import_parts.ROWS_BYTES
    r = client.post(PAGE, data={"csrf_token": session_of(client)["csrf"], "action": "stage"},
                    files={"rows": (None, body)})
    batch = batch_of(r)
    assert run_of(uid, batch).state == "checking" and sum(chunks(uid, batch)) == 7000
    other = client.post("/settings/context", data={"csrf_token": session_of(client)["csrf"]},
                        files={"text": (None, body)})
    assert (other.status_code, other.text) == (413, main.TOO_LARGE) and "1 MiB" in main.TOO_LARGE
    huge = "x" * (web.IMPORT_PART_BYTES + 1)
    r = client.post(PAGE, data={"csrf_token": session_of(client)["csrf"], "action": "stage"},
                    files={"rows": (None, huge)})
    assert (r.status_code, r.text) == (413, main.TOO_LARGE_IMPORT) and "8 MiB" in main.TOO_LARGE_IMPORT
    assert [b for b, _ in batches(uid)] == [batch]


def test_over_8_MiB_refused_with_numbers(person, engine):
    """Rows past 8 MiB are refused before they are read, with their size; a day past 5,000 entries or 7,000 sets
    refuses the file whole, with the day and its numbers (section 9's words)."""
    mib = 1024 * 1024
    data, why = import_file.posted("x" * (9 * mib + 400 * 1024))
    assert data is None and why == ("This file holds 9.4 MiB of rows. Spotter takes up to 8 MiB in one import, about "
                                    "150,000 entries. Nothing was sent.")
    data, why = import_file.posted("x" * import_parts.ROWS_BYTES)
    assert data is None and "MiB" not in why  # 8 MiB itself is read, and refused for what it holds
    meals = [{"description": f"Rice {k}", "kcal": 100, "meal": "lunch"} for k in range(5200)]
    data, why = import_file.posted(sent({"kind": "food_entry", "date": "2016-01-03", "entries": meals}))
    assert why is None, why
    out = import_file.stage(person, data)
    assert out == {"error": "day_too_large", "message": "3 Jan 2016 holds 5,200 food entries. Spotter takes up to "
                   "5,000 for one day: no real day holds more. Nothing was saved."}
    sets = [{"exercise": "Back Squat", "weight": 100, "reps": 5, "times": 20}] * 360
    data, why = import_file.posted(sent({"kind": "lift_session", "date": "2016-01-03", "sets": sets}))
    assert why is None, why
    out = import_file.stage(person, data)
    assert out == {"error": "day_too_large", "message": "3 Jan 2016 holds 7,200 sets. Spotter takes up to 7,000 for "
                   "one day: no real day holds more. Nothing was saved."}
    assert batches(person) == []


def test_third_large_send_waits_before_parse(site, engine, monkeypatch):
    """Two large sends at once are read; a third waits for one to end, up to its wait, then gets the Busy page with
    nothing of its body read (the forgery check, the first to read a body, never runs). A send of 1 MiB or less never
    waits."""
    sends = web.LargeSends()
    assert sends.take() and sends.take() and not sends.take()
    monkeypatch.setattr(web, "LARGE_SEND_WAIT_SECONDS", 0.2)
    assert asyncio.run(sends.wait()) is False

    async def freed_soon():
        loop = asyncio.get_running_loop()
        loop.call_later(0.05, sends.free)
        return await sends.wait()

    assert asyncio.run(freed_soon()) is True
    client, _, uid, _ = site
    read = []
    real = web.csrf.valid

    async def valid(request):
        read.append(request.url.path)
        return await real(request)

    monkeypatch.setattr(web.csrf, "valid", valid)
    monkeypatch.setattr(web, "LARGE_SENDS_AT_ONCE", 0)  # as if two were being read now
    body = sent(*[{**weigh(on, 80), "notes": "n" * 400} for on in days_of(2600)])
    assert len(body.encode()) > 1024 * 1024
    r = client.post(PAGE, data={"csrf_token": session_of(client)["csrf"], "action": "stage"},
                    files={"rows": (None, body)})
    assert r.status_code == 503 and "Busy" in r.text and read == [] and batches(uid) == []
    small = batch_of(post(client, action="stage", rows=sent(weigh("2026-12-14", 80))))
    assert read == [PAGE] and [b for b, _ in batches(uid)] == [small]


# ---------------------------------------------------------------- the plan path (6.1, 6.2)

def test_plan_path_stage_stores_chunks_and_draws_checking(site, engine):
    client, _, uid, _ = site
    woken = engine.woken
    batch = batch_of(post(client, action="stage", rows=many(2500, left_out=[{"reason": "Warm-up sets", "rows": 2}])))
    run_row = run_of(uid, batch)
    assert (run_row.state, run_row.rows_total, run_row.by) == ("checking", 2500, "web")
    assert chunks(uid, batch) == [1000, 1000, 500] and staged_count(uid) == 0 and proposals(uid) == 0
    assert engine.woken == woken + 1
    with db.new_session() as s:
        b = s.get(import_store.Batch, batch)
        assert b.proposal is None and b.expires_at == NOW + timedelta(hours=24)
        assert json.loads(b.page)["left_out"] == [{"reason": "Warm-up sets", "rows": 2}]
    assert import_file.view(uid, batch)["status"] == "checking"
    page = client.get(f"{PAGE}?batch={batch}").text
    assert "Checking your file: 2,500 rows. This page updates by itself." in page
    assert '<meta http-equiv="refresh" content="3">' in page
    assert "It is checked once" not in page and "tries again" not in page


def test_view_never_decides_a_run_batch(site, engine, monkeypatch):
    client, _, uid, _ = site
    batch = planned(client, uid, engine)

    def no(*args, **kwargs):
        raise AssertionError("a run batch's view decided its rows")

    monkeypatch.setattr(imports, "_run", no)
    assert import_file.view(uid, batch)["status"] == "staged"
    assert import_file.view(uid, batch, True)["status"] == "staged"
    assert client.get(f"{PAGE}?batch={batch}").status_code == 200
    assert client.get(f"{PAGE}?batch={batch}&review=1").status_code == 200
    version = import_file.view(uid, batch)["version"]
    assert ok(import_file.confirm(uid, batch, version)) == {"batch": batch, "accepted": True}
    assert import_file.view(uid, batch)["progress"]["state"] == "writing"
    assert client.get(f"{PAGE}?batch={batch}").status_code == 200


def test_preview_from_plan_draws_as_inline(site, engine, monkeypatch):
    """The same rows drawn inline (today's path) and from a plan (run.preview): one page, but for the batch's number
    and the promise in place of the 30-minute line."""
    client, _, uid, _ = site
    rows = sent(weigh("2026-12-14", 82), weigh("2026-12-15", 81), food("2026-12-15"), run("2026-12-15"))
    imported(uid, weigh("2026-12-14", 80))
    inline = batch_of(post(client, action="stage", rows=rows))
    first = _page(client.get(f"{PAGE}?batch={inline}").text)
    ok(import_file.cancel(uid, inline))
    monkeypatch.setattr(import_parts, "SMALL_ROWS", 3)  # 4 rows: past today's path, as a large send is
    plan = batch_of(post(client, action="stage", rows=rows))
    assert plan != inline and engine.check() == 1
    second = _page(client.get(f"{PAGE}?batch={plan}").text)
    old = ("This preview lasts 30 minutes. If you say yes, Spotter adds exactly what you see here. If your log\n"
           "    changed in the meantime, it adds nothing and shows you a new preview.")
    assert old in first and import_file.PROMISE in second
    def same(html, batch):
        return html.replace(f"batch={batch}", "batch=N").replace(f'name="batch" value="{batch}"', "batch")

    assert same(second, plan).replace(import_file.PROMISE, old) == same(first, inline)


def test_ended_token_offers_preview_again_for_24_hours(site):
    client, _, uid, clock = site
    batch = batch_of(post(client, action="stage", rows=sent(weigh("2026-12-14", 80),
                                                           left_out=[{"reason": "Blank", "rows": 1}])))
    version = import_file.view(uid, batch)["version"]
    clock[0] = NOW + timedelta(minutes=31)
    assert import_file.view(uid, batch) == {"batch": batch, "status": "expired", "again": True,
                                            "counts": import_file.view(uid, batch)["counts"]}
    assert import_file.confirm(uid, batch, version)["error"] == "expired"
    assert batches(uid) == [(batch, "staged")] and staged_count(uid) == 1  # the rows live on
    page = text_of(client.get(f"{PAGE}?batch={batch}").text)
    assert "This preview ended Nothing was saved. Preview again" in page
    assert batch_of(post(client, action="again", batch=str(batch))) == batch
    fresh = import_file.view(uid, batch)
    assert fresh["status"] == "staged" and fresh["version"] != version
    assert fresh["expires_at"] == NOW + timedelta(minutes=61)
    assert any(g["examples"] == ["Blank: 1"] for g in fresh["groups"] if g["key"] == "left_out")
    clock[0] = NOW + timedelta(hours=24, minutes=1)
    assert "again" not in import_file.view(uid, batch)
    r = post(client, action="again", batch=str(batch))
    assert r.status_code == 400 and "This preview has ended" in r.text


def test_the_small_preview_shows_the_tokens_end(site):
    client, _, uid, _ = site
    batch = batch_of(post(client, action="stage", rows=sent(weigh("2026-12-14", 80))))
    out = import_file.view(uid, batch)
    assert out["expires_at"] == NOW + timedelta(minutes=30)
    with db.new_session() as s:
        assert s.get(import_store.Batch, batch).expires_at == NOW + timedelta(hours=24)


def test_an_ended_token_with_rows_live_answers_expired_and_keeps_the_rows(site, engine):
    client, _, uid, clock = site
    batch = planned(client, uid, engine)
    version = import_file.view(uid, batch)["version"]
    clock[0] = NOW + timedelta(minutes=31)
    out = import_file.view(uid, batch)
    assert (out["status"], out.get("again")) == ("expired", True)
    assert import_file.confirm(uid, batch, version)["error"] == "expired"
    assert batches(uid) == [(batch, "staged")] and sum(chunks(uid, batch)) == 2500
    assert run_of(uid, batch).state == "ready"


def test_preview_again_after_the_token_ends_reads_the_details_from_the_batch(site, engine):
    client, _, uid, clock = site
    batch = planned(client, uid, engine, left_out=[{"reason": "Blank", "rows": 3}])
    clock[0] = NOW + timedelta(minutes=31)
    with db.session_scope() as s:  # the token row itself gone, as a later pend clears ended ones
        s.execute(delete(store.pending).where(store.pending.c.user_id == uid))
    woken = engine.woken
    assert batch_of(post(client, action="again", batch=str(batch))) == batch
    assert run_of(uid, batch).state == "checking" and proposals(uid) == 0 and engine.woken == woken + 1
    assert engine.check() == 1
    out = import_file.view(uid, batch)
    assert out["status"] == "staged" and out["expires_at"] == NOW + timedelta(minutes=61)
    assert next(g for g in out["groups"] if g["key"] == "left_out")["examples"] == ["Blank: 3"]
    version = out["version"]
    assert ok(import_file.confirm(uid, batch, version)) == {"batch": batch, "accepted": True}


def test_a_choice_on_a_plan_preview_plans_it_again(site, engine):
    client, _, uid, _ = site
    imported(uid, weigh("2016-01-03", 70))
    batch = planned(client, uid, engine)
    version = import_file.view(uid, batch)["version"]
    r = post(client, action="choose", batch=str(batch), version=version, scope="day", on="2016-01-03",
             kind="bodyweight", choice="file")
    assert batch_of(r) == batch and run_of(uid, batch).state == "checking" and proposals(uid) == 0
    assert engine.check() == 1
    assert import_file.view(uid, batch)["chosen"] == {"file": 1, "both": 0}


def _own_send(n, name="Zorbo Pull"):
    rows = [weigh(on, 80) for on in days_of(n)]
    rows.append({"kind": "lift_session", "date": "2016-01-03", "sets": [{"exercise": name, "weight": 40, "reps": 5}]})
    data, why = import_file.posted(json.dumps({"rows": rows, "units": UNITS, "source": None, "left_out": [],
                                               "mappings": [], "own": [{"name": name, "kind": "lift",
                                                                        "records": "reps", "linked_to": None}]}))
    assert why is None, why
    return data


def own_ids(uid, name="Zorbo Pull") -> list[int]:
    from app.models import Exercise
    with db.new_session() as s:
        return list(s.scalars(select(Exercise.id).where(Exercise.user_id == uid, Exercise.name == name)))


def test_cancel_of_a_checking_batch_takes_back_what_it_made(site, engine):
    client, _, uid, _ = site
    batch = ok(import_file.stage(uid, _own_send(2500)))["batch"]
    made = own_ids(uid)
    assert len(made) == 1 and run_of(uid, batch).state == "checking"
    with db.session_scope() as s:  # a reservation the check made (6.1): its own, so never counted as a use
        s.add(import_store.RunExercise(user_id=uid, batch_id=batch, exercise_id=made[0], revision=1))
    assert batch_of(post(client, action="cancel", batch=str(batch))) == batch
    assert batches(uid) == [(batch, "cancelled")] and own_ids(uid) == []
    assert run_of(uid, batch) is None and chunks(uid, batch) == []
    with db.new_session() as s:
        assert s.scalar(select(func.count()).select_from(import_store.RunExercise)) == 0


def test_a_plan_path_batch_keeps_the_exercise_another_preview_cancels(site, engine):
    """A small preview makes an own exercise; a plan-path send names it in its stored rows (import_rows, never
    staged rows). Cancelling the small one leaves the exercise: the plan's rows rest on it (_batch_rows reads them)."""
    client, _, uid, _ = site
    first = ok(import_file.stage(uid, _own_send(1)))["batch"]
    assert len(own_ids(uid)) == 1
    lifted = {"kind": "lift_session", "date": "2016-02-01", "sets": [{"exercise": "Zorbo Pull", "weight": 40,
                                                                      "reps": 5}]}
    data, why = import_file.posted(sent(*[weigh(on, 80) for on in days_of(2500)], lifted))
    assert why is None, why
    second = ok(import_file.stage(uid, data))["batch"]
    assert run_of(uid, second).state == "checking" and staged_count(uid) == 2  # the first's two rows only
    ok(import_file.cancel(uid, first))
    assert len(own_ids(uid)) == 1


def test_a_page_batch_with_a_plan_token_never_raises_in_stage_or_waiting_imports(site, engine):
    """A plan's token carries no page details: the same rows sent again find their batch, and the waiting list
    reads the batch's own, with batch.page written and with it gone."""
    client, _, uid, _ = site
    batch = planned(client, uid, engine)
    data, why = import_file.posted(many(2500))
    assert why is None
    assert ok(import_file.stage(uid, data)) == {"batch": batch}
    assert import_file.waiting_imports(uid) == []
    set_batch(uid, batch, page=None)
    assert import_file.waiting_imports(uid) == []
    assert import_file.view(uid, batch)["status"] == "staged"


def test_another_persons_run_batch_is_not_found(site, engine, make_user):
    client, _, uid, _ = site
    other = make_user(time_zone="UTC").id
    data, why = import_file.posted(many(2500))
    theirs = ok(import_file.stage(other, data))["batch"]
    engine.check()
    assert client.get(f"{PAGE}?batch={theirs}").status_code == 404
    for action in ("again", "keep"):
        assert post(client, action=action, batch=str(theirs), part="1").status_code == 404
    r = post(client, action="confirm", batch=str(theirs), version=import_file.view(other, theirs)["version"])
    assert r.status_code == 400 and run_of(other, theirs).state == "ready"
    assert post(client, action="cancel", batch=str(theirs)).status_code == 400
    assert batches(other) == [(theirs, "staged")]


# ---------------------------------------------------------------- accepted: the page's words (section 9)

def _parts_for_review(uid, batch, reasons) -> int:
    """Review parts as the runner leaves them, one a reason, numbered after the run's own parts: the first's number."""
    with db.session_scope() as s:
        first = (s.scalar(select(func.max(import_store.Part.number)).where(
            import_store.Part.user_id == uid, import_store.Part.batch_id == batch)) or 0) + 1
        for k, (on, why) in enumerate(reasons, start=first):
            payload = {"v": 1, "days": [{"d": 0, "kind": "bodyweight", "date": on, "part": None, "seen": [],
                                         "keys": []}], "groups": [], "units": []}
            s.add(import_store.Part(user_id=uid, batch_id=batch, number=k, state="review", reason=why, entries=1,
                                    sets=0, from_date=datetime.fromisoformat(on).date(),
                                    to_date=datetime.fromisoformat(on).date(), payload=json.dumps(payload),
                                    settles_at=datetime(2027, 1, 20, 9, tzinfo=timezone.utc)))
    return first


def test_every_state_draws_its_words(site, engine, monkeypatch):
    client, _, uid, _ = site
    at = datetime(2026, 12, 22, 14, 5, tzinfo=timezone.utc)

    def words(batch):
        html = client.get(f"{PAGE}?batch={batch}").text
        return text_of(html), '<meta http-equiv="refresh" content="3">' in html

    # checking, behind another, tried again
    other = accepted(client, uid, engine)
    batch = batch_of(post(client, action="stage", rows=many(2600)))
    set_run(uid, batch, rows_total=61500, attempts=1)
    set_batch(uid, batch, expires_at=at)
    said, moving = words(batch)
    assert moving and ("Checking your file: 61,500 rows. This page updates by itself. It is checked once your earlier "
                       "import is written. Spotter could not check it yet and tries again by itself until 22 Dec, "
                       "2:05 pm. Nothing was saved.") in said
    ok(import_file.cancel(uid, batch))
    # the preview past the window, and the promise
    with db.new_session() as s:
        user = s.get(import_file.User, uid)
        line = import_file._window_line(s, user, 61500, {"now": 38500, "later": 23000, "next_at": at.isoformat()})
    assert line == ("Spotter imports up to 50,000 entries in any 24 hours. 38,500 are written in the next few minutes, "
                    "the other 23,000 by themselves from about 22 Dec, 2:05 pm. You do not need to come back.")
    assert import_file.PROMISE == (
        "If you say yes, Spotter adds what you see here, in parts. You can leave this page. If you change a day "
        "the import is adding to, Spotter leaves that day for you to look at and adds the rest. A day you do not look at "
        "keeps your entries after 30 days. You can undo the whole import while it runs and for 90 days after.")
    # accepted, run by run state: the first of its 3 parts written by the runner, 1,000 entries
    batch = other
    assert import_parts.run_once() and run_of(uid, batch).entries_written == 1000
    cases = [
        (dict(state="queued"), "Accepted. It starts once your earlier import is written.", True, True),
        (dict(state="writing", entries_total=61500, entries_written=24000),
         "Writing: 24,000 of 61,500 entries written. You can leave this page: Spotter carries on.", True, True),
        (dict(state="waiting", entries_written=50000, next_attempt_at=at),
         "50,000 of 61,500 written. The other 11,500 are written by themselves from about 22 Dec, 2:05 pm: Spotter "
         "imports up to 50,000 entries in any 24 hours.", True, True),
        (dict(state="paused", reason="stuck", entries_written=40000),
         "Spotter could not write the rest of this import and stopped trying. 40,000 entries are written. You can "
         "undo it.", False, True),
        (dict(state="paused", reason="account"),
         "Spotter stopped writing this import: this account does not allow it now. It carries on once it does.",
         True, True),
    ]
    for values, line, refresh, stop in cases:
        set_run(uid, batch, **values)
        said, moving = words(batch)
        assert line in said and moving == refresh, (values, said)
        assert ("Stop and undo this import" in said) == stop
    first = _parts_for_review(uid, batch, [("2016-01-05", "changed"), ("2016-01-06", "earlier_import"),
                                           ("2016-01-07", "exercise_gone")])
    set_run(uid, batch, state="done", reason=None, attempts=0, review_parts=3)
    said, moving = words(batch)
    assert not moving and ("3 days were not written: they changed after the preview. Each keeps your entries. Spotter "
                           "settles it that way by itself on 20 Jan.") in said
    for why in ("You changed this day.", "Your earlier import wrote this day first.",
                "Its exercise is no longer there."):
        assert why in said
    assert said.count("Keep yours") == 3 and "Stop and undo this import" in said
    assert batch_of(post(client, action="keep", batch=str(batch), part=str(first))) == batch
    said, _ = words(batch)
    assert said.count("Keep yours") == 2 and "2 days were not written" in said
    r = post(client, action="keep", batch=str(batch), part=str(first))
    assert r.status_code == 400 and "settled already" in r.text
    # undoing: stopped by the person, the 1,000 entries the runner wrote counted by the engine, none taken back yet
    code = import_history.undo_view(uid, batch)["code"]
    assert batch_of(post(client, action="undo", batch=str(batch), code=code)) == batch
    set_run(uid, batch, attempts=2)
    said, moving = words(batch)
    assert moving and ("Undoing: 0 of 1,000 entries taken back. Nothing more of this import is written. Spotter "
                       "is trying again by itself.") in said and "Stop and undo" not in said
    # ended: offered again
    plan = planned(client, uid, engine)
    set_run(uid, other, state="stopped")
    with db.session_scope() as s:
        s.execute(delete(store.pending).where(store.pending.c.user_id == uid))
    said, moving = words(plan)
    assert "This preview ended Nothing was saved. Preview again" in said and not moving


def test_a_yes_on_a_plan_whose_exercise_changed_plans_it_again(site, engine):
    """The plan names the person's own exercise; renamed before the yes, the yes plans it again (section 6.3)."""
    client, _, uid, _ = site
    batch = ok(import_file.stage(uid, _own_send(2500)))["batch"]
    assert engine.check() == 1 and run_of(uid, batch).state == "ready"
    ok(exercises_own.rename(uid, own_ids(uid)[0], "Zorbo Row", "web"))
    r = post(client, action="confirm", batch=str(batch), version=import_file.view(uid, batch)["version"])
    assert r.headers["location"] == f"{PAGE}?batch={batch}&changed=1"
    page = client.get(r.headers["location"]).text
    assert run_of(uid, batch).state == "checking" and "Checking your file" in page


def test_a_small_yes_past_the_window_is_accepted_and_written_in_parts(site, engine, monkeypatch):
    """A small preview whose yes would pass the 24-hour window says so in place of today's refusal line, and its yes
    is accepted whole (imports._run defers it), written in parts by the runner."""
    client, _, uid, _ = site
    monkeypatch.setattr(imports, "IMPORT_LIMIT", 1)
    batch = batch_of(post(client, action="stage", rows=sent(weigh("2026-12-14", 80), weigh("2026-12-15", 81))))
    view = import_file.view(uid, batch)
    assert view["promise"] == import_file.PROMISE and view["window_line"].startswith(
        "Spotter imports up to 1 entry in any 24 hours. 1 is written in the next few minutes, the other 1 by "
        "itself from about 18 Dec, 12:00 pm.")
    page = client.get(f"{PAGE}?batch={batch}").text
    assert "This import would be refused now" not in page and import_file.PROMISE in page
    r = post(client, action="confirm", batch=str(batch), version=view["version"])
    assert batch_of(r) == batch and run_of(uid, batch).state == "writing" and live(store.Weight, uid) == 0
    assert batches(uid) == [(batch, "published")]


# ---------------------------------------------------------------- the sweep and the runner's start

def test_sweep_never_touches_an_accepted_batch(site, engine, monkeypatch):
    client, _, uid, clock = site
    done = accepted(client, uid, engine)
    checking = batch_of(post(client, action="stage", rows=many(2600)))
    clock[0] = NOW + timedelta(hours=25)
    monkeypatch.setattr(calllog, "_swept_keys", None)
    assert import_file.end_expired() is True
    assert batches(uid) == [(done, "published")] and run_of(uid, done).state == "writing"
    assert run_of(uid, checking) is None and chunks(uid, checking) == []


async def _no_fetch(*args, **kwargs):
    raise RuntimeError("these tests fetch nothing")


def test_lifespan_runner_only_with_import_runner(switched, engine):
    options, _ = switched
    for runner, started in ((False, 0), (True, 1)):
        engine.started.clear()
        with TestClient(create_app(settings(**{**WEB, **options, "import_runner": runner}), fetch=_no_fetch)) as c:
            assert len(engine.started) == started and c.app.state.import_runner is (engine.started or [None])[0]
        assert all(r.stopping and not r.thread.is_alive() for r in engine.started)  # closed: its thread joined


# Recorded 2026-12-21 on the Stage 9 tree with step 0 of P6 only (import_file.py, imports.py untouched but for the
# step 0 stubs), by _small_answers. Never edited to match a later answer.
# The 3 pages (page, page_review, page_published) were recorded again on 2026-12-31, when the import moved to the signed-in
# look: the owner's yes. Only their markup and the way back's words differ. Every other answer is the first record.
GOLDEN = {'choose': [303, '/settings/import?batch=2&review=1'],
 'confirm': [303, '/settings/import?batch=2'],
 'confirm_again': {'batch': 2, 'published': True},
 'page': '<main class="page" id="main" data-today="https://spotter.example.app/day/2026-12-17" '
         'data-today-lasts="43200">\n'
         '\n'
         '<nav class="day-nav up" aria-label="Back"><a class="back" href="/settings">Settings</a></nav>\n'
         '<header class="head plain"><h1>Import</h1></header>\n'
         '\n'
         '<div class="board one import">\n'
         '\n'
         '\n'
         '\n'
         '\n'
         '<section class="panel import-preview" aria-labelledby="preview-title">\n'
         '  <h2 id="preview-title">Check before you import</h2>\n'
         '  \n'
         '  \n'
         '  \n'
         '  <p>Nothing is added to your log yet. Preview, nothing written. 6 rows from 14 to 15 Dec. Would write 1 weigh-in, 1 '
         'measurement, 1 lift session, 1 food entry and 1 cardio session. 1 row falls on days Spotter already '
         'holds. Weigh-ins run from 81 kg to 82 kg. Every body size is 82 cm. The heaviest set is 100 kg. The '
         'longest distance is 5 km.</p>\n'
         '  \n'
         '  \n'
         '  <p class="warn-line"><strong>1 of the file\'s 2 days already have entries in\n'
         "    Spotter: more than a third.</strong> Spotter kept your entries on those days. Look at them before "
         'you say yes.</p>\n'
         '  \n'
         '  \n'
         '  <p>1 day already had entries in Spotter, and yours\n'
         '    were kept.\n'
         '    <a href="/settings/import?batch=2&amp;review=1#review">Review these days</a></p>\n'
         '  \n'
         '  <p class="small">Read as you chose: weights in kg, distances in km, body sizes in cm. Spotter keeps '
         'kg, km and cm, and converts each number once.</p>\n'
         '  \n'
         '  \n'
         '  \n'
         '  <div class="table-wrap">\n'
         '  <table class="import-counts">\n'
         '    <thead><tr><th scope="col">Rows</th><th scope="col" class="num">Count</th><th scope="col">Why, and '
         'some of them</th></tr></thead>\n'
         '    <tbody>\n'
         '    \n'
         '    <tr>\n'
         '      <th scope="row" class="name">Ready</th>\n'
         '      <td class="num">5</td>\n'
         '      <td class="remark">New to Spotter: written when you say yes.<ul class="examples"><li>Tue 15 Dec: '
         'weigh-in 81 kg</li><li>Tue 15 Dec: lift session, 1 set, heaviest 100 kg</li><li>Tue 15 Dec: 1 food '
         'entry, 500 kcal</li></ul></td>\n'
         '    </tr>\n'
         '    \n'
         '    <tr>\n'
         '      <th scope="row" class="name">Already there</th>\n'
         '      <td class="num">0</td>\n'
         '      <td class="remark">Spotter already holds the same entry: nothing is written twice.</td>\n'
         '    </tr>\n'
         '    \n'
         '    <tr>\n'
         '      <th scope="row" class="name">Changed</th>\n'
         '      <td class="num">0</td>\n'
         '      <td class="remark">Imported before from this app, with other numbers now: shown, never '
         'written.</td>\n'
         '    </tr>\n'
         '    \n'
         '    <tr>\n'
         '      <th scope="row" class="name">Held</th>\n'
         '      <td class="num">1</td>\n'
         '      <td class="remark">Spotter already has entries of this kind on these days. Spotter&#39;s were '
         'kept.<ul class="examples"><li>Mon 14 Dec: weigh-in 82 kg</li></ul></td>\n'
         '    </tr>\n'
         '    \n'
         '    <tr>\n'
         '      <th scope="row" class="name">Left out</th>\n'
         '      <td class="num">2</td>\n'
         '      <td class="remark">Left out on this device before sending.<ul class="examples"><li>Warm-up sets: '
         '2</li></ul></td>\n'
         '    </tr>\n'
         '    \n'
         '    <tr>\n'
         '      <th scope="row" class="name">Invalid</th>\n'
         '      <td class="num">0</td>\n'
         '      <td class="remark">Spotter&#39;s checks refused these rows: each says why.</td>\n'
         '    </tr>\n'
         '    \n'
         '    </tbody>\n'
         '  </table>\n'
         '  </div>\n'
         '  \n'
         '  \n'
         '  <h3>Weigh-ins</h3>\n'
         '  \n'
         "  <p>The file's weigh-ins run from 81 kg to 81 kg. Your latest in Spotter: 80 kg on Mon 14 Dec.</p>\n"
         '  \n'
         '  \n'
         '  \n'
         '  \n'
         '  <h3>Heaviest set of each lift</h3>\n'
         '  <div class="table-wrap">\n'
         '  <table class="import-lifts">\n'
         '    <thead><tr><th scope="col">Lift</th><th scope="col" class="num">In the file</th><th scope="col" '
         'class="num">Yours, last year</th></tr></thead>\n'
         '    <tbody>\n'
         '    <tr><th scope="row" class="name">Back Squat</th>\n'
         '      <td class="num">100 kg</td><td class="num">No sets</td></tr>\n'
         '    </tbody>\n'
         '  </table>\n'
         '  </div>\n'
         '  <p class="small">Check marks a lift more than 1.5 times, or less than half, your heaviest. A file\'s '
         'pounds read as\n'
         '    kilograms look like that: <a href="/settings/import">pick the file again</a> and choose the unit. '
         'The mapping you\n'
         '    sent, names included, is filled in for you.</p>\n'
         '  \n'
         '  \n'
         '  <form method="post" action="/settings/import" class="form-actions">\n'
         '    <input type="hidden" name="csrf_token" value="*">\n'
         '    <input type="hidden" name="batch" value="2">\n'
         '    <input type="hidden" name="version" value="*">\n'
         '    <button class="primary" name="action" value="confirm">Yes, import 5 entries</button>\n'
         '    \n'
         '    <button class="secondary" name="action" value="cancel">Cancel</button>\n'
         '    <input type="hidden" name="key" value="*">\n'
         '  </form>\n'
         '  <p class="small">This preview lasts 30 minutes. If you say yes, Spotter adds exactly what you see here. '
         'If your log\n'
         '    changed in the meantime, it adds nothing and shows you a new preview.</p>\n'
         '</section>\n'
         '\n'
         '\n'
         '\n'
         '\n'
         '</div>\n'
         '</main>',
 'page_published': '<main class="page" id="main" data-today="https://spotter.example.app/day/2026-12-17" '
                   'data-today-lasts="43200">\n'
                   '\n'
                   '<nav class="day-nav up" aria-label="Back"><a class="back" href="/settings">Settings</a></nav>\n'
                   '<header class="head plain"><h1>Import</h1></header>\n'
                   '\n'
                   '<div class="board one import">\n'
                   '\n'
                   '\n'
                   '\n'
                   '\n'
                   '<section class="panel" aria-labelledby="status-title">\n'
                   '  \n'
                   '  <h2 id="status-title">Imported</h2>\n'
                   '  <p>6 rows were written.\n'
                   '    0 already there, 0 held on days Spotter already had,\n'
                   '    0 changed, 0 refused, 2 left out.</p>\n'
                   '  \n'
                   '  <p>Thu 17 Dec: 2 weigh-ins, 1 measurement, 1 lift session, 1 cardio entry, 1 food entry from '
                   '1 row of food. By your choice it\n'
                   '    replaced 1 of your entry on days Spotter\n'
                   '    already had.</p>\n'
                   '  <p><a class="action" href="/settings/import?batch=2&amp;undo=1#undo">Undo this '
                   'import</a></p>\n'
                   '  <p class="small">You see what an undo would do before anything changes.</p>\n'
                   '  \n'
                   '  \n'
                   '  <p><a class="action" href="/settings/import">Import another file</a></p>\n'
                   '</section>\n'
                   '\n'
                   '\n'
                   '\n'
                   '\n'
                   '</div>\n'
                   '</main>',
 'page_review': '<main class="page" id="main" data-today="https://spotter.example.app/day/2026-12-17" '
                'data-today-lasts="43200">\n'
                '\n'
                '<nav class="day-nav up" aria-label="Back"><a class="back" href="/settings">Settings</a></nav>\n'
                '<header class="head plain"><h1>Import</h1></header>\n'
                '\n'
                '<div class="board one import">\n'
                '\n'
                '\n'
                '\n'
                '\n'
                '<section class="panel import-preview" aria-labelledby="preview-title">\n'
                '  <h2 id="preview-title">Check before you import</h2>\n'
                '  \n'
                '  \n'
                '  \n'
                '  <p>Nothing is added to your log yet. Preview, nothing written. 6 rows from 14 to 15 Dec. Would write 1 '
                'weigh-in, 1 measurement, 1 lift session, 1 food entry and 1 cardio session. 1 row falls on days '
                'Spotter already holds. Weigh-ins run from 81 kg to 82 kg. Every body size is 82 cm. The heaviest '
                'set is 100 kg. The longest distance is 5 km.</p>\n'
                '  \n'
                '  \n'
                '  <p class="warn-line"><strong>1 of the file\'s 2 days already have entries in\n'
                "    Spotter: more than a third.</strong> Spotter kept your entries on those days. Look at them "
                'before you say yes.</p>\n'
                '  \n'
                '  \n'
                '  <p>1 day already had entries in Spotter, and yours\n'
                '    were kept.\n'
                '    <a href="/settings/import?batch=2&amp;review=1#review">Review these days</a></p>\n'
                '  \n'
                '  <p class="small">Read as you chose: weights in kg, distances in km, body sizes in cm. Spotter '
                'keeps kg, km and cm, and converts each number once.</p>\n'
                '  \n'
                '  \n'
                '  \n'
                '  <div class="table-wrap">\n'
                '  <table class="import-counts">\n'
                '    <thead><tr><th scope="col">Rows</th><th scope="col" class="num">Count</th><th '
                'scope="col">Why, and some of them</th></tr></thead>\n'
                '    <tbody>\n'
                '    \n'
                '    <tr>\n'
                '      <th scope="row" class="name">Ready</th>\n'
                '      <td class="num">5</td>\n'
                '      <td class="remark">New to Spotter: written when you say yes.<ul class="examples"><li>Tue 15 '
                'Dec: weigh-in 81 kg</li><li>Tue 15 Dec: lift session, 1 set, heaviest 100 kg</li><li>Tue 15 Dec: '
                '1 food entry, 500 kcal</li></ul></td>\n'
                '    </tr>\n'
                '    \n'
                '    <tr>\n'
                '      <th scope="row" class="name">Already there</th>\n'
                '      <td class="num">0</td>\n'
                '      <td class="remark">Spotter already holds the same entry: nothing is written twice.</td>\n'
                '    </tr>\n'
                '    \n'
                '    <tr>\n'
                '      <th scope="row" class="name">Changed</th>\n'
                '      <td class="num">0</td>\n'
                '      <td class="remark">Imported before from this app, with other numbers now: shown, never '
                'written.</td>\n'
                '    </tr>\n'
                '    \n'
                '    <tr>\n'
                '      <th scope="row" class="name">Held</th>\n'
                '      <td class="num">1</td>\n'
                '      <td class="remark">Spotter already has entries of this kind on these days. Spotter&#39;s '
                'were kept.<ul class="examples"><li>Mon 14 Dec: weigh-in 82 kg</li></ul></td>\n'
                '    </tr>\n'
                '    \n'
                '    <tr>\n'
                '      <th scope="row" class="name">Left out</th>\n'
                '      <td class="num">2</td>\n'
                '      <td class="remark">Left out on this device before sending.<ul class="examples"><li>Warm-up '
                'sets: 2</li></ul></td>\n'
                '    </tr>\n'
                '    \n'
                '    <tr>\n'
                '      <th scope="row" class="name">Invalid</th>\n'
                '      <td class="num">0</td>\n'
                '      <td class="remark">Spotter&#39;s checks refused these rows: each says why.</td>\n'
                '    </tr>\n'
                '    \n'
                '    </tbody>\n'
                '  </table>\n'
                '  </div>\n'
                '  \n'
                '  \n'
                '  <h3>Weigh-ins</h3>\n'
                '  \n'
                "  <p>The file's weigh-ins run from 81 kg to 81 kg. Your latest in Spotter: 80 kg on Mon 14 "
                'Dec.</p>\n'
                '  \n'
                '  \n'
                '  \n'
                '  \n'
                '  <h3>Heaviest set of each lift</h3>\n'
                '  <div class="table-wrap">\n'
                '  <table class="import-lifts">\n'
                '    <thead><tr><th scope="col">Lift</th><th scope="col" class="num">In the file</th><th '
                'scope="col" class="num">Yours, last year</th></tr></thead>\n'
                '    <tbody>\n'
                '    <tr><th scope="row" class="name">Back Squat</th>\n'
                '      <td class="num">100 kg</td><td class="num">No sets</td></tr>\n'
                '    </tbody>\n'
                '  </table>\n'
                '  </div>\n'
                '  <p class="small">Check marks a lift more than 1.5 times, or less than half, your heaviest. A '
                "file's pounds read as\n"
                '    kilograms look like that: <a href="/settings/import">pick the file again</a> and choose the '
                'unit. The mapping you\n'
                '    sent, names included, is filled in for you.</p>\n'
                '  \n'
                '  \n'
                '  <form method="post" action="/settings/import" class="form-actions">\n'
                '    <input type="hidden" name="csrf_token" value="*">\n'
                '    <input type="hidden" name="batch" value="2">\n'
                '    <input type="hidden" name="version" value="*">\n'
                '    <button class="primary" name="action" value="confirm">Yes, import 5 entries</button>\n'
                '    \n'
                '    <button class="secondary" name="action" value="cancel">Cancel</button>\n'
                '    <input type="hidden" name="key" value="*">\n'
                '  </form>\n'
                '  <p class="small">This preview lasts 30 minutes. If you say yes, Spotter adds exactly what '
                'you see here. If your log\n'
                '    changed in the meantime, it adds nothing and shows you a new preview.</p>\n'
                '</section>\n'
                '\n'
                '<section class="panel" id="review" aria-labelledby="review-title">\n'
                '  <h2 id="review-title">Days Spotter already holds</h2>\n'
                "  <p>Spotter kept your entries on these days. You can use the file's instead. "
                'For weigh-ins, workouts and cardio you\n'
                '    can also keep both. Food and measurements are totals for a day, '
                "so you pick one.</p>\n"
                '  \n'
                '  <form method="post" action="/settings/import" class="form-actions">\n'
                '    <input type="hidden" name="csrf_token" value="*">\n'
                '    <input type="hidden" name="action" value="choose">\n'
                '    <input type="hidden" name="batch" value="2">\n'
                '    <input type="hidden" name="version" value="*">\n'
                '    <input type="hidden" name="scope" value="all">\n'
                '    <input type="hidden" name="back" value="review">\n'
                '    <span class="small">Every day:</span>\n'
                '    <button class="secondary" name="choice" value="spotter">Keep Spotter\'s</button>\n'
                '    <button class="secondary" name="choice" value="file">Take the file\'s</button>\n'
                '    <button class="secondary" name="choice" value="both">Keep both</button>\n'
                '    <input type="hidden" name="key" value="*">\n'
                '  </form>\n'
                '  <ul class="held-days">\n'
                '  \n'
                '  <li>\n'
                '    <h3>Mon 14 Dec: Weigh-in</h3>\n'
                '    <div class="side-by-side">\n'
                '      <div class="is-kept"><p class="small">In Spotter</p><ul class="examples"><li>Weigh-in 80 kg '
                'on Mon 14 Dec.</li></ul></div>\n'
                '      <div><p class="small">In the file</p><ul class="examples"><li>Mon 14 Dec: weigh-in 82 '
                'kg</li></ul></div>\n'
                '    </div>\n'
                '    <p class="small">Now: Spotter&#39;s kept.</p>\n'
                '    <form method="post" action="/settings/import" class="form-actions">\n'
                '      <input type="hidden" name="csrf_token" value="*">\n'
                '      <input type="hidden" name="action" value="choose">\n'
                '      <input type="hidden" name="batch" value="2">\n'
                '      <input type="hidden" name="version" value="*">\n'
                '      <input type="hidden" name="scope" value="day">\n'
                '      <input type="hidden" name="on" value="2026-12-14">\n'
                '      <input type="hidden" name="kind" value="bodyweight">\n'
                '      \n'
                '      <input type="hidden" name="back" value="review">\n'
                '      \n'
                '      <button class="secondary" name="choice" value="file">Take the file\'s</button>\n'
                '      <button class="secondary" name="choice" value="both">Keep both</button>\n'
                '      <input type="hidden" name="key" value="*">\n'
                '    </form>\n'
                '  </li>\n'
                '  \n'
                '  </ul>\n'
                '  \n'
                '  <p><a class="action" href="/settings/import?batch=2">Back to the preview</a></p>\n'
                '</section>\n'
                '\n'
                '\n'
                '\n'
                '\n'
                '</div>\n'
                '</main>',
 'posted': [{'aliases': [],
             'left_out': [{'reason': 'Warm-up sets', 'rows': 2}],
             'mappings': [],
             'names_cut': 0,
             'notes_cut': {'characters': 0, 'entries': 0},
             'own': [],
             'rows': [{'date': '2026-12-14', 'kind': 'bodyweight', 'weight': 82},
                      {'date': '2026-12-15', 'kind': 'bodyweight', 'weight': 81},
                      {'date': '2026-12-15',
                       'kind': 'lift_session',
                       'sets': [{'exercise': 'Back Squat', 'reps': 5, 'weight': 100}]},
                      {'date': '2026-12-15',
                       'entries': [{'description': 'Rice', 'kcal': 500, 'meal': 'lunch'}],
                       'kind': 'food_entry'},
                      {'date': '2026-12-15',
                       'distance': 5,
                       'exercise': 'Outdoor Run',
                       'kind': 'cardio_entry',
                       'minutes': 30},
                      {'date': '2026-12-15', 'kind': 'measurement', 'measurement_kind': 'waist', 'value': 82}],
             'shapes': [],
             'source': None,
             'units': {'distance_unit': 'km', 'length_unit': 'cm', 'weight_unit': 'kg'}},
            None],
 'stage': [303, '/settings/import?batch=2'],
 'view': {'batch': 2,
          'chosen': {'both': 0, 'file': 0},
          'clash_days': 1,
          'counts': {'changed': 0, 'duplicate': 0, 'held': 1, 'invalid': 0, 'left_out': 2, 'ready': 5},
          'expires_at': '2026-12-17 12:30:00+00:00',
          'file_days': 2,
          'from': '2026-12-14',
          'groups': [{'examples': ['Tue 15 Dec: weigh-in 81 kg',
                                   'Tue 15 Dec: lift session, 1 set, heaviest 100 kg',
                                   'Tue 15 Dec: 1 food entry, 500 kcal'],
                      'key': 'ready',
                      'name': 'Ready',
                      'rows': 5,
                      'why': 'New to Spotter: written when you say yes.'},
                     {'examples': [],
                      'key': 'duplicate',
                      'name': 'Already there',
                      'rows': 0,
                      'why': 'Spotter already holds the same entry: nothing is written twice.'},
                     {'examples': [],
                      'key': 'changed',
                      'name': 'Changed',
                      'rows': 0,
                      'why': 'Imported before from this app, with other numbers now: shown, never written.'},
                     {'examples': ['Mon 14 Dec: weigh-in 82 kg'],
                      'key': 'held',
                      'name': 'Held',
                      'rows': 1,
                      'why': "Spotter already has entries of this kind on these days. Spotter's were kept."},
                     {'examples': ['Warm-up sets: 2'],
                      'key': 'left_out',
                      'name': 'Left out',
                      'rows': 2,
                      'why': 'Left out on this device before sending.'},
                     {'examples': [],
                      'key': 'invalid',
                      'name': 'Invalid',
                      'rows': 0,
                      'why': "Spotter's checks refused these rows: each says why."}],
          'keeps': 0,
          'lifts': [{'file': '100 kg', 'flag': False, 'name': 'Back Squat', 'spotter': None}],
          'many': True,
          'names_cut': None,
          'notes_cut': None,
          'own': [],
          'quota': {'imported': 1, 'limit': 50000, 'within': True},
          'review': None,
          'status': 'staged',
          'summary': 'Preview, nothing written. 6 rows from 14 to 15 Dec. Would write 1 weigh-in, 1 measurement, 1 '
                     'lift session, 1 food entry and 1 cardio session. 1 row falls on days Spotter already holds. '
                     'Weigh-ins run from 81 kg to 82 kg. Every body size is 82 cm. The heaviest set is 100 kg. The '
                     'longest distance is 5 km.',
          'to': '2026-12-15',
          'units': 'Read as you chose: weights in kg, distances in km, body sizes in cm. Spotter keeps kg, km and '
                   'cm, and converts each number once.',
          'unknown': [],
          'version': '*',
          'weigh_ins': {'highest': '81 kg',
                        'latest': '80 kg on Mon 14 Dec',
                        'lowest': '81 kg',
                        'older': None,
                        'unusual': []},
          'writes': 5},
 'view_chosen': {'batch': 2,
                 'chosen': {'both': 0, 'file': 1},
                 'clash_days': 1,
                 'counts': {'changed': 0, 'duplicate': 0, 'held': 0, 'invalid': 0, 'left_out': 2, 'ready': 6},
                 'expires_at': '2026-12-17 12:30:00+00:00',
                 'file_days': 2,
                 'from': '2026-12-14',
                 'groups': [{'examples': ['Mon 14 Dec: weigh-in 82 kg',
                                          'Tue 15 Dec: weigh-in 81 kg',
                                          'Tue 15 Dec: lift session, 1 set, heaviest 100 kg'],
                             'key': 'ready',
                             'name': 'Ready',
                             'rows': 6,
                             'why': 'New to Spotter: written when you say yes.'},
                            {'examples': [],
                             'key': 'duplicate',
                             'name': 'Already there',
                             'rows': 0,
                             'why': 'Spotter already holds the same entry: nothing is written twice.'},
                            {'examples': [],
                             'key': 'changed',
                             'name': 'Changed',
                             'rows': 0,
                             'why': 'Imported before from this app, with other numbers now: shown, never written.'},
                            {'examples': [],
                             'key': 'held',
                             'name': 'Held',
                             'rows': 0,
                             'why': "Spotter already has entries of this kind on these days. Spotter's were kept."},
                            {'examples': ['Warm-up sets: 2'],
                             'key': 'left_out',
                             'name': 'Left out',
                             'rows': 2,
                             'why': 'Left out on this device before sending.'},
                            {'examples': [],
                             'key': 'invalid',
                             'name': 'Invalid',
                             'rows': 0,
                             'why': "Spotter's checks refused these rows: each says why."}],
                 'keeps': 0,
                 'lifts': [{'file': '100 kg', 'flag': False, 'name': 'Back Squat', 'spotter': None}],
                 'many': True,
                 'names_cut': None,
                 'notes_cut': None,
                 'own': [],
                 'quota': {'imported': 1, 'limit': 50000, 'within': True},
                 'review': None,
                 'status': 'staged',
                 'summary': 'Preview, nothing written. 6 rows from 14 to 15 Dec. Would write 2 weigh-ins, 1 '
                            'measurement, 1 lift session, 1 food entry and 1 cardio session. Weigh-ins run from 81 '
                            'kg to 82 kg. Every body size is 82 cm. The heaviest set is 100 kg. The longest '
                            'distance is 5 km.',
                 'to': '2026-12-15',
                 'units': 'Read as you chose: weights in kg, distances in km, body sizes in cm. Spotter keeps kg, '
                          'km and cm, and converts each number once.',
                 'unknown': [],
                 'version': '*',
                 'weigh_ins': {'highest': '82 kg',
                               'latest': '80 kg on Mon 14 Dec',
                               'lowest': '81 kg',
                               'older': None,
                               'unusual': []},
                 'writes': 6},
 'view_published': {'batch': 2,
                    'counts': {'changed': 0, 'duplicate': 0, 'held': 0, 'invalid': 0, 'left_out': 2, 'ready': 6},
                    'status': 'published'},
 'view_review': {'batch': 2,
                 'chosen': {'both': 0, 'file': 0},
                 'clash_days': 1,
                 'counts': {'changed': 0, 'duplicate': 0, 'held': 1, 'invalid': 0, 'left_out': 2, 'ready': 5},
                 'expires_at': '2026-12-17 12:30:00+00:00',
                 'file_days': 2,
                 'from': '2026-12-14',
                 'groups': [{'examples': ['Tue 15 Dec: weigh-in 81 kg',
                                          'Tue 15 Dec: lift session, 1 set, heaviest 100 kg',
                                          'Tue 15 Dec: 1 food entry, 500 kcal'],
                             'key': 'ready',
                             'name': 'Ready',
                             'rows': 5,
                             'why': 'New to Spotter: written when you say yes.'},
                            {'examples': [],
                             'key': 'duplicate',
                             'name': 'Already there',
                             'rows': 0,
                             'why': 'Spotter already holds the same entry: nothing is written twice.'},
                            {'examples': [],
                             'key': 'changed',
                             'name': 'Changed',
                             'rows': 0,
                             'why': 'Imported before from this app, with other numbers now: shown, never written.'},
                            {'examples': ['Mon 14 Dec: weigh-in 82 kg'],
                             'key': 'held',
                             'name': 'Held',
                             'rows': 1,
                             'why': "Spotter already has entries of this kind on these days. Spotter's were kept."},
                            {'examples': ['Warm-up sets: 2'],
                             'key': 'left_out',
                             'name': 'Left out',
                             'rows': 2,
                             'why': 'Left out on this device before sending.'},
                            {'examples': [],
                             'key': 'invalid',
                             'name': 'Invalid',
                             'rows': 0,
                             'why': "Spotter's checks refused these rows: each says why."}],
                 'keeps': 0,
                 'lifts': [{'file': '100 kg', 'flag': False, 'name': 'Back Squat', 'spotter': None}],
                 'many': True,
                 'names_cut': None,
                 'notes_cut': None,
                 'own': [],
                 'quota': {'imported': 1, 'limit': 50000, 'within': True},
                 'review': {'days': [{'both': True,
                                      'choice': 'spotter',
                                      'date': '2026-12-14',
                                      'day': 'Mon 14 Dec',
                                      'file': ['Mon 14 Dec: weigh-in 82 kg'],
                                      'kind': 'bodyweight',
                                      'kind_words': 'Weigh-in',
                                      'part': None,
                                      'spotter': ['Weigh-in 80 kg on Mon 14 Dec.']}],
                            'more': 0},
                 'status': 'staged',
                 'summary': 'Preview, nothing written. 6 rows from 14 to 15 Dec. Would write 1 weigh-in, 1 '
                            'measurement, 1 lift session, 1 food entry and 1 cardio session. 1 row falls on days '
                            'Spotter already holds. Weigh-ins run from 81 kg to 82 kg. Every body size is 82 cm. '
                            'The heaviest set is 100 kg. The longest distance is 5 km.',
                 'to': '2026-12-15',
                 'units': 'Read as you chose: weights in kg, distances in km, body sizes in cm. Spotter keeps kg, '
                          'km and cm, and converts each number once.',
                 'unknown': [],
                 'version': '*',
                 'weigh_ins': {'highest': '81 kg',
                               'latest': '80 kg on Mon 14 Dec',
                               'lowest': '81 kg',
                               'older': None,
                               'unusual': []},
                 'writes': 5}}
