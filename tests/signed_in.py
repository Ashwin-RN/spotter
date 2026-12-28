"""How a test reads Today, Progress, Goals and Settings (contract signed-in-look.md): by what a person sees, a panel by its
name and a row by its own, so a test holds the figure and the words and not the markup round them. Not a test itself.

  panels(page)            the names of the panels, in order
  panel(page, "Lifts")    one of them, and None where it is not drawn
  rows(node)              {a row's name: its figure or its state}, a row being a line that opens or leads on
  row(node, "Weigh-ins")  that row, open
  facts(node)             {a term: its value} of the facts lists inside
  foods(page)             each food of a day: its meal, name, kcal, the small line under it, its note, its row
  weight_line(page)       the weight drawing: its dots, whether its trend is a line, what a finger reads, its name
  described(svg)          a drawing's name and description
  text(node)              its words as they stand on the page, spaces plain, without a drawing's own name and description
"""
import json

from tests.test_pages_text import Node, parse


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
    return [(text(p.find_all("h2")[0]) if p.find_all("h2") else p.attrs.get("aria-label", ""), p)
            for p in main(page).find_all("section") if "panel" in p.classes]


def panels(page) -> list[str]:
    return [name for name, _ in _panels(page)]


def panel(page, name: str) -> Node | None:
    found = [p for said, p in _panels(page) if said == name]
    assert len(found) < 2, f"{len(found)} panels are named {name}"
    return found[0] if found else None


def _rows(node) -> list[tuple[str, str, Node]]:
    out = []
    for one in main(node).iter():
        head = one if one.is_("a", "go") else one.elements()[0] if one.tag == "details" and one.elements() else None
        if head is None or not head.elements():
            continue
        name, *rest = head.elements()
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


def weight_line(page) -> dict:
    [trail] = [d for d in main(page).find_all("div", "trail") if [c for c in d.find_all("circle") if "weighed" in c.classes]]
    return {"dots": [text(c.find_all("title")[0]) for c in trail.find_all("circle") if "weighed" in c.classes],
            "lined": bool([p for p in trail.find_all("path") if "ln" in p.classes]),
            "reads": json.loads(trail.attrs["data-points"]), "name": described(trail.find_all("svg")[0])}
