"""Time frames on Progress' Body weight chart and a lift's chart (contract time-frames.md).

Every test runs on the pinned clock, Tuesday 10 November 2026, never the real date. The page with no frame picked is
the page as it was before frames: the same reads, called the same way, the same chart and words; only the control is
new. Each other frame draws the entries whose effective date falls in its days, ending today.
"""

import json
import re
import xml.etree.ElementTree as ET
from datetime import date, timedelta

import pytest
from sqlalchemy import select

from app import charts, db, drawn, formatting, links, services, web
from app.models import Exercise
from tests.live import Bodyweight, LiftSession, LiftSet, weigh_in
from app.services import body, lifts
from app.services import progress as progress_data
from evals.four_weeks import four_weeks

from .signed_in import facts, lift, main, panel, panels, row, rows, text, weight_line
from .test_charts import SVG, parsed
from .test_css import CSS_PATH, Sheet
from .test_head_writes import every_row
from .test_pages_text import entered_notes, entered_text, names_of, page_findings, step_4_findings
from .test_units_pages import KG_OR_KM, set_units, svg_text, visible
from .test_web import (  # noqa: F401 - fixtures
    FIXED_NOW, NB, client, glued, lift_main, only_user, pinned, seam, shape, sign_in, today_of, web_client,
)

TODAY = date(2026, 11, 10)  # FIXED_NOW's day, the person's own on the default zone
DAYS = {"1w": 7, "1m": 28, "3m": 91, "1y": 365, "all": None}
LABELS = ["1W", "1M", "3M", "1Y", "All"]
WORDS = {"1w": "the last 7 days", "1m": "the last 28 days", "3m": "the last 13 weeks", "1y": "the last year"}
# Days back from today: each frame's first day and the day before it, so a frame a day long or short shows.
EDGES = (0, 6, 7, 27, 28, 90, 91, 364, 365, 700)  # logging takes 2 years
JUNK = "zqxframe"  # a value no page knows, unlike any word a page says
# EDGES' weigh-ins are 80.9 kg 700 days back down to 80 kg today, 0.1 kg a step. By the week, over 1Y and All, each week's plain
# average by hand, from its Monday: (the weigh-ins in it, kg, as a kg page says it, as a lb page does). Over 1Y the first week
# begins on Tuesday 11 Nov 2025, with 80.7 kg alone.
WEEKS = {"9 Dec 2024": (1, 80.9, "80.9 kg", "178.4 lb"), "10 Nov 2025": (2, 80.75, "80.8 kg", "178 lb"),
         "10 Aug": (2, 80.55, "80.6 kg", "177.6 lb"), "12 Oct": (2, 80.35, "80.4 kg", "177.1 lb"),
         "2 Nov": (2, 80.15, "80.2 kg", "176.7 lb"), "9 Nov": (1, 80.0, "80 kg", "176.4 lb")}
WEEKLY = {"all": WEEKS, "1y": {"10 Nov 2025": (1, 80.7, "80.7 kg", "177.9 lb"),
                               **{on: WEEKS[on] for on in list(WEEKS)[2:]}}}
FIRST = {"1w": "4 Nov", "1m": "14 Oct", "3m": "12 Aug", "1y": "11 Nov", "all": "10 Dec 2024"}
WENT = {"1w": "0.1", "1m": "0.3", "3m": "0.5", "1y": "0.7", "all": "0.9"}  # kg from the first weigh-in of each to today's 80
# EDGES' Back Squat sessions (100 kg x 5 today up 2.5 kg a step), each Epley estimated max as the page shows it.
SQUAT_DOTS = ["10 Dec 2024: 142.9 kg", "10 Nov 2025: 140 kg", "11 Nov: 137.1 kg", "11 Aug: 134.2 kg", "12 Aug: 131.3 kg",
              "13 Oct: 128.3 kg", "14 Oct: 125.4 kg", "3 Nov: 122.5 kg", "4 Nov: 119.6 kg", "10 Nov: 116.7 kg"]


def ago(n: int) -> date:
    return TODAY - timedelta(days=n)


def in_frame(n: int, key: str) -> bool:
    """Whether an entry n days back falls in the frame: its first day is days - 1 before today."""
    return DAYS[key] is None or n <= DAYS[key] - 1


def weigh(uid: int, n: int, kg) -> None:
    assert "error" not in services.log_bodyweight(uid, {"kg": str(kg), "date": ago(n).isoformat()}, "claude")


def squat(uid: int, n: int, kg) -> None:
    result = services.log_lifts(uid, {"date": ago(n).isoformat(),
                                      "sets": [{"exercise": "Back Squat", "weight_kg": kg, "reps": 5}]}, "claude")
    assert "error" not in result, result


@pytest.fixture
def person(client, pinned):
    """A signed-in person on the fixed day, with nothing logged."""
    sign_in(client)
    assert today_of(only_user()) == TODAY
    return only_user().id


@pytest.fixture
def edges(person):
    """A weigh-in and a Back Squat session on each of EDGES' days, each weight its own."""
    for i, n in enumerate(EDGES):
        weigh(person, n, 80 + i / 10)
        squat(person, n, 100 + i * 2.5)
    return person


def svg_of(page: str, element_id: str) -> str | None:
    found = re.search(rf'<svg[^>]*\bid="{element_id}".*?</svg>', page, re.S)
    return found.group(0) if found else None


def weight_panel(page: str):
    held = panel(page, "Body weight")
    assert held is not None, panels(page)
    return held


def weighed(page: str) -> list[str]:
    """Each weigh-in's dot on Progress' body weight line, in drawn order: "10 Nov: 80 kg"."""
    return weight_line(weight_panel(page))["dots"]


def weigh_ins(page: str) -> tuple[str, dict[str, str]]:
    """The Weigh-ins row: its count, and once open its facts, each figure under its name and day."""
    held = weight_panel(page)
    return rows(held)["Weigh-ins"], facts(row(held, "Weigh-ins"))


def large_figure(page: str) -> str:
    """The figure printed large on the body weight panel."""
    [big] = weight_panel(page).find_all("p", "big")
    return text(big)


def under_the_figure(page: str) -> list[str]:
    """The panel's notes outside its rows: the change over the days drawn, or why there is no drawing."""
    [read] = [d for d in weight_panel(page).find_all("div") if "data-read" in d.attrs]
    return [text(n) for n in read.iter() if "note" in n.classes and "ends" not in n.classes]


def week_dots(key: str, units: int = 2) -> list[str]:
    """The dots of 1Y and of All, by hand (WEEKS). units: 2 for a kg page, 3 for a lb one."""
    return [f"Week of {on}: {held[units]}{f', average of {held[0]}' if held[0] > 1 else ''}" for on, held in WEEKLY[key].items()]


def plain(said: str) -> str:
    return said.replace(NB, " ")


def undrawn(page: str) -> bool:
    return not weight_panel(page).find_all("svg") and not weight_panel(page).find_all("div", "trail")


def figure(value, quantity: str, units=None) -> str:
    return formatting.show(value, quantity, page=True, units=units).replace(NB, " ")


def dots(page: str, element_id: str) -> list[str]:
    """Each dot's title in a lift's chart, in drawn order: "Tue 10 Nov: 80 kg"."""
    root = ET.fromstring(svg_of(page, element_id))
    return [c.find(f"{SVG}title").text for c in root.iter(f"{SVG}circle")]


def nav_links(node) -> list[tuple]:
    [nav] = node.find_all("nav", "segments")
    assert nav.attrs == {"class": "segments", "aria-label": "Time frame"}
    return [(a.tag, a.attrs, a.text()) for a in nav.elements()]


def weight_links(current: str) -> list[tuple]:
    out = []
    for key, label in zip(DAYS, LABELS):
        href = "/progress#body-weight" if key == "1m" else f"/progress?weight={key}#body-weight"
        out.append(("a", {"href": href, **({"aria-current": "true"} if key == current else {})}, label))
    return out


def lift_links(slug: str, current: str) -> list[tuple]:
    out = []
    for key, label in zip(DAYS, LABELS):
        href = f"/progress/{slug}#max-title" if key == "all" else f"/progress/{slug}?range={key}#max-title"
        out.append(("a", {"href": href, **({"aria-current": "true"} if key == current else {})}, label))
    return out


def chart_card(page: str):
    [card] = [c for c in lift_main(page).elements() if c.is_(cls="chart-card")]
    return card


def lift_dots(page: str) -> list[str]:
    """Each session's dot on a lift's line, in drawn order: "10 Nov: 116.7 kg"."""
    [trail] = main(page).find_all("div", "trail")
    return [text(c.find_all("title")[0]) for c in trail.find_all("circle") if c.find_all("title")]


def lift_top(page: str) -> dict:
    """What a lift's page says over its rows, without its links, whose current one differs by frame."""
    held = lift(page)
    return {k: held[k] for k in ("name", "figure", "beside", "notes", "ends", "reads", "says")}


def spied(monkeypatch) -> dict:
    """_trend and bodyweight_frame, their calls kept."""
    seen = {"trend": [], "frame": []}
    real_trend, real_frame = web._trend, progress_data.bodyweight_frame

    def trend(*args, **kwargs):
        seen["trend"].append((args, kwargs))
        return real_trend(*args, **kwargs)

    def frame(*args, **kwargs):
        seen["frame"].append((args, kwargs))
        return real_frame(*args, **kwargs)
    monkeypatch.setattr(web, "_trend", trend)
    monkeypatch.setattr(web.progress_data, "bodyweight_frame", frame)
    return seen


# ---------------------------------------------------------------- the opening page

def test_the_opening_progress_page_draws_the_last_28_days(client, edges, monkeypatch):
    """No parameter, and 1M named: _trend read once as (user_id, today), the frame's read never, and the drawing the one
    of bodyweight_view, the 28 days. 4 days of weigh-ins are 4 dots on a line. Every figure of the panel is a weigh-in."""
    seen = spied(monkeypatch)
    page = client.get("/progress").text
    assert seen == {"trend": [((edges, TODAY), {})], "frame": []}
    want = drawn.weight(progress_data.bodyweight_view(edges, TODAY)["bodyweight"], "body-weight-line", today=TODAY, height=124)
    assert page.count(str(want)) == 1
    line = weight_line(weight_panel(page))
    assert line["dots"] == ["14 Oct: 80.3 kg", "3 Nov: 80.2 kg", "4 Nov: 80.1 kg", "10 Nov: 80 kg"]
    assert line["lined"] is True
    assert line["name"].replace(NB, " ") == ("Body weight. From 80.3 kg on 14 Oct to 80 kg on 10 Nov. "
                            "4 weigh-ins from 14 Oct to 10 Nov. Latest 80 kg on 10 Nov.")
    count, said = weigh_ins(page)
    assert count == "4"
    assert said == {"Latest": "80 kg on 10 Nov", "Highest": "80.3 kg on 14 Oct", "Lowest": "80 kg on 10 Nov"}
    assert large_figure(page) == "80 kg" and under_the_figure(page) == ["Down 0.3 kg since 14 Oct"]
    assert nav_links(weight_panel(page)) == weight_links("1m")
    seen["trend"].clear()
    named = client.get("/progress?weight=1m").text
    assert seen == {"trend": [((edges, TODAY), {})], "frame": []}
    assert text(weight_panel(named)) == text(weight_panel(page)) and page.count(str(want)) == named.count(str(want)) == 1


def test_the_opening_lift_page_draws_the_chart_it_drew_before(client, edges, monkeypatch):
    """No parameter, and All named: lift_chart over every session, called as before (no since), and the drawing made of it."""
    person = edges
    calls, real = [], progress_data.lift_chart

    def counted(*args, **kwargs):
        calls.append(kwargs)
        return real(*args, **kwargs)
    monkeypatch.setattr(web.progress_data, "lift_chart", counted)
    page = client.get("/progress/back-squat").text
    assert calls == [{}]
    read = services.get_progress(person, "Back Squat", for_page=True)["lift"]
    want = web.signed_in_web.lift_line(real(web._lift_points(read), read["goals"], "Back Squat"), TODAY)
    assert page.count(str(want["svg"])) == 1
    assert lift_dots(page) == SQUAT_DOTS
    held = lift(page)
    assert held["says"] == ("Back Squat, estimated max. From 142.9 kg on 10 Dec 2024 to 116.7 kg on 10 Nov. 10 sessions.")
    assert held["figure"] == "125.4 kg"  # the best of the last 28 days
    assert nav_links(lift_main(page)) == lift_links("back-squat", "all")
    assert lift_top(client.get("/progress/back-squat?range=all").text) == lift_top(page)


# ---------------------------------------------------------------- each frame on Progress

@pytest.mark.parametrize("key", list(DAYS))
def test_each_frame_draws_the_weigh_ins_of_its_days(client, edges, monkeypatch, key):
    """The five links, the one current; the drawn weigh-ins those whose effective date is in the frame, each frame
    ending today, a dot a day up to 3M and a dot a week over 1Y and All; the frame's read is bodyweight_frame with the
    frame's days, and _trend is read only for 1M."""
    seen = spied(monkeypatch)
    r = client.get("/progress" if key == "1m" else f"/progress?weight={key}")
    assert r.status_code == 200
    page = r.text
    card = weight_panel(page)
    assert nav_links(card) == weight_links(key)
    assert glued(card) == []
    want = week_dots(key) if key in WEEKLY else [
        f"{formatting.on_day(ago(n), TODAY)}: {formatting.show(80 + i / 10, 'weigh_in')}"
        for i, n in reversed(list(enumerate(EDGES))) if in_frame(n, key)]
    line = weight_line(card)
    assert [plain(dot) for dot in line["dots"]] == [plain(dot) for dot in want]
    assert [day for _, _, day, *_ in line["reads"]] == [w.split(":")[0] for w in want]
    assert line["lined"] is True and len(want) >= 2
    if key == "1m":
        assert seen == {"trend": [((edges, TODAY), {})], "frame": []}
    else:
        assert seen == {"trend": [], "frame": [((edges, TODAY, DAYS[key]), {})]}


def test_every_frames_points_are_the_weigh_ins_themselves_or_a_weeks_plain_average(edges):
    """Up to 3M a point is a day's weigh-in as it was logged, over 1Y and All the average of its week's (WEEKS, by hand), and
    nothing is smoothed. The first and the latest of each frame are weigh-ins, and the line breaks off where the record does,
    after 335, 273 and 62 days of nothing, on every frame alike."""
    for key in DAYS:
        chart, logged = progress_data.bodyweight_frame(edges, TODAY, DAYS[key])["bodyweight"], [
            {"date": ago(n).isoformat(), "kg": 80 + i / 10} for i, n in reversed(list(enumerate(EDGES))) if in_frame(n, key)]
        assert (chart["first"], chart["latest"], chart["weigh_ins"]) == (logged[0], logged[-1], len(logged)), key
        assert chart["breaks"] == [ago(n).isoformat() for n in (700, 364, 90)], key
        if key not in WEEKLY:
            assert (chart["by"], chart["points"]) == ("day", logged), key
            continue
        assert chart["by"] == "week" and [(p.get("weigh_ins", 1), round(p["kg"], 6)) for p in chart["points"]] == [
            held[:2] for held in WEEKLY[key].values()], key
        # A week is named by its first day in the frame: its Monday, or the day the frame begins.
        assert [p["date"] for p in chart["points"]][:3] == {
            "all": ["2024-12-10", "2025-11-10", "2026-08-10"], "1y": ["2025-11-11", "2026-08-10", "2026-10-12"]}[key]
        assert not [p for p in chart["points"] if "smoothed" in p]
    # get_trends works its series out apart from the chart: the 28 days agree with it.
    assert services.get_trends(edges)["bodyweight"]["series"] == [
        {"date": ago(n).isoformat(), "kg": 80 + EDGES.index(n) / 10} for n in (27, 7, 6, 0)]


def test_the_new_reads_chart_for_28_days_is_bodyweight_views(edges):
    assert progress_data.bodyweight_frame(edges, TODAY, 28)["bodyweight"] == \
        progress_data.bodyweight_view(edges, TODAY)["bodyweight"]
    assert progress_data.bodyweight_frame(987654, TODAY, 7) == {"bodyweight": None, "weigh_ins": 0, "weight": None}


@pytest.mark.parametrize("key", ["1w", "3m", "1y", "all"])
def test_high_latest_and_low_follow_the_frame(client, edges, key):
    """The latest, the highest and the lowest are the frame's own read, each as entered with its date, and no weekly rate is
    beside them. The figure printed large is the latest weigh-in, and the words beside it and at the line's start go by the
    frame's first weigh-in, over 1Y and All too, where the dots are averages. The count is the frame's."""
    framed = progress_data.bodyweight_frame(edges, TODAY, DAYS[key])
    assert framed["weigh_ins"] == sum(1 for n in EDGES if in_frame(n, key))
    w = framed["weight"]
    page = client.get(f"/progress?weight={key}").text
    count, said = weigh_ins(page)
    assert count == str(framed["weigh_ins"])
    assert said == {name: f"{figure(w[held]['kg'], 'weigh_in')} on {formatting.on_day(w[held]['date'], TODAY)}"
                    for name, held in (("Latest", "latest"), ("Highest", "high"), ("Lowest", "low"))}
    inside = [80 + i / 10 for i, n in enumerate(EDGES) if in_frame(n, key)]
    assert (w["high"]["kg"], w["low"]["kg"], w["latest"]["kg"]) == (max(inside), min(inside), 80.0)
    assert large_figure(page) == "80 kg" and under_the_figure(page) == [
        f"Down {WENT[key]} kg since {FIRST[key]}", *(["Each dot is the average of a week."] if key in WEEKLY else [])]
    [ends] = [p for p in weight_panel(page).find_all("p") if "ends" in p.classes]
    assert [text(end) for end in ends.elements()] == [f"{max(inside):g} kg on {FIRST[key]}", "Today"]


# ---------------------------------------------------------------- values the page does not know

@pytest.mark.parametrize("query", ["weight=", "weight=1Y", "weight=1M", f"weight={JUNK}", "weight=1%20y",
                                   f"weight=1y&weight={JUNK}", "Weight=1y", "range=1y"])
def test_a_value_the_page_does_not_know_is_the_default(client, edges, monkeypatch, query):
    """Missing, empty, upper case, any other word, and a junk word sent last: the 1M page, 200, _trend read as
    before, the value nowhere in the page."""
    bare = client.get("/progress").text
    seen = spied(monkeypatch)
    r = client.get(f"/progress?{query}")
    assert r.status_code == 200
    assert seen == {"trend": [((edges, TODAY), {})], "frame": []}
    assert text(weight_panel(r.text)) == text(weight_panel(bare))
    assert weight_line(r.text) == weight_line(bare) and nav_links(weight_panel(r.text)) == weight_links("1m")
    assert JUNK not in r.text and "1%20y" not in r.text and "1 y" not in r.text


def test_with_the_parameter_sent_twice_the_last_is_read(client, edges):
    page = client.get(f"/progress?weight={JUNK}&weight=1y").text
    assert nav_links(weight_panel(page)) == weight_links("1y") and JUNK not in page
    assert [plain(dot) for dot in weighed(page)] == week_dots("1y")


@pytest.mark.parametrize("query", ["range=", "range=1W", f"range={JUNK}", f"range=1w&range={JUNK}", "weight=1w"])
def test_a_lift_value_the_page_does_not_know_is_all(client, edges, query):
    bare = client.get("/progress/back-squat").text
    r = client.get(f"/progress/back-squat?{query}")
    assert r.status_code == 200 and JUNK not in r.text
    assert lift_top(r.text) == lift_top(bare)
    assert nav_links(lift_main(r.text)) == lift_links("back-squat", "all")


# ---------------------------------------------------------------- empty frames, one weigh-in, none at all

def test_an_empty_frame_with_older_weigh_ins_says_so_and_keeps_the_control(client, person):
    """The figure printed large is still the latest weigh-in, with the row saying it is from before these days."""
    weigh(person, 40, 81)
    weigh(person, 45, 80)
    for key in ("1w", "1m"):
        page = client.get("/progress" if key == "1m" else f"/progress?weight={key}").text
        assert nav_links(weight_panel(page)) == weight_links(key)
        assert undrawn(page) and under_the_figure(page) == [f"No weigh-ins in {WORDS[key]}."]
        assert large_figure(page) == "81 kg"
        assert weigh_ins(page) == ("0", {"Before these days": "81 kg"})
    for key in ("3m", "all"):  # All holds 46 days, so it goes by the day
        assert weighed(client.get(f"/progress?weight={key}").text) == ["26 Sep: 80 kg", "1 Oct: 81 kg"]


def test_one_weigh_in_in_the_frame_says_the_chart_starts_from_the_second(client, person):
    weigh(person, 40, 81)
    weigh(person, 3, 80.2)
    page = client.get("/progress?weight=1w").text
    assert undrawn(page)
    assert under_the_figure(page) == ["One weigh-in in the last 7 days. The chart starts from the second one."]
    assert weigh_ins(page) == ("1", {name: "80.2 kg on 7 Nov" for name in ("Latest", "Highest", "Lowest")})
    assert large_figure(page) == "80.2 kg"
    assert nav_links(weight_panel(page)) == weight_links("1w")
    assert len(weighed(client.get("/progress?weight=3m").text)) == 2


def test_all_with_one_weigh_in_names_no_frame(client, person):
    weigh(person, 40, 81)
    page = client.get("/progress?weight=all").text
    assert undrawn(page) and under_the_figure(page) == ["One weigh-in. The chart starts from the second one."]
    assert weigh_ins(page) == ("1", {name: "81 kg on 1 Oct" for name in ("Latest", "Highest", "Lowest")})
    assert row(weight_panel(page), "Weigh-ins").find_all("p", "note") == []


def test_all_with_every_weigh_in_gone_before_its_read_says_none_yet(client, person, monkeypatch):
    """The glance reads a weigh-in, then it is deleted before the frame's read: All has no words, so the panel says "No
    weigh-ins yet." in the drawing's place, never nothing. The control stays."""
    weigh(person, 40, 81)
    real = progress_data.bodyweight_frame

    def gone(*args, **kwargs):
        with db.session_scope() as s:
            for held in s.scalars(select(Bodyweight).where(Bodyweight.user_id == person)):
                held.deleted_at = FIXED_NOW
        return real(*args, **kwargs)
    monkeypatch.setattr(web.progress_data, "bodyweight_frame", gone)
    page = client.get("/progress?weight=all").text
    assert undrawn(page) and under_the_figure(page) == ["No weigh-ins yet."]
    assert nav_links(weight_panel(page)) == weight_links("all")
    assert large_figure(page) == "81 kg" and weigh_ins(page)[0] == "0"
    assert not [name for name in weigh_ins(page)[1] if name.startswith(("Highest", "Lowest"))]


def test_the_frames_words_key_on_the_services_count(client, person, monkeypatch):
    """Never a count the web makes: with the count stood in for, the words follow it."""
    weigh(person, 40, 81)
    real = progress_data.bodyweight_frame
    assert under_the_figure(client.get("/progress?weight=1w").text) == ["No weigh-ins in the last 7 days."]

    def counted(n):
        return lambda *a, **k: {**real(*a, **k), "weigh_ins": n}
    monkeypatch.setattr(web.progress_data, "bodyweight_frame", counted(1))
    page = client.get("/progress?weight=1w").text
    assert under_the_figure(page) == ["One weigh-in in the last 7 days. The chart starts from the second one."]
    assert weigh_ins(page)[0] == "1"
    monkeypatch.setattr(web.progress_data, "bodyweight_frame", counted(2))
    page = client.get("/progress?weight=1w").text
    assert weigh_ins(page)[0] == "2" and under_the_figure(page) == []


def test_with_no_weigh_in_at_all_no_frame_draws_a_control(client, person):
    """Body weight never logged is not drawn, on any frame: a page with nothing says how to start, and one with another
    entry draws that alone."""
    hello = "Log your weight, lifts, food or cardio. Each gets its own graph."
    for logged in (False, True):
        if logged:
            squat(person, 3, 100)
        bare = client.get("/progress").text
        assert (hello in text(main(bare))) is not logged
        assert panels(bare) == (["Lifts", "Last 28 days"] if logged else [])
        for key in DAYS:
            page = client.get(f"/progress?weight={key}").text
            assert not main(page).find_all("nav", "segments") and panel(page, "Body weight") is None
            assert text(main(page)) == text(main(bare)) and "eigh-in" not in text(main(page))


def test_a_weigh_in_dated_after_today_counts_as_todays_in_every_frame(client, person):
    """Logged today in Pacific/Kiritimati (UTC+14), then the zone moves to Pacific/Pago_Pago (UTC-11): the weigh-in
    is dated a day after the person's today, so it counts as today's in every frame, under its own date."""
    services.update_settings(person, {"time_zone": "Pacific/Kiritimati"}, "web")
    assert "error" not in services.log_bodyweight(person, {"kg": "70"}, "claude")
    services.update_settings(person, {"time_zone": "Pacific/Pago_Pago"}, "web")
    assert today_of(only_user()) == TODAY
    weigh(person, 40, 72)
    for key in ("1w", "1m"):
        page = client.get(f"/progress?weight={key}").text
        assert under_the_figure(page) == [f"One weigh-in in {WORDS[key]}. The chart starts from the second one."]
        assert weigh_ins(page) == (
            "1", {name: "70 kg on 11 Nov" for name in ("Latest", "Highest", "Lowest")})
        assert large_figure(page) == "70 kg"
    for key in ("3m", "1y", "all"):  # over 1Y a dot is a week, and today's is the week of Monday 9 November
        page = client.get(f"/progress?weight={key}").text
        assert weighed(page) == (["Week of 28 Sep: 72 kg", "Week of 9 Nov: 70 kg"] if key == "1y" else
                                 ["1 Oct: 72 kg", "11 Nov: 70 kg"])
        assert under_the_figure(page)[0] == "Down 2 kg since 1 Oct"
        assert progress_data.bodyweight_frame(person, TODAY, DAYS[key])["weigh_ins"] == 2


def test_a_lb_account_sees_every_frame_in_lb(client, edges):
    """Each figure is its own weigh-in in lb, to 0.05: 80 kg is 176.35 lb. A week's average is to 0.1 (WEEKS), and is worked
    out of the weigh-ins, never of a kg page's rounded average."""
    set_units(edges, "lb", "mi")
    in_lb = ["176.35", "176.6", "176.8", "177.05", "177.25", "177.45", "177.7", "177.9", "178.15", "178.35"]  # by EDGES, by hand
    went = {"1w": "0.25", "1m": "0.7", "3m": "1.1", "1y": "1.55", "all": "2"}  # between the two figures as printed
    entered, names, notes = entered_text(edges), names_of(edges), entered_notes(edges)
    for key in DAYS:
        address = f"/progress?weight={key}"
        page = client.get(address).text
        card = weight_panel(page)
        assert not KG_OR_KM.search(visible(page)) and not KG_OR_KM.search(svg_text(page)), key
        held = [(n, said) for n, said in reversed(list(zip(EDGES, in_lb, strict=True))) if in_frame(n, key)]
        line, first = weight_line(card), FIRST[key]
        counted, latest = ((f"{len(held)} weigh-ins in {len(WEEKLY[key])} weeks, each week's averaged,", "Latest weigh-in")
                           if key in WEEKLY else (f"{len(held)} weigh-ins", "Latest"))
        assert line["name"].replace(NB, " ") == (
            f"Body weight. From {held[0][1]} lb on {first} to 176.35 lb on 10 Nov. "
            f"{counted} from {first} to 10 Nov. {latest} 176.35 lb on 10 Nov."), key
        assert [plain(dot) for dot in line["dots"]] == (
            week_dots(key, 3) if key in WEEKLY else [f"{formatting.on_day(ago(n), TODAY)}: {said} lb" for n, said in held]), key
        assert not KG_OR_KM.search(" ".join(words for read in line["reads"] for words in read[2:])), key
        assert large_figure(page) == "176.35 lb" and under_the_figure(page)[0] == f"Down {went[key]} lb since {first}", key
        assert weigh_ins(page)[1]["Highest"] == f"{held[0][1]} lb on {first}", key
        assert page_findings(address, page, entered, edges) == [], key
        assert step_4_findings(address, page, names, notes) == [], key


# ---------------------------------------------------------------- a lift

@pytest.mark.parametrize("key", list(DAYS))
def test_each_lift_frame_draws_the_sessions_of_its_days(client, edges, key):
    page = client.get("/progress/back-squat" if key == "all" else f"/progress/back-squat?range={key}").text
    held = lift(page)
    assert nav_links(lift_main(page)) == lift_links("back-squat", key)
    read = services.get_progress(edges, "Back Squat", for_page=True)["lift"]
    by_date = {p["date"]: p["estimated_max_kg"] for p in read["estimated_max_over_time"]}
    want = [(formatting.on_day(ago(n), TODAY), formatting.show(by_date[ago(n).isoformat()], "estimated_max"))
            for n in reversed(EDGES) if in_frame(n, key)]
    assert lift_dots(page) == [f"{on}: {figure}" for on, figure in want] and held["reads"] == want
    # The parts keep their order, and the figure at the top is the estimated max now, on every frame.
    if len(want) > 1:
        assert held["order"] == ["name", "figure", "line", "ends", "times", "rows"]
    assert held["figure"] == formatting.show(read["current_estimated_max_kg"], "estimated_max")


def test_a_lift_frame_with_no_session_says_so_and_keeps_the_figure_and_the_control(client, person):
    squat(person, 40, 100)
    squat(person, 45, 102.5)
    page = client.get("/progress/back-squat?range=1m").text
    held = lift(page)
    assert held["notes"] == ["No sessions in the last 28 days."] and held["reads"] == [] and not main(page).find_all("svg")
    assert held["order"] == ["name", "figure", "note", "times", "rows"]
    assert held["figure"] == lift(client.get("/progress/back-squat").text)["figure"]
    assert nav_links(lift_main(page)) == lift_links("back-squat", "1m") and glued(lift_main(page)) == []
    assert len(lift_dots(client.get("/progress/back-squat?range=3m").text)) == 2


def test_one_session_in_a_lift_frame_says_its_day_and_draws_no_line(client, person):
    squat(person, 40, 100)
    squat(person, 2, 102.5)
    page = client.get("/progress/back-squat?range=1w").text
    held = lift(page)
    assert held["notes"] == ["1 session in the last 7 days, on Sun 8 Nov. The line starts with the second."]
    assert not main(page).find_all("svg") and nav_links(lift_main(page)) == lift_links("back-squat", "1w")
    assert ("Sun 8 Nov", formatting.show(lifts_epley(102.5, 5), "estimated_max")) in [s[:2] for s in held["sessions"]]


def lifts_epley(kg: float, reps: int) -> float:
    from app import metrics  # noqa: PLC0415

    return metrics.epley(kg, reps)


def test_a_lift_with_no_chart_point_draws_no_control_on_any_frame(client, person):
    result = services.log_lifts(person, {"sets": [{"exercise": "Pull-up", "weight_kg": 0, "reps": 8}]}, "claude")
    assert "error" not in result, result
    slug = links.slug("Pull-up")
    for key in DAYS:
        page = client.get(f"/progress/{slug}?range={key}").text
        held = lift(page)
        assert not lift_main(page).find_all("nav", "segments") and held["reads"] == [], key
        assert held["notes"] == ["The line starts from a set with added weight."]


def test_a_short_frame_leaves_the_projection_out_and_keeps_the_goal_line(client, person):
    """four_weeks' Back Squat goal is 120 kg by today + 84. Its own card gives no day yet and draws no line ahead, so the
    lift page draws none on any frame. The goal line is drawn on every one with a line to lay it over."""
    assert "error" not in four_weeks(person)
    for key in DAYS:
        page = client.get(f"/progress/back-squat?range={key}").text
        if key == "1w":  # 1 session in these days: no line, so no goal's line across it
            assert lift(page)["notes"] == ["1 session in the last 7 days, on Fri 6 Nov. The line starts with the second."]
            assert not main(page).find_all("svg")
            continue
        [trail] = main(page).find_all("div", "trail")
        assert [text(t) for t in trail.find_all("text", "goal-words")] == ["Goal 120 kg"], key
        assert not trail.find_all("path", "plan") and "projected" not in lift(page)["says"], key


@pytest.mark.parametrize("ahead, drawn", [(90, True), (91, True), (92, False)])
def test_the_projection_rule_at_its_edge(ahead, drawn):
    """3M is 91 days: a goal 91 days ahead keeps its projection, 92 days ahead does not. Without since, always."""
    history = {"points": {"Back Squat": [(ago(10), 100.0), (ago(3), 102.0)]}}
    goal = [{"kind": "lift", "exercise": "Back Squat", "target_value": 120, "target_date": (TODAY + timedelta(days=ahead)).isoformat(),
             "status": "on_track", "projection": {"projected": 118.0}, "projected_date": None, "projected_range": None}]
    framed = progress_data.lift_chart(history, goal, "Back Squat", since=ago(90), today=TODAY)
    assert framed["goal"]["projected"] == (118.0 if drawn else None)
    assert framed["goal"]["target_kg"] == 120
    assert progress_data.lift_chart(history, goal, "Back Squat")["goal"]["projected"] == 118.0
    assert progress_data.lift_chart(history, goal, "Back Squat", since=ago(2), today=TODAY) is None


def test_lift_chart_takes_since_only_with_today():
    history = {"points": {"Back Squat": [(ago(3), 100.0)]}}
    with pytest.raises(ValueError, match="since needs today"):
        progress_data.lift_chart(history, [], "Back Squat", since=ago(6))
    with pytest.raises(TypeError):
        progress_data.lift_chart(history, [], "Back Squat", ago(6), TODAY)  # keyword-only
    assert progress_data.lift_chart(history, [], "Back Squat", today=TODAY)["points"] == [
        {"date": ago(3).isoformat(), "value": 100.0}]


@pytest.mark.parametrize("path", ["/progress?weight=1y", "/progress?weight=1w", "/progress/back-squat?range=1w",
                                  "/progress/back-squat?range=3m"])
def test_each_framed_page_works_the_lift_history_out_once(client, edges, monkeypatch, path):
    calls, real = [], lifts.history

    def history(*args, **kwargs):
        calls.append(args[2])
        return real(*args, **kwargs)
    monkeypatch.setattr(lifts, "history", history)
    assert client.get(path).status_code == 200 and len(calls) == 1, (path, calls)


# ---------------------------------------------------------------- the pages keep the page rules

def test_framed_pages_keep_the_page_rules(client, person):
    assert "error" not in four_weeks(person)
    weigh(person, 120, 82)
    squat(person, 200, 70)
    entered, names, notes = entered_text(person), names_of(person), entered_notes(person)
    for address in ("/progress?weight=1w", "/progress?weight=3m", "/progress?weight=1y", "/progress?weight=all",
                    "/progress/back-squat?range=1w", "/progress/back-squat?range=1y",
                    "/progress/bench-press?range=1w"):
        r = client.get(address)
        assert r.status_code == 200, address
        assert page_findings(address, r.text, entered, person) == [], address
        assert step_4_findings(address, r.text, names, notes) == [], address


# ---------------------------------------------------------------- long frames stay inside the canvas

def inside(root) -> None:
    """Every dot and every line point inside the viewBox."""
    _, _, width, height = (float(v) for v in root.get("viewBox").split())
    for c in root.iter(f"{SVG}circle"):
        assert 0 <= float(c.get("cx")) <= width and 0 <= float(c.get("cy")) <= height
    for line in root.iter(f"{SVG}polyline"):
        for xy in line.get("points").split():
            x, y = (float(v) for v in xy.split(","))
            assert 0 <= x <= width and 0 <= y <= height


def weigh_daily(uid: int, days: int) -> None:
    """A weigh-in every day for days, ending today, written as rows: logging takes the last 2 years only."""
    with db.session_scope() as s:
        s.add_all([weigh_in(user_id=uid, date=ago(n), kg=80 + (n % 30) / 10, logged_by="claude",
                              dedupe_key=body.weigh_in_key(ago(n), 80 + (n % 30) / 10)) for n in range(days)])


def test_a_year_of_daily_weigh_ins_and_three_years_on_all_stay_inside_the_canvas(client, person):
    """A dot a week: 53 weeks of a year's 365 days, and 158 of 3 years' 1,095. Every dot, every point of the line and every
    place a finger reads stand inside the drawing."""
    weigh_daily(person, 3 * 365)
    for key, weeks, count in (("1y", 53, 365), ("all", 158, 3 * 365)):
        page = client.get(f"/progress?weight={key}").text
        line = weight_line(weight_panel(page))
        assert len(line["dots"]) == len(line["reads"]) == weeks and line["lined"]
        assert f". {count:,} weigh-ins in {weeks} weeks, each week's averaged, from" in line["name"]
        # The last two weeks by hand: 80.8 down to 80.2 kg is 80.5, and 80.1 and 80 kg are 80.05.
        assert [[text(said) for said in read[2:]] for read in line["reads"][-2:]] == [
            ["Week of 2 Nov", "80.5 kg", "The average of 7 weigh-ins"],
            ["Week of 9 Nov", "80.1 kg", "The average of 2 weigh-ins"]]
        assert large_figure(page) == "80 kg"
        [trail] = weight_panel(page).find_all("div", "trail")
        height = float(trail.find_all("svg")[0].attrs["height"])
        stands = [(float(c.attrs["cx"].rstrip("%")), float(c.attrs["cy"])) for c in trail.find_all("circle")]
        assert all(0 <= x <= 100 and 0 <= y <= height for x, y in [*stands, *(read[:2] for read in line["reads"])])
        for path in trail.find_all("path", "ln"):
            assert re.fullmatch(r"M[\d.]+ [\d.]+(L[\d.]+ [\d.]+)*(h\.01)?", path.attrs["d"])
            for x, y in re.findall(r"[ML]([\d.]+) ([\d.]+)", path.attrs["d"]):
                assert 0 <= float(x) <= drawn.WIDE and 0 <= float(y) <= height


def squat_rows(uid: int, back: tuple) -> None:
    """Back Squat sessions written as rows, as four_weeks writes them: logging takes the last 2 years only."""
    with db.session_scope() as s:
        squat_id = s.scalar(select(Exercise.id).where(Exercise.name == "Back Squat"))
        for i, n in enumerate(back):
            keyed = [(squat_id, 1, 140.0 - i * 5, 5)]
            session = LiftSession(user_id=uid, date=ago(n), notes="", logged_by="claude",
                                  dedupe_key=lifts.session_key(ago(n), "", keyed))
            session.sets = [LiftSet(exercise_id=squat_id, set_number=1, weight_kg=140.0 - i * 5, reps=5)]
            s.add(session)


def test_a_lift_over_three_years_stays_inside_the_canvas_on_every_frame(client, person):
    squat_rows(person, (1090, 700, 300, 80, 20, 3, 0))
    for key in DAYS:
        page = client.get(f"/progress/back-squat?range={key}").text
        [trail] = main(page).find_all("div", "trail")
        height = float(trail.find_all("svg")[0].attrs["height"])
        stands = [(float(c.attrs["cx"].rstrip("%")), float(c.attrs["cy"])) for c in trail.find_all("circle")]
        stands += [read[:2] for read in json.loads(trail.attrs["data-points"])]
        assert stands and all(0 <= x <= 100 and 0 <= y <= height for x, y in stands), key
        for path in trail.find_all("path", "ln"):
            for x, y in re.findall(r"[ML]([\d.]+) ([\d.]+)", path.attrs["d"]):
                assert 0 <= float(x) <= drawn.WIDE and 0 <= float(y) <= height, key


# ---------------------------------------------------------------- HEAD

def test_a_head_on_a_framed_page_answers_as_get_and_writes_nothing(client, edges):
    for path in ("/progress?weight=1y", "/progress/back-squat?range=1w"):
        want = client.get(path).status_code
        before = every_row()
        r = client.head(path)
        assert r.status_code == want == 200 and r.content == b""
        assert every_row() == before


def test_the_body_weight_cards_head_wraps_so_five_links_fit_a_phone():
    """The head holds the title and the five links; at 320 px they do not fit on one line."""
    css = Sheet(CSS_PATH.read_text(encoding="utf-8"))
    assert css.value(".bw-card .card-head", "flex-wrap") == "wrap"
    assert css.value(".card-head", "display") == "flex"


def test_the_two_frame_controls_fit_one_row_at_320_px_and_goals_keep_theirs():
    """At 320 px a card holds 248 px. Measured on the build before this rule, the links with 16 px side padding
    were 56, 54, 54, 51 and 52 px wide (their words and border 24, 22, 22, 19 and 20), with an 8 px gap: 299 px, so
    All wrapped. With 8 px padding each link is held at its 44 px minimum, and a 4 px gap: 236 px, one row.
    The drawn chip (drawn-chart-card.md): its 1.5 px border is 1 px wider than those links' 1 px, and the picked one
    carries a 9 px tick and a 4 px gap. With any one picked the row is at most 246 px at 320 px, one row; from a
    370 px screen (298 px in the card) the drawing's 14 px padding and 8 px gap, at most 297 px."""
    css = Sheet(CSS_PATH.read_text(encoding="utf-8"))
    for card in (".bw-card", ".chart-card"):
        assert css.value(f"{card} .segments", "gap") == "4px"
        assert css.value(f"{card} .segments a", "padding") == "0 8px"
        assert css.value(f"{card} .segments a", "justify-content") == "center"
    assert css.value(".segments", "gap") == "8px" and css.value(".segments a", "padding") == "0 16px"
    assert css.value(".segments a", "min-width") == css.value(".segments a", "min-height") == "44px"
    widths = [max(44, words + 2 * 8) for words in (24, 22, 22, 19, 20)]
    assert widths == [44] * 5 and sum(widths) + 4 * 4 <= 320 - 72
    tick = '.bw-card .segments a[aria-current="true"]::before'
    assert (css.value(tick, "width"), css.value(".bw-card .segments a", "gap")) == ("9px", "4px")
    assert css.value(".bw-card .segments a", "border") == "1.5px solid var(--line-strong)"
    wide = ("@media (min-width: 370px)",)
    for card in (".bw-card", ".chart-card"):
        assert css.value(f"{card} .segments", "gap", wide) == "8px"
        assert css.value(f"{card} .segments a", "padding", wide) == "0 14px"
    drawn = [words + 1 for words in (24, 22, 22, 19, 20)]
    for picked in range(5):
        tight = [max(44, w + 2 * 8 + (9 + 4 if i == picked else 0)) for i, w in enumerate(drawn)]
        assert sum(tight) + 4 * 4 <= 320 - 72
        roomy = [max(44, w + 2 * 14 + (9 + 4 if i == picked else 0)) for i, w in enumerate(drawn)]
        assert sum(roomy) + 4 * 8 <= 370 - 72


def test_frame_words_come_through_formatting():
    """The frame table's words, and only the five frames, in order."""
    assert [(f["key"], f["label"], f["days"], f["words"]) for f in web.TIME_FRAMES] == [
        ("1w", "1W", 7, WORDS["1w"]), ("1m", "1M", 28, WORDS["1m"]), ("3m", "3M", 91, WORDS["3m"]),
        ("1y", "1Y", 365, WORDS["1y"]), ("all", "All", None, None)]
    assert web.chart_frame(None, "1m")["key"] == "1m" and web.chart_frame(["1y"], "all")["key"] == "all"
