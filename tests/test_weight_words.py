"""A figure worked out from several weigh-ins is never called a weigh-in, and a count counts weigh-ins, not days: the
weight page's sentences and its line, Progress' chart, its description and its key, and Today's two weight cards."""

import re

import pytest

from app.services import page_reads
from tests.test_weight_now_label import text, weigh
from tests.test_rebirth_memory import site, switched  # noqa: F401 - fixtures
from tests.test_web import seam, web_client  # noqa: F401 - fixtures

BACK = {  # {days back: the day's weigh-ins}, the period, what is said
    "one day, one": ({0: [82]}, None, "Weight 82 kg on 17 Dec. One weigh-in in these 12 weeks, so no change to show."),
    "one day, two": ({0: [80, 82]}, None, "Weight 81 kg on 17 Dec, the average of that day's 2 weigh-ins. There are no "
                                          "others in these 12 weeks, so no change to show."),
    "one day, three": ({2: [80, 82, 81.5]}, None, "Weight 81.2 kg on 15 Dec, the average of that day's 3 weigh-ins. "
                                                  "There are no others in these 12 weeks, so no change to show."),
    "older than a week, two": ({10: [79, 77]}, None, "Weight 77 kg on 7 Dec, the last weigh-in."),
    "before the period, two": ({100: [79, 77]}, None, "Weight: none in these 12 weeks. The last was 77 kg on 8 Sep."),
    "several days in a week": ({5: [80, 82], 1: [81, 80]}, None,
                               "Weight, 7-day average, 80.8 kg on 17 Dec. The first weigh-in was 80 kg on 12 Dec, the "
                               "latest 80 kg on 16 Dec: no change."),
    "a week against a week": ({60: [84, 82], 1: [80, 82]}, None,
                              "Weight, 7-day average, 81 kg on 17 Dec, down 2 kg since the average of 18 to 24 Oct."),
}


@pytest.mark.parametrize("shape", BACK)
def test_the_weight_pages_words_name_a_weigh_in_only_when_it_is_one(site, shape):
    client, _, uid, _ = site
    days, over, words = BACK[shape]
    for back, kgs in days.items():
        for kg in kgs:
            weigh(uid, back, kg)
    lead = text(client.get("/view?show=weight").text)
    assert re.sub(r"^Weight[:,]? ", "", words).lower() in lead.lower()  # its heading names it
    ask, _ = page_reads.asked(uid, ["weight"], over, None)
    assert page_reads.answer(uid, ask)["results"][0]["says"][0] == words
    logged = {f"{kg:g}" for kgs in days.values() for kg in kgs}
    for said in re.findall(r"([\d.]+) kg on [^,.:]+, the last weigh-in|weigh-in was ([\d.]+) kg|the latest ([\d.]+) kg", words):
        assert set(filter(None, said)) <= logged


def test_an_old_last_weigh_in_of_a_day_of_two_ends_the_line_and_is_named(site):
    client, _, uid, _ = site
    for back, kg in ((40, 80), (10, 79), (10, 77)):
        weigh(uid, back, kg)
    ask, _ = page_reads.asked(uid, ["weight"], None, None)
    says = page_reads.answer(uid, ask)["results"][0]["says"]
    assert says[0] == "Weight 77 kg on 7 Dec, the last weigh-in."
    assert says[-1].endswith("7 Dec 77 kg, the last weigh-in.")


def test_the_chart_counts_weigh_ins_and_calls_a_days_figure_an_average(site):
    client, _, uid, _ = site
    for back, kg in ((9, 80), (0, 80), (0, 82)):
        weigh(uid, back, kg)
    page = client.get("/progress").text
    assert "3 weigh-ins on 2 days, each day's averaged, from Tue 8 Dec to Thu 17 Dec. Latest weigh-in 82 kg on Thu 17 Dec." \
        in page.replace("&#39;", "'")
    assert "<title>Thu 17 Dec: 81 kg, average of 2</title>" in page and "<title>Tue 8 Dec: 80 kg</title>" in page
    assert "Each dot is a day: its weigh-in, or the average of its weigh-ins." in text(page)
    assert "Dots are weigh-ins" not in page


def test_the_chart_of_one_weigh_in_a_day_says_weigh_ins(site):
    client, _, uid, _ = site
    for back, kg in ((9, 80), (0, 81)):
        weigh(uid, back, kg)
    page = client.get("/progress").text
    assert "2 weigh-ins from Tue 8 Dec to Thu 17 Dec. Latest 81 kg on Thu 17 Dec." in page
    assert "Dots are weigh-ins" in page and "average of" not in page


def test_several_weigh_ins_on_the_only_day_are_not_no_weigh_ins(site):
    client, _, uid, _ = site
    weigh(uid, 0, 80)
    weigh(uid, 0, 81)
    for path in ("/today", "/progress"):
        page = text(client.get(path, follow_redirects=True).text)
        assert page.count("2 weigh-ins in the last 28 days, all on one day. The chart starts from the second day.") == 1, path
        assert "No weigh-ins in the last 28 days" not in page, path
