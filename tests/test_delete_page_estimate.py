"""The page that asks before a delete says when a food's calories are an estimate, logged or saved. Every name and figure is made up.
No network; in-process clients only."""
import pytest

from tests import signed_in
from tests.test_rebirth_memory import ok, site, switched  # noqa: F401 - fixtures
from tests.test_taken import send  # noqa: F401 - fixtures
from tests.test_web import client, seam, web_client  # noqa: F401 - fixtures


def asked(http, kind, one) -> str:
    return signed_in.text(signed_in.main(http.get(f"/entries/{kind}/{one}/delete").text))


@pytest.mark.parametrize("guess, kcal", [(True, "an estimated 480 kcal"), (False, "480 kcal")])
def test_the_page_says_a_guess_is_one(site, send, guess, kcal):  # noqa: F811
    eaten = ok(send(kind="food", details={"entries": [{"description": "Zorb stew", "kcal": 480, "estimated": guess, "portion": "1 bowl", "meal": "lunch"}]}))
    saved = ok(send("save_food", name="Zorb pie", serving_label="1 slice", kcal_per_serving=480, estimated=guess))
    assert f"Zorb stew, {kcal}, lunch, on " in asked(site[0], "food_entry", eaten["id"])
    assert f"Zorb pie, 1 slice: {kcal}." in asked(site[0], "saved_food", saved["id"])
