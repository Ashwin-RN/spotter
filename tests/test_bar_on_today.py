"""Today as a bar, which is the standard, says of the day's calories what the dial says for who chose that one: the target, what is
left, how far over, and never a figure below 0. Synthetic data, with no network."""
import pytest

from app import services
from tests.test_pieces_areas import ago, switched  # noqa: F401 - a fixture
from tests.test_rebirth_memory import ok, site  # noqa: F401 - a fixture
from tests.test_targets_held import clock, setting  # noqa: F401 - a fixture
from tests.test_web import board, client, day_of, eaten_of, only_user, seam, sign_in, today_of, web_client  # noqa: F401 - fixtures


def today(client):  # noqa: F811
    return day_of(client, today_of(only_user()).isoformat())


@pytest.mark.parametrize("target, eaten, row, left", [
    (2200, 460, "Calories 460 of 2,200 kcal", "1,740 kcal left"),
    (1000, 1160, "Calories 1,160 of 1,000 kcal", "160 kcal over"),
    (1200, 1200, "Calories 1,200 of 1,200 kcal", "0 kcal left")])
def test_the_bar_says_the_target_and_what_is_left_or_over(client, target, eaten, row, left):  # noqa: F811
    sign_in(client)
    uid = only_user().id
    services.update_settings(uid, {"calorie_target_kcal": target}, "web")
    services.log_food(uid, {"entries": [{"description": "Thali", "kcal": eaten}]}, "claude")
    page = today(client)
    food = eaten_of(page)
    assert (food["under"], food["macros"], food["left"]) == ([f"Target {target:,} kcal"], {row: left}, None)
    assert eaten <= target or f"-{eaten - target}" not in page
    [panel] = [p for p in board().main(page).find_all("section", "panel") if "of-food" in p.classes]
    said, = [board().described(s) for s in panel.find_all("svg")]  # who does not see it is told the same
    assert said == f"Calories. {eaten:,} kcal of {target:,} kcal"


def test_with_no_target_there_is_no_bar_and_a_way_to_set_one(client):  # noqa: F811
    sign_in(client)
    services.log_food(only_user().id, {"entries": [{"description": "Thali", "kcal": 460}]}, "claude")
    food = eaten_of(today(client))
    assert (food["under"], food["macros"], food["left"]) == (["Set a calorie target"], {}, None)


def test_a_past_day_goes_by_the_target_it_had(site, clock):  # noqa: F811
    client, _, uid, _ = site  # noqa: F811
    for back, kcal in ((20, 2000), (0, 2600)):
        clock(back)
        setting(uid, calorie_target_kcal=kcal)
    for back in (5, 0):
        ok(services.log_food(uid, {"date": ago(back).isoformat(), "entries": [{"description": "rice", "kcal": 100}]}, "claude"))
    past, today = (eaten_of(client.get(at, follow_redirects=True).text) for at in (f"/day/{ago(5).isoformat()}", "/today"))
    assert past["under"] == ["Target 2,000 kcal"] and list(past["macros"]) == ["Calories 100 of 2,000 kcal"]
    assert today["under"] == ["Target 2,600 kcal"] and today["macros"] == {"Calories 100 of 2,600 kcal": "2,500 kcal left"}
