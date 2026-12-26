"""What is offered once to a person in each AI app they use Spotter through (contract first-time-set-up.md, piece 9): that this
app use Spotter for their diet and exercise in all their chats. It goes out with the first answer the app gets, whatever was
asked, as an app that never opens whoami would never bring it up. The app asks the person, and what it does on their answer is
between the two of them: Spotter is not told, and never asks again in that app.

new(user_id, client_id) -> bool        whether this app never got an answer for this person. A read.
met(user_id, client_id) -> str | None  this app got one: kept, and what to end that answer's reply with. None when it was kept
                                       before, by another call of the same moment too.

An app is known by the id it signed in with, a verified claim of its token. Its SHA-256 is kept, as an id may be a whole address.
An app that signs in anew under another id is another app."""
from hashlib import sha256

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from app import db
from app.want_store import PersonApp


def _app(client_id: str) -> str:
    return sha256(client_id.encode("utf-8")).hexdigest()


def new(user_id: int, client_id: str) -> bool:
    with db.new_session() as s:
        return s.scalar(select(PersonApp.id).where(PersonApp.user_id == user_id, PersonApp.app == _app(client_id))) is None


def met(user_id: int, client_id: str) -> str | None:
    from app import agent_text
    try:
        with db.session_scope() as s:
            s.add(PersonApp(user_id=user_id, app=_app(client_id), at=db.utcnow()))
    except IntegrityError:
        return None
    return agent_text.FIRST_USE
