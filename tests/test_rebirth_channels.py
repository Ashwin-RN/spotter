"""Local authenticated handoff, ordering and authority at the Stage 2 boundary."""
import asyncio
from contextlib import asynccontextmanager
import json
import re

import httpx2
from mcp.client.session import ClientSession
from mcp.client.streamable_http import streamable_http_client
from sqlalchemy import select

from app import config, db, services, weight_store
from app.main import create_app
from app.services import consent, progress, weight
from tests.conftest import claims, sign, RESOURCE
from tests.test_rebirth_weight import DAY, person, switched, weigh
from tests.test_web import only_user, post, seam, sign_in, web_client


@asynccontextmanager
async def connection(app, subject, modern):
    auth = sign(claims(sub=subject), seed=False)
    async with httpx2.AsyncClient(transport=httpx2.ASGITransport(app=app),
                                  headers={"Authorization": f"Bearer {auth}"}) as client:
        async with streamable_http_client(RESOURCE, http_client=client) as streams:
            async with ClientSession(*streams) as session:
                if modern:
                    await session.discover()
                else:
                    await session.initialize()
                tools = await session.list_tools()
                assert {"write_log", "edit_entry", "read_log"} <= {tool.name for tool in tools.tools}
                yield session


async def invoke(session, name, **arguments):
    result = await session.call_tool(name, arguments)
    assert result.structured_content == json.loads(result.content[0].text)
    return result.structured_content


def test_sdk_handoff(switched, provider, make_user):
    u = make_user(time_zone="UTC")
    app = create_app(config.get_settings(), fetch=provider.fetch)

    async def scenario():
        async with app.router.lifespan_context(app):
            async with connection(app, u.subject, False) as old, connection(app, u.subject, True) as current:
                assert old.protocol_version != current.protocol_version
                request = dict(kind="bodyweight", details={"kg": 80}, key="legacy-key")
                original = await invoke(old, "log", **request)
                entry = (await invoke(current, "get_log"))["days"][0]["readings"][0]
                assert entry["id"] == original["id"]
                edit = await invoke(current, "edit_entry", kind="bodyweight", entry_id=entry["id"], kg=81,
                                    revision=entry["revision"], key="modern-edit")
                assert edit["after"]["revision"] == 2
                assert await invoke(old, "log", **request) == original
                assert (await invoke(old, "get_log"))["days"][0]["weigh_in"]["kg"] == 81
                consent.take_back(u.id, "assistant")
                assert (await invoke(old, "log", **request))["error"] == "consent_required"
                assert (await invoke(current, "get_log"))["error"] == "consent_required"

    asyncio.run(asyncio.wait_for(scenario(), 60))


def test_day_order_and_projection(person):
    late = weigh(person, 80, occurred_at=DAY + "T19:00:00+05:30")
    early = weigh(person, 81, occurred_at=DAY + "T05:00:00+05:30")
    assert early["trend"]["latest"]["kg"] == 80
    third = weigh(person, 82)
    day = services.get_log(person)["days"][0]
    assert [r["id"] for r in day["readings"]] == [early["id"], late["id"], third["id"]]
    assert day["mean_kg"] == 81
    assert progress.bodyweight_view(person)["bodyweight"] is None  # three readings of one day are one point
    weigh(person, 80.5, on="2026-12-16")
    chart = progress.bodyweight_view(person)["bodyweight"]
    assert [p["kg"] for p in chart["points"]] == [80.5, 82]  # a day's last weigh-in
    assert chart["latest"]["kg"] == 82
    assert services.get_trends(person)["bodyweight"]["now"] == 82
    assert "error" in weigh(person, 81, occurred_at=DAY + "T23:00:00-08:00")


def test_page_confirmation_is_bound_to_web_and_its_owner(switched, web_client, make_user):
    client = web_client(**switched[0])
    sign_in(client)
    user = only_user()
    services.update_settings(user.id, {"time_zone": "UTC"}, "web")
    weigh(user.id, 80)
    response = post(client, f"/day/{DAY}/weigh-in", kg="90", mode="reading", key="weight-web")
    assert response.status_code == 200
    token = re.search('name="proposal" value="([^"]+)"', response.text).group(1)
    assert "error" in weight.resolve(user.id, token, "confirm", "claude")
    assert "error" in weight.resolve(make_user(time_zone="UTC").id, token, "confirm", "web")
    for _ in range(2):
        assert post(client, "/settings/weigh-in-confirm", action="confirm", proposal=token,
                    key="web-confirm").status_code == 303
    assert services.get_log(user.id)["totals"]["weigh_ins"] == 2


def test_revisions_and_proposal_purge(person):
    entry_id = weigh(person, 80)["id"]
    for i in range(12):
        result = services.edit_entry(person, "bodyweight", entry_id, {"kg": 81 - i % 2}, "web")
        assert result["after"]["revision"] == i + 2
    assert weigh(person, 95)["proposal"]
    with db.new_session() as s:
        assert len(s.execute(select(weight_store.history)).all()) == 10
    from app.services import account
    rows = account.purge(person)["rows"]
    assert rows["weight_reading"] == 1 and rows["weight_revision"] == 10 and rows["weight_proposal"] == 1
    with db.new_session() as s:
        for table in (weight_store.history, weight_store.pending, weight_store.readings):
            assert not s.execute(select(table)).first()

