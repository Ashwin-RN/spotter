# The card after a log, as it works today

Written 28 December 2026, from the code. If you change what the card shows or how it is sent, update this page in the same commit.

## What is running

- A chat app that can draw cards shows one after every `write_log` and `edit_entry`: what was logged in gold, what came before in blue, past a mark in red, a goal as a dashed line.
- Food, lifts, cardio and body weight have a graph. Everything else is 1 plain line: a refusal, a note, a repeat, a rest day, sleep, a correction. A card is never empty.
- One message sent in one call is one card. The latest day with something to draw leads and has the graphs. Everything else it held is a line under them: first what waits for a yes, then what was logged, then what was there already.
- Lines that differ only in their day are one line: "Rest days: Sat 26 and Sun 27 Dec." Under a graph there is room for 4 lines, alone for 12. The last one names what there was no room for.
- A call is saved whole or not at all. When one part of it is refused, the card says "Nothing logged".
- Nothing on the card can be changed by hand yet, so no such change is kept.
- `CARDS=0` turns all of it off. The answers' words are the same with cards and without.

## How it works

| Step | Where |
|---|---|
| 1. The entry is saved and the answer made, as without a card | `Wrapper._call`, `app/mcp_server.py` |
| 2. The card's figures are worked out from the record. If that fails, the entry stays saved and the words go alone | `cards.of`, `app/services/cards.py` |
| 3. They go beside the answer, in `_meta` under `spotter/card`, so the assistant's answer gets no longer | `Wrapper._card`, `app/mcp_server.py` |
| 4. The function names the page's address, and the app fetches the page there. The address holds a digest of the page. An older one answers with today's page | `ADDRESS` and `OLDER`, `app/cards/__init__.py` |
| 5. The page draws what it is handed and works nothing out. It loads nothing from outside, and a typed word is shown as text | `app/cards/log.js`, `app/cards/log.css` |
| 6. If the app kept the figures back, the page shows the first sentence of the answer | `asked`, `app/cards/log.js` |

A lift's line is its estimated max over 12 weeks, a weigh-in's is the smoothed weight of 4 weeks, an activity's is its last 12 sessions. All of it goes to the chat app with the log.

## Why

| Decision | Turned down |
|---|---|
| The figures go beside the answer | Inside it: every log would cost the assistant more to read |
| Corrections have a card, and say what is left of today when they moved it | A card for a delete: on most accounts a delete only gives a link, so "Deleted" would be untrue |
| The card shows what the person tracks. Protein, carbs and fat need a goal, or a food whose grams are the person's own | Showing them to everybody: an assistant is told to send its own estimate of all 3 |
| The latest day leads, and other days are lines | A graph for every day: 3 days of squats drew the same line 3 times |
| A line has the answer's own words. When one reads badly, the service that says it is put right | A second wording for the card, which could come to differ from the chat |
| Plain script and style, with the fonts inside the page | React, tried first on a drawn card: about 7 times the size, and a build step |
| A figure the person never wants brought up is left off | Showing it because it is only a picture |

## To add or take away

- **A kind with a graph:** a row in `GRAPHS`. **A kind with 1 line:** a row in `SAYS`. **One more thing tracked in food:** `_tracked`. All 3 are in `app/services/cards.py`, and the page needs no change for them.
- **A function with a card:** its name in `WITH_CARD` and `meta=card` where it is declared, both in `app/mcp_server.py`.
- **The look:** the colours are the names at the top of `log.css`, the tall font is `TALL` in `app/cards/__init__.py`, and which kinds have a graph is `GRAPHS`. The parts stand in the order `drawn` puts them, in `cards.py`. The look is kept apart from the figures and the drawing, so that people could design their own card some day.
- **The tests:** `tests/test_cards.py` (the figures), `tests/test_card_hook.py` (what is sent), `tests/test_card_page.py` and `tests/browser/test_card_page.py` (the page). Then draw it at phone and computer width and look. It must draw in under 200 ms on a processor slowed 4 times.
