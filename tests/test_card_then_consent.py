"""The last thing before an answer leaves is the check that it may: a card reads the record after the words are worked out, so a
person who takes sharing back while it is drawn gets neither sent. Synthetic data only; no network; in-process clients only."""

from app import mcp_server
from app.services import consent
from tests.conftest import claims, rpc, sign
from tests.test_rebirth_memory import choose, switched  # noqa: F401 - fixtures
from tests.test_web import only_user, seam, sign_in, web_client  # noqa: F401 - fixtures


def test_a_yes_taken_back_while_a_card_is_drawn_keeps_the_answer_and_the_card_back(switched, web_client, monkeypatch):  # noqa: F811
    options, _ = switched
    client = web_client(**options, cards=True)
    sign_in(client)
    user = only_user()
    token = sign(claims(sub=user.subject), seed=False)
    taken_back = {"get_figures": ({"show": ["weight"]}, lambda: choose(user.id, True, False)),  # the private notes' own
                  "get_log": ({}, lambda: consent.take_back(user.id, "assistant"))}
    choose(user.id, True, True)
    for function, (sent, take_back) in taken_back.items():
        draw, *rest = mcp_server.CARDS[function]

        def reply() -> dict:
            return rpc(client, "tools/call", {"name": function, "arguments": sent}, token=token).json()["result"]

        def meanwhile(*given):
            draw(*given), take_back()
            return {"card": {"parts": []}}
        assert "error" not in reply()["structuredContent"]
        with monkeypatch.context() as patched:
            patched.setitem(mcp_server.CARDS, function, (meanwhile, *rest))
            late = reply()
        assert late["structuredContent"].get("error") == "consent_required" and not late.get("_meta"), (function, late)
