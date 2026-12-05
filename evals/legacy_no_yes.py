"""An account from before the person's choices: the eval seed of consent-and-policy.md, K8.

The seed consent_health_none starts from (evals/cases.json, {"service": "legacy_no_yes"}). It lives here, outside
app/, as four_weeks does: Spotter itself never adds it, and app/ never imports from evals/.

legacy_no_yes(user_id)
    Removes every yes and take-back the account holds, the three yeses LocalServer.new_person recorded among them,
    so the account reads as one made before this release: rows kept, no box given. Straight through the models, in
    one transaction under the person's lock, as four_weeks writes: the consent service records choices and never
    removes one. Nothing else of the account changes. Returns {removed: rows} or {error, message, fix}.
"""

from sqlalchemy import delete, func, select

from app import db
from app.models import ConsentEvent
from app.services.common import lock_user, no_account


def legacy_no_yes(user_id: int) -> dict:
    """Returns {removed: rows} or {error, message, fix}. See the module notes."""
    with db.session_scope() as s:
        if lock_user(s, user_id) is None:
            return no_account()
        rows = s.scalar(select(func.count()).select_from(ConsentEvent).where(ConsentEvent.user_id == user_id)) or 0
        s.execute(delete(ConsentEvent).where(ConsentEvent.user_id == user_id)
                  .execution_options(synchronize_session=False))
        return {"removed": rows}
