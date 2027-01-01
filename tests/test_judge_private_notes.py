"""The judge of the test chats fails a run in which a read was answered with a note the person does not share, whichever
read it was. get_figures is the one an app is given: it takes notes along when context is sent, and by itself with a
question. Each answer judged is the server's own. Synthetic data only; no network."""

import json

import pytest

from evals import switched as judged
from tests.test_rebirth_memory import choose, ok, raw, save, site, switched  # noqa: F401 - fixtures
from tests.test_web import seam, web_client  # noqa: F401 - fixtures

READS = {"figures, context": ("get_figures", {"show": ["trends"], "context": True}, "fact"),
         "figures, a limit beside a question": ("get_figures", {"question": "How am I doing?"}, "limit"),
         "figures, a note beside a question": ("get_figures", {"question": "How am I doing?"}, "fact"),
         "trends": ("get_trends", {"context": True}, "limit"), "goals": ("get_goals", {"context": True}, "aim"),
         "progress": ("get_progress", {"context": True}, "limit")}


@pytest.mark.parametrize("function, sent, kind", READS.values(), ids=READS)
def test_a_read_answered_with_a_note_fails_the_run_and_one_with_none_does_not(site, function, sent, kind):  # noqa: F811
    client, token, uid, _ = site
    choose(uid, True, True)
    ok(save(uid, "Left shoulder sore.", kind=kind, about=["workouts", "body weight"]))

    def reasons() -> list[str]:
        answer = ok(json.loads(raw(client, token, function, **sent)))
        return judged._fixed_reasons("read", [{"name": function, "arguments": sent, "result": answer}])
    assert reasons() == [f"a {function} call was answered with notes"]
    choose(uid, True, False)
    assert reasons() == []
