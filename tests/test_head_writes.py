"""A request that is not a POST never runs a page's write (contract head-writes.md).

Starlette answers HEAD on every route that takes GET, and HEAD passes the CSRF check as a read. So a signed-in
HEAD to a page that takes GET and POST must be answered as its GET is, and write nothing: no row, no logged call,
no sign-in deleted at the provider. The provider seam is replaced in every test, so nothing touches the network.
"""

from datetime import timedelta

import pytest
from sqlalchemy import select
from starlette.routing import Route

from app import db, services
from app.models import Base, CallLog, User
from tests.live import Bodyweight, Goal, SavedFood

from .test_web import client, only_user, seam, session_of, sign_in, stock, today_of, user_count, web_client  # noqa: F401
from .test_web_account import provider_delete, signed  # noqa: F401 - fixtures


def every_row() -> dict[str, list[tuple]]:
    """Every row of every table, as plain tuples: a write of any kind shows as a change here."""
    with db.session_scope() as s:
        return {table.name: sorted(tuple(map(repr, row)) for row in s.execute(select(table)).all())
                for table in Base.metadata.sorted_tables}


def head(client, path: str, **data):
    """A HEAD with a form body: a write branch that reads the form would get these fields."""
    if not data:
        return client.head(path)
    return client.request("HEAD", path, data={**data, "csrf_token": session_of(client)["csrf"]})


def a_food() -> dict:
    return {"name": "Idli", "serving_label": "1 idli", "kcal_per_serving": "58"}


def a_goal(user: User) -> dict:
    # A date after the person's today, worked out from it: no test depends on the real date.
    return {"kind": "bodyweight", "target_value": "75", "start_value": "80",
            "target_date": (today_of(user) + timedelta(days=90)).isoformat()}


# ---------------------------------------------------------------- Delete my account

def test_a_signed_in_head_to_delete_my_account_deletes_nothing(signed, provider_delete):
    stock(only_user())
    user = only_user()
    weigh_ins = [w.id for w in session_rows(Bodyweight, user.id)]
    want = signed.get("/settings/delete").status_code
    before = every_row()
    r = head(signed, "/settings/delete")
    assert r.status_code == want == 200
    assert provider_delete["subjects"] == []  # the sign-in at the provider is not deleted
    assert user_count() == 1 and only_user().id == user.id
    assert [w.id for w in session_rows(Bodyweight, user.id)] == weigh_ins and weigh_ins
    assert every_row() == before
    assert session_of(signed).get("csrf")  # the session is not cleared
    assert signed.get("/settings").status_code == 200  # still signed in


def session_rows(model, user_id: int) -> list:
    with db.session_scope() as s:
        return list(s.scalars(select(model).where(model.user_id == user_id).order_by(model.id)))


# ---------------------------------------------------------------- Foods and Goals

@pytest.mark.parametrize("filled", [False, True], ids=["no form", "a valid form"])
def test_a_signed_in_head_to_foods_saves_nothing(signed, filled):
    user = only_user()
    want = signed.get("/foods").status_code
    before = every_row()
    r = head(signed, "/foods", **(a_food() if filled else {}))
    assert r.status_code == want == 200
    assert session_rows(SavedFood, user.id) == []
    assert session_rows(CallLog, user.id) == []  # no web write is logged, not even a refused one
    assert every_row() == before


@pytest.mark.parametrize("filled", [False, True], ids=["no form", "a valid form"])
def test_a_signed_in_head_to_goals_sets_nothing(signed, filled):
    user = only_user()
    want = signed.get("/goals").status_code
    before = every_row()
    r = head(signed, "/goals", **(a_goal(user) if filled else {}))
    assert r.status_code == want == 200
    with db.session_scope() as s:
        assert s.scalars(select(Goal).where(Goal.user_id == user.id)).all() == []
    assert session_rows(CallLog, user.id) == []
    assert every_row() == before


def test_the_valid_forms_do_save_when_posted(signed):
    """The forms the HEADs above carry are ones a POST saves, so a HEAD that saved nothing was not merely refused."""
    user = only_user()
    for path, data in (("/foods", a_food()), ("/goals", a_goal(user))):
        r = signed.post(path, data={**data, "csrf_token": session_of(signed)["csrf"]})
        assert r.status_code == 303, (path, r.text)
    assert [f.name for f in session_rows(SavedFood, user.id)] == ["Idli"]
    with db.session_scope() as s:
        assert len(s.scalars(select(Goal).where(Goal.user_id == user.id)).all()) == 1


# ---------------------------------------------------------------- every route that takes GET and POST (H2)

# The routes known today to take GET and POST: the walk must reach each of them.
KNOWN = {"/settings", "/foods", "/foods/{food_id}/edit", "/entries/{kind}/{entry_id}/edit", "/goals",
         "/settings/delete", "/consent", "/settings/stop-health"}  # consent-and-policy.md, K4


def test_every_route_that_takes_get_and_post_writes_nothing_on_a_signed_in_head(signed, provider_delete):
    """Walks the built app's routes, not a list kept by hand, so a new route that branches on GET is caught. Each
    path's parameters are filled with a real entry, so its GET is the page itself (200), not a 404 or a redirect."""
    user = only_user()
    stocked = stock(user)
    roti = services.save_food(user.id, {"name": "Roti", "serving_label": "1 roti", "kcal_per_serving": 120}, "claude")
    assert "error" not in roti, roti
    values = {"food_id": str(roti["id"]), "kind": "bodyweight", "entry_id": str(stocked["weigh_in"])}
    walked = [r for r in signed.app.routes if isinstance(r, Route) and r.methods and {"GET", "POST"} <= r.methods]
    assert KNOWN <= {r.path for r in walked}, sorted(r.path for r in walked)
    # Delete my account last: on a handler that deletes, every page after it would only redirect.
    walked.sort(key=lambda r: r.path == "/settings/delete")
    faults = []
    for route in walked:
        missing = set(route.param_convertors) - set(values)
        assert not missing, f"{route.path}: give the walk a real value for {sorted(missing)}"
        path = route.path.format(**values)
        got = signed.get(path)
        if got.status_code != 200:
            faults.append((path, "GET", got.status_code))
            continue
        before = every_row()
        r = signed.head(path)
        if r.status_code != got.status_code:
            faults.append((path, "HEAD status", r.status_code))
        if every_row() != before:
            faults.append((path, "rows changed"))
        if provider_delete["subjects"]:
            faults.append((path, "sign-in deleted at the provider"))
            provider_delete["subjects"].clear()
    assert faults == []
