"""A lift with any name can be made, logged, read, linked and opened, and no link opens another lift: a name in any
script, of signs alone, or that differs from another only by an accent, a sign or a letter the old address dropped."""

import re
from urllib.parse import urlsplit

import pytest

from app import exercises, links, rules, services
from app.services import exercises_own as own_ex
from tests.test_weight_now_label import text
from tests.test_rebirth_activity_surfaces import call
from tests.test_rebirth_memory import ok, site, switched  # noqa: F401 - fixtures
from tests.test_web import seam, web_client  # noqa: F401 - fixtures

NAMES = ("स्क्वाट", "स्क्वाट A", "डेडलिफ्ट A", "ضغط الصدر", "深蹲", "Приседания", "ท่าสควอต", "Bench Press पॉज़", "Développé",
         "Developpe", "Développe", "Straße Sled", "💪", "🏋️ 🏋️", "!!", "C# Row", "C Row", "Press 100%", "Press 100",
         "Tug & Go", "Tug Go")


def path(link):
    return urlsplit(link).path


def test_every_name_is_made_logged_read_linked_and_opened_as_itself(site):
    client, token, uid, _ = site
    call(client, token, "log", kind="lifts", details={"sets": [{"exercise": "Bench Press", "weight_kg": 100, "reps": 5}]})
    opened = {}
    for n, name in enumerate(NAMES):
        ok(own_ex.create(uid, name, "reps", by="web"))
        weight = 41 + n
        logged = call(client, token, "log", kind="lifts",
                      details={"sets": [{"exercise": name, "weight_kg": weight, "reps": 1}]}, new_session=True)
        link = logged["links"]["progress"][name]
        read = call(client, token, "get_progress", exercise=name)
        assert read["lift"]["exercise"] == name
        view = client.get(read["links"]["view"].removeprefix("https://" + urlsplit(link).netloc))
        assert view.status_code == 200 and f"{weight} kg" in text(view.text), name
        assert services.get_progress(uid, name)["links"] == {"progress_lift": link}
        page = client.get(path(link))
        assert page.status_code == 200, name
        body = text(page.text)
        assert f"{name} " in body and f"{weight} kg" in body and "100 kg" not in body, name
        opened[path(link)] = name
    assert len(opened) == len(NAMES) and "/progress/bench-press" not in opened
    listed = client.get("/progress").text
    for address, name in opened.items():
        assert f'<a href="{address}">' in listed, name
    # the own exercises page links each to its page too
    mine = client.get("/settings/exercises").text
    assert all(f'"{address}"' in mine for address in opened) and '"/progress/"' not in mine


def test_the_lists_own_addresses_are_unchanged():
    for name in (*exercises.BY_NAME, *exercises.ALIASES, *exercises.WORDS):
        assert links.slug(name) == links.bare(name) != ""


def test_two_names_with_one_address_are_one_name_to_the_matcher():
    held = {}
    for name in (*exercises.BY_NAME, *NAMES, "Bench, Press", "Bench (Press)", "Row_A", "Row A", "e\u0301", "\u00e9"):
        other = held.setdefault(links.slug(name), name)
        assert rules.name_key(other) == rules.name_key(name), (other, name)
        assert re.fullmatch(r"[a-z0-9-]*(~[0-9a-f]{12})?", links.slug(name)) and links.slug(name)


def test_a_link_given_out_before_opens_its_lift_or_lets_the_person_pick(site):
    client, token, uid, _ = site
    for name in ("Développé", "स्क्वाट A", "Zorbo#Row"):
        ok(own_ex.create(uid, name, "reps", by="web"))
    for old, name in (("d-velopp", "Développé"), ("a", "स्क्वाट A"), ("zorbo-row", "Zorbo#Row")):
        page = client.get(f"/progress/{old}")
        assert page.status_code == 200 and name in text(page.text)
    ok(own_ex.create(uid, "डेडलिफ्ट A", "reps", by="web"))  # two lifts now fit the old address: neither is opened
    page = client.get("/progress/a", follow_redirects=False)
    assert page.status_code == 303 and path(page.headers["location"]) == "/progress"
    assert "Bench Press" in text(client.get("/progress/bench-press").text)
    assert client.get("/progress/no-such-lift").status_code == 404


def test_a_blank_name_has_no_link():
    for name in ("", "!!", "  "):
        with pytest.raises(ValueError):
            links.page("progress_lift", lift=name)
