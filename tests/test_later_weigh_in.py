"""A day with 2 weigh-ins has one weight wherever one is shown: the later, so the end of the line is the large figure (the owner's
word, 28 December 2026: the real weigh-in). Made-up records."""
from datetime import timedelta
from decimal import Decimal

from app import db, services
from app.models import User
from app.services import body, compare, page_reads, progress, trends
from tests.test_goals_as_said import weigh
from tests.test_pieces_areas import ago, diary  # noqa: F401 - fixtures
from tests.test_pieces_reads import ask
from tests.test_reads_around import says
from tests.test_rebirth_activity_surfaces import call
from tests.test_rebirth_memory import DAY, person, site, switched  # noqa: F401 - fixtures
from tests.test_web import seam, web_client  # noqa: F401 - fixtures


def test_the_line_of_a_day_is_the_later_weigh_in_and_of_a_week_the_average_of_them_all():
    points = [(DAY - timedelta(days=1), 80), (DAY, 80.4), (DAY, 81.0)]
    held = body.line(points, DAY, DAY - timedelta(days=6), DAY)
    assert held.points == [(DAY - timedelta(days=1),) * 2 + (80, 1), (DAY, DAY, 81.0, 1)]
    assert held.points[-1].kg == body.latest(points, DAY)[1]
    [week] = body.line(points, DAY, DAY - timedelta(days=100), DAY).points
    assert (round(week.kg, 6), week.weigh_ins) == (round((80 + 80.4 + 81.0) / 3, 6), 3)


def test_every_place_that_shows_it_ends_at_the_same_weight(person, diary):
    diary.weigh(ago(3), 80)
    diary.weigh(ago(0), 80.4)
    diary.weigh(ago(0), 81.0)
    diary.save()
    weigh(person)
    whole = trends.get_trends(person)["bodyweight"]
    assert (whole["now"], whole["series"][-1]["kg"], whole["weigh_ins_28d"]) == (81, 81, 3)
    chart = progress.bodyweight_view(person)["bodyweight"]
    assert (chart["points"][-1]["kg"], chart["latest"]["kg"]) == (81, 81) and "weigh_ins" not in chart["points"][-1]
    [goal] = services.goal_charts(person).get("undated") or services.goal_charts(person)["goals"]
    assert goal["path"]["actual"][-1]["value"] == goal["latest"] == 81
    said = " ".join(page_reads.answer(person, ask(person, "weight"))["results"][0]["says"])
    assert "Weight 81 kg on" in said and "17 Dec 81 kg" in said and "80.7" not in said


def test_a_day_read_on_its_own_a_list_of_days_and_a_page_say_the_later_one_too(person, diary):
    diary.weigh(ago(3), 80)
    diary.weigh(ago(0), 80.4)
    diary.weigh(ago(0), 81.0)
    diary.save()
    read = str(page_reads.answer(person, ask(person, "today")))
    assert "Weight: 81 kg, the last of 2 weigh-ins." in read and "80.7" not in read
    rows = services.get_data(person, {"area": "days", "fields": ["date", "weight_kg"], "from_date": ago(0).isoformat()})
    assert [row[-1] for row in rows["rows"]] == [81], rows


def test_how_far_it_moved_is_from_the_first_day_s_own_weight(person, diary):
    diary.weigh(ago(6), 80)
    diary.weigh(ago(6), 82)
    diary.weigh(ago(0), 80)
    diary.save()
    assert "Weight 80 kg on 17 Dec, the latest weigh-in: down 2 kg since 82 kg on 11 Dec." in str(page_reads.answer(person, ask(person, "weight")))


def told(uid, *readings):
    """Weigh-ins in the order they were told: (days ago, the hour, kg)."""
    for back, hour, kg in readings:
        sent = {"kg": kg, "date": ago(back).isoformat(), "mode": "reading", "occurred_at": f"{ago(back)}T{hour:02}:00:00+00:00"}
        assert "error" not in services.log_bodyweight(uid, sent, "claude")


def test_beside_an_earlier_time_now_is_the_later_weigh_in_and_no_average(site):
    client, token, uid, _ = site
    told(uid, (9, 7, 74.2), (0, 6, 74.9), (0, 8, 75.6))
    lines = call(client, token, "get_figures", question="How is my weight now against before?", about=["weight"])["then_and_now"]
    assert any(x.startswith("Weight: now 75.6 kg on 17 Dec") for x in lines) and "75.25" not in str(lines), lines


def test_the_later_of_a_day_goes_by_its_time_and_not_by_when_it_was_told(person):
    told(person, (1, 21, 81), (1, 7, 80.4))
    rows = services.get_data(person, {"area": "days", "fields": ["date", "weight_kg"], "from_date": ago(1).isoformat(),
                                      "to_date": ago(1).isoformat()})
    assert [row[-1] for row in rows["rows"]] == [81], rows
    with db.new_session() as s:
        assert compare.daily(s, s.get(User, person), "weight", None, DAY, today=DAY) == {ago(1): Decimal("81.0")}


def test_a_weight_that_stands_still_is_told_by_what_the_scale_said(person, diary):
    """The average of the week says that it stands still: 80 kg, which the scale never said here."""
    for back in range(0, 40):
        diary.weigh(ago(back), 80.1 if back % 2 else 79.9)
    diary.save()
    said = " ".join(says(person, "weight", "level"))
    assert "Weight, its 7-day average, has not moved by more than 0.4 kg" in said
    assert "79.9 kg at the lowest, 80.1 kg at the highest, 79.9 kg now." in said, said


def test_an_average_of_food_is_rounded_as_it_is_everywhere(person, diary):
    diary.eat(ago(2), 1362)
    diary.eat(ago(1), 1363)
    diary.save()
    assert trends.get_trends(person)["calories"]["avg_7d"] == 1363 and "1,363 kcal" in str(page_reads.answer(person, ask(person, "food")))
