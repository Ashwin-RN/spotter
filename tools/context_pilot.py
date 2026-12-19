import json
import sqlite3
import sys
from contextlib import closing, redirect_stdout
from datetime import timedelta
from decimal import Decimal
from pathlib import Path
from tempfile import TemporaryDirectory

from alembic import command
from alembic.config import Config

from app import config, db, exercises, services, users
from app.context_examples import Climb, FoodLog, climbing_progress, repeat_food
from app.context_pilot import ContextRecord, PlanCoverage, plateau
from app.context_trace import PilotTrace
from app.context_write_guard import ContextWriteGuard, WriteRejected
from app.models import User
from app.services import consent


def _seed(athlete):
    today = users.today_for(athlete)
    for ago in (28, 14, 0):
        date = today - timedelta(days=ago)
        result = services.log_lifts(athlete.id, {"date": date.isoformat(), "sets": [
            {"exercise": "Bench Press", "weight_kg": 80, "reps": 5},
        ]}, "web")
        if "error" in result:
            raise RuntimeError(result["error"])
    return today


def _example(database_path: Path) -> dict:
    address = "sqlite:///" + database_path.as_posix()
    settings = config.Settings(authkit_domain="example.authkit.app",
                               mcp_resource_url="https://spotter.example.com/mcp", database_url=address)
    config.use_settings(settings)
    try:
        alembic = Config(str(config.ROOT / "alembic.ini"))
        alembic.attributes.update(database_url=address, skip_logging=True)
        with redirect_stdout(sys.stderr):
            command.upgrade(alembic, "head")
        with db.session_scope() as session:
            exercises.sync(session)
            athlete = User(provider=settings.auth_provider, subject="synthetic_athlete", time_zone="UTC")
            session.add(athlete)
        consent.agree(athlete.id, consent.BOXES)
        today = _seed(athlete)
        start = today - timedelta(days=28)
        records = (
            ContextRecord(athlete.id, "constraint", "Bench Press", "Pressing bothers my shoulder", today),
            ContextRecord(athlete.id, "source", "all", "Oura", today, source_domain="sleep"),
            ContextRecord(athlete.id, "intention", "Bench Press", "Old video cue", start, start),
        )
        bench = plateau(athlete.id, "Bench Press", records=records,
                        plan=PlanCoverage(athlete.id, "Bench Press", start, today, 5, 3), gap="sleep")
        if "error" in bench:
            raise RuntimeError(bench["error"])
        climbs = climbing_progress((
            Climb(start, "V", "V3", 3, True),
            Climb(today, "V", "V3", 1, True),
            Climb(today, "Font", "6A", 2, False),
        ), start=start, end=today)
        logs = (FoodLog(start, "dish-1", "Paneer bowl", "Sample cafe",
                        Decimal("1"), "bowl", Decimal("420"), "previous estimate", True),)
        food = [repeat_food(logs, name="Paneer bowl")]
        food.append(repeat_food(logs, name="Paneer bowl", confirmed_food_id="dish-1"))
        food.append(repeat_food(logs, name="Paneer bowl", confirmed_food_id="dish-1",
                                amount=Decimal("1.5"), unit="bowl"))
        baseline = services.get_progress(athlete.id, "Bench Press")
        events = [
            PilotTrace("progress.plateau", ("progress", "plan", "context", "coverage"),
                       "needs_input" if bench["follow_up"] else "ok", bench["playbook_version"]).event(),
            PilotTrace("progress.climbing", ("climb_grades",), "ok").event(),
            PilotTrace("food.repeat", ("food_basis",), "ok").event(),
        ]
        return {"baseline": baseline["summary"], "bench": bench, "climbing": climbs,
                "repeat_food": food, "sample_traces": events}
    finally:
        db.dispose()
        config.use_settings(None)


def _write_check() -> dict:
    with closing(sqlite3.connect(":memory:")) as db:
        guard = ContextWriteGuard(db)
        guard.set_permission(1, allowed=True)
        first = guard.write(1, 1, "create", "one", "example", expected_revision=0, value="Initial fixture")
        repeat = guard.write(1, 1, "create", "one", "example", expected_revision=0, value="Initial fixture")
        try:
            guard.write(1, 1, "edit", "two", "example", expected_revision=0, value="Stale fixture")
        except WriteRejected as err:
            stale = str(err)
        else:
            raise RuntimeError("stale edit was allowed")
        return {"duplicate_reused_receipt": first == repeat, "stale_edit": stale, "revision": first.revision}


def main():
    with TemporaryDirectory(prefix="spotter-context-pilot-") as directory:
        out = _example(Path(directory) / "synthetic.db")
        out["write_check"] = _write_check()
        print(json.dumps(out, ensure_ascii=True, indent=2))


if __name__ == "__main__":
    main()
