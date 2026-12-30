# The one read

Written 2026-12-27, from the design the owner agreed that day. Package 2, on top of `notebook.md`.

**Goal: a person asks their AI anything about their training or food, and one call brings the figures, what they told Spotter that bears on it, and nothing that does not.**

## A. Rules over all

1. Everything handed over is worked out in `app/services/` or is the person's own sentence with its day. Nothing is concluded.
2. A note is found by its subject (`subjects.meets`), never by its wording.
3. A note never changes a number.
4. A read writes nothing, and never fails because of its notes: what cannot be read is left out and logged as a fault, without its text.
5. One table says what may go along, one row a part. A new part is a new row.

## B. What an assistant sends to `get_figures`

| Input | What it is |
|---|---|
| `question` | What the person said, word for word. New |
| `about` | What it is about, as on a note: a list of names, or one text split at its commas. New |
| `show` | As today. With `question` or `about` it may be left out: then it is the lifts, activities and figures that `about` names, up to 4, else `trends` |
| `then` | The earlier time to set beside now: a period by its name, `best`, or the subject of something they told Spotter. New |
| `over`, `from_date`, `to_date`, `context` | As today |

The subjects of a question are the names in `about`, in `show`, and the names Spotter knows that stand in `question`, together. With none it is a broad question.

A call with neither `question` nor `about` answers as today, byte for byte. The list stays at 20 functions, 4 open in full.

## C. What comes back, in this order

| | Part | Goes when |
|---|---|---|
| 1 | `limits`: every live limit | Always, all of them, outside every cap |
| 2 | The figures asked for, and the link that draws them | Always |
| 3 | `working_towards`: goals and aims, in the person's order | Always |
| 4 | `then_and_now` | The question's figures; for a broad question, what they log |
| 5 | `notes`: what they try, then what meets the subjects, then remarks still going along, then the rest while there is room | See D |
| 6 | `usual_meals`, `food_today`, `higher_eating_days` | Subjects meet food or body weight, or the question is broad |
| 7 | `last_2_weeks`, `usual_week`, `saved_workouts` | Subjects meet a lift, a part of the body, kit, an activity or workouts, or the question is broad |
| 8 | `so_far`: what they said and did about the subject, in the order of the days | Subjects name a part, a lift or an activity |

`usual_meals`: for each meal, the foods logged most often in the last 28 days with how often, up to 3 a meal. A food logged once is not usual.

The parts of the try-out are the source (`last_2_weeks`, `usual_week`, `so_far`, `higher_eating_days`). Where a service already works a figure out, the part quotes it and works out nothing of its own.

## D. How many notes go

1. Notes other than limits have room for 5,000 bytes, one number in one place. The size is set again by the trial of the 200 notes.
2. While all fit, all go. Past that, in the order of C5; the rest is named by subject and count, never by what it says, with how to open one.
3. An opened subject comes as plain lines, each with its day and its id.
4. `context: true` on the other reads stays as it is.

## E. A figure the person never wants to hear

"Never bring up calories" and "no meat" are both limits about food, and only the first keeps a figure quiet. So the first says it: a limit may carry `unsaid`, a list of figures by the names Spotter knows. It is kept inside `about` as a sort of name of its own, `unsaid:food`, so there is no change to the database.

1. A part or a sentence about an unsaid figure is left out of every answer that puts something beside what was asked for: this read, `whoami`, the answer to a save, and a review.
2. Asked for by name, the figure is given: what a person asks for beats what they said before.
3. The answer does not say that something was left out. The limit itself still goes along, so the assistant keeps to it in its own words.

## F. One before and after

1. The branch's own (`around.py`, `chance.py`, `services/reads_around.py`) is the only one. The try-out's is not built.
2. A note of kind `trying` is a spell that a comparison may take: from its day to its end. Other notes stay out of comparisons, as today.
3. `then_and_now` sets the period asked about, from a week up, else the last 4 weeks, beside the same length before it. When the subjects meet something they try, it is before its first day and since, by the reader of F1, however the note was found.
4. It says "went with", never "caused", and what else changed in the same days.
5. What they named as the outcome is measured: hunger, sleep, energy, a lift. Where nothing of it is logged, that is said, with what to log.
6. `then: best` is when the lifts asked about stood highest.

## G. Limits at a save

The answer to a save names the limits that meet what was saved, by subject: a lift, its parts and its kit; food for a meal. A run meets no limit on meat. A figure that is unsaid is not in that answer.

## H. What it costs

Measured on the made-up person with 10 years of entries and 200 notes, on this PC, beside today's `get_figures`:
- The number of statements does not grow with the number of notes or entries.
- The time is reported for each of 5 questions. Above 1 second for the slowest, the slowest part is put right before the hand-over.
- The size of each answer in characters is reported, part by part.

## I. Files

Free to edit: `app/mcp_server.py`, `app/mcp_schemas.py`, `app/agent_text.py`, `app/short_list.py`, `app/guide.py`, `app/reading.py`, `app/services/page_reads.py`, `app/services/spells.py`, `app/services/reads_around.py`, `app/services/subjects.py`, `app/services/memory.py`, `app/services/log.py`, `app/services/review.py`, `app/pieces.py`.

New: `app/services/bears_on.py` (the table of C and what picks from it), `tests/test_one_read.py`, `tests/notebook_200.py` (the test notebook: made up, dated from a fixed day).

Another file the change needs: say which and why in the hand-over.

## J. Proof

1. The 20 open questions of the benchmark: for each, the facts its sheet lists as needed are in the answer or are said not to be known. A list of what is missing, by question.
2. With 200 notes: every live limit goes, the notes on the subject come before the others, and what is left is counted by subject.
3. "Is eating more in the morning helping?" with `about: ["breakfast"]` finds "bigger breakfast from today", is compared from its first day, and says "went with".
4. "What should I eat after training tonight?" with "never bring up calories", "vegetarian" and "no whey" kept: no kcal anywhere in the answer, both limits first, their usual meals there. "How many calories today?" gives them.
5. A call as it is sent today answers with the same bytes as before the change, over the questions the tests already hold.
6. Each new test is seen to fail with its rule taken out.
7. Old tests that go red are listed with the reason, by group. None is edited in the build.

## Note, 2026-12-28: what the review of the joined code settled

1. **E1 and G stand.** A save's answer has no figure that is unsaid, at any depth: an entry that is itself of one, such as a waist or a climb, says its kind, its id and its day. What waits for the person's yes is said whole, as nobody can say yes to a number they are not told.
2. **E2, asked for by name.** What a person asks counts, and not what an assistant puts in `show` beside their question. A word that keeps a figure out ("without calories, weight or sleep") is no asking for it. With no question sent, what `show` names is given.
3. **E1 for lifts, runs and climbs.** Each goes when its own figure is unsaid. One that the question names is still given.
4. Two notes can be shown by one name, any bench and Bench Press. A drop by that name lists both and asks which.
5. An aim about a meal counts the days with that meal, and not every day with food.

## Note, 2026-12-29: only the person's own words ask for a figure by name

The owner's word, in place of the last sentence of point 2 of the note above. A tap on an old card brought back a weight the person had said never to bring up, since a card sends names as an assistant does.

1. **With no question sent, a limit holds.** What `show` names is no asking, whoever sends it. The rule stands in `app/services/by_name.py`, for every figure and both reads.
2. **A card made for an ask by name keeps the figure.** It is given a pass, which it sends back on the first of its names, so another time on that card still draws it. The pass is signed for 1 account, 1 figure and the limits about it as they stand. It holds only while those limits stand as they did.
3. **Any other card has no pass:** one made before the limit, one of an answer the figure was only beside, one from before this change.
4. A figure held back is taken out of the ask before anything is read, on either side of a comparison and in a question of its own, for the words and the card alike. So it is in no title of a card and in no name a card sends back.
5. Words that are sent decide alone: a pass beside "without my weight" is not read. What keeps a figure out is said before it: "my weight without calories" asks for the weight.
6. A graph drawn before the limit stays in the old chat. No design takes it out.

## Note, 2026-12-30: the question's own words say what is drawn too

Table B said that with nothing in `show` it is what `about` names, else `trends`. A question about body weight that an assistant sent with neither was then answered with the whole board.

1. With nothing in `show`, it is what `about` names and then what the question's own words name, up to 4, else `trends`.
2. A name the question says to leave out is not one of them: "my weight without the calories" is about the weight, and "I have no energy" is about nothing. This is `subjects.asked_about`.
3. What stands in `show` is drawn as it was sent.
4. The subjects of a question, which find the notes and the parts beside the figures, are as they were: a name that is left out still finds its notes.

## Note, 2026-12-30: a question about food brings what to eat

1. A question about food or calories has a part `calories`, right after `limits` and before the figures: what to eat for the goal of body weight they have, what that rests on, and up to 3 ways to the goal, each with its day. The sums are `worked.to_goal`, the sentences `reads_worked.to_eat_says`.
2. It is of today, whatever period the question names. A broad question does not get it.
3. It is left out for a person who never wants calories or body weight brought up, and with no food ever logged.
4. "Deficit", "surplus" and "maintenance" are words for food in a question.
