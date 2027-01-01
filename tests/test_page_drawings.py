"""The drawings of the signed-in pages, as app/drawn.py makes them and the pages' own sheet colours them."""
import re
from datetime import date, timedelta
from pathlib import Path
from types import SimpleNamespace

from app import drawn, formatting

SHEET = (Path(__file__).parents[1] / "app/static/site/signed-in.css").read_text(encoding="utf-8")
DAY = date(2026, 12, 28)
POINTS = [(DAY - timedelta(days=n), 80 + n / 10) for n in range(9, -1, -1)]


def test_a_line_over_days_is_1_plain_line_with_nothing_filled_under_it():
    for more in ({}, {"plan": ((DAY - timedelta(days=9), 81), (DAY + timedelta(days=30), 77)), "target": "77 kg"}, {"levels": ((77, "Goal 77 kg"),)}):
        svg = str(drawn.water(POINTS, "w", "Body weight", "10 weigh-ins", str, today=DAY, **more))
        assert svg.count('class="ln"') == 1 and "clipPath" not in svg and "<rect" not in svg
        assert not [d for d in re.findall(r'<path[^>]* d="([^"]*)"', svg) if d.endswith("Z")]
    assert not re.search(r"\.w[123]\b", SHEET)


def weighed(kilos) -> dict:
    points = [{"date": (DAY - timedelta(days=len(kilos) - 1 - n)).isoformat(), "kg": kg} for n, kg in enumerate(kilos)]
    return {"points": points, "by": "day", "weigh_ins": len(points), "first": points[0], "latest": points[-1], "breaks": [], "daily": True, "goal": None}


def tall(kilos, units=None) -> float:
    svg = str(drawn.weight(weighed(kilos), "w", today=DAY, units=units))
    ys = [float(y) for y in re.findall(r'class="weighed" r="[^"]+" cx="[^"]+" cy="([^"]+)"', svg)]
    assert len(ys) == len(kilos)
    return max(ys) - min(ys)


def test_a_wobble_of_the_weight_is_drawn_small_in_kg_and_in_lb():
    """The line's height is 4 small changes of the weight or more, so 0.1 kg is under a tenth of it. 5 kg takes all of it."""
    for units in (None, formatting.Units("lb", "mi")):
        assert 0 < tall([80, 80.1] * 7, units) <= tall([80, 85], units) / 10


def test_what_was_going_on_still_stands_behind_the_line():
    spell = SimpleNamespace(said="Travel", first=DAY - timedelta(days=5), last=DAY - timedelta(days=3))
    svg = str(drawn.water(POINTS, "w", "Body weight", "10 weigh-ins", str, today=DAY, spells=[spell]))
    assert svg.index("mark-bands") < svg.index('class="ln"')


def test_what_is_past_a_goal_to_stay_under_is_cut_into_stripes_and_keeps_its_colour():
    """Each part runs on to its own end, and the cuts in the panel's own shade stand over it. So no colour of its own says it."""
    whole, held = str(drawn.bar(110, 120, (), "a", "b")), str(drawn.bar(132, 120, (100, 32), "a", "b"))
    assert 'class="over"' not in whole and '<rect class="eaten" x="0%" width="91.67%"' in held
    assert held.index("picked") < held.index('class="over"') and 'x1="83.33%" x2="91.67%"' in held
    for name in ("line.over", ".arc.over"):
        rule = re.search(re.escape(name) + r" \{([^}]*)\}", SHEET)[1]
        assert "stroke: var(--panel)" in rule and "stroke-dasharray" in rule
    assert "--past" not in SHEET


def test_a_warm_up_is_filled_as_the_others_and_half_as_high():
    rule = re.search(r"\.blocks \.warm \{([^}]*)\}", SHEET)[1]
    assert "height: 1rem" in rule and "background" not in rule and "box-shadow" not in rule and "height: 1.75rem" in SHEET
