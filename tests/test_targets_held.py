"""A past day is judged by the target it had (contract figures-phase-1, 1b): the day in the log, the answer to an entry
logged for it, the day page, the chart of 7 days with its words, get_data, get_figures and the export. Every store
switched, synthetic data, no network."""
import csv
import io
import re
from datetime import date, datetime, timedelta, timezone

import pytest
from sqlalchemy import select

from app import charts, db, services, shape_store, users
from app.models import User
from app.services import account, page_reads, targets
from tests import signed_in
from tests.test_pieces_areas import ago, diary, switched  # noqa: F401 - fixtures
from tests.test_rebirth_memory import DAY, ok, person, site  # noqa: F401 - fixtures
from tests.test_web import seam, web_client  # noqa: F401 - fixtures


@pytest.fixture
def clock(switched):
    """at(n): the clock n days before DAY, for a target set then."""
    def at(n=0, hour=12):
        switched[1][0] = datetime(DAY.year, DAY.month, DAY.day, hour, tzinfo=timezone.utc) - timedelta(days=n)
    return at


def setting(uid, **values):
    return ok(services.update_settings(uid, values, "web"))


def protein(uid, n):
    """(target, left) of a past day's protein."""
    macro = ok(services.get_log(uid, ago(n).isoformat()))["days"][0]["food"]["macros"]["protein"]
    return macro["target_g"], macro["left_g"]


def ate(uid, n, food, protein_g):
    """The answer to a food logged for a past day."""
    entry = {"description": food, "kcal": 300, "protein_g": protein_g}
    return ok(services.log_food(uid, {"entries": [entry], "date": ago(n).isoformat()}, "claude"))["summary"]


def held(uid):
    with db.new_session() as s:
        user = s.get(User, uid)
        return targets.held(s, user, users.today_for(user))


def changes(uid=None):
    with db.new_session() as s:
        query = select(shape_store.TargetChange).order_by(shape_store.TargetChange.id)
        rows = s.scalars(query if uid is None else query.where(shape_store.TargetChange.user_id == uid))
        return [(r.name, None if r.value is None else int(r.value), r.from_date) for r in rows]


# ---------------------------------------------------------------- the proof

def test_130_g_against_120_g_stays_reached_after_the_target_goes_to_150(diary, clock):
    clock(9)
    setting(diary.uid, protein_target_g=120)
    clock()
    assert "the 120 g target is reached" in ate(diary.uid, 5, "paneer", 130)
    assert protein(diary.uid, 5) == (120, -10)
    setting(diary.uid, protein_target_g=150)
    assert protein(diary.uid, 5) == (120, -10)
    assert "the 120 g target is reached" in ate(diary.uid, 5, "tea", 0)


def test_today_and_a_day_to_come_take_the_target_of_now(diary, clock):
    clock(9)
    setting(diary.uid, calorie_target_kcal=2000)
    clock()
    setting(diary.uid, calorie_target_kcal=2500)
    now = held(diary.uid)
    assert [now.on(DAY + timedelta(days=n))["calorie_target_kcal"] for n in (-1, 0, 3)] == [2000, 2500, 2500]


# ---------------------------------------------------------------- what is kept

def test_a_first_change_keeps_what_was_before_it_with_no_day_since_when(person, clock):
    clock(9)
    setting(person, calorie_target_kcal=2000)
    assert changes(person) == [("calorie_target_kcal", None, None), ("calorie_target_kcal", 2000, ago(9))]
    assert held(person).on(ago(10))["calorie_target_kcal"] is None and held(person).on(ago(9))["calorie_target_kcal"] == 2000


def test_the_same_value_again_and_another_setting_write_nothing(person, clock):
    setting(person, calorie_target_kcal=2000)
    rows = changes(person)
    services.update_settings(person, {"calorie_target_kcal": 2000}, "web")
    setting(person, time_zone="Europe/Paris")
    assert changes(person) == rows


def test_two_changes_on_one_day_are_that_days_last(person, clock):
    clock(9)
    setting(person, calorie_target_kcal=2000)
    clock(4)
    for kcal in (2100, 2200, 2300):
        setting(person, calorie_target_kcal=kcal)
    clock()
    assert [held(person).on(ago(n))["calorie_target_kcal"] for n in (5, 4, 3, 0)] == [2000, 2300, 2300, 2300]
    assert len(changes(person)) == 3


def test_a_cleared_target_is_none_from_its_day_and_was_there_before(diary, clock):
    clock(9)
    setting(diary.uid, calorie_target_kcal=2000)
    diary.eat(ago(6), 1500)
    diary.eat(ago(2), 1500)
    diary.save()
    clock(4)
    setting(diary.uid, calorie_target_kcal=None)
    clock()
    food = [ok(services.get_log(diary.uid, ago(n).isoformat()))["days"][0]["food"] for n in (6, 2)]
    assert [(f["target_kcal"], f["remaining_kcal"]) for f in food] == [(2000, 500), (None, None)]


def test_a_zone_that_takes_the_day_back_leaves_one_order_of_changes(person, clock):
    clock(1, hour=22)
    setting(person, time_zone="Pacific/Auckland")  # it is already DAY there
    setting(person, calorie_target_kcal=2000)
    setting(person, time_zone="America/Los_Angeles")  # and the day before here
    setting(person, calorie_target_kcal=1800)
    clock()
    dated = [row for row in changes(person) if row[2] is not None]
    assert dated == [("calorie_target_kcal", 1800, ago(1))]
    assert held(person).on(DAY)["calorie_target_kcal"] == 1800


def test_each_target_goes_by_its_own_changes(person, clock):
    clock(9)
    setting(person, calorie_target_kcal=2000, protein_target_g=120)
    clock(4)
    setting(person, protein_target_g=150)
    clock()
    assert held(person).on(ago(6)) == {**dict.fromkeys(account.TARGETS), "calorie_target_kcal": 2000, "protein_target_g": 120}
    assert held(person).earlier(ago(8), DAY) == [(ago(8), ago(5), {"protein_target_g": 120})]


def test_a_person_who_never_changed_one_reads_as_before(diary):
    diary.eat(ago(3), 1500)
    diary.save()
    with db.session_scope() as s:  # a target from before these rows were kept
        s.get(User, diary.uid).calorie_target_kcal = 2000
    assert changes() == [] and held(diary.uid).earlier(ago(400), DAY) == []
    assert ok(services.get_log(diary.uid, ago(3).isoformat()))["days"][0]["food"]["remaining_kcal"] == 500
    assert all("target_kcal" not in day for day in ok(services.get_days(diary.uid))["days"])


# ---------------------------------------------------------------- the readers

@pytest.fixture
def moved(diary, clock):
    """2,000 kcal from 20 days ago and 2,600 from 3 days ago, 2,200 eaten each day."""
    clock(20)
    setting(diary.uid, calorie_target_kcal=2000)
    for n in range(7):
        diary.eat(ago(n), 2200)
    diary.save()
    clock(3)
    setting(diary.uid, calorie_target_kcal=2600)
    clock()
    return diary


def test_the_answer_to_an_entry_logged_for_a_past_day_uses_that_days_target(moved):
    entry = {"entries": [{"description": "rice", "kcal": 100}]}
    then = ok(services.log_food(moved.uid, {**entry, "date": ago(5).isoformat()}, "claude"))
    now = ok(services.log_food(moved.uid, {**entry, "date": ago(0).isoformat()}, "claude"))
    assert "300 kcal over" in then["summary"] and "300 kcal left" in now["summary"], (then["summary"], now["summary"])


def test_get_figures_says_a_past_day_by_its_own_target(moved):
    def day(n):
        ask, missed = page_reads.asked(moved.uid, [f"food:{ago(n).isoformat()}"], None, None)
        assert missed == []
        return str(page_reads.answer(moved.uid, ask))
    assert "2,000 kcal" in day(5) and "2,600" not in day(5)
    assert "2,600 kcal" in day(1)


def test_get_data_says_the_targets_of_the_earlier_days(moved):
    out = ok(services.get_data(moved.uid, {"area": "food", "from_date": ago(6).isoformat()}))
    assert out["earlier_targets"] == [{"from": ago(6).isoformat(), "to": ago(4).isoformat(), "calorie_target_kcal": 2000}]
    assert "earlier_targets" not in ok(services.get_data(moved.uid, {"area": "food", "from_date": ago(3).isoformat()}))


def lines(svg):
    return re.findall(r'<line class="goal" x1="([\d.]+)" x2="([\d.]+)" y1="([\d.]+)" y2="([\d.]+)"', svg)


def test_the_chart_of_7_days_steps_where_the_target_moved_and_says_so(moved):
    days = ok(services.get_days(moved.uid))["days"]
    assert [d["target_kcal"] for d in days[-7:]] == [2000] * 3 + [2600] * 4
    svg = str(charts.eaten_small_svg(days, DAY, 2600))
    first, second = lines(svg)
    assert first[1] == second[0] and float(first[2]) > float(second[2]) and first[2] == first[3]
    assert "Calorie target 2,000 kcal to Sun 13 Dec, then 2,600 kcal." in svg


def test_the_chart_with_one_target_is_drawn_as_it_was(moved):
    days = [{k: v for k, v in d.items() if k != "target_kcal"} for d in ok(services.get_days(moved.uid))["days"]]
    one = charts.eaten_small_svg(days, DAY, 2600)
    assert one == charts.eaten_small_svg([{**d, "target_kcal": 2600} for d in days], DAY, 2600)
    assert len(lines(str(one))) == 1 and "Calorie target 2,600 kcal." in one


def test_a_target_taken_away_or_first_set_in_the_7_days_has_no_line_where_there_was_none(moved, clock):
    days = ok(services.get_days(moved.uid))["days"]
    for was, now, said in ((None, 2600, "none to Sun 13 Dec, then 2,600 kcal."), (2000, None, "2,000 kcal to Sun 13 Dec, then none.")):
        week = [{**d, "target_kcal": was if date.fromisoformat(d["date"]) < ago(3) else now} for d in days]
        svg = str(charts.eaten_small_svg(week, DAY, now))
        assert len(lines(svg)) == 1 and f"Calorie target {said}" in svg


def test_the_export_holds_each_change_and_the_value_before_them(moved):
    held_ = services.export_data(moved.uid)["files"]["target_changes.csv"].lstrip("\ufeff")
    rows = list(csv.DictReader(io.StringIO(held_)))
    assert [(r["target"], r["value"], r["from_date"]) for r in rows] == [
        ("calorie_target_kcal", "", ""), ("calorie_target_kcal", "2000", ago(20).isoformat()),
        ("calorie_target_kcal", "2600", ago(3).isoformat())]


def test_one_person_never_reads_or_erases_anothers_targets(moved, make_user):
    other = make_user(time_zone="UTC").id
    setting(other, calorie_target_kcal=1500)
    assert held(other).on(ago(5))["calorie_target_kcal"] is None and held(moved.uid).on(ago(5))["calorie_target_kcal"] == 2000
    assert changes(other) == [("calorie_target_kcal", None, None), ("calorie_target_kcal", 1500, DAY)]


# ---------------------------------------------------------------- the pages

def test_the_day_page_judges_a_past_day_by_its_own_target(site, clock):
    client, _, uid, _ = site
    clock(20)
    setting(uid, calorie_target_kcal=2000)
    clock()
    setting(uid, calorie_target_kcal=2600)
    services.set_look(uid, {"chart": "dial", "keep": True}, "web")
    ok(services.log_food(uid, {"entries": [{"description": "rice", "kcal": 100}]}, "claude"))
    past, today = (client.get(at, follow_redirects=True).text for at in (f"/day/{ago(5).isoformat()}", "/today"))
    assert signed_in.text(signed_in.panel(past, "Eaten")) == "Eaten No food logged Target 2,000 kcal"
    assert "2,600" not in signed_in.text(signed_in.main(past))
    eaten = signed_in.text(signed_in.panel(today, "Eaten today so far"))
    assert eaten.startswith("Eaten today so far 100 kcal Target 2,600 kcal 2,500 kcal left ")


def aim_of(client):
    """The target drawn across Progress' 7 days: ([(x1, x2, y1, y2)] of its level parts, the same of its steps, its words, what a
    screen reader says)."""
    [svg] = signed_in.panel(client.get("/progress").text, "Eaten a day").find_all("svg", "aim")
    parts = [tuple(float(line.attrs[name].rstrip("%")) for name in ("x1", "x2", "y1", "y2")) for line in svg.find_all("line", "goal")]
    return ([p for p in parts if p[2] == p[3]], [p for p in parts if p[2] != p[3]],
            [signed_in.text(t) for t in svg.find_all("text", "goal-words")], signed_in.as_said(svg, "desc").replace("\u00a0", " "))


@pytest.mark.parametrize("was, now, words, said", [
    (2000, 2600, ["Target 2,600"], "2,000 kcal a day to Sun 13 Dec, then 2,600 kcal a day."),
    (2600, 2000, ["Target 2,000"], "2,600 kcal a day to Sun 13 Dec, then 2,000 kcal a day."),
    (None, 2600, ["Target 2,600"], "2,600 kcal a day."),
    (2000, None, [], "2,000 kcal a day to Sun 13 Dec."),
    (2600, 2600, ["Target 2,600"], "2,600 kcal a day.")])
def test_the_line_across_progress_7_days_steps_where_the_target_moved(site, clock, was, now, words, said):
    """Each day stands under the target it had, the one its own page judges it by, and a day that had none has no line."""
    client, _, uid, _ = site
    clock(20)
    if was:
        setting(uid, calorie_target_kcal=was)
    clock(6)
    ok(services.log_food(uid, {"entries": [{"description": "rice", "kcal": 2200}]}, "claude"))
    clock(3)
    setting(uid, calorie_target_kcal=now)
    clock()
    level, steps, shown, desc = aim_of(client)
    assert (shown, desc) == (words, f"The dashed line is your target, {said}")
    split = round(3 / 7 * 100, 1)  # 4 days back is the last of the old target, so 3 of the 7 stand under it
    first, last = (0 if was else split), (100 if now else split)
    moved = was and now and was != now
    assert [(round(x1, 1), round(x2, 1)) for x1, x2, _, _ in level] == ([(0, split), (split, 100)] if moved else [(first, last)])
    assert len(steps) == bool(moved)
    if moved:
        (_, _, then, _), (_, _, since, _) = level
        assert (then > since) == (was < now)  # the higher target stands higher
        assert [round(part, 1) for part in steps[0][:2]] == [split, split] and steps[0][2:] == (then, since)  # joined
    for n, aim in ((4, was), (3, now)):  # the days on each side of it
        assert ok(services.get_log(uid, ago(n).isoformat()))["days"][0]["food"]["target_kcal"] == aim


def test_todays_target_is_written_over_every_line_it_reaches(site, clock):
    client, _, uid, _ = site
    clock(20)
    setting(uid, calorie_target_kcal=2600)
    clock()
    setting(uid, calorie_target_kcal=2400)
    ok(services.log_food(uid, {"entries": [{"description": "rice", "kcal": 2200}]}, "claude"))
    [svg] = signed_in.panel(client.get("/progress").text, "Eaten a day").find_all("svg", "aim")
    [words] = svg.find_all("text", "goal-words")
    assert float(words.attrs["y"]) < min(float(line.attrs["y1"]) for line in svg.find_all("line", "goal"))
