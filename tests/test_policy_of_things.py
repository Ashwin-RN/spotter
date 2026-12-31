"""The privacy page and the health data page name what a person takes, and what their food holds beside its 4 numbers."""

from .test_policy_pages import FILLED, filled, main_of  # noqa: F401 - fixture
from .test_web import plain_words, seam, web_client  # noqa: F401 - fixtures

IN_SHORT = ("Food with its kcal, protein, carbs and fat. What you say you take or do, such as vitamins, supplements or a "
            "sauna, with how many and what each holds. Other amounts in your food, such as iron or fibre, once you ask "
            "Spotter to track them. Lifts, cardio and climbs.")
IN_FULL = ("What you say you take or do, such as vitamins, supplements or a sauna: the day, how many, what you call one "
           "of it, such as a scoop, what each holds and where that number came from, other names you use for it, and "
           "your note. Other amounts your food holds, such as iron or fibre, once you ask Spotter to track them.")


def test_both_pages_name_what_a_person_takes(filled):  # noqa: F811
    privacy, health = (plain_words(main_of(filled.get(path).text)) for path in ("/privacy", "/health-data"))
    assert privacy.count(IN_SHORT) == 1 and health.count(IN_SHORT) == 1
    assert privacy.count(IN_FULL) == 1
    kept = privacy[privacy.index("What Spotter keeps"):privacy.index("Where it comes from")]
    assert kept.index("Food. What you ate") < kept.index(IN_FULL) < kept.index("Cardio. The activity")
