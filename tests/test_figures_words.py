"""What an assistant sends get_figures in its own words (the figures rebuild, piece 1k): a period is read as it says or said not
to be, never as another; a word that names nothing here is answered with where it is, that Spotter does not keep it, or its
nearest names. The calls marked real were sent by a model in the kept chats. No network, no clock but the test's."""
from datetime import date

import pytest

from app import pieces, services, times
from app.services import page_reads
from tests.test_calls_surface import DAY, call, site, switched  # noqa: F401 - fixtures
from tests.test_pieces_list import OWNER, TODAY  # Tuesday 22 December 2026
from tests.test_rebirth_memory import ok
from tests.test_web import client as web, seam, web_client  # noqa: F401 - fixtures


def read(show, over=None, on=None, pounds=False):
    """(the ask's link, what was not read), as page_reads.asked reads it."""
    names, over, on, unread = times.named(
        show, over, on, lambda text: bool(pieces.plain(text, OWNER, TODAY)), today=TODAY)
    ask, missed = pieces.named(names, over, on, OWNER, today=TODAY, pounds=pounds)
    missed = [*unread, *missed]
    if not (ask.wants or ask.less):
        return None, missed
    link = pieces.query(ask)
    assert pieces.read_link(link, TODAY) == ask, link  # a link opens as what was asked
    return link, missed


# ================================================================ a period in words

DAYS = {
    "today": ("2026-12-22", "2026-12-22"), "yesterday": ("2026-12-21", "2026-12-21"),
    "this week": ("2026-12-21", "2026-12-22"), "last week": ("2026-12-14", "2026-12-20"),
    "the last week": ("2026-12-16", "2026-12-22"), "past week": ("2026-12-16", "2026-12-22"),
    "this month": ("2026-12-01", "2026-12-22"), "last month": ("2026-11-01", "2026-11-30"),
    "This Month": ("2026-12-01", "2026-12-22"), "this_month": ("2026-12-01", "2026-12-22"),
    "the last month": ("2026-11-23", "2026-12-22"), "month to date": ("2026-12-01", "2026-12-22"),
    "this quarter": ("2026-10-01", "2026-12-22"), "last quarter": ("2026-07-01", "2026-09-30"),
    "this year": ("2026-01-01", "2026-12-22"), "last year": ("2025-01-01", "2025-12-31"), "ytd": ("2026-01-01", "2026-12-22"),
    "last_28d": ("2026-11-25", "2026-12-22"), "last 28 days": ("2026-11-25", "2026-12-22"), "30 days": ("2026-11-23", "2026-12-22"),
    "the last 3 months": ("2026-09-23", "2026-12-22"), "6 months": ("2026-06-23", "2026-12-22"),
    "last two weeks": ("2026-12-09", "2026-12-22"), "past year": ("2025-12-24", "2026-12-22"),
    "month before last": ("2026-10-01", "2026-10-31"), "2 weeks ago": ("2026-12-07", "2026-12-13"),
    "5 months ago": ("2026-07-01", "2026-07-31"), "last weekend": ("2026-12-19", "2026-12-20"),
    "october": ("2026-10-01", "2026-10-31"), "in June": ("2026-06-01", "2026-06-30"), "June 2025": ("2025-06-01", "2025-06-30"),
    "december": ("2026-12-01", "2026-12-22"), "2025": ("2025-01-01", "2025-12-31"), "q3": ("2026-07-01", "2026-09-30"),
    "since June": ("2026-06-01", "2026-12-22"), "since 1 June": ("2026-06-01", "2026-12-22"),
    "since monday": ("2026-12-21", "2026-12-22"), "since last month": ("2026-11-01", "2026-12-22"),
    "since 2 months ago": ("2026-10-22", "2026-12-22"), "june to august": ("2026-06-01", "2026-08-31"),
    "1 to 15 june": ("2026-06-01", "2026-06-15"), "december to january": ("2025-12-01", "2026-01-31"), "august to june": ("2025-08-01", "2026-06-30"),
    "2026-11-01 to 2026-11-30": ("2026-11-01", "2026-11-30"), "between june 3rd and june 9th": ("2026-06-03", "2026-06-09"),
}


@pytest.mark.parametrize("text", DAYS)
def test_a_period_in_words_is_the_days_it_says(text):
    span = times.read(text, TODAY)
    assert (span.first.isoformat(), span.last.isoformat()) == DAYS[text]


@pytest.mark.parametrize("text", ["all", "all time", "ever", "since the beginning", "my whole history"])
def test_all_there_is(text):
    assert times.sent(times.read(text, TODAY), TODAY) == ("all", None)


@pytest.mark.parametrize("text", ["", "a while", "recently", "tomorrow", "next month", "0w", "0 days", "june 2027", "2027",
                                  "30 february", "zzgleb", "the day", "a year ago", "since", "1066", "9999 years",
                                  "june" * 40, None, 7, "2026-12-23", "٢٠٢٥"])
def test_what_is_no_period_that_has_been_is_not_read(text):
    assert times.read(text, TODAY) is None


def test_a_period_ends_no_later_than_today_on_every_day_of_two_years():
    for n in range(731):
        today = date.fromordinal(date(2027, 2, 28).toordinal() + n)
        for text in DAYS:
            if span := not text.startswith("2026") and times.read(text, today):
                assert span.first <= span.last <= today, (text, today)
        week, month = times.read("last week", today), times.read("last month", today)
        assert (week.last - week.first).days == 6 and week.first.weekday() == 0
        assert month.first.day == 1 and date.fromordinal(month.last.toordinal() + 1).day == 1


@pytest.mark.parametrize("show, over, link", [
    ("sets by muscle this month", None, "show=sets~muscle&over=2026-12-01"),  # real
    ("sets by muscle", "this month", "show=sets~muscle&over=2026-12-01"),  # real
    (["trends"], "2026-07-01 to 2026-07-31", "show=trends&on=2026-07-01,2026-07-31"),
    ("food last month", None, "show=food&on=2026-11-01,2026-11-30"),
    (["food last month", "sleep last month"], None, "show=food,sleep&on=2026-11-01,2026-11-30"),
    ("bench since 1 june", None, "show=lift:bench-press&over=2026-06-01"), ("bench", "1 june", "show=lift:bench-press&over=2026-06-01"),
    ("bench by sleep over the last 3 months", None, "show=lift:bench-press~sleep&over=2026-09-23"),
    ("weight 5 months ago", None, "show=weight&on=2026-07-01,2026-07-31"), ("workouts in june", None, "show=workouts&on=2026-06-01,2026-06-30"),
    ("last week", None, "on=2026-12-14,2026-12-20"), ("food", "4 weeks", "show=food&over=4w"), ("food", "all time", "show=food&over=all"),
    ("food today", None, "show=food:2026-12-22"), ("food on sunday", None, "show=food:2026-12-20"), ("food", "4w", "show=food&over=4w"),
])
def test_a_time_in_show_or_over_is_the_period(show, over, link):
    assert read(show, over) == (link, [])


@pytest.mark.parametrize("show", ["Glute Bridge March", "food by month", "food over 2000", "carry 40 m"])
def test_a_name_that_only_sounds_like_a_time_keeps_all_its_words(show):
    link, [miss] = read(show)
    assert link is None and miss["name"] == show


def test_a_second_period_is_said_and_never_taken_in_silence():
    link, [miss] = read(["food last month", "sleep this month"])
    assert link == "show=food&on=2026-11-01,2026-11-30" and miss["name"] == "sleep this month" and "one period" in miss["why"]
    link, [miss] = read("food last month", "4w")
    assert link == "show=food&on=2026-11-01,2026-11-30" and (miss["field"], miss["name"]) == ("over", "4w") and miss["why"]


# ================================================================ the words with one right answer each

LIFT_OF = "with that lift as a filter"
WORDS = {  # what is sent: the link it reads as, or what the refusal says to do
    "1rm": "Send the lift by name", "bench 1rm": "show=lift:bench-press", "reps": "send the lift by name", "bench sets": LIFT_OF,
    "personal records": "show=progress~best-list", "plateau": "show=progress~level", "streak": "show=workouts~weeks-kept",
    "maintenance calories": "show=food~maintenance", "how am i doing": "show=trends",
    "my routine": "get_routines", "next workout": "show=workouts~due", "program": "get_routines",
    "saved foods": "find_food", "protein target": "whoami", "time zone": "whoami", "exercise list": "list_exercises",
    "calories burned": "get_data", "my data": "what_is_logged", "next week": "when a goal may be reached from goals.",
    "rest day": "food by workouts",
    "running pace": "send it by name", "recently": "the time in over",
    "mood": "show=mood", "recovery": "Spotter keeps no recovery score.", "vo2 max": "Spotter keeps no vo2 max.",
    "energy": "show=energy", "fibre": "less=fibre", "sodium": "less=salt", "body fat": "less=body-fat", "HRV": "less=heart-rate-variability",
    "sleep quality": "show=sleep-quality", "rpe": "comes from read_log", "blood sugar": "less=blood-sugar", "photos": "less=photos",
    "heart rate": "show=resting-heart-rate", "calories": "show=food", "lift_session": "show=workouts", "weigh-ins": "show=weight",
    "by sleep": "such as bench by sleep", "progress by sleep": "in place of progress, such as bench by sleep",  # real, both
    "nights under 6 hours": "bench by sleep under 6 hours",
}


@pytest.mark.parametrize("word", WORDS)
def test_each_word_has_its_one_answer(word):
    link, missed = read(word)
    if "=" in WORDS[word]:
        assert (link, missed) == (WORDS[word], [])
    else:
        assert link is None and WORDS[word] in missed[0]["why"]


@pytest.mark.parametrize("word, near", [
    ("slep", "sleep"), ("bak squat", "Back Squat"), ("bench by running the day after", "Bench Press the day after running"),
    ("squat and run, compare squat performance the day after a run with other days", "Back Squat the day after running")])  # real
def test_a_word_spotter_does_not_know_has_its_nearest_names(word, near):
    link, [miss] = read(word)
    assert link is None and near in miss["nearest"] and "why" not in miss
    assert read(near)[1] == []


def test_every_place_a_refusal_names_is_there():
    from app import short_list
    text = " ".join(pieces.ELSEWHERE)
    held = set(short_list.NAMES)  # the functions an app is given
    for name in ("get_routines", "find_food", "whoami", "read_log", "get_data", "list_exercises", "what_is_logged"):
        assert name in text and name in held, name
    for name in ("get_trends", "get_progress", "get_goals"):  # get_figures answers what they did, so it sends nobody there
        assert name not in text, name
    for words in pieces.ELSEWHERE.values():
        for word in words:
            link, missed = read(word)
            assert link is None and missed[0]["why"], word  # none of them is a name that show takes


@pytest.mark.parametrize("word", ["squat reps", "squat sets", "squat volume"])
def test_the_sets_of_a_lift_are_sent_for_with_the_lift_and_older_ones_with_the_day_of_each(word):
    """The hint for squat reps led to a list of reps with no day, where no workout can be told from another (real)."""
    from app.services import fields
    link, [miss] = read(word)
    assert link is None and "Send squat:" in miss["why"] and read("squat")[1] == []
    assert "date and set_number in fields" in miss["why"] and {"date", "set_number"} <= {f.name for f in fields.LIFT_SETS.fields}


# ================================================================ through the door

@pytest.fixture
def ask(site):  # noqa: F811
    client, token, uid, _ = site
    ok(services.log_measurement(uid, {"kind": "sleep_hours", "value": 7}, "web"))
    return lambda **sent: call(client, token, "get_figures", **sent)


def test_the_real_calls_that_were_refused_or_answered_with_another_time(ask):
    month = (DAY.replace(day=1).isoformat(), DAY.isoformat())
    for sent, name, days in (
            ({"area": "lift_session", "period": "last_28d"}, "workouts", ("2026-11-20", DAY.isoformat())),
            ({"show": ["sets by muscle"], "over": "2026-12-01", "to_date": "2026-12-14"}, "sets~muscle", ("2026-12-01", "2026-12-14")),
            ({"show": ["trends"], "over": "2026-07-01", "to_date": "2026-07-31"}, "trends", ("2026-07-01", "2026-07-31")),
            ({"show": "sets by muscle this month"}, "sets~muscle", month), ({"show": "sets by muscle", "period": "this month"}, "sets~muscle", month),
            ({"show": "sets by muscle", "over": "this month"}, "sets~muscle", month)):
        out = ask(**sent)
        assert [r["show"] for r in out["results"]] == [name] and (out["from"], out["to"]) == days, (sent, out)
        assert "note" not in out, sent


def test_other_shapes_of_the_same_call(ask):
    for sent, name in (({"show": "sleep", "by": "weekday"}, "sleep~weekday"), ({"area": "sleep", "by": "weekday", "period": "4w"}, "sleep~weekday"),
                       ({"show": ["sleep"], "since": "1 june"}, "sleep"), ({"show": "sleep", "timeframe": "last week"}, "sleep")):
        out = ask(**sent)
        assert [r["show"] for r in out["results"]] == [name] and "note" not in out, (sent, out)
    assert ask(show="sleep", since="1 june")["from"] == "2026-06-01"
    assert ask(show="sleep", timeframe="last week")["to"] == "2026-12-13"
    assert "'nonsense' is not a field" in ask(show="sleep", nonsense="this month")["message"]
    assert "error" in ask(show="sleep", over="4w", period="this month")  # two periods


def test_a_period_that_is_not_read_says_which_days_were_taken_and_what_to_send(ask):
    out = ask(show="sleep", over="a while")
    assert out["note"].startswith("Not read: a while. The figures are in these 12 weeks, which was not asked for. over takes 4w,")
    for text in page_reads.PERIODS_READ.removeprefix("over takes ").replace(" or ", ", ").split(", "):
        assert "note" not in ask(show="sleep", over=text), text  # what it says to send is read


def test_a_period_that_is_not_read_beside_days_that_were_sent_never_says_they_were_not_asked_for(ask):
    days = {"from_date": "2026-12-01", "to_date": "2026-12-20"}
    for over in ("a while", "4w"):
        out = ask(show="sleep", over=over, **days)
        assert out["note"].startswith(f"Not read: {over}. over takes 4w,") and out["from"] == "2026-12-01", (over, out)
    # days that cannot be read are not the days taken, so the answer still says which were
    out = ask(show="sleep", from_date="2026-12-20", to_date="2026-12-01")
    assert "The figures are in these 12 weeks, which was not asked for." in out["note"], out


def test_a_refusal_says_where_the_thing_is_and_never_that_spotter_does_not_keep_what_it_does(ask):
    out = ask(show="my routine")
    assert (out["error"], out["message"], out["field"]) == ("invalid_field", "Not read: my routine.", "show")
    assert out["fix"] == "Routines, the program and what is planned come from get_routines."
    out = ask(show=["slep", "1rm"])
    assert out["fix"].startswith("Send the lift by name") and "Send show again with" in out["fix"] and "sleep" in out["fix"]
    assert [r["says"] for r in ask(show="mood")["results"]] == [["No mood scores yet."]]
    for word in ("zzgleb", "slep", "my routine"):
        assert "does not keep it" not in ask(show=word)["fix"]
    assert "sleep" in [r["show"] for r in ask(show=["sleep", "my routine"])["results"]]
    assert "come from get_routines" in ask(show=["sleep", "my routine"])["note"]


def test_every_example_get_figures_gives_in_its_own_words_is_read():
    """What agent_text tells an assistant to send: each name after a colon or "such as", and each period."""
    from app import agent_text
    said = agent_text.SHOW_WORDS
    for name in ("lunge", "measurements", "chest area", "legs", "progress", "goals", "trends", "day", "bench by sleep",
                 "squat the day after running", "food by bests", "food by weekday", "volume by muscle", "food by workouts",
                 "bench by sleep under 6 hours", "squat by protein over 150 g", "food this month vs last month",
                 "bench since the break", "food today", "resting heart rate", "steps", "climbs"):
        assert name in said and read(name)[1] == [], name
    for over in ("4w", "12w", "1y", "all", "this month", "last week", "June 2026", "since 1 June"):
        assert over in agent_text.OVER_WORDS and read("sleep", over)[1] == [], over
