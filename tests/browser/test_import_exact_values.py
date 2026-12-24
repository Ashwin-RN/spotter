"""What the import page sends and stores, to the exact value, for 4 shapes of file whose older probes pass when the page
sends nothing at all (test_stage9_review_probes.py: PA19, PA12, PN1 and PN2 leave early on a refusal, or say only which
value is wrong). Each file here is readable, so a refusal is a fault, but
for a duration with no unit, where the page must ask and then take the answer. The files are made up."""

import pytest

from .test_import_page import pick
from .test_stage9_review_probes import KM, bodies, go, publish, said, unit
from .test_stage9_round_trip import cardio_rows


def sent(page, kind: str) -> list[dict]:
    """Preview pressed: the rows of one kind the page sent, with the send they went in."""
    assert go(page) is not None, f"nothing was sent: {said(page)!r}"
    body = bodies(page)[-1]
    return [{**r, "_send": body} for r in body["rows"] if r["kind"] == kind]


def test_each_weigh_in_goes_in_the_unit_of_its_own_row(page, served):
    pick(page, "w.csv", b"date,weight,unit\n2026-01-01,80,kg\n2026-01-02,176,lb\n")
    page.page.select_option("#field-0-2", "unit")
    page.page.select_option("#unit-weight_unit", "kg")
    rows = {r["date"]: (r["weight"], unit(r["_send"], r, "weight_unit")) for r in sent(page, "bodyweight")}
    assert rows == {"2026-01-01": ("80", "kg"), "2026-01-02": ("176", "lb")}


def test_120_seconds_written_with_a_plus_are_stored_as_2_minutes(page, served):
    pick(page, "runs.csv", b"Date,Activity,Duration (s)\n2026-01-02,Outdoor Run,+120\n")
    assert len(sent(page, "cardio_entry")) == 1
    publish(page)
    assert [float(r["minutes"]) for r in cardio_rows(served.user_id)] == [2.0]


def test_the_duration_is_sent_and_the_time_of_day_beside_it_is_not(page, served):
    pick(page, "runs.csv", b"Date,Time,Activity,Distance (km),Duration\n2026-12-10,07:30,Outdoor Run,5.0,30\n"
                           b"2026-12-11,08:15,Outdoor Run,6.0,35\n")
    assert go(page) is None and "Duration: the page cannot tell" in said(page)  # no unit on the column: it asks
    page.page.select_option("#field-0-4", "minutes")
    runs = sent(page, "cardio_entry")
    assert [(r["date"], float(r["minutes"]), float(r["distance"])) for r in runs] == [
        ("2026-12-10", 30.0, 5.0), ("2026-12-11", 35.0, 6.0)]


@pytest.mark.parametrize("data, maps, km, kmh", [
    (b"Date,Activity,Duration (s),Speed (km/h),Distance (m)\n2026-12-10,Outdoor Run,1800,10,5000\n",
     {3: "speed", 4: "distance"}, 5.0, 10.0),
    (b"Date,Activity,Duration (s),Speed (mph),Distance (km)\n2026-12-10,Outdoor Run,1800,6,4.828\n",
     {3: "speed", 4: "distance"}, 4.828, 6 * 1.609344),
    (b"Date,Activity,Duration (s),Speed (km/h),Distance (m)\n2026-12-10,Outdoor Walk,1800,,250\n",
     {3: "speed", 4: "distance"}, 0.25, None),
], ids=["metres beside km/h", "km beside mph", "metres beside an empty speed"])
def test_a_distance_and_a_speed_each_go_in_their_own_unit(page, served, data, maps, km, kmh):
    pick(page, "cardio.csv", data)
    for col, field in maps.items():
        page.page.select_option(f"#field-0-{col}", field)
    [row] = sent(page, "cardio_entry")
    assert float(row["distance"]) * KM[unit(row["_send"], row, "distance_unit")] == pytest.approx(km, abs=1e-6)
    if kmh is None:
        assert not row.get("speed")
    else:
        own = (row.get("units") or {}).get("speed_unit") or unit(row["_send"], row, "distance_unit")
        assert float(row["speed"]) * KM[own] == pytest.approx(kmh, abs=1e-6)
