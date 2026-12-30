# The figures rebuild, phase 3: events and named numbers

Written and approved on 25 December 2026. The studies named here were opened and read on 25 December 2026, four of them as abstracts only (Schwartz, Hui, Barnett, Heymsfield), and the sentences put right by them.

**Goal: a person can say what happened and when, and give a number of their own. Spotter then shows the days before, during and after, says what differed, and never says why.**

## A. Rules over all

1. The rules of phase 1, section A, hold here word for word. So does 1q: one row a thing, one table a join, nothing dressed as something else.
2. An event is what the person said. Spotter never makes one from a gap, a poor week or a note, and never guesses its last day.
3. One event is 1 time. No number of days around it makes it more, so nothing is ever claimed from it.
4. The words *because, caused, cost, helped, hurt, due to, effect, thanks to* and *worked* are in no sentence of Spotter's about an event. A sentence says when, how much and beside what.
5. Spotter keeps what has a row. What has none is not written, and the answer says so. There is no row named "other".
6. The person's own words are shown back as written. They are never sorted, searched for meaning, put in a link or in a log of calls.
7. A figure with too few days gives its day counts in place of an average, by phase 1's numbers: 5 days a side for an average, 10 a side in 4 separate spells for a claim.

## B. The pieces

### 3a. What is kept

`day_fact` holds both shapes as 0036 makes it. **No column of it is missing.** `name` is always a row of `app/shapes.py`; the person's own word is in `word`.

| | `event` | `number` |
|---|---|---|
| `name` | the kind, from the list | the kind, from the list |
| `word` | their words, such as "flu" or "Lisbon". May be empty | for a test, its name, at most 32 letters. Empty for a score |
| `on_date`, `until` | first day, last day. `until` empty: no last day was said | the day. `until` stays empty |
| `value`, `unit` | empty | the figure, and its unit as kept |
| `moment` | empty | before, during or after training, when said |
| `method` | empty | how a test was done, when said |
| `place` | empty: parked with the private kinds | empty |

- **Kinds of event:**

| Row | What a person says | One day |
|---|---|---|
| `ill` | "I was ill Monday to Thursday" | no |
| `away` | "I am in Lisbon this week" | no |
| `race` | "I ran the marathon on Sunday", a meet, a match, a show day | yes |
| `block` | "I started my cut", a build, a peak, a deload | no |
| `routine` | "I began night shifts", a new job, a new baby, a move, a month of fasting | no |

- **Kinds of number:** the scores `energy`, `mood`, `hunger` and `sleep-quality`, each 0 to 10; and `test`, something the person does and measures the same way each time: grip, balance on one foot, sit to stand in 30 seconds, sit and reach.
- A one-day event is written with `until` equal to its first day. So an empty `until` has one meaning: no last day was said.
- `log(kind="event", date, details={about, word, until})` and `log(kind="number", date, details={about, word, value, unit, moment, method})`, several in `items`. `edit_entry`, `delete_entry` and `restore_entry` take both. "It ended Thursday" is an edit of `until`.
- The same event, first day and word again is a repeat and writes nothing. So is the same number, day, moment and value, unless `allow_repeat`.
- Dates: a first day up to 2 years back, as every entry. An event may also start up to 1 year ahead: "my meet is on 14 March". A day that has not come is marked and counted down to, and is in no comparison. A number is never ahead of today.
- `shape_store.over(s, user_id, first, last)` gives the events that touch a period. `live` reads by first day only and would miss one that began before it.
- Read back in `get_log`, `get_data` (areas `events` and `numbers`), `get_figures`, `/view`, the day page and the export (`day_facts.csv` has the columns already). On the day page a person sees them and can delete them. No form in this phase.
- **Proof:** one more kind of either shape, added in a throwaway copy, changes fewer than 10 files under `app/`. A test each for export, account delete, "stop keeping my health data" and each clean-up, kept versions included.

### 3b. What is let in: a rule, not a list of what is forbidden

A number is let in by what it is measured in:

- **0 to 10:** only a score that has a row. There is no score with a name of the person's own.
- **A test:** any name, in a unit of length, weight, time or a plain count. Nothing else: no %, mg, mmHg, mmol, ng or units.
- A name that finds a thing Spotter keeps (weight, waist, steps, a lift) is sent to that thing's own kind. A name that finds a row of `NOT_KEPT` is refused, whatever its unit.

So pain has no score to go in, blood pressure, a dose, a blood value and a body fat % have no unit to go in, and no new name has to be thought of for that to hold. An event is let in by its row: a period, a dose, a symptom or an injury fits none.

What is answered, and nothing is written:

| Said | Answer |
|---|---|
| "knee pain 4 of 10" | "Spotter keeps no pain scores. Nothing was written." |
| "period started today" | "Spotter keeps no menstrual cycle. Nothing was written." |
| "120 over 80" | "Spotter keeps no blood pressure. Nothing was written." |
| "testosterone 540 ng/dl" | "Spotter keeps a test measured in a length, a weight, a time or a count. ng/dl is none of these. Nothing was written." |
| "focus 7 of 10" | "Spotter keeps a score of energy, mood, hunger or sleep quality. Nothing was written." |

- Where private notes are kept, one more sentence: "A private note can hold it in your own words." Never offered where they are off.
- `NOT_KEPT` loses `energy`, `hunger` and `sleep-quality`, and `ELSEWHERE` loses `mood`, in the same change.
- What the rule can not do: a person or an assistant can write "started 5 mg" as the word of a `routine`. It is kept as their words, read by no rule, shown on their own page, exported and erased with the rest. The privacy page says so.
- **Proof:** a table of 40 things said, half let in and half not, each with its one answer; 10 of them names that are in no list.

### 3c. A person's own number

- Two names are one when `rules.name_key` gives one key: case, spaces, hyphens, plurals. "Sit-and-reach" is "sit and reach". The first spelling is shown.
- A name that is only near ("grip" and "grip strength") is never joined. The answer names the near one and says that `edit_entry` renames.
- The first entry of a name fixes its unit. A later one in a unit of the same sort is converted by the one table of units; any other is refused, naming the unit held.
- Several a day are all kept. The day's figure is their average. A figure before training, during it and after it are three lines, never averaged together.
- A change of `method` ends the line and starts another, and the sentence says so.
- Two scores are never added, averaged together or made into one figure.
- Small change: 1 of 10 for a score's average. A test has none, so it is shown and never claimed. Among 796 people with cancer, 1 point was the best cutoff for each of 10 symptoms scored 0 to 10 (Hui 2015, *Cancer*, read as an abstract). An older study of 103 patients put it at 2.4 points for tiredness ([Schwartz 2002](https://digitalcommons.usu.edu/psych_facpub/280)), and a review finds no one value that fits every scale ([Nordin 2016](https://link.springer.com/article/10.1186/s12874-016-0167-6)). An average over 10 days or more moves less than one rating does. The first plan said 2.
- In a link a test goes by the id of one of its entries, never by its name.

### 3d. Spells: the one form everything here reads

- `app/services/spells.py` gives a `Spell`: a source, an id, a first day, a last day or none, and how it is said. One row a source:

| Source | From | Who sees it |
|---|---|---|
| events | `day_fact` | the person and the assistant |
| the program | `plan_program`, and `plan_change` for the ones before it: each from its start to the next one's, or to the end of its weeks | both |
| daily and weekly targets | `target_change` | both |
| time off | a stretch of 7 days or more, and over twice the usual gap, with no training logged or said | both, as "no training logged", never "time off" |
| private notes that carry a day or an end | `memory_note` | the person's own page, when notes are kept. The assistant only when they are shared |

- A note is only drawn. It is never counted, compared or turned into an event. When a note and an event touch, both are drawn, each in its own words.
- Marks, before and after, side by side, and the list beside a "why" all read this and nothing else.

### 3e. Before, during and after: how the days are cut

`app/around.py`, pure. In: a spell, the other spells, the days of the thing, today. Out: the stretches, or why there is none.

1. **During** is the first day to the last, both included.
2. With no last day said there is no "during" and no "after". There is **before** and **since**, up to today, and the sentence says "no last day said".
3. **Before** ends the day before the first day. **After** starts the day after the last. Each is 28 days, or a number the person names.
4. Each stops sooner at a break in the record (`day_rules.runs`), at the end or start of another time of the same event, and at today. Then the longer is cut to the length of the shorter, so both are equally long.
5. Under 7 days each: no comparison, and the answer says which side is short and by how many days.
6. Events of the same kind and the same word that overlap or touch are one time.
7. **Two different events that overlap:** a day counts for each of them. No day is shared out or dropped. The answer names the other one with its dates: "Flu, 8 to 12 Nov, falls inside the same days." When the two cover the same days, it says that the record can not tell them apart.
8. A program that changed, a target that changed and time off inside any stretch are named the same way.
9. Today's sum is left out while it can still grow.

**Proof:** a table of 30 spells on one made-up record, each with its days by hand: one day long, no end, touching, nested, over a break, ending today, ahead, the first week of a record.

### 3f. What may be said of it

| Times it has happened | What is said |
|---|---|
| 1 to 3 | The figure of each stretch with its days; the last figure before and the first after, with their dates; the difference, and whether it is over the thing's small change. Then: "It has happened once, so the record can not say whether it was this. Anything else that changed in those days would look the same." |
| 4 or more, 10 days a side | The same, and the words of phase 1: "tends to be higher after", "tends to be lower after" or "no clear difference". Then: "The record does not say why." |

- With 4 times or more, **the 7 days just before each start are left out** of the averages and of the claim, drawn hollow and said. Many events begin after a poor week: people rest when they are run down. Tried on made-up records where nothing changed, with events that follow the poorest week: a false claim in up to 21 of 100 with that week in, at most 4 of 100 with it out.
- With 1 to 3 times the last week stays in, since nothing is claimed.
- One other thing that changed is named from the spells and, where none is held, the second sentence stands alone.
- **"Why has my bench stalled?"** is answered with facts in a fixed order: how long it has been level; what changed on or near that day (spells first, then sets a week, food, sleep and weight that moved by more than their small change); what did not; which days nobody spoke for. No reason is given. The answer says that the record does not say why.
- **"What did my two weeks off do to my bench?"** needs no event: the spell is the time with no training logged that lasted about as long as they say. When none fits, the answer names the longest there is.
- Grounds: one change with one before and one after does not carry a cause; the usual standard asks for the effect at 3 separate points in time ([What Works Clearinghouse](https://files.eric.ed.gov/fulltext/ED510743.pdf)). A poor spell tends to be followed by a better one by itself ([Barnett 2005](https://pubmed.ncbi.nlm.nih.gov/15333621/)). Spotter asks for 4, its own number from phase 1.
- **Proof:** no claim from 1, 2 or 3 times on any record (0 of 100 in the trial). From 4 times, a false claim in at most 8 of 100 of any sort of record, events that follow a poor week included. A true step as large as the usual day-to-day scatter found at least 60 of 100 with 4 times and 85 with 6 (62 and 89 at worst in the trial). A test reads every sentence of this phase for the words of rule A4.

### 3g. Pictures and calculations

Each is one rule. "Too little" is what is said when there are not days enough.

| What it answers | From | Least | Too little |
|---|---|---|---|
| **Marks on a chart.** What was going on then | spells that touch the chart: one day a thin line, a stretch a shaded band, each with its word at the top and in the words beside the chart. At most 6, the longest first, and "2 more" | 1 spell | no mark, and nothing said |
| **Before and after.** What it was like around an event | 3e, drawn on one line of days counted from the event. Several times: thin lines and their middle | 7 days a side; 5 with a figure | "Only 3 days since. It takes 7." |
| **Side by side.** This build against the last | 2 or 3 spells, or 2 programs, by week from the start; for a race, by weeks before the day. `compare.times` works out each week | 3 weeks in each | which has fewer, and how many |
| **Your usual range** | the last 28 days before today, since the last break, in order of size: from the r-th lowest to the r-th highest, r being a tenth of one more than the days, rounded (3 of 28, 2 of 20) | 20 days | "12 of the 20 days it takes" |
| **Calories for a rate** | the steady figure of 1h, plus the kg a week × 7,700 ÷ 7 | the steady figure exists | what 1h says is missing |
| **Weekend against the week** | average eaten on each, against the steady figure | 5 days each | the day counts |
| **Per kilo of body weight** | a day's grams, or a meal's, or a lift, by the 7-day average weight of that day | a weigh-in within 7 days, 5 whole food days | which is missing |
| **Metres per heartbeat** | metres a minute ÷ average heart rate, for runs of 20 minutes or more | 3 runs in each stretch | how many there are |
| **Race time** | the best run of 5 km to 21.1 km in the last 12 weeks: time × (new distance ÷ old) to the power 1.07 | 1 such run | "No run of 5 km or more in 12 weeks" |
| **Before the record goes quiet** | the 4 weeks before each stretch of time off, against the other weeks | 4 stretches | the stretches, each with its dates |

- **Usual range** is said as what was, never as a chance: "Between 52 and 58 on 24 of your last 28 days. Today 61." Days next to each other are alike, so the next day falls outside more often than 2 in 10: 21 to 34 of 100 in the trial, and 3 days in a row in up to 20 of 100. So 3 in a row is stated and never called a sign of anything. It is the person's own range, since people differ by up to 70 beats in resting heart rate, and most vary far less from week to week ([Quer 2020](https://pmc.ncbi.nlm.nih.gov/articles/PMC7001906/)).
- **Calories for a rate** is "a place to start", and says to look again after 4 weeks: weight often falls faster than this rule in the first month, then slower ([Hall 2011](https://pmc.ncbi.nlm.nih.gov/articles/PMC3880593/), and Heymsfield 2012, read as an abstract). No figure for a loss of over 1% of body weight a week **P**, or where it comes out under 1,200 kcal: the answer says that Spotter gives none that low. Every figure under 1,500 carries one sentence more: "Under 1,500 a day for a man, or 1,200 for a woman, is for a doctor to say" ([Harvard Health 2024](https://www.harvardhealth.org/staying-healthy/calorie-counting-made-easy)). Spotter does not know which the person is, and does not ask.
- **Race time** is for running only. Over 21.1 km it adds: "Half of marathon runners take 10 minutes or more longer than this rule says" ([Vickers 2016](https://pmc.ncbi.nlm.nih.gov/articles/PMC5000509/), whose shortest race is 5 km, and which took 1.07 as the middle of published values from 1.05 to 1.08). The 12 weeks are Spotter's own.
- **Metres per heartbeat** names what the record does not hold: heat, hills and wind.
- **Proof:** each on a record worked out by hand, one just short of its least, and one with a break in the middle. The false claims of 3f. The range's share outside, by the trial.

### 3h. Goals: "must not get worse" and "stay between"

- `set_goal` takes `aim`: `reach` (as now, and what every goal is today), `hold` or `between`. `hold` needs one limit and which way is worse, which goes by the kind as now. `between` needs two.
- A date is optional for both. With none it stands until the person closes it.
- With no limit given for `hold`, the answer suggests one: where they stand now, less one small change. It is set only when they say yes.
- They come back in a new list, `limits`, beside the goals of now: the thing, its limits, where it is now, and `kept`: true, false, or null when nothing was logged in the last 28 days. The goals of now, which need a target and a date, keep their list and each of its fields as they are: `_counts` in `services/goals.py` asks for `aim` too. Never "reached", never "behind".
- "Kept" goes by the figure the goal already reads: the best of 28 days for a lift, the 7-day average for weight, the latest of the others.
- In words: "Bench must not go under 95 kg: now 97.5 kg, 2.5 kg above." "Under since 3 Dec." Drawn as a line, or a band for two.
- When a `reach` goal is reached, the answer offers a `between` around it, once.
- What a goal is for and its limits live in the `details` of `plan_goal` (phase 2, 0037).
- **Proof:** a goal of each of the 4 kinds, for each aim, over a record that crosses its limit, comes back, and falls silent.

### 3i. What it costs an assistant to read

- The first instructions do not grow: 0 characters.
- `log`: two words among its kinds. How each is sent is in `guide`, topics `event` and `number`, read only when needed: at most 700 characters each.
- `get_figures`: one line, at most 220 characters, with 4 examples: "bench around flu", "this build against the last", "resting heart rate, usual range", "protein per kilo". `set_goal`: at most 200 characters.
- In all at most 700 characters over the functions' descriptions and arguments. Measured at the join, and anything over is cut.
- New result fields are null by default and left out where a day or a goal has none.

## C. The database

- `day_fact`: nothing to add.
- `plan_goal`: nothing to add here. What a goal is for (`aim`: `reach`, `hold` or `between`) and its limits are names in the `details` that phase 2 gives it in 0037. No `aim` is `reach`.
- No migration in this phase.
- `goal_metadata.csv` carries them as phase 2 carries a goal's details. `goals.csv` keeps its header.

## D. Packages

| Package | Pieces | Owns | Lines, code and tests | When |
|---|---|---|---|---|
| R1 the cut | 3e, the rule of 3f | new `app/around.py` | 250, 450 | now |
| R2 the sums | 3g: range, rate, per kilo, per beat, race | new `app/usual.py`, `app/worked.py` | 300, 500 | now |
| R3 marks | 3g, drawing only | new `app/marks.py`, called by one line each in `charts.strips_svg`, `_strips.html`; its styles | 250, 300 | now, the call lines after S |
| R4 goals | 3h | `services/goals`, `fitness_store`, `goals.html`, goal models in `mcp_schemas` after S | 400, 550 | after phase 2's K9 |
| S the seam | below | the lead | 150, 50 | when P13 and P14 are joined |
| R5 kept | 3a, 3b, 3c | `shapes`, `shape_store`, new `services/happened.py`, a row in each join | 700, 900 | after S |
| R6 spells and answers | 3d, 3f, 3g around, side by side, quiet, why | new `services/spells.py`, `services/reads_around.py`, rows in `pieces` | 700, 900 | after S; tries events by R5's rows as fixed data until joined |
| R7 answers of the sums | 3g, the rest | new `services/reads_worked.py`, rows in `pieces` | 400, 500 | after R2 and S |
| The lead | join, fingerprints, the can-and-cant pages, privacy words, `library/`, dated notes in older contracts | | | last |

- Side by side: R1, R2 and R3 first. Then R5, R6 and R7 at once, and R4 after phase 2's K9. Nothing else waits for phase 2 but the seam.
- What is handed on: R1 gives `cut(spell, others, days, today)`. R5 gives rows of `day_fact` and `shape_store.over`. R6 gives `spells.of(s, user, first, last, page)`, which R3's marks and R4's words read.

**S, the seam with phase 2, made once by the lead before either phase touches these files.** Each is a table; both phases add rows and neither edits a function:

| File | The table |
|---|---|
| `pieces` | `PIECES`, `NOT_KEPT`; and `grouping()`'s chain of ifs becomes rows, first that fits |
| `page_reads` | `_comparison` picks its reader from one table, name to function. New readers live in their own modules |
| `log_shape`, `mcp_schemas`, `mcp_server`, `agent_text` | `SHAPE_DETAILS`, `SHAPE_ARGUMENTS`, `SHAPE_RESULTS`, `SHAPE_FIELDS`, `SHAPE_STEPS`, `SHAPE_HOW`. `SHAPE_TOPICS` says "of a day" for all: its words move to the row |
| `shapes` | the helpers that read `of(DAY)` alone take the shape |
| `chance`, `services/fields`, `data`, `entries`, `export`, `account` | least changes, areas, facts and files: the tables 1q makes |
| `charts` | strips take a list of things to lay over: marks (3), labels (2) |
| `day.html`, `privacy.html`, `health_data.html`, `library/`, `docs/can-and-cant*.md` | one include, or one list row, for each phase |

Phase 2 alone owns the set and workout details, warm-ups, left and right, and labels. Phase 3 reads them when they are there and builds nothing for them.

## E. Tests

- Every new test fails on the code before its piece. The proofs of section B run with a fixed seed.
- The 12 people, and what each is there to show:

| Person | Must hold |
|---|---|
| logs everything | each picture and each sum of 3g |
| forgets a third of workouts | before and after give the days nobody spoke for |
| never says what kind of day | the same, and no claim |
| half-logs weekends | rate and per kilo leave part days out |
| stops for 2 weeks | the two weeks off, with no event said |
| stops for 5 months and returns | no stretch crosses the break |
| has 1 entry | each "too little" sentence |
| has 10 years | 40 events: 6 marks and "34 more"; time to answer under 1 second |
| uses lb | tests, per kilo and limits in lb |
| crosses time zones | an event's days are the person's own |
| imported everything | events said beside imported days |
| logs nothing | an event alone is kept, shown and claims nothing |

- Edits to existing tests, for the owner's yes, exact lines at build: the head revision (as phase 2 leaves it, `0037`) in `test_hardening_schema`, `test_consent_schema`, `test_macros_schema`, `test_rebirth_review`, `test_rebirth_memory`, `test_rebirth_stage9_counter`, `test_notes_schema`, `test_import_parts_schema`; the kinds `log` and `edit_entry` take in `test_calls_reading`, `test_nulls_and_repeats`; names known and not known in `test_pieces_list` and `test_figures_words.py:123`, `:124`, `:209` (`energy`, `hunger`, `mood` and `sleep-quality` are kept now); the goal's fields in `test_goals`, `test_mcp`; the export's files in `test_export`, `test_import_parts_readers`; the date and words of the privacy page in `test_policy_records`; the fingerprints in `test_rebirth_agent_surface`, `test_feedback`, `test_inputs`. A red test outside the list stops the package.

## F. Exit check

- Of the 16 questions, "Why" and "Event" pass in 2 of 3 chats each. The other 14 are no worse.
- Of the 260 questions, by the first reader's count, 91 worked out after phase 2 become 131. By a stricter reading, of those 40: **30 get their whole answer in figures, 10 get the facts of a question that asks for advice or a cause.** Of the 30, 7 need phase 2 as well (16, 71, 92, 152, 182, 183, 228).
  - Whole: 13, 16, 20, 21, 27, 30, 35, 56, 62, 69, 71, 72, 92, 98, 99, 103, 112, 151, 152, 163, 182, 183, 186, 197, 201, 222, 228, 241, 244, 258.
  - Facts only: 3, 17, 29, 48, 74, 77, 94, 185, 189, 190.
- A kind of event and a kind of number added in a throwaway copy, each under 10 files.
- Every changed page through `tools/ui_capture.py`, and the pictures opened.
- Privacy: a new row on `privacy.html` after "What you say of a day": "What you say happened: an illness, a trip, a race, a training block or a change in your days, with its first and last day and your own words. Scores you give from 0 to 10 for energy, mood, hunger and sleep. Tests you name, with their figure and how you did them." The same in the Nevada list, in `health_data.html`, and in appendix A and B of `docs/contracts/consent-and-policy.md`. It goes live with the code. The page promises a notice on the site, and an email where practical, **before** what Spotter keeps changes: the lead does both first. Nobody is asked for their health yes again (the owner, 24 December 2026, for phase 1).
- Two reviewers on a frozen copy, then the whole suite on a clean export before a push.

## G. Not in this phase

- **When a change began.** 1 question (96). On made-up records a plain rule named the week about 2 weeks late, and named a change where there was none in up to 10 of 100. Known methods were tried on 500 readings or more and are least sure near the ends ([Shi 2021](https://arxiv.org/pdf/2101.01960)). The chart from the first day of the cut is there to look at.
- **Pool lengths.** 1 question (121). It needs the length of the pool, which nothing holds.
- **Alcohol, caffeine and fibre.** 1 question (70). They add up through a day, which would be a second rule for numbers.
- **A finish time for a ride.** 1 question (120). The rule for running is not shown to hold for it.
- Events on a form, an event made from a note, a readiness score, any forecast of illness or injury.
- **What good weeks share.** 3 questions (27, 71, 77). With many things looked at, one differs by luck: an answer with no claim that still sounds like one.
- First to go if the phase must be smaller: 3h.

## Notes from the build, 2026-12-25

- **3f, how often a true step is found.** The rule and its limits stand. The worst sort of made-up record gave a false claim in 7.0 of 100, over 256 sorts of 300 records each. A step as large as the usual day-to-day scatter is found as often as 3f asks, 60 of 100 with 4 times and 85 with 6, where the record has no slow wave of its own and a day keeps at most half of the day before's difference. The lowest found in 100:

| How alike two days are | No slow wave: 4 times, 6 | A slow wave, up and down in 120 days: 4 times, 6 |
|---|---|---|
| 0 | 96.7, 100 | 47.7, 85.0 |
| 0.3 | 88.3, 98.7 | 31.7, 65.7 |
| 0.5 | 72.3, 94.3 | 20.3, 58.0 |
| 0.8 | 47.7, 68.0 | 17.3, 39.0 |

  So "no clear difference" on a record that drifts says little. No claim went the wrong way round.
- **3g, race time.** The runs it is worked out from are 5 km to 21.1 km, judged to 0.1 km, and with none it says so: "No run of 5 km to 21.1 km in 12 weeks." For a distance under 5 km it gives no time: the shortest race of the study is 5 km.
- **3g, weekend against the week** takes the same days as the steady figure beside it, so both sides are of one period.
- **3d, a program that was deleted** and followed by another comes back as one that was on: `plan_change` holds no line for the delete.
- **3f, a time off.** "Bench before and after my two weeks off" stays phase 1's answer, before and after the last break. "What did my two weeks off do to my bench" is 3f's.
- **3g, before the record goes quiet, level and a time off** are read over the whole record, whatever time is asked for.
- **3a, an event with no last day** is shown on its first day and on today, not on each day between.
- **3c, a comparison goes by one line of a number:** the one with the most days in the 12 weeks up to its latest entry, and it names it.
- **3e.7, what else was going on** is one sentence, each thing once with its dates. What covers the same days, or ran all through them, has its own.
- **3g, metres per heartbeat** says that heat, hills and wind are not counted in, in place of "the record does not hold": metres climbed are kept since phase 2.
- **3g, a time that the rule sets** (the usual range, before and after an event, a race time and the like) is not offered in other lengths on its page: the answer names its days.
- **3e.7, what stands above the picture,** is one rule for every answer of its own, those of phases 1 and 2 too (two times, a break, what is ahead, details, labels): what was asked, then how few it stands on and what is not known, up to 3 sentences and 200 characters. The rest is behind "more". Of two things that start on one day, one sentence says that the record can not tell them apart.
- **3f, the 7 days left out** from the 4th time on stand beside the 28 days before a start, not in them, so each side has as many days that count and 7 days a side can be compared however often it happened.
- **3e.4, a break across an event:** the silence before it and after it are one, less the event's own days. So a race in the middle of 40 silent days is set beside nothing.
- **2h, weeks kept up** go by the one count of weeks (phase 1, 1e): a week with other training is a week without this. The days nobody spoke for are named beside both.
- **2h and 2i, claims from sets:** the sets of one workout on one side are one sign, not five, so a claim goes by their average. What is shown is of all sets, as before.
- **2c, half a set** is said as a half wherever sets are: 1.5 sets, not 2.
- **2j, a distance goal** tells 17 of 100 people who are on pace that they are behind (21 at worst), over the 15 agreed. The other 7 kinds hold it.

## Notes from the end review of what is shown, 2026-12-26

- **3e, every one of a kind.** "Weight around every race" takes every race, whatever each was called. By its own words ("flu") it takes those of that word alone.
- **3e, which one a word means.** Of several, the latest that has begun. One that is to come only when there is no other, or for "next". "My holiday" is the trip that was said, else the last break in the record.
- **3g, level** of a thing that went on rising says that it has not stalled, with the last 28 days beside the 28 before.
- **3g, a time of its own.** The usual range, a rate, weekends, a race time, left against right and what is next each look at days their own rule sets. A length sent with one of them is not used, and `from` and `to` are the answer's own days. A length said after an event, "weight around flu for 14 days", is how many days on each side.
- **2h, hard sets** are said as what was counted, "Sets with 3 or fewer left: 48 sets, 4.8 sets a week", since "hard" is a judgement and no figure. The person's words for it are found as before.
- **3h, a goal to keep** is an open goal in every count. Asked about an earlier day, it is read as it stood on that day, its limit too.
- **2h and 2i, protein for each kg and the likely most for each kg** say their least change, as every other comparison does.
- **A number with no unit** in a question is in the unit of the thing it is asked of: "sleep over 8" is 8 hours.

## Notes from the end review of what is written, 2026-12-26

- **3c, a name that is not kept** (E20) is found word by word, whatever stands between the words: "pain, knee", "knee/pain" and "(pain)" are one. A new name given by an edit goes by the same rule, a new spelling of the old name too.
- **3c, a plain count** goes under any other name. So "insulin, 10, count" is taken, and the refusal of "10 units" says not to send it so.
- **3c, a figure too small to keep** is refused, and never kept as 0. A figure that is moved to another name has to fit that name's unit.
- **3c, a repeat** is the same name, words, moment and figure of a day, the figure in the unit the first is kept in.
- **3a, one event that is there twice** (one brought back beside the same, or one renamed to the same) is one time of it in every count.
- **3g, marks on a chart, Progress and a lift's page.** Their charts mark only what the person said happened (`spells.happened`): at most 6 are marked, the longest first, and a gap in training or a target would take their place. The pages a link opens mark every source.

## Note, 2026-12-30: look again after 3 weeks

"Calories for a rate" now says to look again after 3 weeks, not 4 (the owner's pick), and what to eat for a goal says the same: 1 number, `worked.LOOK_AGAIN`. The calories that hold a weight are worked out of the last 21 days, so after 3 weeks all of them are on the new way of eating.
