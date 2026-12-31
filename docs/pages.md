# The pages behind sign-in, as they work today

Written 28 December 2026, from the code. If you change where a page sits or what it does, update this document in the same commit.

A person logs by talking. These pages show the record and put it right. The bar has 4 tabs: Today, Progress, Goals, Settings (`TABS` in `app/web.py`).

## Which page holds what

| Address | What it is for | Drawn by |
|---|---|---|
| `/today`, `/day/{date}` | One day: food, lifts, cardio, climbs, the weigh-in, measurements, and what kind of day it was | `web.day_page`, `day.html` |
| `/progress` | Body weight, trends, cardio, and every lift | `web.progress_page`, `progress.html` |
| `/progress/{lift}` | One lift: how it has moved, its bests, its sessions | `web.progress_lift_page`, `progress_lift.html` |
| `/tracked` | What a person tracks: each thing with its last 7 days, and the names that are kept and not tracked. It only shows | `app/tracked_web.py`, `tracked.html` |
| `/goals` | Open and closed goals, wishes in the person's own words, setting a goal, and the daily and weekly amounts | `web.goals_page`, `goals.html` |
| `/foods`, `/routines` | Saved foods. Saved workouts and the program | `web.py`, `foods.html`, `routines.html` |
| `/entries/{kind}/{id}/edit`, `/delete` | One entry: change it, or delete it from the link an assistant gave | `web.py`, `edit.html`, `delete_entry.html` |
| `/view` | What a link from a chat opens: one page about whatever was asked | `app/view_web.py`, `view.html` |
| `/settings` | Account, time zone, units, what an assistant may do, how Spotter answers, the questions, the choices, the person's data | `web.settings_page`, `settings.html` |
| `/settings/context` | Private notes | `app/context_web.py`, `memory_notes.html` |
| `/settings/climbing`, `/settings/exercises` | Log a climb. A person's own exercises | `app/context_web.py` |
| `/settings/import` | Bring a history over from another app | `app/context_web.py`, `import_file.html`, `static/import.js` |
| `/owner/accounts`, `/owner/calls`, `/owner/feedback` | For the owner alone | `web.py`, `owner_*.html` |

The whole list, with what each address takes, is `PAGES`, `OWNER_PAGES` and `routes` in `app/web.py`.

## How a page gets its figures

- **No page works a figure out.** `app/services/` does, and `app/services/page_reads.py` turns figures into the sentences that a page and a chat both say.
- **`/view` has no fixed parts.** What can be asked for is one list, `app/pieces.py`: a row added there is known to the page, the links and the answers. Its pictures are drawn by `app/charts.py`. What they are drawn from is `app/plots.py`, which the card in a chat asks too.
- **A page and an assistant write by the same path,** so what one refuses the other refuses. Each form carries the entry's revision. If that revision is out of date, the form changes nothing.
- **Before a picture, a chart or a goal's page:** `library/CONTEXT.md` says which file to read.

## The look

**Today and any other day, Progress, Goals and Settings** are always dark, on the public pages' black, with one font for every letter, Bebas Neue: `app/templates/signed_in.html`, the rows in `_rows.html`, `app/static/site/signed-in.css` and `tabs.js`. `app/signed_in_web.py` puts the figures in the page's order and `app/drawn.py` draws them. A graph over days is 1 plain line, with nothing filled under it. A pressed tab gets a line over it at once, until its page is there. The Today tab leads straight to that day's own page (`/day/{date}`), and only goes by `/today` once the date has changed. Once a page is there, its script loads the other 3 tabs, one after another, and a tap on one that has come shows it at once. Such a copy lives a minute, in the page's memory alone. What was decided: [signed-in-look](contracts/signed-in-look.md).

**Every other signed-in page:** `app/templates/base.html` and `app/static/style.css`: cream paper by day, charcoal by night, by the phone's own setting. Colours are named at the top of the stylesheet, and `tests/test_css.py` holds their contrast. The public pages share none of that sheet: see `docs/website.md`.

## The body

The body of muscles is 1 drawing in 1 file, `app/body.json`. `/view` draws from it, and both card pages carry it as data (`app/cards/__init__.py`). The question card draws from it (`tools/question_card/src/body.ts`), so a changed body needs no build of the card.

The file has `names`, the order in which the card's arrows go through the muscles, and `views`, now the front and the back. Each view has its `name`, the word printed under it, `at`, where its middle stands across the frame, `outline`, `head`, `middle` (the line down the head), `lines` (bone, fingers and toes), and `muscles`: a path for each muscle seen from that side.

What a change of it must keep:

- **Half a shape is written, from the middle out.** The other half is its mirror, so a body whose sides differ cannot be drawn.
- **The frame is 640 wide and 620 tall.** Another body is drawn to fit it.
- **A muscle has one of Spotter's 17 names** (`MUSCLE_NAMES`, `app/exercises.py`), and each of the 17 is in `names` and on a view. A muscle with a new name is first a change of that list.

The shapes are in the file. The colours, the words, the shades and how a muscle is picked are not.

## Check a change

The tests of the page touched, `tests/test_signed_in_look.py`, `tests/test_one_font.py`, `tests/test_page_rules.py` and `tests/test_pages_text.py`. Then `python tools/ui_capture.py app`, and look at its pictures. It takes the everyday pages. Run it again with `--switched` for the others: Settings, notes, the import and `/view`.
