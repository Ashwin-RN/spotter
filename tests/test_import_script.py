"""The import page's own script (app/static/import.js) run on made-up files in node, with no browser: what it reads, what
it says and what it sends, and, for the numbers, what Spotter then keeps. The names are the page's own, read from the
page; a send goes through the page's post. No network; the clock is frozen at the neighbours' NOW."""

import html
import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest
from sqlalchemy import select

from app import db, fitness_store, measure_store, weight_store
from app.services import import_file, import_parts
from tests.test_import_parts_page import PAGE, batch_of, post, text_of
from tests.test_rebirth_memory import NOW, ok, person, site, switched  # noqa: F401 - fixtures
from tests.test_web import only_user, seam, sign_in, web_client  # noqa: F401 - fixtures

NODE = shutil.which("node")
pytestmark = pytest.mark.skipif(NODE is None, reason="node is not on this machine: the page's script cannot be run")
ROOT = Path(__file__).resolve().parent.parent
LIFTS = "Date,Exercise,Weight (kg),Reps\n"
NOT_KNOWN = "A measure in a unit Spotter does not take for it"


@pytest.fixture
def page(site, tmp_path):
    return Page(site[0], site[2], tmp_path)


class Page:
    def __init__(self, client, uid, folder):
        self.client, self.uid, self.folder = client, uid, folder
        found = re.search(r'<script type="application/json" id="import-names">(.*?)</script>', client.get(PAGE).text, re.S)
        self.names = folder / "names.json"
        self.names.write_text(html.unescape(found.group(1)), encoding="utf-8")

    def read(self, text, *chosen, name="log.csv"):
        """One file as the page reads it: {said, controls, problem, sent, missing}. chosen: (a control's id, its value)."""
        cases, out = self.folder / "cases.json", self.folder / "out.json"
        cases.write_text(json.dumps([{"id": 1, "name": name, "text": text, "set": chosen}]), encoding="utf-8")
        done = subprocess.run([NODE, str(ROOT / "tests/import_script/drive.js"), str(ROOT / "app/static/import.js"),
                               str(self.names), str(cases), str(out)], capture_output=True, text=True, timeout=60)
        assert done.returncode == 0, done.stderr[-2000:]
        [answer] = json.loads(out.read_text(encoding="utf-8"))
        assert not answer["missing"], answer["missing"]
        return answer

    def send(self, text, *chosen) -> dict:
        """The file read, sent and staged as the page sends it: {body, view, batch}."""
        answer = self.read(text, *chosen)
        assert answer["sent"], (answer["problem"], answer["controls"])
        batch = batch_of(post(self.client, action="stage", rows=json.dumps(answer["sent"])))
        import_parts.run_until_idle()
        return {"body": answer["sent"], "batch": batch, "view": import_file.view(self.uid, batch)}

    def keep(self, text, *chosen) -> dict:
        """send, then the person's yes."""
        out = self.send(text, *chosen)
        r = post(self.client, action="confirm", batch=str(out["batch"]), version=out["view"]["version"])
        assert r.status_code == 303, r.text[-500:]
        import_parts.run_until_idle()
        return out

    def kept(self, model, *names) -> list:
        with db.new_session() as s:
            return [tuple(getattr(x, n) for n in names) for x in s.scalars(select(model).where(
                model.user_id == self.uid, model.deleted_at.is_(None)).order_by(model.date, model.id))]

    def measured(self) -> list:
        return self.kept(measure_store.Event, "kind", "value")

    def sessions(self) -> list:
        """[(notes, [(exercise id's weight, reps), ...]), ...]"""
        with db.new_session() as s:
            return [(x.notes, [(y.weight_kg, y.reps) for y in x.sets]) for x in s.scalars(
                select(fitness_store.ActivitySession).where(fitness_store.ActivitySession.user_id == self.uid)
                .order_by(fitness_store.ActivitySession.date, fitness_store.ActivitySession.id))]


def left(body) -> dict:
    return {x["reason"]: x["rows"] for x in body["left_out"]}


def body_file(*fields):
    return ("kind-0", "body"), *((f"field-0-{k}", name) for k, name in enumerate(fields, 1))


# ---------------------------------------------------------------- a unit named beside a number, wherever it is named

@pytest.mark.parametrize("text, fields", [
    ("Date,Water,Unit\n2026-12-14,2.5,L\n2026-12-15,500,ml\n2026-12-16,3,cups\n", ("water_ml", "unit")),
    ("Date,Metric,Amount,Unit\n2026-12-14,Water,2.5,litres\n2026-12-15,Water,500,ml\n2026-12-16,Water,3,cups\n",
     ("metric", "amount", "unit")),
], ids=["a unit column", "a measure a row"])
def test_litres_become_ml_and_a_unit_spotter_does_not_know_leaves_the_row_out(page, text, fields):
    out = page.keep(text, *body_file(*fields))
    assert page.measured() == [("water_ml", 2500), ("water_ml", 500)]
    assert left(out["body"]) == {NOT_KNOWN: 1}


@pytest.mark.parametrize("head, cell, kind, kept", [
    ("Water (l)", "2.5", "water_ml", 2500), ("Water", "2.5 L", "water_ml", 2500), ("Water", "750", "water_ml", 750),
    ("Sleep (min)", "450", "sleep_hours", 7.5), ("Sleep", "450 min", "sleep_hours", 7.5),
    ("Sleep", "7h 30m", "sleep_hours", 7.5), ("Sleep", "7.5", "sleep_hours", 7.5),
    ("Waist (mm)", "840", "waist", 84), ("Waist", "84 cm", "waist", 84),
])
def test_a_unit_in_the_columns_name_or_in_the_cell_is_read_the_same_way(page, head, cell, kind, kept):
    chosen = list(body_file(kind))
    page.keep(f"Date,{head}\n2026-12-14,{cell}\n", *chosen)
    assert page.measured() == [(kind, kept)]


def test_a_weight_in_each_rows_own_unit_and_stones_with_pounds_are_read(page):
    page.keep("Date,Weight,Unit\n2026-12-14,80,kg\n2026-12-15,176,lb\n")
    assert [round(kg, 3) for kg, in page.kept(weight_store.Weight, "kg")] == [80, 79.832]
    sent = page.read("Date,Weight\n2026-12-10,12 st 4 lb\n2026-12-11,12st 4\n")["sent"]
    assert [r["weight"] for r in sent["rows"]] == ["12 st 4 lb", "12st 4"] and left(sent) == {}


def test_a_duration_in_hours_is_kept_in_minutes_and_metres_as_km(page):
    page.keep("Date,Activity,Distance,Distance Unit,Duration (h)\n2026-12-14,Outdoor Run,5000,m,0.5\n"
              "2026-12-15,Outdoor Run,3,mi,0.5\n")
    kept = page.kept(fitness_store.ActivityCardio, "minutes", "distance_km")
    assert [(m, round(km, 2)) for m, km in kept] == [(30, 5), (30, 4.83)]


def test_energy_in_kilojoules_is_never_kept_as_calories(page):
    answer = page.read("Date,Meal,Food,Energy (kJ)\n2026-12-14,Lunch,Rice,1255\n")
    assert "1255" not in json.dumps(answer["sent"] or {}) and "kilojoules" in " ".join(answer["said"])


# ---------------------------------------------------------------- each number carries its own unit

@pytest.mark.parametrize("head, row", [
    ("Distance (m),Speed (mph)", "5000,6.214"), ("Distance (km),Speed (mph)", "5,6.214"),
    ("Distance (mi),Speed (km/h)", "3.107,10"), ("Distance (km),Speed (m/s)", "5,2.7778"),
    ("Distance (mi),Speed (mph)", "3.107,6.214"),
])
def test_a_distance_and_a_speed_in_two_units_are_each_kept_right(page, head, row):
    out = page.keep(f"Date,Activity,Minutes,{head}\n2026-12-14,Outdoor Run,30,{row}\n")
    [(km, speed)] = page.kept(fitness_store.ActivityCardio, "distance_km", "speed_kmh")
    assert (round(km, 1), round(speed, 1)) == (5, 10), out["body"]["rows"]


# ---------------------------------------------------------------- what makes one workout

WORKOUT = ["Back Squat,100,5", "Bench Press,60,8", "Pull-Up,0,6"]


@pytest.mark.parametrize("text, chosen", [
    (LIFTS + "".join(f"2026-12-01 18:0{k},{x}\n" for k, x in enumerate(WORKOUT)), ()),
    ("Date,Time,Exercise,Weight (kg),Reps\n" + "".join(f"2026-12-01,18:0{k},{x}\n" for k, x in enumerate(WORKOUT)),
     (("field-0-1", "time"),)),
    (LIFTS + "".join(f"2026-12-01T18:0{k}:00Z,{x}\n" for k, x in enumerate(WORKOUT)), ()),
    (LIFTS + "".join(f"2026-12-01,{x}\n" for x in WORKOUT), ()),
], ids=["in the date's cell", "in a column of its own", "as moments", "no time"])
def test_the_sets_of_one_workout_go_together_wherever_their_time_is(page, text, chosen):
    page.keep(text, *chosen)
    assert page.sessions() == [("", [(100, 5), (60, 8), (0, 6)])]


def test_with_no_name_a_long_gap_starts_another_workout_and_the_preview_says_the_rule(page):
    out = page.send(LIFTS + "2026-12-01 07:00,Back Squat,100,5\n2026-12-01 07:20,Back Squat,100,5\n"
                            "2026-12-01 18:00,Bench Press,60,8\n")
    assert [len(r["sets"]) for r in out["body"]["rows"]] == [1, 1]
    assert any("3 hours" in line for line in out["view"]["read_as"])
    shown = text_of(page.client.get(f"{PAGE}?batch={out['batch']}").text)
    assert "a gap of more than 3 hours starts another" in shown


def test_two_workouts_of_different_names_on_one_day_stay_two_however_close(page):
    out = page.send("Date,Workout,Exercise,Weight (kg),Reps\n2026-12-01 18:00,Push,Bench Press,60,8\n"
                    "2026-12-01 18:05,Push,Bench Press,60,8\n2026-12-01 18:06,Pull,Pull-Up,0,6\n")
    assert [sum(x.get("times", 1) for x in r["sets"]) for r in out["body"]["rows"]] == [2, 1]


# ---------------------------------------------------------------- the decimal mark, from every row

def test_a_decimal_comma_past_row_5000_is_read_as_the_column_is_written(page):
    rows = "".join(f"2026-12-01,{80 + k % 3}\n" for k in range(5200))
    sent = page.read("Date,Weight (kg)\n" + rows + '2026-12-02,"82,5"\n')["sent"]
    assert sent["rows"][-1]["weight"] == "82.5" and left(sent) == {}


def test_a_column_that_could_be_read_two_ways_asks(page):
    text = 'Date,Activity,Minutes,Distance (km)\n2026-12-01,Outdoor Cycling,60,"1,250"\n'
    answer = page.read(text)
    assert answer["sent"] is None and '1,250' in " ".join(answer["said"]) + answer["problem"]


# ---------------------------------------------------------------- long workouts, and sets that repeat

def test_a_workout_of_more_than_60_sets_goes_in_as_several_sessions(page):
    out = page.keep(LIFTS + "2026-12-01,Back Squat,100,5\n" * 130)
    assert [len(sets) for _, sets in page.sessions()] == [60, 60, 10]
    assert any("60" in line for line in out["view"]["read_as"])
    again = page.send(LIFTS + "2026-12-01,Back Squat,100,5\n" * 130)["view"]
    assert {g["key"]: g["rows"] for g in again["groups"] if g["rows"]} == {"duplicate": 130}


def test_sets_of_a_time_and_a_distance_keep_all_of_both(page):
    out = page.keep("Date,Exercise,Weight (kg),Reps,Sets,Minutes,Distance (m)\n2026-12-01,Rowing Machine,,,3,5,1000\n"
                    "2026-12-01,Back Squat,100,5,1,,\n")
    [(minutes, km)] = page.kept(fitness_store.ActivityCardio, "minutes", "distance_km")
    assert (minutes, km) == (15, 3)
    assert any("times the sets" in line or "sets" in line for line in out["view"]["read_as"])


# ---------------------------------------------------------------- other languages, one table

@pytest.mark.parametrize("text, days", [
    ("Datum;Gewicht (kg)\n1. Dez. 2026;80\n5. März 2026;81\n", ["2026-12-01", "2026-03-05"]),
    ("Fecha;Peso (kg)\n3 de dic de 2026;80\n1 de septiembre de 2026;81\n", ["2026-12-03", "2026-09-01"]),
    ("Date;Poids (kg)\n1er juin 2026;80\n3 août 2026;81\n", ["2026-06-01", "2026-08-03"]),
    ("Data;Peso (kg)\n1 de dezembro de 2026;80\n2 fev 2026;81\n", ["2026-12-01", "2026-02-02"]),
    ("Data;Peso (kg)\n1 dicembre 2026;80\n2 gen 2026;81\n", ["2026-12-01", "2026-01-02"]),
    ("Datum;Gewicht (kg)\n1 maart 2026;80\n2 mei 2026;81\n", ["2026-03-01", "2026-05-02"]),
], ids=["German", "Spanish", "French", "Portuguese", "Italian", "Dutch"])
def test_months_and_columns_read_in_each_language_once_the_person_ticks(page, text, days):
    unticked = page.read(text)
    assert unticked["sent"] is None and "another language" in unticked["problem"]
    sent = page.read(text, ("words-0", True))["sent"]
    assert [r["date"] for r in sent["rows"]] == days and [r["weight"] for r in sent["rows"]] == ["80", "81"]


@pytest.mark.parametrize("head", ["Datum,Oefening,Gewicht,Herhalingen", "Datum,Übung,Gewicht,Wiederholungen",
                                  "Fecha,Ejercicio,Peso,Repeticiones", "Data,Esercizio,Peso,Ripetizioni",
                                  "Data,Cwiczenie,Weight,Powtorzenia", "Data,Exercício,Peso,Repetições",
                                  "Date,Exercice,Poids,Répétitions"])
def test_a_file_with_an_exercise_column_is_never_guessed_as_weigh_ins(page, head):
    answer = page.read(f"{head}\n2026-12-01,Back Squat,100,5\n2026-12-01,Bench Press,60,5\n")
    assert answer["controls"]["kind-0"] == "lift" and answer["controls"]["field-0-1"] == "exercise"


# ---------------------------------------------------------------- what leaves the device, and a second's fraction

def test_the_page_says_that_a_left_out_columns_name_is_sent_and_none_of_its_values_is(page):
    answer = page.read("Date,Weight (kg),Diary\n2026-12-14,80,private words\n", ("field-0-2", "skip"))
    sent = json.dumps(answer["sent"])
    assert "Diary" in sent and "private words" not in sent
    said = " ".join(answer["said"])
    assert "Columns left out never leave this device" not in said and "only its name is sent" in said


def test_a_fraction_of_a_second_is_kept_so_two_readings_stay_in_order(page):
    page.keep("Date,Weight (kg)\n2026-12-14T08:00:00.900Z,80\n2026-12-14T08:00:00.1Z,79\n2026-12-14T08:00:01Z,81\n")
    kept = page.kept(weight_store.Weight, "occurred_at", "kg")
    assert sorted((at.isoformat()[17:], kg) for at, kg in kept) == [
        ("00.100000+00:00", 79), ("00.900000+00:00", 80), ("01+00:00", 81)]


@pytest.mark.parametrize("units, sent", [(("l", "st"), "12 st 4 lb"), (("l",), "12 st 4 lb"), (("st",), "12 st 4 lb"),
                                         (("l", "kg"), None), (("kg",), None)])
def test_stones_and_pounds_are_read_whichever_unit_column_names_the_weights(page, units, sent):
    heads = {"l": "Water unit"}
    out = page.read("Date,Stones,Pounds,Water," + ",".join(heads.get(u, "Weight unit") for u in units)
                    + "\n2026-12-14,12,4,2," + ",".join(units) + "\n",
                    *body_file("weight", "weight_lb", "water_ml", *["unit"] * len(units)))["sent"]
    assert [r["weight"] for r in (out or {"rows": []})["rows"] if r["kind"] == "bodyweight"] == ([sent] if sent else []), out
