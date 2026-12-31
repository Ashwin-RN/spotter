"""Your exercises says what each of the person's own lifts works, in the words every answer has. Synthetic data only; no network; the
clock is frozen."""
import re

from app.services import exercises_own as own_ex
from tests.test_rebirth_activity_surfaces import page_of
from tests.test_rebirth_memory import ok, site, switched  # noqa: F401 - fixtures
from tests.test_web import seam, web_client  # noqa: F401 - fixtures


def make(uid, name, **said) -> int:
    return ok(own_ex.create(uid, name, **said))["exercise"]["id"]


def under(client, name) -> list[str]:
    """What stands under a name in the list of their own exercises."""
    [row] = [row for row in re.findall(r"<summary>(.*?)</summary>", page_of(client, "/settings/exercises"), re.S)
             if re.match(rf"<span>{name}(<| <small>)", row)]
    return [re.sub(r"<[^>]+>", "", said) for said in re.findall(r'<span class="works">(.*)</span>', row, re.S)]


def test_your_exercises_says_what_each_of_their_lifts_works(site):
    client, _, uid, _ = site
    ok(own_ex.set_muscles(uid, make(uid, "zorbo fly"), ["chest"], ["shoulders"]))
    ok(own_ex.set_muscles(uid, make(uid, "zorbo row"), ["lats", "biceps"], given="said"))
    ok(own_ex.set_muscles(uid, make(uid, "yorb row"), ["lats", "middle back", "lower back"],
                          ["biceps", "forearms", "hamstrings", "abdominals"], given="said"))
    make(uid, "zorbo press", linked_to="Bench Press")
    make(uid, "zorbo heave")
    make(uid, "padel", kind="cardio")
    says = {"zorbo fly": ["Works chest, and shoulders at half. Estimated by your AI."], "zorbo row": ["Works lats and biceps."],
            "yorb row": ["Works lats, middle back and lower back, and biceps, forearms, hamstrings and abdominals at half."],
            "zorbo press": ["Works what Bench Press works."], "zorbo heave": ["Muscles not known."], "padel": []}
    assert {name: under(client, name) for name in says} == says
