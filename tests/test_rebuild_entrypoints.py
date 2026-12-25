import json
import re
from datetime import datetime, timezone

import pytest
from sqlalchemy import func, select

from app import db, services
from app.context_models import climbs
from app.models import Bodyweight
from app.services import account, export
from tests.conftest import claims, rpc, sign
from tests.test_web import only_user, seam, sign_in, web_client


_POLICY = dict(operator_name="Synthetic Pilot", operator_city="Testpur",
               operator_state="Test State", contact_email="test@example.com")
_TODAY = datetime(2026, 12, 17, 12, tzinfo=timezone.utc)


def _field(response, name):
    hit = re.search(r'name="' + re.escape(name) + r'" value="([^"]+)"', response.text)
    assert hit is not None, response.status_code
    return hit.group(1)


def _post(client, path, form, *, files=None):
    page = client.get(path)
    return client.post(path, data={"csrf_token": _field(page, "csrf_token"), "key": _field(page, "key"),
                                   **form}, files=files)


def _call(client, token, tool, **arguments):
    response = rpc(client, "tools/call", {"name": tool, "arguments": arguments}, token=token)
    assert response.status_code == 200
    return response.json()["result"]


def _count(model):
    with db.new_session() as s:
        return s.scalar(select(func.count()).select_from(model))


@pytest.mark.old_side
def test_first_party_context_to_mcp_and_back_to_erase(web_client, make_user, monkeypatch):
    monkeypatch.setattr(db, "utcnow", lambda: _TODAY)
    client = web_client(rebuild_enabled=True, **_POLICY)
    sign_in(client)
    person = only_user()
    other = make_user(time_zone="UTC")
    assert other.id != person.id
    path = "/settings/context"
    assert client.get(path).status_code == 200
    assert client.post(path, data={"action": "permissions", "retain": "yes"}).status_code == 403
    assert _post(client, path, {"action": "permissions", "retain": "yes", "share": "yes",
                                "confirmed": "yes"}).status_code == 303
    content = {"action": "create", "kind": "constraint", "scope": "Bench Press",
               "text": "Left shoulder discomfort", "confirmed": "yes"}
    assert _post(client, path, content).status_code == 303
    token = sign(claims(sub=person.subject))
    found = _call(client, token, "review_context", job="plateau", exercise="Bench Press")
    assert found["structuredContent"]["evidence"]["context"][0]["text"] == "Left shoulder discomfort", found
    assert "Left shoulder" not in json.dumps(_call(client, sign(claims(sub=other.subject)),
                                                    "review_context", job="plateau", exercise="Bench Press"))
    exported = export.export_data(person.id)["files"]
    assert "Left shoulder" in exported["athlete_context.json"].decode()
    assert "Left shoulder" in exported["context_notes.csv"]
    assert "fingerprint" not in exported["context_actions.csv"]
    assert _post(client, path, {"action": "permissions", "retain": "yes", "confirmed": "yes"}).status_code == 303
    assert _call(client, token, "review_context", job="plateau", exercise="Bench Press")[
        "structuredContent"]["evidence"]["context"] == []
    result = account.purge(person.id)
    assert result["purged"]
    assert "athlete_context.json" not in export.export_data(person.id)["files"]


@pytest.mark.old_side
def test_multipart_preview_confirm_and_climbing_read(web_client, monkeypatch):
    monkeypatch.setattr(db, "utcnow", lambda: _TODAY)
    client = web_client(rebuild_enabled=True, **_POLICY)
    sign_in(client)
    person = only_user()
    token = sign(claims(sub=person.subject))
    assert _post(client, "/settings", {"time_zone": "UTC"}).status_code == 303
    path = "/settings/import"
    payload = b"date,kind,weight\n2026-12-16,bodyweight,80\n"
    preview = _post(client, path, {"action": "preview", "source": "generic", "weight_unit": "kg"},
                    files={"csv": ("synthetic.csv", payload, "text/csv")})
    assert preview.status_code == 200, preview.text
    assert _count(Bodyweight) == 0
    assert _post(client, path, {"action": "confirm", "token": _field(preview, "token")}).status_code == 200
    assert _count(Bodyweight) == 1
    assert _post(client, "/settings/climbing", {"date": "2026-12-17", "scale": "V", "grade": "V3",
                                               "attempts": "2", "completed": "yes", "confirmed": "yes"}).status_code == 303
    found = _call(client, token, "review_context", job="climbing", start="2026-12-10", end="2026-12-17")
    assert found["structuredContent"]["evidence"]["groups"][0]["attempts"] == 2, found
    timeline = _call(client, token, "review_context", job="timeline", start="2026-12-10", end="2026-12-17")
    assert timeline["structuredContent"]["evidence"]["entries"][0]["kind"] == "bodyweight", timeline
    assert _count(climbs) == 1
    account.purge(person.id)
    assert _count(climbs) == 0


@pytest.mark.old_side
def test_ambiguous_weigh_in_then_exact_user_confirmation(web_client, monkeypatch):
    monkeypatch.setattr(db, "utcnow", lambda: _TODAY)
    client = web_client(rebuild_enabled=True, **_POLICY)
    sign_in(client, zone=None)  # the page's own form for the zone holds the key the last post sends
    person = only_user()
    token = sign(claims(sub=person.subject))
    services.log_bodyweight(person.id, {"kg": 80, "date": "2026-12-16"}, "web")
    args = {"on": "2026-12-17", "kg": 90}
    ambiguous = _call(client, token, "record_precision", kind="ambiguous", key="ambiguous-1", **args)
    assert ambiguous["structuredContent"]["error"] == "ambiguous_log_intent", ambiguous
    pending = _call(client, token, "record_precision", kind="bodyweight", key="unusual-1", **args)
    assert pending["structuredContent"]["error"] == "ask_first", pending
    assert "confirmation" not in pending["structuredContent"] and _count(Bodyweight) == 1
    path = "/settings/weigh-in-confirm"
    proof = _field(client.get(path), "proposal")
    assert _post(client, path, {"proposal": proof}).status_code == 303
    assert _count(Bodyweight) == 2
    assert _post(client, path, {"proposal": proof}).status_code == 400
    assert _count(Bodyweight) == 2


def test_feature_flag_does_not_change_default_tool_list(http, token_for):
    tools = rpc(http, "tools/list", token=token_for()).json()["result"]["tools"]
    assert not {"review_context", "query_context", "record_precision"} & {tool["name"] for tool in tools}
