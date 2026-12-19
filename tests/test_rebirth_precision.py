"""Reproduce the inherited post-commit reply failure through an authenticated SDK session."""
import asyncio

from sqlalchemy import func, select

from app import config, context_precision, db
from app.main import create_app
from app.models import LiftSet
from tests.test_rebirth_channels import connection, invoke
from tests.test_rebirth_weight import DAY, switched


def test_numbered_set_invalid_reply_rolls_back_before_real_retry(switched, provider, make_user, monkeypatch):
    user = make_user(time_zone="UTC")
    app = create_app(config.get_settings(), fetch=provider.fetch)
    record = context_precision.record
    observed = []

    def broken_reply(*args, **kwargs):
        result = record(*args, **kwargs)
        observed.append(len(result["session"]["sets"]))
        return {**result, "id": "invalid-result"}

    def count():
        with db.new_session() as session:
            return session.scalar(select(func.count()).select_from(LiftSet))

    async def scenario():
        async with app.router.lifespan_context(app):
            async with connection(app, user.subject, True) as client:
                first = await invoke(client, "log", kind="lifts", key="first-squat",
                                     parts=[{"movement": "Back Squat", "weight_kg": 100, "reps": 5}])
                request = dict(kind="set", on=DAY, key="append-squat", exercise="Back Squat",
                               kg=100, reps=5, session_id=first["id"], set_number=2)
                with monkeypatch.context() as fault:
                    fault.setattr(context_precision, "record", broken_reply)
                    result = await invoke(client, "record_precision", **request)
                    assert result["error"] == "internal_error"
                    assert observed == [2] and count() == 1
                saved = await invoke(client, "record_precision", **request)
                assert saved["id"] == first["id"] and saved["duplicate"] is False
                assert [s["set_number"] for s in saved["session"]["sets"]] == [1, 2]
                assert await invoke(client, "record_precision", **request) == saved
                assert count() == 2

    asyncio.run(asyncio.wait_for(scenario(), 60))
