"""The pilot's import page as a person meets it, written down: what GET and POST /settings/import answer and what they
store, for a test to compare across code versions. Stage 9 (package P4a) built a new page for the folded surface; in
every other state the page must stay as it was at d4013f0, the commit before it. This module imports only what exists
at d4013f0, so the same steps run there and here: tests/fixtures/imports/old_flow_d4013f0.json is this module's
record() run on a clean export of d4013f0 (written by tests/test_rebirth_import_page.py's
test_on_a_mixed_surface_get_and_post_answer_and_store_as_at_d4013f0, which says how to make it again), and the test
compares this tree's record with it.

What varies by run is taken out: the session's CSRF token, each form's key, the proposal token, the stylesheet's
content hash, and the columns that hold a token's random value. Ids, dates and times stay: the clock is frozen."""

import re

from sqlalchemy import MetaData, Table, inspect, select

from app import db, services
from tests.test_web import session_of

PAGE = "/settings/import"
GENERIC = ("kind,date,weight,exercise,reps,description,kcal,meal,minutes,distance\n"
           "bodyweight,2026-12-10,80.4,,,,,,,\n"
           "bodyweight,2026-12-11,80.2,,,,,,,\n"
           "lift_session,2026-12-11,100,Back Squat,5,,,,,\n"
           "food_entry,2026-12-11,,,,Rice and dal,640,lunch,,\n"
           "cardio_entry,2026-12-12,,Outdoor Run,,,,,31,5.2\n"
           "bodyweight,not a date,80,,,,,,,\n")
HEVY = ('"title","start_time","end_time","description","exercise_title","superset_id","exercise_notes","set_index",'
        '"set_type","weight_kg","reps","distance_km","duration_seconds","rpe"\n'
        '"Push Day","10 Dec 2026, 07:05","10 Dec 2026, 08:00","","Bench Press (Barbell)",,"",0,"normal",60,5,,,\n'
        '"Push Day","10 Dec 2026, 07:05","10 Dec 2026, 08:00","","Bench Press (Barbell)",,"",1,"normal",62.5,5,,,\n'
        '"Push Day","10 Dec 2026, 07:05","10 Dec 2026, 08:00","","Moon Press",,"",0,"normal",20,5,,,\n')
SHARED = {"alembic_version", "exercise", "fitness_writer", "usda_food", "usda_search"}
RANDOM_COLUMNS = {"token", "nonce", "secret"}  # a proposal's token and the like: new on every run
SCRUBBED = (
    (re.compile(r'(name="csrf_token" value=")[^"]*(")'), r"\1CSRF\2"),
    (re.compile(r'(name="key" value=")[^"]*(")'), r"\1KEY\2"),
    (re.compile(r'(name="token" value=")[^"]*(")'), r"\1TOKEN\2"),
    (re.compile(r'(href="/static/style\.css)[^"]*(")'), r"\1\2"),
)


def scrubbed(text: str) -> str:
    for pattern, put in SCRUBBED:
        text = pattern.sub(put, text)
    return text


def answer(response) -> dict:
    out = {"status": response.status_code}
    if response.status_code in (301, 302, 303, 307):
        out["location"] = response.headers["location"]
    else:
        out["page"] = scrubbed(response.text)
    return out


def post(client, data: dict, files: dict | None = None):
    return client.post(PAGE, data={"csrf_token": session_of(client)["csrf"], **data}, files=files,
                       follow_redirects=False)


def stored() -> dict:
    """Every row of every table, by primary key (every column where a table has none), the random columns blanked.
    Spotter's shared tables (SHARED: the exercise list, the writers, the food search's) are left out: no import
    writes them. Read through the app's own engine."""
    engine = db.get_engine()
    tables = {}
    with engine.connect() as c:
        for name in sorted(inspect(engine).get_table_names()):
            if name in SHARED:
                continue
            table = Table(name, MetaData(), autoload_with=engine)
            keys = inspect(engine).get_pk_constraint(name)["constrained_columns"] or [col.name for col in table.c]
            rows = c.execute(select(table).order_by(*[table.c[k] for k in keys])).mappings().all()
            tables[name] = [{k: (None if k in RANDOM_COLUMNS and v is not None else _plain(v)) for k, v in r.items()}
                            for r in rows]
    return tables


def _plain(value):
    if value is None or isinstance(value, (int, float, str, bool)):
        return value
    return str(value)


def record(client, user_id: int) -> dict:
    """The steps, in order: the empty page; a generic CSV previewed, then confirmed; a Hevy file previewed, then
    cancelled; a reload of the page; and the rows stored after each step that writes."""
    out = {"get": answer(client.get(PAGE, follow_redirects=False))}
    services.update_settings(user_id, {"time_zone": "UTC"}, "web")
    shown = post(client, {"action": "preview", "source": "generic", "weight_unit": "kg", "distance_unit": "km"},
                 {"csv": ("rows.csv", GENERIC.encode(), "text/csv")})
    out["generic_preview"] = answer(shown)
    token = re.search(r'name="token" value="([^"]+)"', shown.text)
    out["generic_confirm"] = answer(post(client, {"action": "confirm", "token": token.group(1) if token else ""}))
    out["stored_after_confirm"] = stored()
    hevy = post(client, {"action": "preview", "source": "hevy"}, {"csv": ("workouts.csv", HEVY.encode(), "text/csv")})
    out["hevy_preview"] = answer(hevy)
    token = re.search(r'name="token" value="([^"]+)"', hevy.text)
    out["hevy_cancel"] = answer(post(client, {"action": "cancel", "token": token.group(1) if token else ""}))
    out["get_again"] = answer(client.get(PAGE, follow_redirects=False))
    out["stored_at_end"] = stored()
    return out
