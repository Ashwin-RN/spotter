# The 2 cards, as they work today

Written 28 December 2026, from the code. If you change what a card shows or how it is sent, update this page in the same commit.

- **The logging card**, after a log. It is running. `read_log` has a card too: a day by its things, and several days by their days.
- **The question card**, the answer to a question such as "how has my bench gone?". It is running: `get_figures` sends it.

# The logging card

## What is running

- A chat app that can draw cards shows one after every `write_log` and `edit_entry`, by its places ([card-says](contracts/card-says.md)): what the thing is called, its answer, what that is held against, a picture, and what is next. What was just logged is gold, what came before is blue, a goal is a dashed mark. What is over a goal to stay under is cut into stripes, so that it is seen in any colour.
- Food, lifts, cardio, body weight and measurements have a picture. Everything else is words: a refusal, a note, a repeat, a rest day, sleep, a correction. A card is never empty.
- One message sent in one call is one card. The latest day with something to draw leads: the first thing of it with a picture is the card. Everything else the message held is a line under it: first what waits for a yes, then what was logged, then what was there already.
- A lift says what was lifted, large: "72.5 kg". Where its sets had different weights it is "up to 75 kg", and each weight stands under its block. A lift with no weight says its reps, its time or its distance the same way. A drop set is 1 block that steps down, with a weight under each step where it changes. All of it is `placed_sets`, and the question card draws the same.
- A new best is said under the figure, with the old one and its day. Among several lifts "New best" stands under the sets of its lift, with a small peak before it, beside what was done the last time.
- The large figure is the latest, and never changes under a finger. A point that is touched says its own figure and day over itself.
- Lines that differ only in their day are one line: "Rest days: 26 and 27 Dec." Under a picture there is room for 4 lines, alone for 12. The last one names what there was no room for.
- A call is saved whole or not at all. When a part of it is refused for something that is the person's to settle, such as a day still to come, the card says "Nothing logged" and why.
- Any other refusal is of how the assistant wrote the call, which it mends by itself most of the time. Its card speaks of that one try, so it stays true whether or not a card of what went in comes after it: "One try did not go in. Nothing from that try was saved." What waits because something was left out is "Not logged yet: Weigh-in" and "The chat asks about it first", with no field's name.
- A correction has the figure as it is now, "It was 560 kcal" under it, the other change with what it was, then what is left of today. At most 2 changes, those a person speaks of first.
- What is left of a day stands last: "91 g protein left today". With a food nobody knows the protein of it is "about 91 g", the end of the bar is torn, and the card asks for what is missing.
- What a person tracks and has a target of a day for, such as a mineral, has the same bar, mark and words, after a pill, a food and a read of a day. A target of a week has no mark on a day.
- No sentence is cut. A long text gives its first whole sentences, 140 characters at most, and always one. No card has a ";": what a service joins by one is a sentence of its own (`stops`).
- Nothing on the card can be changed by hand yet, so no such change is kept.
- A person can have a look of their own: [below](#a-persons-own-look). With no choice made, nothing here is different.
- `CARDS=0` turns all of it off. The answers' words are the same with cards and without.

## How it works

| Step | Where |
|---|---|
| 1. The entry is saved and the answer made, as without a card | `Wrapper._call`, `app/mcp_server.py` |
| 2. The card's figures are worked out from the record. If that fails, the entry stays saved and the words go alone | `cards.of`, `app/services/cards.py` |
| 3. They go beside the answer, in `_meta` under `spotter/card`, so the assistant's answer gets no longer | `Wrapper._card`, `app/mcp_server.py` |
| 4. The function names the page's address, and the app fetches the page there. The address holds a digest of the page. An older one answers with today's page | `ADDRESS` and `OLDER`, `app/cards/__init__.py` |
| 5. The page draws what it is handed and works nothing out. It loads nothing from outside, and a typed word is shown as text | `places`, `app/cards/look.js`, and `app/cards/places.css`. The talk with the app is `app/cards/log.js` |
| 6. If the app kept the card back, or an old chat holds one from before the places, the page shows the first sentence of the answer | `cardOf`, `app/cards/log.js` |
| 7. For a person who wants no cards, the answer says `nothing` in place of the figures, also a refusal and an answer over the limit. The page then draws nothing | `_card` and `_undrawn`, `app/mcp_server.py`, `app/cards/look.js` |

A lift's line is its estimated max over 12 weeks, a weigh-in's is the weigh-ins of 4 weeks, an activity's is its last 12 sessions. All of it goes to the chat app with the log.

## Why

| Decision | Turned down |
|---|---|
| The figures go beside the answer | Inside it: every log would cost the assistant more to read |
| Corrections have a card, and say what is left of today when they moved it | A card for a delete: on most accounts a delete only gives a link, so "Deleted" would be untrue |
| The card shows what the person tracks. Protein, carbs and fat need a target, or a food whose grams are the person's own | Showing them to everybody: an assistant is told to send its own estimate of all 3 |
| The latest day leads, and other days are lines | A graph for every day: 3 days of squats drew the same line 3 times |
| A line has the answer's own words. When one reads badly, the service that says it is put right. A correction is the one that has words of its own, from the version the edit kept, since the answer names fields for an assistant (28 December 2026) | A second wording for the card, which could come to differ from the chat |
| A refusal always has a card | None at all: the app opens the card's frame for the function, before there is an answer |
| Plain script and style, with the fonts inside the page | React, tried first on a drawn card: about 7 times the size, and a build step. The question card has it, for its moving parts |
| No red on either card. What is over something to stay under, such as calories or the high side of a range, is cut into stripes. Which targets those are on a day is `Aims.side` in `app/services/targets.py`: what the person said, else what their goal makes it, else what the thing is by itself. A new best and a goal reached are gold | Red for whatever is past a mark: a new best and enough protein looked like a fault |
| A weight's line goes through the weigh-ins themselves, and the large figure is the latest one: it is the person's actual data (the owner's word, 28 December 2026). Over more than 3 months (92 days) it has a point a week, and says "Average of each week" | A smoothed line and a 7-day average: they showed a weight that no scale had shown, and "Reached" stood above its goal line |
| A drop set or a rest-pause is one block of its parts, joined on one base line, each as high as its weight is of the set's heaviest and never under 18 px, so that its reps fit. Touched, it says the set in one line (the owner's yes to the sketch, 28 December 2026) | A block for each part: 3 sets read as 5 |
| Each point of a line is a small dot where the points are 9 px apart or more, on average. Closer, it is the plain line. The space decides, not the range, on both cards and for every line | Dots on every line: at 12 weeks on a phone they run together |
| One font on both cards, Bebas Neue, for every word and every figure (the owner's word, 28 December 2026). It has capitals alone and one weight, so order is by size and shade: nothing is under 16 px, and small lines have a little space between the letters. A letter it does not have is the system's own | A second font for the small words |
| Every line is a short whole sentence, or a label with its value (the owner's word, 28 December 2026): "Was 81.7 kg on 22 Dec". A full stop stands only between two sentences of one line (`worded`). No comma joins two facts, and a day has no weekday. A year is said only where it is needed | "was 81.7 kg, Tue 22 Dec" |
| The gold is `#ffc738`, the web pages' own | A gold of the card's own |
| A figure the person never wants brought up is left off | Showing it because it is only a picture |

## To add or take away

- **A kind that can be the card:** a row in `PARTS`, and its name in `GRAPHS` where it leads. **A kind with 1 line:** a row in `SAYS`. Both are in `app/services/cards.py`. **One more thing to follow over a day:** its target (`app/services/targets.py`), and `places.followed` has it. The page needs no change for them.
- **Before anything is drawn:** ask how it appears, and what would make it stand out to a person who looks back at it. The cue is a shape or a place, never a colour alone, so that it holds in every look a person may pick later (the owner's word, 28 December 2026).
- **A function with a card:** its line in `CARDS` and `meta=card(...)` where it is declared, both in `app/mcp_server.py`.
- **The look:** the names at the top of `app/cards/places.css`, which stands in both pages before a card's own sheet, hold the standard look: colours, letters, sizes, corners and lines. A rule in it reads a name and never a value (`tests/test_card_places.py`). The font is `FONT` in `app/cards/__init__.py`. The look is kept apart from the figures and the drawing.
- **A choice of a look:** its row in `app/look.py`. `tests/test_look.py`, `tests/test_looks.py` and `tests/browser/test_look.py` hold them.
- **The tests:** `tests/test_places.py`, `tests/test_places_log.py` and `tests/test_places_words.py` (the figures), `tests/test_card_hook.py` (what is sent), `tests/test_card_page.py` and `tests/browser/test_card_look.py` (the page). Then draw it at phone and computer width and look. It must draw in under 200 ms on a processor slowed 4 times.

# A person's own look

Written 29 December 2026. What was decided: [own-look](contracts/own-look.md). `set_look` is on the list of functions. A person who wants no card of a sort is given the list without it (`list_tools`, `app/mcp_server.py`).

| Choice | What it does on the cards |
|---|---|
| A colour | It takes gold's place on both cards. What came before is the same hue, darker. One too dark to be seen is made just light enough |
| Left out | Calories, protein, carbs or fat is off the card after a meal and off a correction's line. At least 1 stays |
| Leads | That figure is the large one, and its bar is the first |
| Dial | The day's calories go round a dial, where they have a target. Everything else stays a bar |
| Short | The card after a log has no graph. A meal says what is left of what leads |
| Questions only, or never | The answer says `nothing`, and the page draws nothing |

- The choices are read once a card (`looks.of`). They change which figures are drawn, their order and their form, and never a figure.
- A limit note wins over a look. A limit takes out words and figures (`unsaid`). A look takes out figures alone (`undrawn`), so a food named Protein Bar keeps its name.
- When what leads is not known for a food of the meal, the card says so: "Protein not logged for 1 food".
- What came before stands at least 3 apart from what is new, in the standard look and in every colour a person picks (`APART`, `app/look.py`), so the 2 differ without their colour. An empty part always has an outline, since its fill alone is close to the ground.
- `app/cards/look.js` stands before both cards' own script. It sets the colours by their names in the sheets, so the question card needs no build for a look.
- An example is a made-up meal and lift, each marked Example. The meal is drawn by the code that draws a real one, against the goals the person has.
- A card that draws nothing asks for a height of 1, and then of 0 a tenth of a second later, the same in every app. Seen on the web on 30 December 2026, with 1 height alone: Claude closes the box at 0 and leaves a line at 1, ChatGPT closes it at 1 and keeps its first height at 0. The 2 one after the other are worked out from that and not yet seen in a real app.

# The question card

## What it shows

- One rule for every question on how a thing goes: the answer, then the graph, with the least words (the owner's word, 28 December 2026). The answer is the latest figure, large, and one line on how far it moved: "Up 14.2 kg since 9 Oct". That is the graph's own change, from the first figure drawn to the last, so the words and the picture agree. Where the graph went higher than it ends, the line says so: "Best: 92.5 kg on 18 Dec". The answer in the chat begins with the same change, so one screen has one. After it a lift's best of 4 weeks stands beside its best of the 4 before, and says that it is a best. Bars of a day each, and a week that is not over, get no such line. A goal says "Now 78.6 kg. 1.6 kg to go". The peak before it says that the last session set a new best.
- A lift asked for alone has its last 3 sessions between the two, the latest first, in the logging card's blocks, smaller.
- Of the answer's sentences only the first of a thing stands on the card, and only one that is short (`ROW`, 110 characters) and names it. How a figure is made, what was not counted and long lists of muscles are the chat's to say.
- A line needs 5 points, on both cards (`POINTS`, `app/services/cards.py`). With fewer, the thing has its latest figure and no graph. A point is a mark with at least 1 entry behind it: a week with nothing in it is none.
- Each thing asked about, by its kind: a line with its latest point larger, bars from 0 for what adds up over a day, the body for muscles, rows for groups such as weekdays, a list, or the answer's own sentences.
- A long break in the record parts the line, and the card says how long it was. No line is drawn across it.
- A graph is never less high than a few times the least change that matters, so a small wobble stays small. Bars start at 0.
- Touching a graph by mouse, finger or arrow keys shows that day's figure over its point, on every graph at once, and the large figure stays the latest. Letting go or clicking keeps it, and the same again, or Escape, lets it go.
- In a chat there is 1 picture. Each thing after it is 1 row: its name, its figure and small words. The full page draws them all. Where a chat gives less height, the picture gives way to its figure, for 1 thing too.
- 1 week, 4 weeks, 12 weeks, 1 year or all: the card asks for the figures again. Change takes a thing off, or adds one of the things this person logs most: the rows of the answer to `trends`, by their ids. Nothing of this is saved.
- Goals alone are a line each: the goal, what is left, and where it stands. An answer of one sentence, or of today, has nothing for the card, so it shows the answer's first sentence.

## How it works

| Step | Where |
|---|---|
| 1. `get_figures` answers as without a card | `app/services/page_reads.py` |
| 2. The card's figures are read through the answer's own link, so the card, the words and the page behind the link are one set | `question_card.of`, `app/services/question_card.py` |
| 3. The page draws them. It works out places, never a figure: every number comes with its words | `places`, `app/cards/look.js`, and `Placed`, `tools/question_card/src/placed.tsx` |
| 4. For another period it sends `get_figures` through the chat app, with the names the answer gave, and tells the assistant what now stands on the card. If the app does not let a card ask, there are no buttons. A tap holds nobody's words, so it never brings back a figure a limit holds back, but on the card that was made for an ask of it by name (`app/services/by_name.py`) | `again`, `tools/question_card/src/placed.tsx`, and `talk`, `tools/question_card/src/main.tsx` |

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
| 1 picture in the chat, so an answer on 3 things is seen nearly whole on a phone | 2 pictures, as it was until 30 December 2026: 3 things came to 918 px, and a phone shows about 520. All of them: 5 things came to over 2 screens of a phone |
| A lift's change names the day the earlier of its two figures was done: "Its best is up 12.3 kg since 1 Oct." It can be a day before the graph begins, and stands in the answer alone, after the change of the line. A record younger than the period is "so far", and no period is said that is longer than the record | "Its two figures are its best of 8 Sep to 5 Oct and of 1 to 28 Dec", and "2 sessions in these 12 weeks" to somebody 1 week in |
| The server cuts the line, says the break and sets the height | The card doing it, which could then differ from the page behind the link |

**The tests:** `tests/test_places.py` and `tests/test_places_question.py` (the figures), `tests/test_answer_page.py` and `tests/browser/test_answer_page.py` (the page).

# Both cards in a light and in a dark app

- A card is drawn on its own dark ground, with round corners, and its page is see-through round them, so the chat shows there.
- A browser lets a page be seen through only when the page is light or dark as its frame is. Where they differ it paints a ground of its own behind the page: white in a dark app, which showed as white corners (found 29 December 2026).
- So the page is light or dark as the chat app says it is: `theme` in the app's first answer, and again each time the app changes it. Until the app has said which, the page is as the device is. One piece does it for both cards, `app/cards/theme.js`, which `page` in `app/cards/__init__.py` puts after each card's own script.
- The card's own colours do not change with it. The tests: `tests/test_card_theme.py` and `tests/browser/test_card_theme.py`, which reads the colour of the corner itself.
- Seen in Chromium, in a stand-in app. Not yet seen in a real chat app or on an iPhone.

## What is left

- A weight's line is the one every page draws: `body.line`, with a stop where the record breaks off (`day_rules.breaks`). It says from how many days on a line is by the week, and the weeks go from Monday to Sunday. The large figure is `body.latest`.
