"""Own data only, on the stores the live site uses, with every one of them on: person B holds one of everything a person
can own, and person A sends B's own ids, tokens, revisions, codes, keys and names to every function and every page.

One world, built once in this process through the functions and the pages, then kept as two copies of the database:
"beside", with B in it, and "alone", the same but for B, who never came. Each call of A's is sent to both, the same to the
letter. It must read the same: then A cannot learn that B, an id, a token or a name of B's exists. That one rule covers every
reader and every number, rounded or summed. Beside it, no answer holds a mark of B's that A did not send (marks_in), no row
of B's is changed, and the very same call from B goes through, so that a refusal of A's is the owner check's and nothing
else's.
C, who has logged nothing, sends each call too: a reader that falls back on the latest row of anybody is caught there.

What is tested is read from the app, never from a list here: the functions tools/list publishes and every one registered
beside them, which an app that connected before may still call, the routes the app is
built of and the tables of the database. A new function or page with no row in CALLS or PAGES fails, and so does a new table
B has no row in, until it is named here with its reason."""

import base64
import functools
import html
import io
import json
import re
import time
import zipfile
from datetime import datetime, timedelta, timezone
from itertools import count
from urllib.parse import parse_qsl, urlparse

import pytest
from sqlalchemy import Engine, MetaData, event, select
from starlette.routing import Mount

from app import db, fitness_store, memory_store, own_look_page, pieces, services, shapes, thing_store, web, web_auth, weight_store
from app.models import Base
from app.services import amounts, common, exercises_own, import_file, import_history, import_parts, own_looks, page_reads, things
from app.services.fields import AREAS
from tests.conftest import TEST_DIR, claims, rpc, sign
from tests.test_mcp import registered_tools
from tests.test_web import seam, session_of, sign_in, web_client  # noqa: F401 - seam and web_client are fixtures

pytestmark = pytest.mark.usefixtures("older_entries")  # 2026-12-28, undo that: what is deleted here is no fresh log

NOW = datetime(2026, 12, 17, 21, 30, tzinfo=timezone.utc)  # an evening, when Spotter may ask of the day's food
STEM = {"A": "wkmja", "B": "qzvxb", "C": "vhgjc"}  # each word a person types begins with theirs, and no other word does
KINDS = ("bodyweight", "lift_session", "cardio_entry", "measurement", "food_entry", *shapes.SHAPES, "context")  # what log takes
STATES = ("live", "edited", "gone")
AT_ONCE = ("event", "context")  # what a delete through an assistant takes with no preview: notebook.md, E5
PREVIEWED = (*(kind for kind in KINDS if kind not in AT_ONCE), "climb", "saved_food", "routine")
PAGE = "/settings/import"


def ago(days: int) -> str:
    return (NOW - timedelta(days=days)).date().isoformat()


def days_ago(kind: str, state: str = "live") -> int:
    """How long ago the entry of a kind in a state is: a day of its own."""
    return 1 + 3 * KINDS.index(kind) + STATES.index(state)


# ---------------------------------------------------------------- a person, and what they do

class Person:
    """Someone signed in, on the pages and over MCP. made: {(kind, state): (id, revision)}; held: what else a call can
    name (tokens, codes, batches, keys), by a name of its own."""

    def __init__(self, who: str, number: int):
        self.who, self.word, self.number = who, STEM[who], number
        self.subject = f"user_{self.word}"
        self.made, self.held, self.typed = {}, {}, set()

    def signs_in(self, client, seam, make_user):  # noqa: F811 - the fixture's value
        self.id = make_user(subject=self.subject, time_zone="UTC", id=604_185_000 + 111 * self.number).id
        seam.identity = web_auth.Identity(self.subject, f"{self.word}mail@example.com", f"{self.word}person",
                                          f"session_{self.word}")
        client.cookies.clear()
        sign_in(client)
        self.cookie, self.csrf = client.cookies.get(web.SESSION_COOKIE), session_of(client)["csrf"]
        self.meets(client)

    def meets(self, client):
        """The app of this test. One token for all of it: whoami says when it ends."""
        self.client, self.token = client, sign(claims(sub=self.subject), seed=False)

    def tool(self, name: str, arguments: dict):
        return rpc(self.client, "tools/call", {"name": name, "arguments": arguments}, token=self.token)

    def page(self, method: str, path: str, query: dict, form: dict):
        self.client.cookies.clear()
        self.client.cookies.set(web.SESSION_COOKIE, self.cookie, domain=self.client.base_url.host)
        if method == "GET":
            return self.client.get(path, params=query)
        return self.client.post(path, params=query, data={"csrf_token": self.csrf, **form})

    def types(self, sent: dict) -> None:
        self.typed |= said_in(repr(sent))

    def say(self, tool: str, waits: bool = False, /, **arguments) -> dict:
        self.types(arguments)
        out = self.tool(tool, arguments).json()["result"]["structuredContent"]
        assert out.get("error") == ("ask_first" if waits else None), (tool, arguments, out)
        return out

    def send(self, path: str, **form) -> str:
        self.types(form)
        r = self.page("POST", path, {}, form)
        assert r.status_code == 303 and "unchanged" not in r.headers["location"], (path, form, r.status_code, r.text[-900:])
        return r.headers["location"]

    def drawn(self, page: str, action: str | None = None, **typed) -> dict:
        """The fields of the form on one of their pages that posts to action, as drawn, and what they type in it."""
        text = self.page("GET", page, {}, {}).text
        form = re.search(rf'<form[^>]*action="{re.escape(action or page)}(?:#[^"]*)?"[^>]*>(.*?)</form>', text, re.S)[1]
        fields = {}
        for tag in re.findall(r"<input[^>]*>", form):
            has = dict(re.findall(r'([\w-]+)="([^"]*)"', tag))
            if has.get("type") not in ("radio", "checkbox", "submit") or " checked" in tag:
                fields[has.get("name")] = html.unescape(has.get("value", ""))
        for name, options in re.findall(r'<select[^>]*name="([^"]+)"[^>]*>(.*?)</select>', form, re.S):
            values = re.findall(r'<option value="([^"]*)"( selected)?', options)
            fields[name] = html.unescape(next((value for value, chosen in values if chosen), values[0][0] if values else ""))
        for name, text in re.findall(r'<textarea[^>]*name="([^"]+)"[^>]*>(.*?)</textarea>', form, re.S):
            fields[name] = html.unescape(text)
        return {**{name: value for name, value in fields.items() if name not in (None, "csrf_token", "key")}, **typed}

    def keep(self, kind: str, state: str, answer: dict) -> tuple[int, int]:
        self.made[kind, state] = (answer.get("id") or answer["ids"][0], answer.get("revision") or 1)
        return self.made[kind, state]

    def at(self, kind: str, state: str = "live") -> int:
        return self.made[kind, state][0]

    def revision(self, kind: str, state: str = "live") -> int:
        return self.made[kind, state][1]

    def entry(self, kind: str, state: str = "live") -> dict:
        """How a call names an entry of theirs."""
        return {"kind": kind, "entry_id": self.at(kind, state), "revision": self.revision(kind, state)}

    def number_of(self, base: float) -> float:
        """A number of theirs, with 2 decimals, so it is kept and shown as it was said."""
        return round(base + 0.37 * self.number + 0.05, 2)


def said(p: Person, kind: str, state: str) -> dict:
    """log's arguments for an entry of this kind: its words and its numbers are the person's own."""
    w, k, n = p.word, STATES.index(state), p.number_of
    lift, days = f"{w}hidden" if state == "edited" else f"{w}press", days_ago(kind, state)
    more = {
        "lift_session": lambda: {"parts": [
            {"movement": "squat", "weight_kg": n(110 + k), "reps": 5, "reps_left": 2, "rest_s": 180, "technique": [f"{w}slow"],
             "setup": [f"{w}belt"]}, {"movement": lift, "weight_kg": n(104 + k), "reps": 5},
            *({"movement": "Dumbbell Row", "weight_kg": n(41 + k), "reps": 9 + (side == "left"), "side": side}
              for side in ("left", "right"))],
            "details": {"effort": 7, "minutes": 60 + p.number, "gear": [f"{w}shoe"], "occurred_at": f"{ago(days)}T18:05"}},
        "cardio_entry": lambda: {"parts": [{"movement": f"{w}glide", "minutes": 41 + k, "distance_km": n(11 + k)}],
                                 "details": {"gear": [f"{w}bike"], "route": [f"{w}loop"], "effort": 6}},
        "bodyweight": lambda: {"details": {"kg": n(181 + k)}},
        "measurement": lambda: {"details": {"kind": "waist", "value": n(121 + k)}},
        "food_entry": lambda: {"details": {"entries": [{"description": f"{w}dal{state}", "kcal": 1111 + 13 * p.number + k,
                                                        "estimated": True, "portion": f"{w}bowl{state}"}]}},
        "day": lambda: {"details": {"about": "training", "state": "rest"}},
        "event": lambda: {"details": {"about": "ill", "word": f"{w}flu{state}", "until": ago(days)}},
        "number": lambda: {"details": {"about": "test", "word": f"{w}grip", "value": n(151 + k), "unit": "kg"}},
        "context": lambda: {"details": {"text": f"{w}note{state} of a shoulder", "kind": "fact",
                                        "about": [f"{w}press", "body", f"{w}trip{state}"], "lasts": "until changed"}},
    }[kind]()
    noted = {} if kind in ("context", "food_entry") else {"notes": f"{w}{kind.replace('_', '')}{state}"}
    dated = {} if kind == "context" else {"date": ago(days)}
    return {"kind": kind, **dated, **noted, **more, "key": f"{w}-key-{kind}-{state}"}


def changed(p: Person, kind: str) -> dict:
    """edit_entry's change of an entry of this kind."""
    w, n = p.word, p.number_of
    return {"lift_session": {"notes": f"{w}sessionchanged"}, "cardio_entry": {"minutes": 47, "notes": f"{w}cardiochanged"},
            "bodyweight": {"kg": n(183)}, "measurement": {"value": n(127)}, "food_entry": {"kcal": 1777 + p.number},
            "day": {"notes": f"{w}daychanged"}, "event": {"word": f"{w}fluchanged"}, "number": {"value": n(157)}, "context": {"text": f"{w}notechanged of a shoulder"}}[kind]


def rows_sent(p: Person, *rows, **more) -> str:
    """The rows field as the import page's script posts it."""
    return json.dumps({"rows": list(rows), "units": {"weight_unit": "kg", "length_unit": "cm", "distance_unit": "km"},
                       "source": None, "left_out": [], "mappings": [], **more})


def weighed(p: Person, on: str, base: float) -> dict:
    return {"kind": "bodyweight", "date": on, "weight": p.number_of(base)}


def staged(p: Person, name: str, *rows, **more) -> int:
    """A file's rows sent by the import page, waiting for the yes: its batch, kept under name."""
    p.held[name] = int(re.search(r"batch=(\d+)", p.send(PAGE, action="stage", rows=rows_sent(p, *rows, **more)))[1])
    return p.held[name]


def accept(p: Person, name: str) -> None:
    batch = p.held[name]
    p.send(PAGE, action="confirm", batch=str(batch), version=import_file.view(p.id, batch)["version"])


def settle(p: Person) -> None:
    """What a person sets before they log: C does this and no more."""
    p.send("/settings/delete-confirm", delete_in_chat="chat")
    p.send("/settings/context", action="choices", keep="yes", share="yes", revision="0")


def fill(p: Person, owner, monkeypatch) -> None:
    """One of everything a person can own, each made as a person makes it: said to the assistant or sent by a page. The two
    of the owner's record alone are the owner's act, so they go in by the service the owner's page calls. The order of their
    goals and notes, which no function or page writes yet, goes in as its rows, and so does what they take and what holds it."""
    w, n = p.word, p.number_of
    for action in ("suspend", "lift"):
        done = services.set_account_status(owner, {"account_id": p.id, "action": action, "reason": f"{w}{action}"})
        assert done["changed"], done
    settle(p)
    for step in (0, 1):  # the second change leaves the first as what the target was
        p.say("update_settings", calorie_target_kcal=2711 + 100 * step + p.number, protein_target_g=141 + step + p.number,
              suggest_questions=True, detail="takeaway")
    for name, kind in ((f"{w}press", "lift"), (f"{w}glide", "cardio"), (f"{w}hidden", "lift")):
        p.send("/settings/exercises", action="make", name=name, kind=kind, records="reps")
    with db.new_session() as s:
        own = Base.metadata.tables["exercise"]
        p.held |= {f"exercise_{name.removeprefix(w)}": key for name, key in s.execute(
            select(own.c.name, own.c.id).where(own.c.user_id == p.id))}
    for kind in KINDS:
        for state in STATES:
            p.keep(kind, state, p.say("log", **said(p, kind, state)))
        p.keep(kind, "edited", p.say("edit_entry", **p.entry(kind, "edited"), **changed(p, kind)))
    p.say("log", kind="event", date=ago(-40), details={"about": "travel", "word": f"{w}island"})  # to come: a delete by about finds it
    p.send("/settings/exercises", action="hide", exercise=str(p.held["exercise_hidden"]))
    p.say("log", items=[one for k in range(4) for on in [ago(40 + 3 * k)] for one in (  # what two people both do and call the same
        {"kind": "cardio_entry", "date": on, "parts": [{"movement": "run", "minutes": 50 + k, "distance_km": 10}],
         "details": {"effort": 5 + k, "avg_hr": 140 + p.number + k}},
        {"kind": "number", "date": on, "details": {"about": "energy", "value": 2 + (k + p.number) % 5}})])
    for state, grade in zip(STATES, ("one", "two", "three")):  # a climb is logged on its page alone
        p.send("/settings/climbing", date=ago(50), scale=f"{w}scale", grade=f"{w}grade{grade}", attempts="3", completed="yes",
               confirmed="yes")
        with db.new_session() as s:
            climb = fitness_store.ActivityClimb
            p.made["climb", state] = (s.scalar(select(climb.id).where(climb.user_id == p.id).order_by(climb.id.desc())), 1)
    p.keep("climb", "edited", p.say("edit_entry", **p.entry("climb", "edited"), notes=f"{w}climbchanged"))
    for k, state in enumerate(STATES):
        food = dict(name=f"{w}roti{state}", serving_label=f"{w}serving{state}")
        p.keep("saved_food", state, p.say("save_food", **food, kcal_per_serving=n(131 + k)))
        lifts = [{"exercise": f"{w}press", "sets": 3, "reps": 5, "weight_kg": n(107 + k)}]
        p.keep("routine", state, p.say("save_routine", name=f"{w}routine{state}", lifts=lifts))
        aim = ({"kind": "bodyweight"}, {"kind": "lift", "exercise": f"{w}press"},
               {"kind": "measurement", "measurement_kind": "waist"})[k]
        p.keep("goal", state, p.say("set_goal", **aim, target_value=n(150 + k), target_date="2027-03-31",
                                    text=f"{w}goal{state}"))
    p.keep("saved_food", "edited", p.say("save_food", name=f"{w}rotiedited", serving_label=f"{w}servingnew",
                                         kcal_per_serving=n(139)))
    p.keep("routine", "edited", p.say("save_routine", name=f"{w}routineedited", revision=1, lifts=[
        {"exercise": f"{w}press", "sets": 4, "reps": 6, "weight_kg": n(117)}]))
    for state, change in (("edited", {"target_value": n(157)}), ("gone", {"status": "dropped"})):
        p.keep("goal", state, p.say("set_goal", goal_id=p.at("goal", state), revision=1, **change))
    for weeks, over in ((4, {}), (6, {"revision": 1})):
        p.keep("program", "live", p.say("save_program", name=f"{w}program", **over, blocks=[
            {"weeks": weeks, "days": [{"weekday": "monday", "routine": f"{w}routinelive"}]}]))
    p.say("log", kind="food_entry", details={"entries": [{"saved_food_id": p.at("saved_food"), "servings": 2,
                                                          "notes": f"{w}eaten"}]})
    p.say("send_feedback", text=f"{w}feedback", doing=f"{w}doing")
    for kind in AT_ONCE:
        dropped = p.say("delete_entry", **p.entry(kind, "gone"))
        assert dropped["deleted"] is True, dropped
        p.keep(kind, "gone", dropped)
    for kind in PREVIEWED:
        code = p.say("delete_entry", **p.entry(kind, "gone"))["confirm"]
        p.keep(kind, "gone", p.say("delete_entry", **p.entry(kind, "gone"), confirm=code))
        p.held[f"code_{kind}"] = p.say("delete_entry", **p.entry(kind))["confirm"]
    with db.session_scope() as s:
        s.add_all(memory_store.PersonOrder(user_id=p.id, place=place, kind=kind, ref_id=p.at(of)) for place, (kind, of) in
                  enumerate((("goal", "goal"), ("note", "context")), start=1))
        pill, err = things.make(s, p.id, f"{w}pill", things.OWN, f"{w}scoop")
        assert err is None and things.add_name(s, pill, f"{w}capsule")[1] is None
        taken = thing_store.Tally(user_id=p.id, date=NOW.date(), name=thing_store.NAME, value=n(3), thing_id=pill.id, dedupe_key=w,
                                  notes=f"{w}withwater", logged_by="web", revision=1, zone="UTC", created_at=NOW, updated_at=NOW)
        s.add(taken)
        s.flush()
        for row, told in ((pill, n(210)), (taken, n(211)), (s.get(fitness_store.FoodSaved, p.at("saved_food")), n(212))):
            assert amounts.first(s, row, [amounts.Told(f"{w}zorbium", "label", told, f"{w}drops")])[1] is None
    drawn = {"art": {w: f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 9 9"><circle r="{"ABC".index(p.who) + 2}"/></svg>'},
             "drawings": [{"place": "band", "art": w, "height": 40}]}  # a picture of each person's own, that a page wears
    assert services.set_look(p.id, {"own": drawn, "keep": True}, "claude")["own"] == drawn  # a look in their own words: no function gives it yet
    p.held["code_program"] = p.say("delete_entry", **p.entry("program"))["confirm"]
    p.held["cursor"] = p.say("get_data", area="weigh_ins", limit=1)["more"]
    p.held["view"] = p.say("get_figures", show=[f"{w}press"], over="all")["links"]["view"]
    _imports(p, monkeypatch)
    # last: what waits for a yes, so that nothing said after it moves it
    asked = p.say("log", True, kind="lift_session", parts=[{"movement": "squat", "weight_kg": n(311), "reps": 5}])
    p.held["chat_sets"] = asked["held"][0]["log_if_yes"]["details"]["proposal"]
    p.held["chat_weight"] = p.say("log", True, kind="bodyweight", details={"kg": n(241), "mode": "reading"})["proposal"]
    asked = p.page("POST", f"/day/{ago(0)}/weigh-in", {}, {"kg": str(n(243)), "mode": "reading"})
    p.held["page_weight"] = re.search(r'name="proposal" value="([^"]+)"', asked.text)[1]


def _imports(p: Person, monkeypatch) -> None:
    """An import in each state a person can leave one in."""
    w, n = p.word, p.number_of
    columns = {"headers": [f"{w}date", f"{w}kilos"], "kind": "body", "fields": ["date", "weight"], "date_format": "iso"}
    staged(p, "batch_done", weighed(p, ago(100), 185), mappings=[
        {**columns, "shape": "mapped", "zone": "local", "units": {}, "options": {}}],
        shapes=[{**columns, "file_kind": "csv"}], own=[], aliases=[{"words": f"{w}alias", "exercise": f"{w}press"}])
    accept(p, "batch_done")
    staged(p, "batch_undone", weighed(p, ago(101), 186))
    accept(p, "batch_undone")
    code = import_history.undo_view(p.id, p.held["batch_undone"])["code"]
    p.send(PAGE, action="undo", batch=str(p.held["batch_undone"]), code=code)
    batch = staged(p, "batch_staged", weighed(p, ago(1), 187), weighed(p, ago(102), 188))
    p.send(PAGE, action="choose", batch=str(batch), version=import_file.view(p.id, batch)["version"], scope="day", on=ago(1),
           kind="bodyweight", choice="file")
    p.held["undo_code"] = import_history.undo_view(p.id, p.held["batch_done"])["code"]
    p.held["import_rows"] = [{"kind": "measurement", "date": ago(103), "measurement_kind": "hips", "value": n(129)}]
    p.held["import_token"] = p.say("import_entries", rows=p.held["import_rows"], length_unit="cm")["token"]
    with monkeypatch.context() as small:  # a large file takes the way in parts: here 2 rows are large
        small.setattr(import_parts, "SMALL_ROWS", 1)
        staged(p, "batch_parts", weighed(p, ago(110), 189), weighed(p, ago(111), 189))
        import_parts.run_until_idle()
        accept(p, "batch_parts")
        p.say("log", kind="bodyweight", date=ago(110), details={"kg": n(184)})  # so that day's part waits for a word
        import_parts.run_until_idle()
        p.held["part"] = str(import_file.view(p.id, p.held["batch_parts"])["progress"]["review"][0]["number"])
        staged(p, "batch_ready", weighed(p, ago(112), 189), {"kind": "lift_session", "date": ago(112), "sets": [
            {"exercise": f"{w}press", "weight": n(109), "reps": 5}]})
        import_parts.run_until_idle()
    with monkeypatch.context() as full:  # a file with an exercise of its own that there is no room for: it waits
        full.setattr(exercises_own, "CAP", 1)
        staged(p, "batch_full", {"kind": "lift_session", "date": ago(113), "sets": [
            {"exercise": f"{w}row", "weight": n(108), "reps": 5}]},
            own=[{"name": f"{w}row", "kind": "lift", "records": "reps", "linked_to": None}])
    for name in ("batch_staged", "batch_ready", "batch_full"):
        p.held[f"version_{name}"] = import_file.view(p.id, p.held[name])["version"]


# ---------------------------------------------------------------- the two worlds

class World:
    """a, b and c, signed in on one app, and the two databases, as they stood when everybody was done."""
    clock = 0.0
    kept = None  # what the first test to need it built, for the rest of the process

    def __init__(self, client, seam, make_user, monkeypatch):  # noqa: F811 - the fixture's value
        self.people = [Person(who, number) for number, who in enumerate(STEM, start=3)]
        self.a, self.b, self.c = self.people
        for person in (self.a, self.c):
            person.signs_in(client, seam, make_user)
        owner = make_user(subject="user_owner")
        fill(self.a, owner, monkeypatch)
        settle(self.c)
        self.alone = _written()
        self.b.signs_in(client, seam, make_user)
        fill(self.b, owner, monkeypatch)
        self.beside = _written()
        self.ids = next(_ids)
        self.rows = held(self.b)
        self.stand("beside")
        with db.get_engine().begin() as c:
            numbers = c.execute(select(weight_store.writer)).mappings().all()
        self.stand("alone")  # a new entry of A's gets the same number whether B has been here or not
        with db.get_engine().begin() as c:
            theirs = everything(c)
            for row in numbers:
                c.execute(weight_store.writer.update().where(weight_store.writer.c.kind == row["kind"]).values(
                    last_id=row["last_id"]))
        self.alone = _written()
        self.marks = marks_in(f"{self.rows} {self.b.held} {self.b.subject}") - marks_in(f"{theirs} {self.a.held}")

    def stand(self, which: str) -> None:
        """The process's database as this one, whatever the last call did to it."""
        global _ids
        World.clock += 86_400  # the limits on calls, pages and exports begin again
        _write(getattr(self, which))
        _ids = count(getattr(self, "ids", 0), 7)


def _written() -> bytes:
    db.dispose()  # Windows keeps the file locked while a connection is open
    return (TEST_DIR / "test.db").read_bytes()


def _write(database: bytes) -> None:
    db.dispose()
    (TEST_DIR / "test.db").write_bytes(database)


def _not_waited_for(connection, _) -> None:
    connection.execute("PRAGMA synchronous=OFF")  # each write is thrown away a moment later: the disk need not have it


_ids = count(730_418_003, 7)


def _numbered(mapper, connection, row) -> None:
    """A row whose table gives its own ids takes a long one: B's are marks then, and A's next id is the same in both
    worlds. The tables that count from the store's own counter are set to begin as far on (world)."""
    if "id" in mapper.columns and row.id is None and mapper.columns["id"].type.python_type is int:
        row.id = next(_ids)


@pytest.fixture
def world(web_client, seam, make_user, monkeypatch):  # noqa: F811
    monkeypatch.setattr(db, "utcnow", lambda: NOW)

    async def gone(subject):
        """The provider's own delete, which no test reaches."""

    monkeypatch.setattr(web_auth, "delete_identity", gone)
    monkeypatch.setattr(common, "WRITE_LIMIT", 1000)  # all that a person has is said in one moment here
    for module, name in ((common, "admission_clock"), (web, "page_clock"), (web, "export_clock")):
        monkeypatch.setattr(module, name, lambda: time.monotonic() + World.clock)
    client = web_client(operator_name="Asha Example", operator_city="Testpur", operator_state="Teststate",
                        contact_email="contact@example.com")  # what the policy pages are drawn with
    before = _written()  # what this process's other tests stand on
    event.listen(Base, "before_insert", _numbered, propagate=True)
    event.listen(Engine, "connect", _not_waited_for)
    try:
        if World.kept is None:
            with db.get_engine().begin() as c:
                table = weight_store.writer
                for k, kind in enumerate(sorted(c.scalars(select(table.c.kind)))):
                    c.execute(table.update().where(table.c.kind == kind).values(last_id=810_000_000 + 1_000_000 * k))
            World.kept = World(client, seam, make_user, monkeypatch)
        for person in World.kept.people:
            person.meets(client)
        yield World.kept
    finally:
        event.remove(Base, "before_insert", _numbered)
        event.remove(Engine, "connect", _not_waited_for)
        _write(before)


# ---------------------------------------------------------------- the rows, read from the database's own tables

@functools.cache
def tables() -> dict:
    """{table: a function of a person's id that picks the rows that are theirs, or None where a table is nobody's}. Theirs by
    a column that names a person, or by the row it hangs on."""
    found = MetaData()
    found.reflect(db.get_engine())
    picks = {}

    def pick(table):
        if table.name not in picks:
            picks[table.name] = None
            named = [column for column in table.c if column.name in ("user_id", "account_id")
                     or any(key.column.table.name == "user" for key in column.foreign_keys)]
            over = [(column, key.column) for column in table.c for key in column.foreign_keys
                    if key.column.table is not table]
            if table.name == "user":
                picks[table.name] = lambda who: select(table).where(table.c.id == who)
            elif named:
                picks[table.name] = lambda who: select(table).where(named[0] == who)
            else:
                for column, parent in over:
                    if (theirs := pick(parent.table)) is not None:
                        picks[table.name] = lambda who: select(table).where(column.in_(
                            theirs(who).with_only_columns(parent)))
        return picks[table.name]

    for table in found.sorted_tables:
        pick(table)
    return picks


def held(p: Person) -> dict[str, list]:
    """Every row of every table that is this person's, whole."""
    with db.get_engine().connect() as c:
        return {name: sorted(repr(tuple(row)) for row in c.execute(theirs(p.id)))
                for name, theirs in tables().items() if theirs is not None}


def everything(c) -> str:
    found = MetaData()
    found.reflect(c)
    return str([tuple(row) for table in found.sorted_tables for row in c.execute(select(table))])


# ---------------------------------------------------------------- what an answer says

WORD = re.compile(f"(?:{'|'.join(STEM.values())})[a-z]*")
NUMBER = re.compile(r"(?<![\w.-])\d+(?:\.\d+)?(?![\w-])")  # never a part of a code: a code is letters, digits, - and _
CODE = re.compile(r"[\w-]{12,}")  # a token, a confirm code, a hash
DRAWN = re.compile(r"[\w-]{16,}")  # what is drawn anew for every answer: a form's token and key, a nonce, a preview's token


def marks_in(text: str) -> set[str]:
    """The words, the long numbers and the codes in a text. A number of under 6 characters is no mark: another person's can be
    the same. It is the two worlds' answers, the same to the letter, that no such number passes."""
    plain = re.sub(r"(?<=\d),(?=\d{3}\b)", "", text)
    return {*WORD.findall(plain.lower()), *(n for n in NUMBER.findall(plain) if len(n) >= 6),
            *(code for code in CODE.findall(plain) if any(ch.isdigit() for ch in code))}


def said_in(text: str) -> set:
    """The words and the numbers with decimals in a text: what a person of this file says in one is theirs."""
    return {*WORD.findall(text.lower()), *(float(number) for number in NUMBER.findall(text) if "." in number)}


def leaves(value):
    if isinstance(value, dict):
        value = [part for pair in value.items() for part in pair]
    if isinstance(value, list):
        for part in value:
            yield from leaves(part)
    else:
        yield str(value)


def read(r) -> tuple[str, str]:
    """(an answer as one text: its status, its headers and its body, a zip's files each; what its cookies hold)."""
    cookies = [re.search(r"=([^.;]*)", part)[1] for part in r.headers.get_list("set-cookie")]
    said_ = [f"{name}: {value}" for name, value in r.headers.items() if name not in ("content-length", "set-cookie")]
    kind = r.headers.get("content-type", "")
    if kind.startswith("application/zip"):
        with zipfile.ZipFile(io.BytesIO(r.content)) as z:
            body = "\n".join(f"{name}\n{z.read(name).decode('utf-8-sig')}" for name in z.namelist())
    else:
        body = "\n".join(leaves(r.json())) if kind.startswith("application/json") else r.text
    return "\n".join([str(r.status_code), *said_, body]), "\n".join(
        base64.b64decode(c + "=" * (-len(c) % 4)).decode("utf-8", "replace") for c in cookies)


class Call:
    """One call a person makes, the same whoever makes it, and what comes of it when it is B's own: it answers, it changes
    what B has, or it is refused, for the reason beside it."""

    def __init__(self, name: str, sent: dict | None = None, own: str = "answers", query: dict | None = None):
        self.name, self.sent, self.own, self.query = name, sent or {}, own, query or {}

    def __call__(self, person: Person):
        method, _, path = self.name.partition(" ")
        return person.page(method, path, self.query, self.sent) if path else person.tool(self.name, self.sent)

    def __repr__(self) -> str:
        return f"{self.name} {self.sent} {self.query} {self.own}"


def came_of(r) -> str:
    kind = r.headers.get("content-type", "")
    if kind.startswith("application/json") and "result" in r.json():
        return "answers" if "error" not in (r.json()["result"].get("structuredContent") or {"error": True}) else "refused"
    return "answers" if r.status_code < 400 else "refused"


def settled(rows: dict) -> dict:
    """What a person keeps: not the line of a call and what it answered, which stand whatever the call did."""
    return {name: found for name, found in rows.items() if name not in ("call_log", "fitness_receipt")}


def check(world: World, call: Call) -> None:
    world.stand("beside")
    answers = []
    for person in (world.a, world.c):
        answer, cookies = read(call(person))
        found = (marks_in(answer) | marks_in(cookies)) & world.marks - marks_in(repr(call))
        assert not found, (person.who, call, found, answer[-3000:])
        answers.append(answer)
    assert held(world.b) == world.rows, call
    mine = call(world.b)
    own = came_of(mine)
    if own == "answers" and settled(held(world.b)) != settled(world.rows):
        own = "changes"
    assert own == call.own, (call, own, mine.status_code, mine.headers.get("location"), read(mine)[0][-3500:])
    world.stand("alone")
    for person, answer in zip((world.a, world.c), answers):
        assert DRAWN.sub("*", answer) == DRAWN.sub("*", read(call(person))[0]), (person.who, call)


# ---------------------------------------------------------------- what is asked: a row for each function and each page

def every(b: Person, *states: str, kinds=(*KINDS, "climb")) -> list[dict]:
    return [b.entry(kind, state) for kind in kinds for state in states]


def asked(b: Person) -> dict[str, str]:
    """{a reader of an answer of its own (page_reads.readers): what is asked of it}: of what people call the same, so that a
    row of anybody's would count, and of a word of B's where it takes one."""
    ill = f"{b.word}flulive"
    return {
        "times": "food this month vs last month", "break": "food since the break", "ahead": "squat in 8 weeks",
        "usual-range": "food usual range", "rate": "food to gain 0.25 kg a week", "weekend-and-week": "weekend against the week",
        "per-kilo": "protein per kg", "per-beat": "run metres per heartbeat", "race": "10 km race time",
        "each": "squat around every illness", "off": "what did a week off do to my squat", "quiet": "food before I go quiet",
        "level": "why is my squat stuck", "beside": f"squat during {ill} vs {b.word}fluchanged", "around": f"squat around {ill}",
        "load": "training load", "grade": "climbs by grade", "never-done": "climbing projects", "by-label": "squat by technique",
        "days-since": "days since each lift", "weeks-kept": "workouts kept up", "first-last": "when did I last squat",
        "inside": "squat set by set", "left-right": "dumbbell row left against right",
        "reps-left": "am I stronger on squat, or closer to failure", "rest": "squat by rest", "start": "squat by start time",
        "start-hours": "workout start times", "length": "workout length", "near-failure": "chest sets close to failure",
        "next": "next weight for squat", "due": "what should I lift today", "maintenance": "maintenance calories",
        "best-list": "squat personal best", "to-eat": "how much to eat"}


# a thing that a question names one of, beside the things that go by their own name
ONE_OF = {"lift": ("squat", "{}press"), "activity": ("run", "{}glide"), "goal": ("goals",), "area": ("chest area", "legs"),
          "test": ("{}grip",), "days-said": ("rest days",)}


def also(sent: dict, own: str) -> Call:
    """A call of B's that does not do what its function does for a call of its kind: own says what comes of it."""
    return Call("", sent, own)


# {function: what A sends it that is B's}, plain where there is nothing of B's to name
CALLS = {
    "whoami": lambda b: [{}],
    "list_exercises": lambda b: [{}, {"search": f"{b.word}press"}],
    "guide": lambda b: [{"topic": "lifts"}],
    "log": lambda b: [
        *(also(said(b, kind, "live"), "answers") for kind in KINDS),  # said a second time with its key: B's own first answer
        {"kind": "food_entry", "details": {"entries": [{"saved_food_id": b.at("saved_food"), "servings": 3}]}},
        # B's test in other letters and another unit: it goes by B's name and unit for B alone
        {"kind": "number", "details": {"about": "test", "word": f"{b.word}Grip", "value": 100, "unit": "lb"}},
        *({"kind": kind, "details": {"action": action, "proposal": b.held[name]}, "key": f"answer-{action}"}
          for action in ("confirm", "cancel") for kind, name in (("lift_session", "chat_sets"), ("bodyweight", "chat_weight"))),
        {"kind": "context", "details": {"text": f"{b.word}notelive of a shoulder", "kind": "fact",
                                        "about": ["workouts", f"{b.word}press", f"{b.word}triplive"], "lasts": "passing"}}],
    "set_goal": lambda b: [
        {"goal_id": b.at("goal", state), "revision": b.revision("goal", state), **change} for state, change in
        (("live", {"status": "hit"}), ("edited", {"target_value": 158.5}), ("gone", {"status": "open"}))]
        + [{"kind": "lift", "exercise": f"{b.word}press", "target_value": 250, "target_date": "2027-04-30"}],
    "get_progress": lambda b: [{}, {"exercise": f"{b.word}press"}, {"exercise": f"{b.word}alias", "context": True},
                               {"exercise": "climbing", "scale": f"{b.word}scale"}],
    "update_settings": lambda b: [{"calorie_target_kcal": 2100}, also(
        {"calorie_target_kcal": 2100, "key": f"{b.word}-key-day-live"}, "refused")],  # B's key, used for another call
    "get_log": lambda b: [{"days": 14}, {"date": ago(50)}, {"before": ago(5)}],
    "edit_entry": lambda b: [
        *({**one, "notes": "moved"} for one in every(b, "live", "edited", kinds=(*KINDS[:4], "climb", "day"))),
        {**b.entry("food_entry"), "kcal": 90}, {**b.entry("context"), "text": "moved"},
        {**b.entry("context"), "about": [f"{b.word}press", f"{b.word}tripmoved"], "lasts": "passing"},
        {"items": [{**b.entry("bodyweight"), "notes": "moved"}, {**b.entry("measurement"), "notes": "moved"}]}],
    "restore_entry": lambda b: [
        *every(b, "gone", kinds=(*KINDS, "climb", "saved_food", "routine")), {"items": every(b, "gone", kinds=KINDS[:3])},
        *({**one, "undo_edit": True} for one in every(b, "edited"))],
    "delete_entry": lambda b: [{**b.entry(kind), "confirm": b.held[f"code_{kind}"]} for kind in (*PREVIEWED, "program")]
        + [b.entry(kind) for kind in AT_ONCE]
        + [{"about": f"{b.word}triplive"}, {"about": [f"{b.word}press", f"{b.word}tripedited"], "kind": "context"},
           {"about": f"{b.word}island"}]
        + [also({"about": f"{b.word}press"}, "answers")]  # two notes of B's are about it: each is listed, none dropped
        + [also(b.entry("bodyweight", "edited"), "answers")],  # the first call asks, and says what the entry is
    "find_food": lambda b: [{"query": f"{b.word}roti"}, {"query": f"{b.word}dal", "repeat": True},
                            {"query": f"{b.word}rotilive", "repeat": True, "food_id": b.at("saved_food"), "servings": 2}],
    "save_food": lambda b: [
        {"name": f"{b.word}roti{state}", "serving_label": "1 piece", "kcal_per_serving": 99} for state in ("live", "gone")]
        + [{"name": "thali", "serving_label": "1 plate", "items": [
            {"saved_food_id": b.at("saved_food", state), "servings": 2} for state in ("live", "edited")]}],
    "get_trends": lambda b: [{}, {"context": True}],
    "get_goals": lambda b: [{"include_closed": True, "context": True}],
    "import_entries": lambda b: [
        {"rows": b.held["import_rows"], "length_unit": "cm", "token": b.held["import_token"], "dry_run": False,
         "key": "import-now"},
        {"rows": [{"kind": "lift_session", "date": ago(200), "sets": [
            {"exercise": f"{b.word}press", "weight": 20, "reps": 5}]}], "weight_unit": "kg"}],
    "send_feedback": lambda b: [{"text": f"{b.word}feedback again", "doing": f"{b.word}doing"}],
    "save_routine": lambda b: [
        {"name": f"{b.word}routine{state}", "revision": b.revision("routine", state),
         "lifts": [{"exercise": f"{b.word}press", "sets": 1, "reps": 9}]} for state in ("live", "edited")],
    "save_program": lambda b: [{"name": f"{b.word}program", "revision": b.revision("program"), "blocks": [
        {"weeks": 3, "days": [{"weekday": "friday", "routine": f"{b.word}routinelive"}]}]}],
    "get_routines": lambda b: [{}],
    "set_look": lambda b: [{"lead": "protein", "keep": True}],
    "what_is_logged": lambda b: [{}],
    "get_data": lambda b: [{"area": area} for area in AREAS]
        + [{"area": "weigh_ins", "limit": 1, "cursor": b.held["cursor"]},
           {"area": "lift_sets", "filters": {"exercise": f"{b.word}press"}, "from_date": ago(300)}]
        + [{"area": "context", "filters": {"about": about}} for about in (f"{b.word}press", f"{b.word}triplive")],
    "get_figures": lambda b: [{"show": [name.format(b.word)], "over": "all"} for name in (
        "progress", "trends", "day", *(name for piece in pieces.PIECES for name in ONE_OF.get(piece.name, (piece.name,))),
        *asked(b).values())],
}
CALLS |= {"write_log": CALLS["log"], "read_log": CALLS["get_log"]}  # their names in the list; the older ones still answer
WRITES = "log write_log set_goal update_settings edit_entry restore_entry delete_entry save_food import_entries send_feedback " \
         "save_routine save_program set_look".split()


def go(path: str, own: str | None = None, *, query: dict | None = None, **form) -> tuple:
    return path, own, query, form


def revised(b: Person, kind: str, state: str = "live", **more) -> dict:
    return {"revision": str(b.revision(kind, state)), **more}


def batch(b: Person, name: str, **more) -> dict:
    return {"batch": str(b.held[name]), "version": b.held.get(f"version_{name}", ""), **more}


def worn(b: Person) -> list[str]:
    """The files of the look that B's pages wear: the sheet and its picture."""
    with db.new_session() as s:
        page = own_look_page.page(own_looks.now(s, b.id))
    return [f"{page.name}.css", *(f"{name}.svg" for name in page.pictures)]


OWN = tuple(web.EDIT_FIELDS)  # the kinds with a page of their own to edit
ALL = (*KINDS[:-1], "climb")  # and all that the pages delete and bring back beside
# {route: [what is sent to it]}: plain, then each page and form that takes something of B's
PAGES = {
    **{f"GET {path}": (lambda b, path=path: [go(path)]) for path in (
        "/", "/setup", "/hi", "/faq", "/why", "/what-it-can-do", "/food-photos", "/privacy", "/health-data", "/terms", "/sign-in", "/sign-in/go", "/settings", "/today", "/foods", "/routines",
        "/progress", "/tracked", "/goals", "/settings/stop-health", "/settings/delete", "/settings/climbing", "/settings/exercises",
        "/settings/weigh-in-confirm", "/settings/targets", "/settings/claude-can", "/settings/delete-confirm", "/health", "/ready",
        "/favicon.ico", "/robots.txt", "/sitemap.xml", "/consent")},
    "GET /auth/callback": lambda b: [go("/auth/callback", "refused", query={"code": "code-1", "state": b.held["cursor"]})],
    "GET /settings/context": lambda b: [go("/settings/context"), go("/settings/context", query={"view": "markdown"}),
                                      go("/settings/context", query={"erase": "1"})],
    "GET /day/{date}": lambda b: [go(f"/day/{ago(days)}") for days in (1, 5, 8, 50, 110, *map(days_ago, shapes.SHAPES))] + [
        go(f"/day/{ago(1)}", query={"deleted": f"{kind}-{b.at(kind, 'gone')}", "saved": f"{kind}-{b.at(kind)}"})
        for kind in OWN],
    "GET /view": lambda b: [go(urlparse(b.held["view"]).path, query=dict(parse_qsl(urlparse(b.held["view"]).query)))] + [
        go("/view", query={"show": show}) for show in ("body", "food", "progress", "goals")],
    "GET /settings/look/{colour}.css": lambda b: [go("/settings/look/33aa55.css")],
    "GET /settings/look/own/{file}": lambda b: [go(f"{own_look_page.AT}{name}") for name in worn(b)],
    "GET /progress/{lift}": lambda b: [go(f"/progress/{b.word}{name}") for name in ("press", "hidden")],
    "GET /foods/{food_id}/edit": lambda b: [go(f"/foods/{b.at('saved_food')}/edit"),
                                            go(f"/foods/{b.at('saved_food', 'gone')}/edit", "refused")],  # it is deleted
    "GET /entries/{kind}/{entry_id}/edit": lambda b: [go(f"/entries/{kind}/{b.at(kind)}/edit") for kind in OWN],
    "GET /entries/{kind}/{entry_id}/delete": lambda b: [
        go(f"/entries/{kind}/{b.at(kind)}/delete") for kind in (*ALL, "saved_food", "routine", "program", "context")],
    "GET /settings/import": lambda b: [go(PAGE)] + [
        go(PAGE, query={"batch": str(b.held[name]), **more}) for more in ({}, {"undo": "1"}, {"review": "1"})
        for name in ("batch_done", "batch_undone", "batch_staged", "batch_parts", "batch_ready", "batch_full")],
    "POST /consent": lambda b: [go("/consent", "answers", terms="yes", health="yes", assistant="yes")],  # given already
    "POST /sign-out": lambda b: [go("/sign-out")],
    "POST /settings": lambda b: [go("/settings", **b.drawn("/settings", "/settings#zone", time_zone="Asia/Kolkata"))],
    "POST /settings/claude-can": lambda b: [go("/settings/claude-can", claude_can="log")],
    "POST /settings/delete-confirm": lambda b: [go("/settings/delete-confirm", delete_in_chat="page")],
    "POST /settings/targets": lambda b: [go("/settings/targets", **b.drawn("/goals", "/settings/targets",
                                                                            calorie_target_kcal="2050"))],
    "POST /settings/export": lambda b: [go("/settings/export", "answers", **more) for more in
                                        ({}, {"include_notes": "yes"}, {"legacy": "weight"})],
    "POST /settings/stop-assistant": lambda b: [go("/settings/stop-assistant")],
    "POST /settings/stop-health": lambda b: [go("/settings/stop-health")],
    "POST /settings/delete": lambda b: [go("/settings/delete")],
    "POST /day/{date}/weigh-in": lambda b: [go(f"/day/{ago(70)}/weigh-in", kg="80.5")],
    "POST /day/{date}/measurement": lambda b: [go(f"/day/{ago(70)}/measurement", kind="hips", value="99")],
    "POST /day/{date}/food": lambda b: [go(f"/day/{ago(70)}/food", description=f"{b.word}dallive", kcal="200")],
    "POST /day/{date}/cardio": lambda b: [go(f"/day/{ago(70)}/cardio", exercise=f"{b.word}glide", minutes="20")],
    "POST /day/{date}/sets": lambda b: [go(f"/day/{ago(0)}/sets", action=action, proposal=b.held["chat_sets"])
                                        for action in ("confirm", "cancel")],
    "POST /settings/weigh-in-confirm": lambda b: [
        go("/settings/weigh-in-confirm", own, action=action, proposal=b.held[name]) for action in ("confirm", "cancel")
        for name, own in (("page_weight", None), ("chat_weight", "refused"))],  # what the chat asked is answered there
    "POST /foods": lambda b: [go("/foods", name=f"{b.word}rotilive", serving_label="1 piece", kcal_per_serving="90")],
    "POST /foods/{food_id}/edit": lambda b: [go(path, **b.drawn(path, kcal_per_serving="90")) for path in [
        f"/foods/{b.at('saved_food')}/edit"]],
    "POST /foods/{food_id}/delete": lambda b: [go(f"/foods/{b.at('saved_food')}/delete", **revised(b, "saved_food"))],
    "POST /foods/{food_id}/restore": lambda b: [
        go(f"/foods/{b.at('saved_food', 'gone')}/restore", **revised(b, "saved_food", "gone"))],
    "POST /routines/{routine_id}/delete": lambda b: [go(f"/routines/{b.at('routine')}/delete", **revised(b, "routine"))],
    "POST /routines/{routine_id}/restore": lambda b: [
        go(f"/routines/{b.at('routine', 'gone')}/restore", **revised(b, "routine", "gone"))],
    "POST /routines/program/{program_id}/delete": lambda b: [
        go(f"/routines/program/{b.at('program')}/delete", **revised(b, "program"))],
    "POST /routines/program/{program_id}/restore": lambda b: [
        go(f"/routines/program/{b.at('program')}/restore", "refused", **revised(b, "program"))],  # it is not deleted
    "POST /entries/{kind}/{entry_id}/edit": lambda b: [
        go(path, **b.drawn(path, date=ago(72))) for path in (f"/entries/{kind}/{b.at(kind)}/edit" for kind in OWN)],
    "POST /entries/food_entry/{entry_id}/confirm": lambda b: [
        go(f"/entries/food_entry/{b.at('food_entry')}/confirm", **revised(b, "food_entry"))],
    "POST /entries/{kind}/{entry_id}/delete": lambda b: [
        go(f"/entries/{kind}/{b.at(kind)}/delete", **revised(b, kind)) for kind in (*ALL, "context")],
    "POST /entries/{kind}/{entry_id}/restore": lambda b: [
        go(f"/entries/{kind}/{b.at(kind, 'gone')}/restore", **revised(b, kind, "gone")) for kind in ALL] + [
        go(f"/entries/{kind}/{b.at(kind, 'edited')}/restore", **revised(b, kind, "edited", undo_edit="true")) for kind in ALL],
    "POST /goals": lambda b: [
        go("/goals", kind="lift", exercise=f"{b.word}press", target_value="250", target_date="2027-04-30")],
    "POST /goals/{goal_id}/status": lambda b: [
        go(f"/goals/{b.at('goal', state)}/status", **revised(b, "goal", state, status=status))
        for state, status in (("live", "hit"), ("edited", "dropped"), ("gone", "open"))],
    "POST /settings/context": lambda b: [
        go("/settings/context", action="edit", id=str(b.at("context")), text="moved", kind="fact",
           about=f"{b.word}press, {b.word}triplive", lasts="passing",
           **revised(b, "context")),
        *(go("/settings/context", action=action, id=str(b.at("context", state)), **revised(b, "context", state))
          for action, state in (("resolved", "live"), ("delete", "live"), ("restore", "gone"))),
        go("/settings/context", action="add", text=f"{b.word}notelive again", kind="fact",
           about=f"workouts, {b.word}triplive", lasts="passing"),
        go("/settings/context", action="erase"),
        go("/settings/context", action="choices", keep="yes", revision="1")],
    "POST /settings/climbing": lambda b: [
        go("/settings/climbing", action="edit", id=str(b.at("climb")), date=ago(71), scale="V", grade="V4", attempts="2",
           completed="yes", **revised(b, "climb")),
        go("/settings/climbing", action="delete", id=str(b.at("climb")), **revised(b, "climb"))],
    "POST /settings/exercises": lambda b: [
        go("/settings/exercises", action="rename", exercise=str(b.held["exercise_press"]), name="a new name"),
        go("/settings/exercises", action="link", exercise=str(b.held["exercise_press"]), linked_to="Barbell Bench Press"),
        go("/settings/exercises", action="hide", exercise=str(b.held["exercise_press"])),
        go("/settings/exercises", action="show", exercise=str(b.held["exercise_hidden"])),
        go("/settings/exercises", action="unname", words=f"{b.word}alias"),
        go("/settings/exercises", "refused", action="make", name=f"{b.word}press", kind="lift", records="reps")],  # B has it
    "POST /settings/import": lambda b: [
        go(PAGE, action="stage", rows=rows_sent(b, weighed(b, ago(115), 190))),
        go(PAGE, action="paste", pasted=f"kind,date,weight\nbodyweight,{ago(116)},{b.number_of(190)}", weight_unit="kg"),
        go(PAGE, action="choose", scope="day", on=ago(1), kind="bodyweight", choice="spotter", **batch(b, "batch_staged")),
        go(PAGE, action="confirm", **batch(b, "batch_staged")), go(PAGE, action="cancel", **batch(b, "batch_staged")),
        go(PAGE, "answers", action="again", **batch(b, "batch_staged")),  # its preview still stands
        go(PAGE, action="confirm", **batch(b, "batch_ready")), go(PAGE, action="own", **batch(b, "batch_full")),
        go(PAGE, action="keep", part=b.held["part"], **batch(b, "batch_parts")),
        go(PAGE, action="undo", code=b.held["undo_code"], **batch(b, "batch_done"))],
    # the owner's own pages: nobody else is let in
    "GET /owner/accounts": lambda b: [go("/owner/accounts", "refused")],
    "GET /owner/calls": lambda b: [go("/owner/calls", "refused")],
    "GET /owner/feedback": lambda b: [go("/owner/feedback", "refused")],
    "POST /owner/accounts/status": lambda b: [go("/owner/accounts/status", "refused", action="suspend", drawn="0")],
    "POST /owner/feedback/delete": lambda b: [go("/owner/feedback/delete", "refused", ids="1")],
}


def calls_of(b: Person, name: str) -> list[Call]:
    """The calls of a row, each a person's word on who they are beside it: a page takes no field that names a person."""
    if name in CALLS:
        own = "changes" if name in WRITES else "answers"
        return [Call(name, one.sent, one.own) if isinstance(one, Call) else Call(name, one, own) for one in CALLS[name](b)]
    named = dict.fromkeys(("user_id", "user", "account_id", "account", "one"), str(b.id)) | {"subject": b.subject}
    method, own = name.split(" ")[0], "changes" if name.startswith("POST") else "answers"
    return [Call(f"{method} {path}", {**named, **form} if method == "POST" else {}, said_ or own, {**named, **(query or {})})
            for path, said_, query, form in PAGES[name](b)]


def part_of(name: str) -> str:
    """The test a row is in: a function its own, the reads of the site together, its forms by where they stand."""
    return name if name in CALLS else "GET" if name.startswith("GET") else re.match(r"POST /[\w-]+", name)[0]


@pytest.mark.parametrize("part", dict.fromkeys(map(part_of, [*CALLS, *PAGES])))
def test_a_person_never_meets_what_is_anothers(world, part):
    for name in filter(lambda name: part_of(name) == part, [*CALLS, *PAGES]):
        world.stand("beside")
        for call in calls_of(world.b, name):
            check(world, call)


def listed(person: Person, what: str) -> list[dict]:
    return rpc(person.client, f"{what}/list", {}, token=person.token).json()["result"][what]


def test_every_function_and_every_page_has_a_row(world):
    world.stand("beside")
    names = {tool["name"] for tool in listed(world.a, "tools")} | set(registered_tools(world.a.client))
    assert sorted(names) == sorted(CALLS)
    routes = [route for route in world.a.client.app.routes if not isinstance(route, Mount)]
    assert sorted({f"{method} {route.path}" for route in routes for method in route.methods - {"HEAD"}}) == sorted(PAGES)
    # the files that ship with the site, and the door the functions stand behind
    assert [route.path for route in world.a.client.app.routes if isinstance(route, Mount)] == ["/static", ""]


def test_every_answer_of_its_own_is_asked_for(world, monkeypatch):
    """A new reader has a question in asked, and the question gets to it."""
    world.stand("beside")
    reached, readers = [], page_reads.readers()
    monkeypatch.setattr(page_reads, "readers", lambda: {
        name: lambda *sent, name=name: reached.append(name) or readers[name](*sent) for name in readers})
    questions = asked(world.b)
    for name, question in questions.items():
        world.b.tool("get_figures", {"show": [question], "over": "all"})
        assert reached[-1:] == [name], (name, question, reached)
    assert set(questions) == set(readers)


def test_a_resource_holds_nothing_of_anybodys(world):
    world.stand("beside")
    assert (uris := [found["uri"] for found in listed(world.a, "resources")])
    for uri in uris:
        for person in world.people:
            r = rpc(person.client, "resources/read", {"uri": uri}, token=person.token)
            assert r.json()["result"]["contents"] and not marks_in(read(r)[0]) & world.marks, (uri, person.who)


def test_no_function_takes_the_name_of_a_person(world):
    """An argument that names an account is refused, not read past."""
    b = world.b
    world.stand("beside")
    for name in CALLS:
        for field, value in (("user_id", b.id), ("account_id", b.id), ("user", b.subject)):
            sent = next(iter(calls_of(b, name))).sent
            assert came_of(world.a.tool(name, {**sent, field: value})) == "refused", (name, field)
    assert held(world.b) == world.rows


# ---------------------------------------------------------------- the world is not empty

NOT_HELD = {"write_key": "a key goes in fitness_receipt: no function or page here writes one"}
NOBODYS = {
    "alembic_version": "the number of the last migration",
    "fitness_writer": "one row a kind of entry, with the last id given out",
    "import_shape": "the column names of a kind of file many people send, with no account beside them",
    "usda_food": "a public food list's own rows, kept for a time", "usda_search": "and its answers to a word searched for"}


def test_b_has_a_row_in_every_table_a_person_can_have_one_in(world):
    world.stand("beside")
    theirs = {name for name, pick in tables().items() if pick is not None}
    assert set(tables()) - theirs == set(NOBODYS)
    assert {name for name in theirs if not world.rows[name]} == set(NOT_HELD)
    with db.get_engine().connect() as c:  # still written by nobody: a reason that has gone out of date fails
        found = MetaData()
        found.reflect(c)
        assert not [name for name in NOT_HELD if c.execute(select(found.tables[name])).first()]


def test_everything_b_said_comes_back_to_b(world):
    """That A meets nothing of B's is not because there is nothing to meet: with B's own sign-in every word and every number B
    gave is in an answer, or, where it is thrown away or waits, in the answer to B's own yes, undo or restore."""
    seen = set()
    for name in [*(name for name in PAGES if name.startswith("GET")), "POST /settings/export", *(
            name for name in CALLS if name not in WRITES), "restore_entry", "log", "import_entries"]:
        for call in calls_of(world.b, name):
            world.stand("beside")
            seen |= said_in(read(call(world.b))[0])
    # the exercise a full list had no room for: its page counts it, and names it only while there is no room
    assert world.b.typed - seen == {f"{world.b.word}row"}
