"""The shape of a card (docs/contracts/card-says.md), read as a stranger would: faults(card) names each thing on it that is not so, with
every sum worked out again. SPOILED: a card of tests/fixtures/card_says/cards.json by its name, and what makes it wrong."""
import re
from datetime import date

EACH = ("day", "week", "month")   # what each mark of a line is of
KINDS = {"bars", "amounts", "sets", "line", "path", "body", "list"}
LEAST, ROWS, FIRST = 5, 5, 4
BLOCKS, UNDER, ALONE = 12, 4, 12   # blocks in a row, lines under a picture, lines on a card with none
NAME, WORDS = 64, 110   # characters
DONE = ("lift:", "routine:", "workout", "weight", "cardio", "activity:")     # what a person did, and never an estimate
COUNTED = ("pill", "tablet", "capsule", "scoop", "drop", "min", "kg", "lb", "km", "mi")
DAYS = {"1w": 7, "4w": 28, "12w": 84, "1y": 364, "all": 99999}   # app/pieces.py PERIODS


def add(*figures):
    """(the sum of the known ones, whether it is whole). None where none is known."""
    known = [f["value"] for f in figures if f and f["value"] is not None]
    return sum(known) if known else None, not any(f["estimated"] or f["without"] for f in figures if f)


def near(a, b):
    """Whether 2 numbers are the same, None too: 6.1 and 18.2 are 24.299999999999997 to a computer."""
    return a == b or None not in (a, b) and abs(a - b) < 1e-6


def can_draw(blocks):
    """Whether the sets of a lift can be drawn from its blocks."""
    return 0 < len(blocks) <= BLOCKS and all({"todo", "under"} < set(b) for b in blocks)


def faults(card, today=date(2026, 12, 30)):
    """Each fault of one card, in words. today: the day its periods count back from."""
    if "nothing" in card:
        return [] if card == {"nothing": True} else ["nothing stands with something"]
    out = [] if set(card) <= {"parts", "lines", "title", "ask", "view", "look"} else [f"a field too many: {set(card)}"]
    if not card["parts"] and not card["lines"]: out.append("an empty card")

    def figure(f, at):
        if set(f) - {"note"} != {"value", "unit", "words", "estimated", "without", "of"}: return out.append(f"{at}: not a figure")
        if f["value"] is None and f["without"] != f["of"]: out.append(f"{at}: no value, and not said to be without")
        if f["value"] is not None and f["estimated"] > abs(f["value"]) + 1e-6: out.append(f"{at}: more estimated than there is")
        if f["without"] > f["of"] or f["of"] < 1: out.append(f"{at}: counts")
        if f["estimated"] and f["unit"] in COUNTED: out.append(f"{at}: what was done is marked as an estimate")
        if f["value"] is not None and (f["estimated"] or f["without"]) and not f.get("note"): out.append(f"{at}: sounds sure")
        plain = re.fullmatch(r"(?:about )?([\d,]+(?:\.\d+)?) \D+", f["words"])   # "32 min 30 s" and "no help" are read by nobody here
        if plain and f["value"] is not None and abs(float(plain[1].replace(",", "")) - abs(f["value"])) > .5: out.append(f"{at}: words {f['words']} are not {f['value']}")

    def walk(x, at):
        if isinstance(x, dict):
            if "value" in x: figure(x, at)
            if len(x.get("name") or "") > NAME: out.append(f"{at}: a name of {len(x['name'])}")
            if "value" in x: pass
            else: [walk(v, f"{at}.{k}") for k, v in x.items()]
        elif isinstance(x, list): [walk(v, f"{at}[{i}]") for i, v in enumerate(x)]
        if isinstance(x, str) and len(x) > WORDS and not at.endswith((".text", ".view")): out.append(f"{at}: words of {len(x)}")
        if isinstance(x, str) and (";" in x or x.endswith(".") or "\u2014" in x): out.append(f"{at}: words {x}")

    def stands(row, at, *figures):
        now, whole = add(*figures)
        target, left = row["target"]["value"], row.get("left")
        if now is None:
            if left or "stands" in row: out.append(f"{at}: {row['name']} stands somewhere, and is not known")
            return
        right = "reached" if row["side"] == "reach" and now >= target - 1e-6 else "over" if row["side"] == "under" and now > target + 1e-6 else "left"
        if row["stands"] != right and not (row["stands"] == "reached" and row["side"] == "under" and now <= target and "left" not in row):
            out.append(f"{at}: {row['name']} {row['stands']}, and it is {right}")
        if left and abs(left["value"] - (0 if right == "reached" else abs(target - now))) > .01: out.append(f"{at}: {row['name']} left {left['value']}")
        if left and left["value"] and not whole and not left["words"].startswith("about "): out.append(f"{at}: {row['name']} sounds sure")

    walk(card, "card")
    if card["lines"] and not card["parts"] and len(card["lines"]) == 1: out.append("1 line alone, and it should be a part")
    if len(card["lines"]) > (UNDER if card["parts"] else ALONE): out.append(f"{len(card['lines'])} lines")
    # The sign of a new best and the words for it come together: `best` says there is a sign, and the words are never the only place it is told.
    for one, words, told in (*((part, part.get("note", ""), part["id"].startswith("lift:") and "new best" in part.get("note", "").lower()) for part in card["parts"]),
                             *((line, line.get("words", ""), bool(re.match(r"New best\b|\d+ new bests?\b", line.get("words", "")))) for line in card["lines"])):
        if told != (one.get("best") is True) or "best" in one and (one["best"] is not True or "new best" not in words.lower()): out.append(f"{one['name']}: a new best, and its sign")
    for part in card["parts"]:
        at, pic, answer = part["name"], part.get("picture"), part["answer"]
        if not {"id", "name", "answer", "compared", "next"} <= set(part) <= {"id", "name", "answer", "compared", "next", "picture", "note", "best"}: out.append(f"{at}: places {set(part)}")
        if part["id"].startswith(DONE) and answer.get("estimated"): out.append(f"{at}: what was done is marked as an estimate")
        if len(part["compared"]) > ROWS or len(part["next"]) > 3: out.append(f"{at}: too many rows")
        for row in part["compared"]:
            if "target" in row: stands(row, at, row["now"])
            if row.get("kind") == "session" and not ({"words", "when", "figure", "text", "blocks"} <= set(row) and can_draw(row["blocks"])): out.append(f"{at}: a session")
        if pic is None: continue
        if pic["kind"] not in KINDS: out.append(f"{at}: picture {pic['kind']}")
        if pic["kind"] in ("bars", "sets"):
            more = pic.get("more")
            if more and (len(pic["rows"]) != FIRST or more["count"] != len(more["rows"]) or more["count"] < 2) or len(pic["rows"]) > ROWS: out.append(f"{at}: rows and more")
            every = pic["rows"] + (more["rows"] if more else [])
            if part["id"] == "food" and "value" in answer and answer not in [row["this"] for row in every]: out.append(f"{at}: 1 figure, 2 truths")
            for row in every:
                if pic["kind"] == "sets":
                    if not can_draw(row["blocks"]): out.append(f"{at}: blocks of {row['name']}")
                    continue
                (sum_, _), day = add(row.get("before"), row["this"]), row["day"]
                if (sum_ is None) != (day["value"] is None) or sum_ is not None and abs(sum_ - day["value"]) > .01: out.append(f"{at}: the day of {row['name']}")
                if any(not near(day[k], sum(f[k] for f in (row.get("before"), row["this"]) if f)) for k in ("estimated", "without", "of")): out.append(f"{at}: the day of {row['name']} is not said whole")
                if "entries" in row and not (near(add(*(e["figure"] for e in row["entries"] if e["new"]))[0], row["this"]["value"]) and near(add(*(e["figure"] for e in row["entries"]))[0], day["value"])):
                    out.append(f"{at}: the entries of {row['name']} do not make the day")
                if "before" in row and row["before"]["unit"] != row["this"]["unit"]: out.append(f"{at}: units of {row['name']}")
                if "target" in row: stands(row, at, row.get("before"), row["this"])
        if pic["kind"] == "line":
            days = []
            for one in pic["lines"]:
                held = [p for p in one["points"] if p[1] is not None]
                days += [date.fromisoformat(p[0]) for p in held]
                if [p[0] for p in held] != sorted(p[0] for p in held): out.append(f"{at}: days out of order")
                every, none = [date.fromisoformat(p[0]) for p in one["points"]], [i for i, p in enumerate(one["points"]) if p[1] is None]
                apart = {(b - a).days for a, b in zip(every, every[1:])}
                in_breaks = [i for i in none if any(b["after"] < i and all(one["points"][k][1] is None for k in range(b["after"] + 1, i + 1)) for b in one["breaks"])]
                if one["adds"] and none and len(apart) > 1 and not apart <= {28, 29, 30, 31}: out.append(f"{at}: a day of the bars has no mark: {sorted(apart)} days apart")
                if one["adds"] and "names" not in one and (none[:1] == [0] or none[-1:] == [len(every) - 1]): out.append(f"{at}: an empty mark at an end")
                if (len(none) - len(in_breaks) + len(one.get("torn", [])) if one["adds"] else 0) - sum(int(words.split()[0]) for words in one.get("gaps", [])) not in ((0, 1) if one.get("going") and none[-1:] == [len(every) - 1] else (0,)): out.append(f"{at}: the gaps do not add up")
                if one.get("each") not in EACH or one.get("by") and one["each"] == "day": out.append(f"{at}: what each mark is of")
                signs, marks = {"targets", "torn", "going", "names"} & set(one), len(every)
                if signs and one.get("each") != "day": out.append(f"{at}: the signs of a day on a line by the {one.get('each')}")
                if signs and marks > 1 and apart != {1}: out.append(f"{at}: the signs of a day on marks {sorted(apart)} days apart")
                if "targets" in one and (len(one["targets"]) != marks or any(aim is not None and (len(aim) != 2 or aim[1] not in ("reach", "under")) for aim in one["targets"])): out.append(f"{at}: a target for each mark")
                if "torn" in one and (not one["torn"] or one["torn"] != sorted(set(one["torn"])) or any(not 0 <= i < marks or one["points"][i][1] is None for i in one["torn"])): out.append(f"{at}: torn marks")
                if "going" in one and (one["going"] is not True or every[-1] != today): out.append(f"{at}: a mark that goes on, and it is not today's")
                if "names" in one and (marks > 7 or one["names"] != [day.strftime("%a") for day in every[:-1]] + ["Today" if every[-1] == today else every[-1].strftime("%a")]): out.append(f"{at}: the names of the marks")
                if any(set(b) != {"after", "words"} or not 0 <= b["after"] < len(one["points"]) for b in one["breaks"]): out.append(f"{at}: breaks")
                if any(not one["low"] <= n <= one["high"] for n in [p[1] for p in held] + ([one["goal"]["number"]] if "goal" in one else [])): out.append(f"{at}: outside low and high")
                for plan in one.get("plans", []):
                    if set(plan) != {"label", "points"} or len(plan["points"]) < 2 or any(len(p) != 4 or not one["low"] <= p[1] <= one["high"] for p in plan["points"]): out.append(f"{at}: a plan")
                if part["id"] == "weight" and not one.get("by") and held and held[-1][1] != answer["value"]: out.append(f"{at}: the line ends elsewhere")
            if len(days) < LEAST: out.append(f"{at}: a line of {len(days)} points")
            if periods := pic.get("periods"):
                names, shorter = [p[0] for p in periods["list"]], 0
                if len(names) < 2 or periods["chosen"] not in [None, *names] or names != sorted(names, key=DAYS.get): out.append(f"{at}: periods")
                if {one.get("each") for one in pic["lines"]} == {"day"}:   # a mark of several days tells nothing of a shorter period
                    back = DAYS.get(periods["chosen"], (today - min(days, default=today)).days + 1)
                    for name in (name for name in names if DAYS[name] <= back):   # each holds 5 points, and more than the one before it. A longer one than is drawn is not to be seen here
                        held = sum((today - day).days < DAYS[name] for day in days)
                        if held < LEAST or held <= shorter: out.append(f"{at}: period {name} holds {held}")
                        shorter = held
                    if any((today - day).days >= back for day in days): out.append(f"{at}: more is drawn than {periods['chosen']}")
    return out


SPOILED = (("1 meal", lambda c: c["parts"][0]["picture"]["rows"][0]["left"].update(value=301, words="about 301 kcal")),
           ("1 meal", lambda c: c["parts"][0]["picture"]["rows"][0]["left"].update(words="300 kcal")),
           ("1 meal", lambda c: c["parts"][0]["answer"].pop("note")),
           ("1 meal", lambda c: c["parts"][0]["picture"]["rows"][2]["day"].update(value=207, words="207 g")),
           ("1 meal", lambda c: c["parts"][0].update(name="x" * 65)),
           ("1 meal", lambda c: c["parts"][0]["picture"]["rows"][0]["entries"].pop(1)),
           ("7 not logged, beside a log", lambda c: c["parts"].clear()),
           ("11 a drop set still to do", lambda c: c["parts"][0]["picture"]["rows"][0]["blocks"][0].pop("todo")),
           ("3 weigh-in", lambda c: c["parts"][0]["picture"]["lines"][0]["points"].__delitem__(slice(0, 3))),
           ("3 weigh-in", lambda c: c["parts"][0]["answer"].update(estimated=1)),
           ("1 six things followed", lambda c: c["parts"][0]["picture"]["more"].update(count=3)),
           ("8 one thing", lambda c: c["parts"][0]["picture"]["periods"]["list"].pop()),
           ("8 one thing", lambda c: c["parts"][0]["picture"]["lines"][0]["points"].pop(3)),
           ("8 a goal with its way", lambda c: c["parts"][0]["picture"]["lines"][0]["plans"][0]["points"].pop()),
           ("8 bars with empty days", lambda c: c["parts"][0]["picture"]["lines"][0].pop("gaps")),
           ("8 bars with empty days", lambda c: c["parts"][0]["picture"]["lines"][0]["points"].pop(1)),
           ("8 a year by the week", lambda c: c["parts"][0]["picture"]["lines"][0].update(each="day")),
           ("8 a year by the week", lambda c: c["parts"][0]["picture"]["lines"][0].pop("each")),
           ("8 one thing", lambda c: c["parts"][0]["picture"]["periods"].update(chosen="1w")),
           ("2 one lift, a new best", lambda c: c["parts"][0].pop("best")),
           ("2 one lift, a new best", lambda c: c["parts"][0].pop("note")),
           ("1 meal, and a new best beside it", lambda c: c["lines"][0].pop("best")),
           ("8 one lift", lambda c: c["parts"][0]["compared"][2].pop("blocks")),
           ("8 bars, 1 empty before a break", lambda c: c["parts"][0]["picture"]["lines"][0].pop("gaps")),
           ("4 day closed", lambda c: c["parts"][0]["compared"][1]["now"].update(estimated=60)),
           ("2 workout", lambda c: c["parts"][0].update(sixth="x")))
