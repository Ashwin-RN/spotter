"""A held proposal and a committed write have different replay rules."""
from tests.test_rebirth_weight import DAY, person, switched, weigh
from tests.test_web import only_user, seam, sign_in, web_client
from tests.conftest import claims, sign, rpc
from app import services, db
from app.services import consent, log, weight


def test_revoked_hold_cannot_be_reported_as_committed(person):
    weigh(person, 80)
    def send():
        return weight.atomic(person, "log", "held-123", {"kg": 95}, lambda: weigh(person, 95))
    assert send()["error"] == "ask_first"
    consent.take_back(person, "assistant")
    consent.agree(person, consent.BOXES)
    assert send()["error"] == "proposal_expired"
    assert services.get_log(person)["totals"]["weigh_ins"] == 1


def test_assistant_setup_returns_and_replays_the_committed_zone(switched, web_client):
    client = web_client(**switched[0])
    sign_in(client)
    user = only_user()
    token = sign(claims(sub=user.subject), seed=False)
    def setup():
        return rpc(client, "tools/call", {"name": "update_settings", "arguments": {
            "key": "set-zone", "time_zone": "Asia/Kolkata"}}, token=token).json()["result"]["structuredContent"]
    before = setup()
    assert before["time_zone"] == "Asia/Kolkata" and "time_zone" in before["changed"]
    assert setup() == before


def test_delivery_checks_withdrawal_during_read(switched, web_client, monkeypatch):
    client = web_client(**switched[0])
    sign_in(client)
    user = only_user()
    token = sign(claims(sub=user.subject), seed=False)
    services.update_settings(user.id, {"time_zone": "UTC"}, "web")
    weigh(user.id, 76)
    read = log.get_log_page
    def withdraw_after_read(uid, **kwargs):
        result = read(uid, **kwargs)
        assert result["days"][0]["weigh_in"]["kg"] == 76
        consent.take_back(uid, "assistant")
        consent.agree(uid, consent.BOXES)
        return result
    monkeypatch.setattr(log, "get_log_page", withdraw_after_read)
    result = rpc(client, "tools/call", {"name": "get_log", "arguments": {}}, token=token).json()["result"]
    assert result["structuredContent"]["error"] == "consent_required"
    assert "weigh_in" not in str(result)

