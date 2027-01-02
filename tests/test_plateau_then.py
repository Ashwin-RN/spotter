"""Since when a thing is level, asked with past dates: worked out from what was there up to the last day asked for, and worded
as of that day. What it has to say is what the same question says on a record that ends on that day. Made-up records in the
switched stores. No network, no clock but the test's."""
import re
from datetime import date

import pytest

from app.services import page_reads
from evals.sixteen_weeks import sixteen_weeks
from tests.test_pieces_areas import ago, diary, switched  # noqa: F401 - fixtures
from tests.test_rebirth_memory import DAY, person  # noqa: F401 - fixtures
from tests.test_spells import happened

THEN = date(2026, 9, 1), date(2026, 10, 15)
END = (DAY - THEN[1]).days


def told(uid, show, on=None):
    """All that an assistant is told: the sentences of the whole answer."""
    ask, missed = page_reads.asked(uid, [show], None, on)
    assert not missed
    results = page_reads.answer(uid, ask)["results"]
    return [text for row in results for text in (*row["says"], *row.get("rest", ()))]


def fill(diary, stop=0):
    """A lift, a weight and a waist that are level from some 9 weeks before THEN's end and go up a lot after it, with food,
    sleep and a workout beside them, up to stop days ago."""
    for n in range(END + 120, stop - 1, -1):
        past = n - END
        if n % 2 == 0:
            diary.lift(ago(n), *[("Bench Press", 100 - max(0, past - 60) / 2 if past >= 0 else 160, 1)] * 3)
        diary.weigh(ago(n), 80 - max(0, past - 60) / 10 if past >= 0 else 95)
        diary.eat(ago(n), (2500 if past > 60 else 2000) if past >= 0 else 4000)
        if n % 7 == 0:
            diary.measure(ago(n), "waist", 90 if past >= 0 else 120)
        if past >= 0 or n % 3:
            diary.measure(ago(n), "sleep_hours", 7 if past >= 0 else 4)
    diary.save()
    happened(diary.uid, "ill", "flu", ago(END + 62), ago(END + 58))


def test_the_sixteen_weeks_are_told_as_of_the_last_day_asked_for(person):
    sixteen_weeks(person)
    for show in ("squat plateau", "plateau", "weight plateau"):
        text = " ".join(told(person, show, THEN))
        assert "15 Oct" in text
        assert not re.search(r"\bago\b|\bnow\b|\b(Nov|Dec)\b|\b(1[6-9]|2\d|3[01]) Oct\b", text), (show, text)


@pytest.mark.parametrize("show", ["bench press plateau", "plateau", "weight plateau", "waist plateau"])
def test_nothing_after_the_last_day_asked_for_is_in_it(diary, make_user, show):
    """The same figures, whether or not the record went on."""
    fill(diary)
    other = type(diary)(make_user(time_zone="UTC").id)
    fill(other, stop=END)
    went_on, ended = told(diary.uid, show, THEN), told(other.uid, show, THEN)
    assert went_on == ended and any("had not moved" in text for text in went_on)


def test_it_is_worded_as_of_that_day(diary):
    fill(diary)
    says = told(diary.uid, "weight plateau", THEN)
    # 80 kg from 60 days before 15 Oct on, and 0.1 kg less for each day before that. The average of the 7 days that end 61
    # days before is 0.1 to 0.7 kg under, so 79.6 kg: 0.4 kg off, which is not more than 0.4. A day earlier it is 0.5 off.
    assert says[0] == "Weight, its 7-day average, had not moved by more than 0.4 kg since 15 Aug, 61 days before 15 Oct."
    assert "80 kg on 15 Oct." in says[3]
    [lead, bench, _] = told(diary.uid, "plateau", THEN)
    assert lead.startswith("By 15 Oct, 1 of 1 lift had not moved, the longest Bench Press, since ")
    assert bench.endswith("days before 15 Oct.")


def test_a_thing_that_goes_on_is_told_by_the_days_up_to_then(diary):
    for n in range(END + 120, -1, -1):
        diary.weigh(ago(n), 90 - (n - END) * .03 if n >= END else 90)
    diary.save()
    assert re.match(r"Weight, its 7-day average, had not stalled: up [\d.]+ kg in the 28 days to 15 Oct, up [\d.]+ kg in the 28 "
                    r"before\.", told(diary.uid, "weight plateau", THEN)[0])


def test_a_thing_first_logged_after_it_was_not_there_then(diary):
    for n in range(END - 1, -1, -1):
        diary.weigh(ago(n), 80)
        diary.lift(ago(n), ("Bench Press", 100, 1))
    diary.save()
    assert told(diary.uid, "weight plateau", THEN)[0] == "Weight: no figure to go by, up to 15 Oct."
    assert told(diary.uid, "plateau", THEN) == ["No lift was logged by 15 Oct."]


def test_a_record_that_had_broken_off_by_then_says_so_of_that_day(diary):
    for n in (*range(END + 90, END + 60, -1), *range(END - 1, -1, -1)):
        diary.weigh(ago(n), 80)
    diary.save()
    assert told(diary.uid, "weight plateau", THEN)[0] == (
        "Weight: none logged since 15 Aug, so nothing can be said of it on 15 Oct.")


@pytest.mark.parametrize("show", ["bench press plateau", "plateau", "weight plateau", "waist plateau"])
def test_a_range_that_ends_today_is_told_as_no_dates_are(diary, show):
    fill(diary)
    plain = told(diary.uid, show)
    assert plain[0] == told(diary.uid, show, (THEN[0], DAY))[0]
    assert "had not" not in " ".join(plain)
