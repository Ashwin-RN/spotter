# What a card says: the contract

**Goal: a card holds the answer to what was just said, in the same 5 places every time, and every figure on it is Spotter's.**

Written 30 December 2026. The code: `app/services/places.py` has the shape and the most of each, `cards.py` the card after a log, `question_card.py` the card of a question, `plan_cards.py` the card of a goal or a routine, `reads_worked.py` the card of how much to eat, `app/whole.py` a figure and how much of it is known. The examples: 88 made-up cards in `tests/fixtures/card_says/`. `tests/card_shape.py` works every sum of a card out again, and holds the examples and the cards of the tests to this page.

It is handed over under 1 key, `card`, beside the fields that the pages draw from today. When the pages draw from `card` alone, those go. **Changed 30 December 2026:** they are gone. `spotter/card` holds `card` and nothing else, or `{"nothing": true}` where no card is drawn, and an old chat's card shows the first sentence of its answer.

## Rules over all

1. The card works out no number. Each figure comes with its words. A bare number only places a mark, and stands in 1 measure for the whole picture. It is never read out. Pounds are in the words.
2. A place with nothing true to say is left out, or is an empty list where this page says "always". It is never a 0 or a dash.
3. 1 shape for every kind of record. No field, and no line of code, names a kind of food, lift or substance.
4. What the person never wants brought up is on no card.

| What | Most | Past it |
|---|---|---|
| A name | 64 letters | Cut at a word, with "…". The chat has the whole |
| Any other words | 110 letters | Said shorter. A sentence is never cut |
| Rows in `compared`, `bars`, `sets` | 5 | The first 4, and `more` with the count and the rest |
| Sets in a row | 12 | 11, and a block with "+4" for the rest |
| Lines | 4 under a picture, 12 on a card with none | The last one names the rest |
| `next` | 3 | |

A figure never gives way. The line for who hears a card (`text`) has no most.

## A card

`card` is `{"nothing": true}`, or:

| Field | Holds |
|---|---|
| `parts` | 1 part for a log, a goal, a routine, how much to eat, "how am I doing". Up to 4 for a question that names several things |
| `lines` | The other things of a message, 1 line each: `{mark, name, figure, day, was, left, words, best}`. A correction, or a try that did not go in, is a line beside something else, and a part when it is alone |
| `title`, `view`, `ask`, `look` | The title of several parts, the page's address, what a button sends, the person's own look |

**A part** has `id`, `name`, `answer`, `compared` and `next` always, `picture` and `note` when there is one, and no other field. `id` is the name `get_figures` has for the thing, or the row's own id, since a person can rename a thing. `note` is 1 short line that the answer cannot stand without.

## A figure

`{value, unit, words, estimated, without, of}`, and `note`.

| Field | Is |
|---|---|
| `value` | The number, or empty when it is not known. Never 0 for "not known" |
| `unit`, `words` | As the person has them: "80 kg", "2 pills", "no help" |
| `estimated` | How much of `value` is an estimate, in the same unit |
| `without`, `of` | How many entries have no figure, out of how many |
| `note` | There when `estimated` or `without` is over 0 and there is a number: "Estimated", "1 of 5 not known" |

- What a thing holds can be an estimate. What the person did never is: a weight, reps, minutes, a weigh-in.
- The same figure in 2 places of a card is the same in all its fields.
- What is left or over from a sum that is not whole starts with "about". Never "at least" or "at most".

## The places

**`answer`** is a figure, or `{words}`. For a log it is what was logged now.

**`compared`** has 0 to 5, each words or a row.
- Words: `{kind, words}`, of `before`, `since`, `target`, `now`, `eaten`, `burned`, `training`, `changed`.
- The last 3 sessions of a lift asked for by itself, the latest first: `{kind: "session", words, when, figure, text, blocks}`. `blocks` are those of a picture of `sets`. `words` are for a card that draws none.
- A row: `{id, name, now, was, when, sets, best, target, side, stands, left}`. `was` is the last one of an earlier day.
- A target whose bar is in the picture is not said here again.

**`next`** has 0 to 3 of `{kind, words}`, of `left`, `over`, `goal`, `stands`, `program`, `pace`, `nearest`, `way`, `keep`, `log`, `find`, `sure`, `ask`. The first matters most. An answer that ends at a limit or at "not known" always has 1. A goal's words say what they measure when that is not the large figure. No card says that a person is behind.

**`side` and `stands`:** `side` is `reach` or `under`, from the target. `stands` is `left`, `reached` or `over`. Only `under` can be `over`. A day that is closed under its limit is `reached`, with no `left`.

**The order of a person's things:** what they put first, then what has a target or was asked for, then the rest. `places.followed` is the 1 function that says so.

## The pictures

| `kind` | Holds |
|---|---|
| `bars` | `rows` of what adds up over the day |
| `sets` | `rows` of `{id, name, figure, text, blocks}`. A block is `{words, weight, under, todo}`. `todo` is true for a set still to do |
| `line` | `lines`, and `periods` |
| `path` | `start`, `now`, `goal`: numbers, to place 3 marks |
| `amounts` | `rows` of `{name, number, words}` |
| `body`, `list` | The muscles, and entries in words |

**A row of `bars`:** `{id, name, before, this, day, target, side, stands, left, entries}`. `this` is all of the message. `day` is the day's sum. `before` is left out on the first of the day. With no target `target`, `side`, `stands` and `left` are left out.

**`more`** in `bars` and `sets`: from 6 rows on, `{count, rows}` with the others.
- **`listed`:** on a row under `more` whose figure is not whole. `words` is the figure in a list, "about 13.7 mg" for an estimate, and `note` is what goes in brackets after it.

**A `line`:** `{name, points, each, low, high, breaks, gaps, adds, by, goal, plans}`.
- `points`: `[day, number or empty, words, the day in words]`. `each`: what 1 mark is of, `day`, `week` or `month`. `adds`: bars from 0. `by`: what a mark is an average of.
- `breaks`: `[{after, words}]`, `after` the place of the last mark before the break.
- **`gaps`:** words for the empty marks of what adds up: "3 days have nothing logged", "1 day may not be complete". Where a mark is a week it is "2 weeks have nothing logged", and where it is of several months, over 5 years, "3 bars have nothing logged". What counts every day has a mark for each day or week between the first and the last. What is done on some days has no gap for a day without it. A day inside a break is not counted.

**A line needs 5 points.** Fewer: no `picture`. A point is a mark that at least 1 entry stands behind. A true 0 is a point.

**`periods`:** `{list: [[id, words]], chosen}`. A period is in the list if it has 5 points and holds logged days that no shorter one in the list holds. With under 2 in the list it is left out. A person who named a period gets that one. If they named none and theirs has too few points, they get the next longer one that has enough.

## Which card

| What came | Card |
|---|---|
| A log | The first thing of the message with something to draw is the part. The rest are lines |
| What adds up over a day | The day with its bars |
| A reading, or a session with figures of its own | Its line, or its sets for a lift |
| A goal that is set, a routine that is saved | The goal with its path, the routine with its sets still to do |
| A question | What its words ask for, and what the assistant named. "Goals" beside a named thing draws only the goals of that thing |
| How much to eat | What to eat, what that rests on, and the ways |
| Talk, a delete, an answer with no part and no line | `nothing` |

`nothing` closes the box: the page asks for a height of 1, and then of 0. An assistant that reads figures to answer talk says so with `card` false on `get_figures`, and nothing is drawn. Where it does not say so, the card comes.

## How much to eat

| Step | Rule |
|---|---|
| What the goal needs | What they burn (`metrics.maintenance`) and the goal's pace at 7,700 kcal a kilo |
| The gap | That, less the food of the last 7 days that count |
| Normal swings | The scatter of their own weigh-ins round their straight line. A gap inside it is nothing to change |
| Food | In steps of 50 from what they eat, to the side of the need that keeps the goal's day. Never under 1,200 |
| Movement | More minutes a week of the cardio they log the most minutes of. (MET - 1) x 1.05 x body weight an hour. Walking for an activity with no MET, and for a person with no cardio |
| The most movement | 300 minutes a week with all the cardio they do already. A minute at 6 MET or more counts as 2 |
| Both | Half the gap each, each to its own limit |
| The day | With food alone 1 day, said with "around". With minutes always from `day` to `late`: `late` counts half of the movement's calories, which can be up to 50% out |
| A gain | Food alone |

| Case, from the top the first that fits | Large figure | `next` |
|---|---|---|
| What they burn is not known | "Not known yet" | What to log |
| No goal, one that is reached, or a gain with no day it can reach | What they burn, 1,200 at the least | That it holds their weight |
| Under 5 of the last 7 days of food count, or under 5 weigh-ins in the 28 days | What the goal needs, 1,200 at the least | What to log |
| They eat under 1,200 | 1,200 | Is all of the food logged? |
| The gap is inside the swings, or it is under 50 kcal and there is no way to the goal | What they eat now | Nothing to change |
| No way that can be counted on | What they eat now | The day that gets them there as they eat now, else a doctor |
| Else | The food way | The ways |

- A figure under 1,500 has the doctor's words in `note`. Nobody is told a figure to eat under 1,200.
- What exercise burns is on no card. "3 workouts and 85 minutes of cardio a week are in it" is in `compared`.
- "Look again in 3 weeks" is `worked.LOOK_AGAIN`.

## Added later

30 December 2026:

- **The card of "goals" has a row for each goal, with `left`:** `{kind: "goal", words}`, what the goal is and how far: "Body weight 75 kg. 4 kg to go by 5 Mar", "Bench Press 100 kg. Nothing logged yet", "Back Squat 90 kg. Reached". 2 goals on 1 thing are 2 rows, and the second has the goal's own id. It has no `nearest`, since each row says how far it is. "How am I doing" is as it was.
- **The food of 1 meal is 1 thing, with its sum,** also where a message sent the foods apart.
- **What a person never wants brought up takes itself off a card, and nothing beside it.** With no calories, a meal keeps its protein. A goal that names such a figure is in no place, and is not counted.
- **What a person typed is whole sentences too,** beside something else as by itself. Only a first sentence that is too long is cut, at a word.
- **30 December 2026, a new best.** A part that is 1 lift has `best: true` when its last session set a new best, and else it is left out. The card draws the sign before the `note`, whose words tell it. A line has `best: true` too, and its `words` start with it: "New best. 3 × 5 at 90 kg".
- **2 lines above were added:** how an assistant says that nothing is to be drawn, and a gap under 50 kcal with no way to the goal. Both were built so from the start.

31 December 2026:

- **A read of days has a card.** 1 day is drawn by its things, and several by their days. A read with no figure draws `nothing`.
- **1 day:** the parts and lines of a logged meal, with every entry of the day in them. Today, `answer` is what is left. A past day, `answer` is what it came to, and `compared` how that stood to the target of that day. A day that is not whole has why in `note`, and nothing against the target.
- **Several days:** the part is the first thing the person follows that has a figure on those days. `answer` is the average of the full days, from 4 of them on, and `compared` says how many they are and on how many the target was met. With fewer, `answer` is how many days are logged, and `next` what an average needs. Anything else of those days is a line.
- **A day is a date everywhere** but in `names`.
- **A picture that adds up can have `targets`:** `[number, side]` for each mark, or null, by the target and the side that day had. `goal.words` says it, and an earlier one. With no `targets`, `goal` is every mark's.
- **`torn`:** the places of the marks whose sum is not all of it. They are drawn, and `gaps` counts them. A row of `bars` has `torn: true`.
- **`going: true`:** the last mark is a day that is not over.
- **`names`:** the weekday of each mark, or "Today", for up to 7 marks. An empty mark at an end then stays.
- **`goal.name`:** what stands before the goal's words, "Target" for a number to hold each day. With none, it is "Goal".
- **A line of `get_figures` that adds up by the day has the same signs,** for anything with a target for the day: `targets`, `torn`, `going`, and `names` for up to 7 marks. A mark of a week or a month has none of them.
- **How much to eat:** The card shows "How much to eat" only when show names it or the person asks "How much to eat" in those exact words. For other food questions, the card shows what show names.
- **On how many days the target was met** is said from 2 logged days on, with too few full days for an average too. A card of `get_figures` says it as well, under the figure.
- **2 to 4 logged days of what adds up over a day have the same part by `read_log` and by `get_figures`:** that of several days, above. `get_figures` with no time asked for begins with the first logged day. 1 day alone, a lift and body weight are as they were.
- **A day that lands on its target has no 0 in it:** "On the target that day", "Fat on the target that day", and "On the target today" where nothing is left of today, "On the target" on a card headed Today. A target to reach is "Protein target reached", as before.
- **A calorie target the person set comes before the table of cases.** It is the large figure while it is 1,200 kcal or more, moves their weight by 1% of it a week at the most, and gets them to their goal in time, as near as the swings of their scale can tell. A goal with no date, or with one too soon to be met, has no time to miss: the target has to move them towards it. With no goal, or one that is reached, only the 2 limits hold. With too little logged to know what they burn, only the 1,200 does.
- **Where it is the answer:** `compared` starts with "Your target", and `next` is 1 line: "At your target: around 11 Mar 2027", or "Stay at this. Look again in 3 weeks" with no day to say. With too little logged it is what to log, and for who eats under 1,200 it asks whether all of the food is logged. The ways are not on the card.
- **Where it misses:** the figure of the table is large, `compared` starts with "Your target is at most 2,700 kcal", and the last line of `next` is "Set your target to 2,320 kcal?". There is no offer under 1,500 kcal, or for a gain with no day it can reach.
- **The 3 ways, beside that offer:** the food way and the movement way stay on the card, since `next` holds 3 lines. An assistant still has all 3.
- **Something taken or done** (a pill, a scoop, a sauna) is a part by itself, and a line beside a meal. Its `id` is `thing:` and the thing's own number.
- **Its `answer`** is what it holds, where that is 1 thing, or the only one it is named for: "150 mg magnesium", with "1 × magnesium pill" in `note`. Else it is how many they took: "1 × tablet" for a multivitamin, and nothing more.
- **Where that amount is not known,** `answer` is how many they took, "2 × pill", `note` says "Magnesium amount not known", and `next` is `find`: "The product's name or label would fill it in". How many they took is never an estimate.
- **What 1 pill holds, or a thing to track, sent with no time of it,** draws `nothing`.
- **A total in a question of the assistant's own** says what it rests on in the words of `listed` and its `note`: "kcal sum about 40", "kcal sum 545 (335 of it estimated)", "protein g sum 6 (1 of 2 not known)", "protein g sum not known". How many are not known is said once, at the first total of its field. None of these numbers is ever a bar.
- **What a food or a pill holds, of a thing the person tracks,** is 1 more thing with a figure, on every card of a day, a week and a log. Its `id` is `thing:` and its own number, and a look can put it first or leave it out by that. With no target it has no `target`, `stands` or `left`.
- **Its days:** from what is taken alone a day with an entry is whole, and a day with none is "nothing logged", never 0. From food too, a day is whole when its food is whole and every food has a figure for it. A pill of unknown strength leaves its day out. An average says of how many days it is.
  - **31 December 2026, from which day food is asked:** always for a thing kept in mcg, mg or g. For any other, from the first food or pill that says how much of it it holds (`things.food_from`). Until then only what they log of it counts, and no food is asked about it.
- **After a log of something taken,** `compared` says "300 mg before it", and the picture has the day's sum of each thing it holds that is tracked. A sum that only says the answer again is left out.
- **In a line** the amount has no name where the line's own name says it: "Magnesium", "300 mg", "3 × pill". Else it has: "Red one", "200 mg magnesium".
- **Over some days** something taken is a line of how many and on which days, "3 × tablet", "13, 15 and 16 Dec", unless a line or the part gives its amount by the day already.
- **31 December 2026, the word after a number.** A unit stands right after its number, as the person said it: "6 min", "2 sessions", "2 katori". After 1 a plural s comes off, "1 session", and nothing is ever added. The × stands before a thing: "1 × tablet". A word is a unit where Spotter measures with it, or where the person tracks that thing in it, and it is then said in the word they track it in (`amounts.unit_of`). The same on a card, on the pages and in the answer.
