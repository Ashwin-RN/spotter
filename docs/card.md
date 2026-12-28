# The 2 cards, as they work today

Written 28 December 2026, from the code. If you change what a card shows or how it is sent, update this page in the same commit.

- **The logging card**, after a log. It is running.
- **The question card**, the answer to a question such as "how has my bench gone?". It is built and tested, and not yet tied to `get_figures`: the last section says what is left.

# The logging card

## What is running

- A chat app that can draw cards shows one after every `write_log` and `edit_entry`: what was logged in gold, what came before in blue, a goal as a dashed line. A new best or a goal reached has a larger gold dot. Red is only for what is over a goal to stay under, such as calories.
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

A lift's line is its estimated max over 12 weeks, a weigh-in's is the weigh-ins of 4 weeks, an activity's is its last 12 sessions. All of it goes to the chat app with the log.

## Why

| Decision | Turned down |
|---|---|
| The figures go beside the answer | Inside it: every log would cost the assistant more to read |
| Corrections have a card, and say what is left of today when they moved it | A card for a delete: on most accounts a delete only gives a link, so "Deleted" would be untrue |
| The card shows what the person tracks. Protein, carbs and fat need a goal, or a food whose grams are the person's own | Showing them to everybody: an assistant is told to send its own estimate of all 3 |
| The latest day leads, and other days are lines | A graph for every day: 3 days of squats drew the same line 3 times |
| A line has the answer's own words. When one reads badly, the service that says it is put right | A second wording for the card, which could come to differ from the chat |
| Plain script and style, with the fonts inside the page | React, tried first on a drawn card: about 7 times the size, and a build step. The question card has it, for its moving parts |
| Red means one thing on both cards: over something to stay under, such as calories or the high side of a range. Which goals those are is `OF` in `app/services/targets.py`. A new best and a goal reached are gold (the owner's word, 28 December 2026) | Red for whatever is past a mark: a new best and enough protein looked like a fault |
| A weight's line goes through the weigh-ins themselves, and the large figure is the latest one: it is the person's actual data (the owner's word, 28 December 2026). Over more than 3 months (92 days) it has a point a week, and says "Average of each week" | A smoothed line and a 7-day average: they showed a weight that no scale had shown, and "Reached" stood above its goal line |
| A drop set or a rest-pause is one block of its parts, joined on one base line, each as high as its weight is of the set's heaviest and never under 18 px, so that its reps fit. Touched, it says the set in one line (the owner's yes to the sketch, 28 December 2026) | A block for each part: 3 sets read as 5 |
| Each point of a line is a small dot where the points are 9 px apart or more, on average. Closer, it is the plain line. The space decides, not the range, on both cards and for every line | Dots on every line: at 12 weeks on a phone they run together |
| The gold is `#ffc738`, the web pages' own | A gold of the card's own |
| A figure the person never wants brought up is left off | Showing it because it is only a picture |

## To add or take away

- **A kind with a graph:** a row in `GRAPHS`. **A kind with 1 line:** a row in `SAYS`. **One more thing tracked in food:** `_tracked`. All 3 are in `app/services/cards.py`, and the page needs no change for them.
- **Before anything is drawn:** ask how it appears, and what would make it stand out to a person who looks back at it. The cue is a shape or a place, never a colour alone, so that it holds in every look a person may pick later (the owner's word, 28 December 2026).
- **A function with a card:** its name in `WITH_CARD` and `meta=card` where it is declared, both in `app/mcp_server.py`.
- **The look:** the colours are the names at the top of `log.css`, the tall font is `TALL` in `app/cards/__init__.py`, and which kinds have a graph is `GRAPHS`. The parts stand in the order `drawn` puts them, in `cards.py`. The look is kept apart from the figures and the drawing, so that people could design their own card some day.
- **The tests:** `tests/test_cards.py` (the figures), `tests/test_card_hook.py` (what is sent), `tests/test_card_page.py` and `tests/browser/test_card_page.py` (the page). Then draw it at phone and computer width and look. It must draw in under 200 ms on a processor slowed 4 times.

# The question card

## What it shows

- Each thing asked about, by its kind: a line on 3 blues with its latest figure, bars from 0 for what adds up over a day, the body for muscles, rows for groups such as weekdays, a list, or the answer's own sentences.
- A long break in the record parts the line, and the card says how long it was. No line is drawn across it.
- A graph is never less high than a few times the least change that matters, so a small wobble stays small. Bars start at 0.
- Touching a graph by mouse, finger or arrow keys shows that day's figure on every graph at once. Letting go or clicking keeps it, and the same again, or Escape, lets it go.
- In a chat there are 2 pictures, and further things are said in one figure each. The full page draws them all. Where a chat gives less height, a picture gives way to its figure.
- 1 week, 4 weeks, 12 weeks, 1 year or all: the card asks for the figures again. Change takes a thing off, or adds one of the things this person logs most. Nothing of this is saved.
- An answer of one sentence, of today, or of goals alone has no figures for the card, so it shows the answer's first sentence.

## How it works

| Step | Where |
|---|---|
| 1. `get_figures` answers as without a card | `app/services/page_reads.py` |
| 2. The card's figures are read through the answer's own link, so the card, the words and the page behind the link are one set | `question_card.of`, `app/services/question_card.py` |
| 3. The page draws them. It works out places, never a figure: every number comes with its words | `app/cards/answer.js`, `app/cards/answer.css` |
| 4. For another period it sends `get_figures` through the chat app, with the names the answer gave, and tells the assistant what now stands on the card. If the app does not let a card ask, there are no buttons | `again` and `tell`, `tools/question_card/src/main.tsx` |

## To change its look or what it does

The 2 files in `app/cards` are built. Their source is `tools/question_card`: React for the page, Motion for the moving, Vite for the build. All of it runs on a PC, never on the live server, and the server needs no Node.

```
cd tools/question_card
npm install
node build.mjs
```

`node build.mjs <folder>` takes the packages from another folder instead. The build stops when a version is not the one `package.json` names, and it writes the packages' licences to `app/cards/LICENCES.txt`. An edit with no build turns `tests/test_answer_page.py` red.

| Decision | Turned down |
|---|---|
| React and Motion for this card alone: parts come, go and move, and graphs glide from one period to another | The same for the logging card, which only draws once |
| 2 pictures in the chat | All of them: 5 things came to over 2 screens of a phone |
| The card says which days a lift's two figures are the best of. The earlier is of the 4 weeks before the graph begins, so it can be over the graph's lowest | The two figures alone: "80.2 to 92.5 kg" stood beside a graph from 75.8, and read as a mistake |
| The server cuts the line, says the break and sets the height | The card doing it, which could then differ from the page behind the link |

**The tests:** `tests/test_question_card.py` (the figures), `tests/test_answer_page.py` and `tests/browser/test_answer_page.py` (the page).

## What is left

- `app/mcp_server.py` does not send it yet: `get_figures` needs the hook, the page's address and the resource, as `write_log` has them.
- A weight's line is worked out in `_weighed`, `app/services/question_card.py`, until the services give it. Until then a weight has no sentence of how it went, since the service's own still speaks of a 7-day average.
