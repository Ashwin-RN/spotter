"""What a person takes, as the way in will write it (app/services/amounts.py and things.py). Every name and figure is made up."""
import pytest
from sqlalchemy import select

from app.services import amounts
from app.services.amounts import Told
from app.thing_store import Thing
from tests.test_amounts import food, held, me, pill, s, wrote  # noqa: F401 - fixtures among them


# ---------------------------------------------------------------- a food's own four numbers

LABEL = ("Energy", "Total Energy", "Calories", "kcal", "Total Calories", "Fat", "Total Fat", "Total fats", "Carbs", "Total Carbs",
         "Total Carbohydrate", "Total carbohydrates", "Protein", "Total Protein")


@pytest.mark.parametrize("holder", [food, pill])
def test_a_food_s_own_numbers_never_become_a_thing(s, me, holder):  # noqa: F811 - fixtures
    row = holder(s, me)
    before = s.scalars(select(Thing.name)).all()
    out = wrote(amounts.first(s, row, [Told(name, "label", 5, "g") for name in LABEL]))
    assert out == ([], [], list(LABEL)) and held(s, row) == {}
    assert s.scalars(select(Thing.name)).all() == before and s.get(type(row), row.id) is row


@pytest.mark.parametrize("name", ["Saturated Fat", "Trans fat", "Total Sugars", "Dietary Fiber", "Energy blend", "Total Omega-3"])
def test_what_only_has_such_a_word_in_its_name_is_a_thing_of_its_own(s, me, name):  # noqa: F811 - fixtures
    row = food(s, me)
    out = wrote(amounts.first(s, row, [Told(name, "label", 5, "g")]))
    assert out.elsewhere == [] and held(s, row) == {name: (5, "label")}
