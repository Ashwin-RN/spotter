"""A weight an assistant is given is a number it can quote, at a weigh-in's step, and a change agrees with the two readings
said beside it, with several weigh-ins on a day and in either unit."""

import re
from datetime import timedelta
from decimal import Decimal

import pytest

from app import services
from app.services import page_reads
from tests.test_rebirth_activity_surfaces import call
from tests.test_rebirth_memory import DAY, ok, site, switched  # noqa: F401 - fixtures
from tests.test_web import seam, web_client  # noqa: F401 - fixtures


def on(back):
    return (DAY - timedelta(days=back)).isoformat()


def weigh(client, token, back, **kg):
    out = call(client, token, "log", kind="bodyweight", date=on(back), details={**kg, "mode": "reading"})
    assert "error" not in out, out
    return out


def places(number):
    return max(0, -Decimal(repr(number)).as_tuple().exponent)


def test_get_trends_and_a_logs_trend_give_weights_at_two_decimals(site):
    client, token, uid, _ = site
    ok(services.update_settings(uid, {"weight_unit": "lb"}, "web"))
    for back, lb in ((3, 150.3), (1, 150.7), (1, 151.9), (1, 151.2)):
        weigh(client, token, back, lb=lb)
    trend = weigh(client, token, 0, lb=151)["trend"]
    series = call(client, token, "get_trends")["bodyweight"]["series"]
    assert [p["kg"] for p in series] == [68.17, 68.58, 68.49]  # the middle one the last of its day, 151.2 lb
    assert (trend["first"], trend["latest"]) == ({"date": on(3), "kg": 68.17}, {"date": on(0), "kg": 68.49})
    assert all(places(kg) <= 2 for kg in (trend["change_kg"], trend["now_avg"]))
    # a page works in the person's unit from what was logged, not from the rounded kg
    exact = services.get_trends(uid, exact=True)["bodyweight"]["series"]
    assert exact[0]["kg"] == pytest.approx(150.3 * 0.45359237, abs=1e-9)


@pytest.mark.parametrize("logged, change, method", [
    ([(6, 80), (6, 82), (0, 80)], 0.0, "simple change"),
    ([(6, 80), (0, 81), (0, 79.5)], -0.5, "simple change"),
    ([(0, 80), (0, 82)], 2.0, "simple change"),
    ([(6, 80.05), (0, 80.4)], 0.35, "simple change"),
    ([(0, 80)], None, "single weigh-in"),
    ([(30, 80), (30, 82), (0, 80)], -1.0, "7-day average"),
])
def test_a_logs_change_is_its_latest_less_its_first(site, logged, change, method):
    client, token, _, _ = site
    for back, kg in logged:
        trend = weigh(client, token, back, kg=kg)["trend"]
    assert (trend["method"], trend["change_kg"], trend["weigh_ins"]) == (method, change, len(logged))
    if method == "simple change":
        assert change == round(trend["latest"]["kg"] - trend["first"]["kg"], 2)
    if method == "7-day average":
        assert change == round(trend["now_avg"] - trend["then_avg"], 1)


@pytest.mark.parametrize("unit, logged, said", [
    ("kg", [(6, 80.05), (0, 80.4)], "Weight 80.4 kg on 17 Dec, the latest weigh-in: up 0.35 kg since 80.05 kg on 11 Dec."),
    ("kg", [(6, 80), (6, 82), (0, 80)], "Weight 80 kg on 17 Dec, the latest weigh-in: down 2 kg since 82 kg on 11 Dec."),
    ("kg", [(6, 82), (6, 80), (0, 80)], "Weight 80 kg on 17 Dec, the latest weigh-in: no change since 80 kg on 11 Dec."),
    ("kg", [(6, 80.26), (0, 80)], "Weight 80 kg on 17 Dec, the latest weigh-in: down 0.26 kg since 80.26 kg on 11 Dec."),
    ("lb", [(6, 150.35), (0, 151.2)], "Weight 151.2 lb on 17 Dec, the latest weigh-in: up 0.85 lb since 150.35 lb on 11 Dec."),
])
def test_the_weight_pages_change_is_the_two_readings_apart(site, unit, logged, said):
    client, token, uid, _ = site
    ok(services.update_settings(uid, {"weight_unit": unit}, "web"))
    for back, amount in logged:
        weigh(client, token, back, **{unit: amount})
    ask, _ = page_reads.asked(uid, ["weight"], None, None)
    words = page_reads.answer(uid, ask)["results"][0]["says"][0]
    assert words == said
    latest, first = (Decimal(x) for x in re.findall(r"([\d.]+) (?:kg|lb) on", words))
    moved = re.search(r"(up|down) ([\d.]+)", words)
    assert abs(latest - first) == (Decimal(moved.group(2)) if moved else 0)
