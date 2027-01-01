# The signed-in look contract

**Goal: Today (and any other day), Progress, Goals and Settings take the type, the black and the drawings of the public pages. They show the same record, from the same reads.**

Built 28 December 2026 against `main` at `f01a2f5`.

## For the owner

| What | Before | After |
|---|---|---|
| The look | Cream paper by day, charcoal by night | Always dark, as the public pages |
| A page | Cards, tables, tiles and sheets | A board of quiet panels, 2 in a row on a wide screen and 1 on a phone. A row says a thing and its figure, and opens in place |
| Colour | Blue for most things | One colour an area, on every page: food orange, lifts blue, cardio violet, body green. Gold is what is picked and a new best |
| Food against its goals | Words | A dial and 3 bars. The goal is the dashed mark |
| A goal | Its plan line, its projection, and Behind | One verdict: Reached, Ahead, On track, or what is left of it |
| Daily and weekly amounts | On Settings | On Goals. Settings has a row that leads there |
| Setting a goal | A form on Goals | Told to an assistant. The form is one link away, at `/goals?kind=` |
| Trends, on Progress | A table | Each figure beside its own graph |
| Anything an assistant reads | | Nothing changes |

The other signed-in pages keep the look they had. No migration, no new package.

## Decisions

1. **Always dark**, whatever the phone's own setting. The owner's.
2. **Never behind.** A goal that is neither reached nor on track says how far there is to go, and a time how much faster: "2:30 faster to go". A grade has no amount between two, so it says Not there yet.
3. **A figure stands in one place on a page.** What was never logged is not drawn, and what is not known says so.
4. **Edit and Delete of lifts** stand in a row of their own, The whole session, since each changes every lift of it.
5. **A question's form asks one question** and names it (`asks`), so saving one answer leaves the others as they are. A form that names none asked them all.
6. **A unit's form sends the other unit as it is,** since `update_settings` keeps the two together.
7. **One font for every letter: Bebas Neue,** tall capitals in one weight, the tabs, the notes, the forms, the buttons and the ids included. Size, room and a softer shade carry the order: 48, 36, 24, 18 and 16 px, and nothing under 16. A letter it has not got is the system's. DM Sans is not loaded here at all. `tests/test_one_font.py` holds it in the sheet, and `tools/ui_capture.py` reads the fonts a page really draws and calls any other one a fault. The owner's, the evening of 28 December 2026: "use one font means use one bloody font". It replaces the two fonts of earlier that day.
8. **Panels of a row end level,** and one that stands alone takes the whole row, so a page with little logged leaves no empty half.
9. **A colour is never the only sign:** each area is named, a day still going is hollow, a goal is dashed.
10. **The foot of the site** is the last row, closed, on each of the 4 pages: the policies stay one tap away.
11. **One button and one text for it.** Every button is dark with a thin edge, its words in the size and weight of the text beside it. The line to copy sits in the same quiet box, no longer in gold. Gold is what is picked, the day a line stands on, and a new best. The owner's, 28 December 2026.
12. **What the old pages said and the first build left out is back:** the cardio of the last 7 days and the 4 weeks one by one, the last weigh-in of a longer time ago, what a missing maintenance figure needs, the grams eaten beside what is left, the goal of a macro not logged yet, the share of the day's food from estimates, the way to set a calorie target, a goal's start before its first entry, a goal's date that has passed, "so far" while a day's food is not over, and the questions still to answer. A read that fails is said, and is never taken for an empty record.
13. **Settings in short sentences,** each line under a choice in the size of the choice. What an assistant may do says the whole record and the settings, and lists no kind of either. The owner's, 28 December 2026.
14. **Body weight's line goes through the weigh-ins as they were logged,** each a small dot on it, on Today and on Progress. It is not smoothed, and neither panel says "trend" or gives an average over days. A day that holds several weigh-ins stands at the later one, as everywhere a day's weight is shown. The latest weigh-in is the figure printed large. A finger, a mouse or the arrow keys on a day give that day and its weigh-in, and the drawing's name counts the weigh-ins for a screen reader. The line breaks at a long gap. The line is there from the 2nd day, as on the cards. **Over 1Y and All a point is a week,** the plain average of its weigh-ins, and the page says so under the line: "Each dot is the average of a week". A week with none has no point, and the line runs on through it: it stops only where the record breaks off, at the same places as in the shorter ranges. A point reads as its week, such as "Week of 21 Dec", with how many weigh-ins it holds. The large figure, the change beside it and the figure at the line's start are weigh-ins in every range, never an average. The owner's, 28 December 2026: "It's the actual data that we're conveying, right? Let's just go back to the non-smooth line." It replaces his faint dots under a smoothed line, of the same day.
15. **A set with parts is one block.** A drop set or a rest-pause is joined, with no gap and a thin dark line between its parts, each as high as its share of the heaviest weight, so a drop steps down like stairs and 3 sets count as 3. Opened, the set says its number and what it was, and each part after the first stands under it as "then", tied to it by a line at the left. What the parts are is `lifts.whole_sets`' answer. The owner's, 28 December 2026.
16. **A goal with no date stands in a group of its own,** under those with one. It has no plan, so its bar has no mark, its target is a level dashed line across its path, and it is not counted among the goals on track until it is reached. The form takes an empty date, and never asks where a person is now: with nothing logged a goal starts from its first entry, and its row says which.
17. **Goals lists every amount of a day a person keeps to,** steps, sleep and water too (`targets.now`). The form sets its 6 as before, and says that the other 3 are told to the assistant.
18. **A wish with no number is quoted, "In your words", under the goals.** It is a live note of the kind aim. Its cue is the large opening quotation mark: it has no bar, no figure and no word for how it stands, and no count takes it in.
19. **One line says how the goals stand, and never makes a goal that cannot be judged read as a miss** (`glance.standing`). "2 of 3 on track" only where every goal can be judged. Else it counts those that go well, "1 on track", and the small line under it names the rest: "1 is too early to say. 2 have no date.". With none going well it says how many goals there are.
20. **A sheet or a script is kept a year under its own version, and every other file an hour** (`web.Static`). The version is in the address, so a changed file has a new one.
21. **3 signs are shapes, so they stand without their colour.** A warm-up set is half as high as the others and an outline. A new best has a peak on top of its lift's weight, and before the words that count them. A goal that goes well has a tick, and there are as many ticks as the line at the top counts.
22. **The other tabs load while a person reads the first.** The page opened is drawn whole. Then its script asks for the other 3, one after another, in the order of the tabs. A tap on one that has come shows it at once, Back and Forward too. A tap on one that has not goes the usual way, and the asking stops. The owner's, 28 December 2026: "make the first page load immediately, and then the other three load while the person is going through the first page."
    - **What it may ask:** Spotter's own address, never one outside. The policy of these pages says `connect-src 'self'` for it, by his "Yes, allow it" of the same day. Every other page keeps the strict line. So does one of the 4 that answers a form, is Settings with the health data taken back, or has no time zone saved yet (`web.loads_ahead`).
    - **Never an old page:** a copy lives 60 seconds in the page's memory and nowhere else, and every answer is `no-store`. All copies go when the person leaves for another window or app, or sends a form, since that is when something is logged. Past its minute one is asked for again at the next sign of life, so nothing is asked for a page that lies there unread. None is shown once the day is over.
    - **Whose it is:** a copy counts only when it carries the same session's token and the same sheet and scripts as the open page. Signed out on another device, an open page can still show a copy for up to 60 seconds.
    - **It is no visit:** it says so (`Spotter-Ahead: 1`), which only the 4 tabs heed. It does not lengthen the sign-in, and it has a count of its own, as large as the page limit and beside it.
    - **Off** with data saving or a 2G line, where the browser says so. Safari does not. After a refusal or an error nothing is asked for a minute.
23. **The amounts' form saves only what the person changed on it.** It carries what it was drawn with, so a page opened before the assistant changed the calories does not put the old ones back when only the protein is edited. A post whose record of that holds what no form draws is refused.
24. **A line is a short sentence, or a label with its value.** No comma hangs one fact on another, and nothing is explained at the foot of a panel. A day in a line has no weekday, and its year only from 12 months away (`formatting.on_day`). A goal's row is its name and its date, "Body weight 77 kg by 22 Feb", and under its bar "Now 78.6 kg. 1.6 kg to go." The mark of today's plan says "Plan". When a goal is likely reached is a fact beside its pace, "Likely date", and the sentence made for an assistant stays with the assistant. What a day or a week is held to is a target, and a goal is a goal. A setting with no choice made says "Not set", and the food that keeps a weight where it is says "Calories to keep your weight". The credit for cardio's calories stands in About Spotter. Where the lines quoted in decisions 12, 14, 19 and 21 differ from this one, this one holds. The owner's, the evening of 28 December 2026: "Have it in clear, short sentences."
25. **The new bests counted are the lifts that have one** (`glance.peaks`), so the number at the head of Lifts is the number of peaks on the page. A lift with 2 kinds of best says both in its open row.

## How it is built

| Piece | Where |
|---|---|
| The frame of the 4 pages, on `base.html` | `app/templates/signed_in.html` |
| The rows they are made of | `app/templates/_rows.html` |
| The look, read alone | `app/static/site/signed-in.css` |
| The tab that answers at once and the other 3 loaded ahead, picking a meal, reading a day along a line | `app/static/site/tabs.js` |
| The drawings, figures in and SVG out | `app/drawn.py` |
| Services' figures put in a page's order, with their words | `app/signed_in_web.py` |
| The few sums a page prints that no other read gives | `app/services/glance.py` |

- The page's policy refuses a style attribute, so a drawing places everything with SVG attributes, in shares of the width.
- Every drawing has a role, a title and a desc of its own, and every panel a heading: where the page shows none, one that only a screen reader reads.
- What stretches with the width stands in a `symbol` drawn through `use`. A rule that names the drawing around it does not reach inside, so each shape there has a class of its own.
- With scripts off, every row still opens, every link still leads and every form still saves.
- A figure the script shows is one the server wrote, in words, in the page.

## Changed since

**1 January 2027, messages.** A page that is missing, a save that is refused and every other message stand in this frame for a person who is signed in, as 1 panel with the 4 tabs. Signed out, and after a crash, a message keeps the public pages' frame and its painting. The owner's.

**30 December 2026, the graphs.** A line over days is 1 plain line, on Today, Progress and Goals, as on the cards in a chat. The 3 blocks of colour under it are gone. The dots, the goal, the plan, the words and what was going on stand where they stood.

**30 December 2026, no red on a figure.** What is past a goal to stay under is cut into stripes that show the panel, and keeps the colour its part has: the area's, or gold for a picked meal. The words say how far over. Red is only an error, or a delete.

**30 December 2026, a warm-up set** is filled as the others are, and still half as high. This replaces the outline of decision 21.

**31 December 2026, the body.** On the page a link opens, the body is the one of the card in a chat, and the muscles trained most are gold, as they are there. So gold has 1 use more on the pages. The area a page is about has 1 white line round the whole of it. The owner's pick of 2 drawings.

**31 December 2026, a page more: "What you track", `/tracked`,** with Progress lit in the tabs. A row is a thing: its name, its figure with the day or the week it is of, and 7 places, the last one today. A block is a day's sum, a mark at a height a reading, a flat line a day with nothing logged, a torn end a day that is not all known. The dashed line is the target of a day, an outline what is left of today, stripes what is past a limit, and a bar over the blocks a target for a week. It has no form and no button. `drawn.strip` draws it.

**31 December 2026, the way to it:** under the board of Progress, above "About Spotter", is 1 row, "What you track" with how many rows that page has. It is a line and no panel, on an empty Progress too, and with nothing tracked it says no 0. It points to the right, as it leads to a page, where a row that opens points down.
