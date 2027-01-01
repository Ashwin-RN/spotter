"""What a review of b37f4b83 says goes wrong, one test a finding, by doing it as a person or an assistant would. Each says what is
right, so it is red while its finding is true. Every name and figure is made up. No network; in-process clients only."""
from tests.test_food_holds import food_of, held
from tests.test_rebirth_memory import ok, site, switched  # noqa: F401 - fixtures
from tests.test_saved_food_holds import eat, save  # noqa: F401 - fixtures
from tests.test_taken import holds, send  # noqa: F401 - fixtures
from tests.test_web import seam, web_client  # noqa: F401 - fixtures


def amounts_now(send, at) -> list:  # noqa: F811
    return [value for value, *_ in held(send, at)]


def test_6_2_servings_for_1_double_the_iron_though_the_food_has_a_new_label(send, save, eat):  # noqa: F811
    at = ok(eat(save(holds=holds(4))["id"]))["ids"][0]
    save(holds=holds(7))
    out = ok(send("edit_entry", kind="food", entry_id=at, revision=food_of(send, at).revision, servings=2))
    assert amounts_now(send, at) == [8]


def test_6b_each_amount_goes_by_itself_and_only_what_was_stated_of_the_whole_stays(send, save, eat):  # noqa: F811
    """The label's own goes by the count though the calories are another number by now, and what they stated of it all stays."""
    at = ok(eat(save(holds=holds(4))["id"], holds=holds(9, name="Quell", source="said")))["ids"][0]
    save(kcal_per_serving=500, holds=holds(4))
    out = ok(send("edit_entry", kind="food", entry_id=at, revision=food_of(send, at).revision, servings=2))
    assert sorted(amounts_now(send, at)) == [8, 9] and "Quell stayed as the person stated" in out["note"]
