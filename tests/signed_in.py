"""How a test reads Today, Progress, Goals and Settings (contract signed-in-look.md): by what a person sees, a panel by its
name and a row by its own, so a test holds the figure and the words and not the markup round them. Not a test itself.

  panels(page)            the names of the panels, in order
  panel(page, "Lifts")    one of them, and None where it is not drawn; a name no page of the 4 writes goes red
  rows(node)              {a row's name: its figure or its state}, a row being a line that opens or leads on
  row(node, "Weigh-ins")  that row, open
  facts(node)             {a term: its value} of the facts lists inside
  foods(page)             each food of a day: its meal, name, kcal, the small line under it, its note, its row
  weight_line(page)       the weight drawing: its dots, whether a line joins them, what a finger reads, its name
  described(svg)          a drawing's name and description
  text(node)              its words as they stand on the page, spaces plain, without a drawing's own name and description
  lift(page)              a lift's page: its figure and what stands beside and under it, its line, its rows, its new bests, its sessions
  goal(page, 1)           an open goal: its row, its way to the target, its facts, its path and its forms, no-break spaces kept
"""
import json
from pathlib import Path

from app import formatting
from tests.test_pages_text import Node, parse

WRITTEN = "".join((Path(__file__).parents[1] / "app" / "templates" / f"{page}.html").read_text(encoding="utf-8")
                  for page in ("day", "progress", "goals", "settings"))


def text(node: Node) -> str:
    def said(one) -> str:
        return one if isinstance(one, str) else "".join(said(c) for c in one.children if getattr(c, "tag", "") not in ("title", "desc"))
    return " ".join(said(node).replace("\u00a0", " ").split())


def described(svg: Node) -> str:
    """A drawing's own name and description, as a screen reader says them."""
    title, desc = (next(text(e) for e in svg.elements() if e.tag == tag) for tag in ("title", "desc"))
    return f"{title}. {desc}"


def main(page: str | Node) -> Node:
    if isinstance(page, Node):
        return page
    [found] = parse(page).find_all("main")
    return found


def _panels(page) -> list[tuple[str, Node]]:
    held = [(text(p.find_all("h2")[0]) if p.find_all("h2") else p.attrs.get("aria-label", ""), p)
            for p in main(page).find_all("section") if "panel" in p.classes]
    assert all(name for name, _ in held), "a panel has no name"
    return held


def panels(page) -> list[str]:
    return [name for name, _ in _panels(page)]


def panel(page, name: str) -> Node | None:
    assert name in WRITTEN, f"no page writes a panel named {name}: is it an old name?"
    found = [p for said, p in _panels(page) if said == name]
    assert len(found) < 2, f"{len(found)} panels are named {name}"
    return found[0] if found else None


def _rows(node) -> list[tuple[str, str, Node]]:
    out = []
    for one in main(node).iter():
        if not (one.is_("a", "go") or one.tag == "details"):
            continue
        head = one if one.tag == "a" else one.elements()[0]
        name, *rest = head.elements() or [head]
        out.append((text(name), " ".join(filter(None, map(text, rest))), one))
    return out


def rows(node) -> dict[str, str]:
    held = _rows(node)
    names = [name for name, _, _ in held]
    assert len(set(names)) == len(names), f"two rows share a name: {names}"
    return {name: said for name, said, _ in held}


def row(node, name: str) -> Node:
    [found] = [one for said, _, one in _rows(node) if said == name]
    return found


def facts(node) -> dict[str, str]:
    terms, values = (main(node).find_all(tag) for tag in ("dt", "dd"))
    assert len(terms) == len(values) and len({text(t) for t in terms}) == len(terms)
    return {text(t): text(v) for t, v in zip(terms, values)}


def as_said(svg: Node, *parts: str) -> str:
    """A drawing's title and desc, or the one asked for, its no-break spaces kept."""
    return ". ".join(next(e.text() for e in svg.elements() if e.tag == tag) for tag in parts or ("title", "desc"))


def goal(page, goal_id: int) -> dict:
    """An open goal of Goals. name, verdict ("" where its row has none; well: drawn as going well) and small are its row's; way: {says: its name for a
    screen reader, mark: whether today's plan is marked}, or None; facts: [(term, value)]; notes: the lines under them;
    path: the drawing of its days, or None: {name, reads: [(day, figure)] a finger reads, plan: whether its plan is drawn,
    words: what stands beside its dashed lines}; ends: the 2 days under it; forms: each button with where it posts and what
    it sends."""
    [held] = [d for d in panel(page, "Your goals").find_all("details") if d.attrs.get("id") == f"goal-{goal_id}"]
    head, inside = held.elements()
    [name], [verdict] = head.find_all("strong"), head.find_all("em") or [None]
    [small] = head.find_all("small") or [None]  # none under a goal with no date and nothing logged
    ways, trails = head.find_all("svg", "way"), inside.find_all("div", "trail")
    assert len(ways) < 2 and len(trails) < 2
    ends = [p for p in inside.find_all("p") if "ends" in p.classes]
    path = trails and {"name": as_said(trails[0].find_all("svg", "water")[0]),
                       "reads": [(day, figure) for _, _, day, figure in json.loads(trails[0].attrs["data-points"])],
                       "plan": bool(trails[0].find_all("path", "plan")),
                       "words": [t.text() for t in trails[0].find_all("text", "goal-words")]}
    return {"name": name.text(), "verdict": verdict.text() if verdict else "", "well": bool(verdict) and "open" not in verdict.classes, "small": small.text() if small else "",
            "way": {"says": as_said(ways[0], "desc"), "mark": bool(ways[0].find_all("line", "mark"))} if ways else None,
            "facts": [(t.text(), v.text()) for t, v in zip(inside.find_all("dt"), inside.find_all("dd"), strict=True)],
            "notes": [p.text() for p in inside.find_all("p", "note") if p not in ends],
            "path": path or None, "ends": [s.text() for p in ends for s in p.elements()],
            "forms": [sends(f) for f in inside.find_all("form")]}


def sends(form: Node) -> dict:
    """A form as it is pressed: {button: its words, to: its method and address, and each hidden field: its value}."""
    [button] = form.find_all("button")
    return {"button": button.text(), "to": f"{form.attrs.get('method')} {form.attrs.get('action')}",
            **{i.attrs["name"]: i.attrs.get("value") for i in form.find_all("input") if i.attrs.get("type") == "hidden"}}


LIFT_PARTS = {("h2", ""): "name", ("p", "big"): "figure", ("div", "trail"): "line", ("p", "ends"): "ends", ("p", "note"): "note",
              ("nav", "segments"): "times", ("div", "list"): "rows"}


def _order(top: Node) -> list[str]:
    """The parts of a lift's top panel, from the top. What a row holds is the row's own."""
    inside = [one for part in top.find_all("div", "list") for one in part.iter() if one is not part]
    found = [next((name for (tag, cls), name in LIFT_PARTS.items() if one.tag == tag and (not cls or cls in one.classes)), None)
             for one in top.iter() if not any(one is held for held in inside)]
    return [name for name in found if name]


def lift(page) -> dict:
    """A lift's page. name, figure and beside: the top panel's; notes: the lines under the figure; ends: the 2 ends of the line; reads:
    [(day, figure)] a finger reads, none with no line; order: the parts of the top panel, from the top; says: the drawing's name and description; rows:
    [(name, figure)] of that panel, in order; bests: (what a day stands by, [(day, figure, the rest, where it leads)]), the older ones
    too; sessions: [(day, estimated max, where it leads)]."""
    held = dict(_panels(page))
    top = _panels(page)[0][1]
    big, trail = top.find_all("p", "big"), top.find_all("div", "trail")
    new = held.get("New bests")
    return {"panels": list(held), "name": text(top.find_all("h2")[0]), "figure": text(big[0]) if big else None,
            "beside": next((text(n) for n in top.iter() if "data-read-note" in n.attrs or n.is_("span", "note")), None),
            "notes": [text(p) for p in (top.elements()[0].elements() if big else top.elements()) if p.is_("p", "note") and "ends" not in p.classes],
            "ends": [text(s) for p in top.find_all("p", "ends") for s in p.elements()],
            "reads": [tuple(text(said) for said in read[2:]) for t in trail for read in json.loads(t.attrs["data-points"])],
            "order": _order(top), "says": described(trail[0].find_all("svg")[0]) if trail else None,
            "rows": [(name, said) for name, said, _ in _rows(top)],
            "bests": (next((text(n) for n in new.find_all("span", "note")), None) if new else None,
                      [(text(a.elements()[0]), text(a.find_all("b", "won")[0]), " ".join(map(text, a.find_all("small"))), a.attrs["href"])
                       for a in (new.find_all("a", "best-day") if new else [])]),
            "sessions": [(text(li.find_all("a")[0]), text(li.find_all("span")[0]), li.find_all("a")[0].attrs["href"])
                         for ul in top.find_all("ul", "by-day") for li in ul.find_all("li")]}


def foods(page) -> list[dict]:
    out = []
    for meal in main(page).find_all("details"):
        if "data-meal" not in meal.attrs:
            continue
        for one in meal.find_all("li"):
            name, kcal = [e for e in one.elements() if e.tag == "span"][:2]
            notes = [text(p) for p in one.find_all("p", "entry-note")]
            out.append({"meal": meal.attrs["data-name"], "name": text(name), "kcal": text(kcal),
                        "small": text(one.find_all("small")[0]), "note": notes[0] if notes else None, "row": one})
    return out


def saved_foods(page) -> list[dict]:
    """Foods' rows as they stand, in order, no-break spaces kept: the name, whether it says estimate, the kcal at its right, a
    meal's foods, every line under it as (term, words) in order, and what it can do as (words, where it goes). A row that
    holds anything else goes red."""
    [held], out = main(page).find_all("section", "of-food"), []
    for one in [row for box in held.find_all("div", "list") for row in box.elements()]:
        head, inside = one.elements()
        name, kcal = head.elements()
        meal, facts, does = inside.elements() if len(inside.elements()) == 3 else [None, *inside.elements()]
        assert (one.tag, head.tag, name.tag, kcal.tag, facts.tag, does.classes) == ("details", "summary", "span", "b", "dl", ["entry-actions"])
        lines = [(term.text(), said.text()) for term, said in zip(facts.find_all("dt"), facts.find_all("dd"), strict=True)]
        assert [e.tag for e in facts.elements()] == ["dt", "dd"] * len(lines)
        out.append({"name": "".join(c for c in name.children if isinstance(c, str)).strip(), "tags": [t.text() for t in name.elements()],
                    "kcal": kcal.text(), "foods": [li.text() for li in meal.find_all("li")] if meal else None, "lines": lines,
                    "does": [(a.text(), a.attrs["href"]) if a.tag == "a" else (a.find_all("button")[0].text(), a.attrs["action"])
                             for a in does.elements()]})
    return out


GRAMS = {"grams_per_serving": "Grams", "protein_g_per_serving": "Protein", "carbs_g_per_serving": "Carbs", "fat_g_per_serving": "Fat"}


def foods_held(foods: list[dict]) -> list[dict]:
    """What saved_foods must read, from the foods list_saved_foods gives: every live one in its order. What a food does not hold
    has no line, so none is never shown as 0. A true 0 is said."""
    show = lambda value, quantity, **more: formatting.show(value, quantity, page=True, **more)  # noqa: E731
    return [{"name": f["name"], "kcal": show(f["kcal_per_serving"], "kcal_per_serving", unit=False),
             "lines": [("One serving is", f["serving_label"]),
                       *((term, show(f[field], "grams")) for field, term in GRAMS.items() if f.get(field) is not None),
                       ("Times logged", show(f["times_logged"], "count") if f["times_logged"] else "Not yet")]}
            for f in foods if f.get("deleted_at") is None]


def foods_figures(page) -> list[dict]:
    """saved_foods, down to what foods_held gives."""
    return [{key: f[key] for key in ("name", "kcal", "lines")} for f in saved_foods(page)]


def weight_line(page) -> dict:
    [trail] = [d for d in main(page).find_all("div", "trail") if [c for c in d.find_all("circle") if "weighed" in c.classes]]
    return {"dots": [text(c.find_all("title")[0]) for c in trail.find_all("circle") if "weighed" in c.classes],
            "lined": bool([p for p in trail.find_all("path") if "ln" in p.classes]),
            "reads": json.loads(trail.attrs["data-points"]), "name": described(trail.find_all("svg")[0])}
