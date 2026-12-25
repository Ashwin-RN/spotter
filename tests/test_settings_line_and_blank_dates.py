"""What Settings says a second log still replaces, true on each side of the switch, and the date of an entry's edit form:
one it does not carry leaves the entry on its day, a blank one is refused. In-process clients; synthetic data."""

import pytest

from app import services, web
from tests.test_rebirth_activity_surfaces import page_of
from tests.test_rebirth_memory import DAY, ok, person, site, switched  # noqa: F401 - fixtures
from tests.test_web import post, seam, web_client  # noqa: F401 - fixtures

OLD = "A second weigh-in or measurement on a day still replaces the first, which is kept."
EARLIER = "2026-12-10"


def test_settings_says_what_a_second_log_replaces_with_every_store_switched(site):
    client, _, uid, _ = site
    page = page_of(client, "/settings")
    assert OLD not in page and "Every weigh-in stays, and water and steps add up." in page
    for kg in (80, 81):
        ok(services.log_bodyweight(uid, {"kg": kg, "mode": "reading"}, "web"))
    for kind, value in (("waist", 84), ("waist", 85), ("steps", 3000), ("steps", 4000)):
        sent = {"kind": kind, "value": value, **({"mode": "increment"} if kind == "steps" else {})}
        ok(services.log_measurement(uid, sent, "web"))
    day = services.get_log(uid)["days"][0]
    assert [row["kg"] for row in day["readings"]] == [80, 81]
    assert {m["kind"]: m["value"] for m in day["measurements"]} == {"waist": 85, "steps": 7000}


@pytest.mark.old_side
def test_the_line_is_the_old_one_with_nothing_switched():
    assert web.claude_can_lines() == web.CLAUDE_CAN_LINES and OLD in web.claude_can_lines()["log"]


@pytest.mark.parametrize("date, status, day", [(None, 303, EARLIER), ("", 400, EARLIER), ("  ", 400, EARLIER),
                                               ("2026-12-11", 303, "2026-12-11")])
def test_a_weigh_ins_edit_form_moves_it_only_to_a_date_it_gives(site, date, status, day):
    client, _, uid, _ = site
    entry = ok(services.log_bodyweight(uid, {"kg": 80, "mode": "reading", "date": EARLIER}, "web"))["id"]
    path = f"/entries/bodyweight/{entry}/edit"
    assert 'name="date"' in page_of(client, path)
    sent = {"kg": "80.5", "revision": "1", **({} if date is None else {"date": date})}
    assert post(client, path, **sent).status_code == status
    held = [d for d in services.get_log(uid, date="2026-12-17", days=14)["days"] if d["weigh_in"]]
    assert [(d["date"], d["weigh_in"]["kg"]) for d in held] == [(day, 80.5 if status == 303 else 80)]
