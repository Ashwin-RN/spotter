"""The test notebook: 200 notes of one made-up person, dated from one fixed day (contract one-read, D and J). No line is
anybody's.

notes() gives them as memory.save takes them, the same 200 each time. 196 hold on DAY and 4 have ended. Of those that hold, 8
are limits, 5 aims, 3 things tried, 4 passing remarks and 176 facts: 8 about each of 22 subjects. keep() saves them."""
from datetime import date, timedelta

DAY = date(2026, 12, 27)
CHANGED = "until changed"

LIMITS = (
    ("No overhead pressing, my left shoulder pinches", ["shoulder"], []), ("I do not eat meat", ["food"], []),
    ("Never bring up calories with me", ["food"], ["calories"]), ("No whey, it upsets my stomach", ["food", "whey"], []),
    ("No running on hard ground, for the knee", ["knee", "run"], []), ("Nothing after 9 in the evening", ["workouts"], []),
    ("No barbell at home, only dumbbells", ["kit", "barbell"], []), ("My weight stays between us", ["weight"], []))
AIMS = (("Do a pull-up without help by the summer", ["pull up"]), ("Run 10 km without stopping", ["run"]),
        ("Sleep 7 hours on work nights", ["sleep"]), ("Feel fine in the suit at the wedding", ["wedding"]),
        ("Cook dinner at home on 4 days a week", ["food", "cooking"]))
TRYING = (("Bigger breakfast from today", ["breakfast"], 21), ("Magnesium before bed", ["sleep"], 12),
          ("Slower lowering on squats", ["squat"], 30))
PASSING = (("Sore throat since yesterday", ["throat"], 2), ("Stiff neck from the flight", ["neck"], 5),
           ("Little time this week, a deadline", ["work"], 3), ("Knee a bit sore after the hill", ["knee"], 4))
ENDED = (("No deadlifts until the back is better", "limit", ["lower back", "deadlift"], 200, 120),
         ("Try creatine", "trying", ["creatine"], 150, 90), ("Two trainings a week while the thesis runs", "fact", ["workouts"], 300, 210),
         ("Half marathon in spring", "aim", ["run"], 320, 200))
SUBJECTS = ("knee", "shoulders", "lower back", "bench press", "squat", "deadlift", "row", "run", "cycling", "swimming", "sleep",
            "food", "protein", "water", "steps", "weight", "workouts", "work", "travel", "gym", "wedding", "family")
FACTS = ("The first thing I would say about {}: mornings suit it best", "For {}, I keep to what worked last winter",
         "With {}, two easy weeks come before a hard one", "My brother and I talk about {} on Sundays",
         "I read a book on {} and kept one page of it", "On {}, short and often beats long and rare for me",
         "When it rains I leave {} for the next day", "I like to plan {} on paper, not on a screen")


def notes() -> list[dict]:
    """Each as {text, kind, about, lasts, date} and, where it has one, unsaid or ended (the day it stopped being so)."""
    out = [{"text": text, "kind": "limit", "about": about, "days": 40 + n, **({"unsaid": unsaid} if unsaid else {})}
           for n, (text, about, unsaid) in enumerate(LIMITS)]
    out += [{"text": text, "kind": "aim", "about": about, "days": 60 + n} for n, (text, about) in enumerate(AIMS)]
    out += [{"text": text, "kind": "trying", "about": about, "days": days} for text, about, days in TRYING]
    out += [{"text": text, "kind": "fact", "about": about, "days": days, "lasts": "passing"} for text, about, days in PASSING]
    out += [{"text": text, "kind": kind, "about": about, "days": days, "ended": (DAY - timedelta(days=ended)).isoformat()}
            for text, kind, about, days, ended in ENDED]
    out += [{"text": fact.format(subject), "kind": "fact", "about": [subject], "days": 70 + n * len(FACTS) + k}
            for n, subject in enumerate(SUBJECTS) for k, fact in enumerate(FACTS)]
    return [{"lasts": CHANGED, **{k: v for k, v in note.items() if k != "days"},
             "date": (DAY - timedelta(days=note["days"])).isoformat()} for note in out]


def keep(user_id: int, some=None) -> dict[str, int]:
    """Saves them, or some of them, through the notes service, and gives {the text: the id}."""
    from app import db
    from app.memory_store import MemoryNote
    from app.services import memory
    ids = {}
    for note in notes() if some is None else some:
        ended = note.get("ended")
        saved = memory.save(user_id, {**{k: v for k, v in note.items() if k != "ended"}, "allow_repeat": True}, "web")
        assert "error" not in saved, (note, saved)
        ids[note["text"]] = saved["id"]
        if ended:
            with db.session_scope() as s:
                row = s.get(MemoryNote, saved["id"])
                row.state, row.ended_on = "resolved" if note["kind"] in ("limit", "fact") else "done", date.fromisoformat(ended)
    return ids
