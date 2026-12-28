# The figures rebuild, phase 2: details and labels

Written and approved on 25 December 2026. **P** marks a number of Spotter's own, with no study behind it. The studies named here were opened and read on 25 December 2026, two of them as abstracts only (Zourdos, Senna), and the sentences put right by them.

**Goal: a person can say how a set or a workout went, and put their own word on an entry. It stays on that set or entry whatever is done to it, and Spotter answers from it.**

## A. Rules over all

1. The rules of phase 1, section A, hold here word for word. So does 1q: one row a thing, no list of names beside the table.
2. A detail nobody gave is not known. It is never 0, never "no", and never worked out from another set.
3. A detail is part of its set or its entry. It has no life of its own: no id, no date, no delete.
4. Every answer that rests on a detail says how many of the sets or workouts it was given for.
5. A label keeps the person's own word. Two spellings are joined by a rule, never by a guess.
6. A sum or a rule of training is said as what it is: its name, what it was worked out from, and that it is a rule.

## Before the pieces: one side, tests that watch it, and reads that grow no more

A review of the whole code (25 December 2026) found that 6% of `app/` serves the stores of before the move, which can not be switched back on, and that over a third of the tests watch only those. The owner's yes to each of these is of the same day. In this order. S2, S3, S4 and S6 are joined and tested in one run; S1 and S5 each have a run of their own:

- **S1 Tests watch what is live.** The shared set-up of the tests, and `evals/need.py`, stand on the switched side. A test whose expected value differs there is shown with its reason. A test of the old side alone goes with the step that takes its code.
- **S2 The pilot goes:** `context_api`, `services/athlete_context`, `services/context_timeline`, `services/context_precision` and the pilot's page paths, where nothing live reads them.
- **S3 One surface:** `build_server` and `mcp_schemas` describe one side. The published function list stays the same to the letter.
- **S4 One path:** no `active()`, `folded()` or `legacy` in a service. The export of before the switch and its button on Settings go.
- **S5, after phase 3:** the mover, the settings that choose a writer, the old models and, last, a migration that drops the 16 old tables, after a backup. Older migrations stay. With it go the names nothing uses.
- **S6 Reads that grow no more:** an answer reads the lifts it is asked about, as columns. A first day is asked of the database. The hourly clean-up of foods has an index to go by (in 0037). A set is one named thing with one list of its fields, which a detail joins as a row.
- **Proof:** a made-up person with 10 years gets each of the ten most used answers in under 400 ms where half a year takes under 120, on the same PC. Every answer is the same to the letter before and after S2 to S6, on the 12 made-up people. An export made before the move can still be brought in.
- **Goal dates, a trial:** a random walk with drift on weekly means, for each kind of goal, against `app/finish.py`, on the proofs of phase 1's 1g. It takes the place of today's rule only if it wins on them.

## B. The pieces

### 2a. Where a detail lives, and why it can not get lost

**Not in a table of its own** (the owner's yes, 25 December 2026). Each of the four training tables gets one nullable column, `details`: a short JSON text such as `{"reps_left":2,"side":"left","technique":["paused"]}`. The plan said one side table. That does not carry both well:

- An edit of a workout throws its sets away and writes new ones (`entries.edit_entry`: `row.sets = []`, then `new_set` for each). So a set's id does not last, and nothing can point at it.
- A set's number does not last either. `lifts.number_sets` deals them again from 1. Take the second of 5 sets out, and rows kept by number would stand on the wrong sets, silently.
- Every writer (log, edit, undo, the waiting set, the import, the merge of two exercises) would have to keep the second table in step. One miss puts a detail on the wrong set.

**What a set is:** its place in its workout: workout, lift, number. It is a value inside the workout, and its details are part of that value, as its weight is. So whatever carries the weight carries the details:

| What happens | What carries the set today | What changes |
|---|---|---|
| Log, add sets later | `number_sets` gives a tuple of 6, `new_set` writes it | the tuple gets a 7th item when there are details |
| Edit another field | the sets are not touched | nothing |
| Edit the sets | the new list replaces the old | 2b |
| Undo an edit | `version_of` keeps the sets as lists, `put_back` writes them | the lists have a 7th item. `version_sets` reads older ones of 4 and 6 |
| Delete and restore | the row stays, `deleted_at` moves | nothing |
| A set that waits for a yes | `slips` holds the whole tuples of a new log, or the edit itself, which is run again on a yes | the 7th item goes with them |
| An import sent twice | matched by key or by the sets' values | details are in neither, so the match holds. 2g says what a second send may fill |
| An import in parts | `unit_values` freezes the tuples | the 7th item goes with them |
| An export brought back | `lift_sets.csv` | one column a detail, read back by the same names |
| Two exercises made one | the set's row gets another exercise | nothing |
| Account delete, "stop keeping my health data", each clean-up | by table | nothing: no new table |

- If a writer is missed, the detail is lost and reads "nobody said". It can not land on another set.
- A cardio entry, a climb and a workout keep their row through an edit, so their details stay by themselves.
- An entry with no details gives the same version, the same answer and the same duplicate key as today, to the letter.
- **Tried on 25 December in a throwaway copy** with the column, the 7th item and the rule of 2b: 96 random edits on the real functions, each undone, made again, deleted, restored and given a note. No detail lost, doubled or moved. In 29 test files that open these tables, over 900 tests passed and 15 failed: 13 hold the number of the last migration, 1 wants `notes` to be a table's last column, and 1 wants every new column named to a reader (K6 does that). The import, the waiting set and the export were tried with no details in them; with details they are read from the code and not yet run.
- **The cost:** the database does not check a detail's range. `app/details.py` does, on every way in. A detail can not be searched by the database; each reader already loads the person's own sets and works in Python.
- **The gain:** one more detail or one more kind of label is one row in `app/shapes.py`, with no migration. With one column for each detail it would be a migration each time.

### 2b. An edit of the sets that says nothing of details

`edit_entry` takes the whole list of sets. A detail not named in it stays with the set it was on. One rule, for each lift by itself, in `app/details.py`:

1. A set sent with `set_number`, as Spotter's answers give it, is that set.
2. A set with the same weight, reps, time and distance is the same set: first those in the same order, then those that moved.
3. A set whose numbers changed is the old one it took the place of, found by the fewest changes between the two lists.
4. An old set left over is gone, and its details with it. A new one left over has none.
5. A detail the edit names wins. `null` clears it.

- What went is said: "The set of 100 kg with 2 reps left was taken out." An undo brings it back.
- **What the rule can not know (tried on 360,000 random edits of one lift):** with one change at a time, or sets put in another order, no detail landed on a set with other numbers and none was lost. Among sets with the very same numbers, nobody can tell which one went: the last one goes, unless `set_number` is sent. When a set is taken out and another changed in the same edit, 3 of 100 went to the neighbour, and 22 of 100 where only the weight differed from set to set. `set_number` settles those too. The web form sends it, so a person on the page never meets this.
- `edit_entry` also takes `set_details`: `[{"exercise": "bench", "set_number": 3, "reps_left": 2}]`. "I had 2 left on that last set" then needs no list of all sets. The numbers of the set are not touched.
- A set or a workout sent a second time in chat is a repeat, as now, and writes nothing. If it brings a detail the kept one lacks, the answer says so and gives the `edit_entry` to send.
- **Proof:** the two trials above as tests with a fixed seed, on the real functions. One test for each row of the table in 2a. A test that finds every place that builds a set.

### 2c. The details

Each is one row of a second table in `app/shapes.py`: name, what it is of, range, unit, words, how it is said when it is missing.

| Detail | Of | Kept as | A person says | An import fills it from | Read back as |
|---|---|---|---|---|---|
| `reps_left` | a set | 0 to 10, in halves | "2 left in the tank", "to failure" is 0 | Hevy `rpe` | "2 reps left" |
| `warm_up` | a set | true or false | "the first two were warm-ups" | Hevy `set_type`, a warm-up column | "warm-up" |
| `side` | a set | left or right. Both sides is nothing said | "10 left, 8 right" | nothing | "left" |
| `rest_s` | a set | 0 to 3,600 seconds, before that set | "3 minutes between sets": all but the first | nothing | "3 min rest" |
| `effort` | a workout, a cardio entry | 0 to 10, in halves: how hard all of it was | "it was a 7 of 10" | nothing | "effort 7 of 10" |
| `minutes` | a workout | 1 to 600 | "took 50 minutes", "6 to 7:10" | Hevy `end_time` less `start_time` | "50 min" |
| `moving_min` | a cardio entry | above 0, at most `minutes` | "45 minutes moving" | Strava Moving Time | "45 min moving" |
| `climbed_m` | a cardio entry | 0 to 20,000 m, or ft as said | "300 m of climbing" | Strava Elevation Gain | "300 m climbed", or ft |

- **Start time is no new detail.** `occurred_at` and `original_time` are in all four tables. A workout and a climb now take `start` as cardio does, and `end`; Spotter works out the minutes. A clock time with no offset is in the person's own zone. The time of day is the clock at the place, read by one function.
- **RPE of a set.** `rpe` is taken in chat and from a file, and kept as reps left: 10 less the number, from 7 up. This is how that scale is made: 10 is none left, 9 is 1 ([Zourdos 2016](https://openrepository.aut.ac.nz/items/efef3b25-6701-4fb5-bb82-55fcd2a26027)). Under 7 the scale gives a span (5 to 6 is 4 to 6 left), not a count, so in chat the person is asked how many were left, and from a file it stays in the note as now.
- "Effort" of one set is `reps_left`. Effort of all of it is `effort`. One is never made from the other.
- **Warm-ups** (the owner's yes). A set said to be a warm-up is in no count of sets and no volume. It stays in the workout, in the list of sets and in the bests: a weight lifted was lifted. A set of which nothing was said counts, as today. The sentence says "6 warm-ups left out" when there are any.
- **A set of one side counts a half**, in sets and in volume. Today 3 sets on each side are 3 sets, with the reps of one side. Said side by side they are 6 rows, and must still be 3.
- **Proof:** each row at both ends of its range, one past them, and with nothing said. The same workout logged as "3 sets a side" and as 6 rows gives the same sets and the same volume.

### 2d. Labels

A label is a kind from a closed list and the person's own word. It is a row of the same table, whose value is a list of at most 5 words of at most 64 characters.

| Kind | Of | Such as |
|---|---|---|
| `technique` | a set | paused, close grip, no touch |
| `setup` | a set | seat 4, pin 12, blue band |
| `gear` | a cardio entry, a workout | blue Pegasus, road bike, new chain |
| `route` | a cardio entry | river loop |
| `match` | a cardio entry | Sam, doubles, league |
| `result` | a cardio entry | won, lost, drew. These 3 only |
| `climb` | a climb | the name of the climb |
| `style` | a climb | slab, overhang, crimps |

- **Two spellings.** Two words are one when `rules.name_key` gives one key: case, spaces, hyphens, plurals. The spelling said last is shown.
- **Near is not the same.** "Pegasus" and "blue Pegasus" are two. When a word is new and others of that kind are held, the answer lists up to 5 of those: "New gear: Pegasus. Held before: blue Pegasus, road bike." The assistant or the person puts it right with `edit_entry`.
- **One word changed everywhere:** `edit_entry(kind="label", changes={"label": "gear", "from": "Pegasus", "to": "blue Pegasus"})`. Each entry keeps its version, and the answer gives the count.
- A match is a cardio entry with `match` or `result`. The score stays in the note.
- **A link holds the kind and never the word:** `running by gear`, not "running in blue Pegasus". A picture of one word is a group of the first, with an entry's id: `gear:cardio-812`.
- Not on food, a weigh-in or a tape measurement: none of the 260 questions asks for one. That needs the column there and one word in a row.
- **Proof:** 30 pairs of words, half one and half two. The export, a link and a row of the call log are searched for the word.

### 2e. Said in chat

- On the folded log a part takes the details and labels of a set, and `details` those of the whole. The reader (`app/reading.py`) knows their names and other names from the rows: "rir", "rpe", "left in the tank", "rest".
- "3 sets of 8, 2 left on the last" goes on the last alone. "All paused" goes on each.
- What is said back: `get_log`, the day page and the answer to a log show a set's details after its numbers, in words: "100 kg x 5, 2 reps left, paused". A new key `details` in a set or an entry, there only when there are any. No field is removed.
- On the day page a person sees them. No form for them in this phase; the form that exists loses none (2b).
- `NOT_KEPT` loses `effort`, `rest-between-sets`, `time-of-day` and `elevation`. `hold-type` and `grip-type` go to `style`.

### 2f. Climbs in the data, and the order of grades

- `what_is_logged` and `get_data` get an area `climbs`, as each other kind has (the owner's go, 25 December 2026).
- `app/grades.py`, pure: for V, Font, YDS, French, UIAA and Ewbank, one rule each that reads a grade into its place in that scale: "V5", "v5+", "5.10a", "6c+". It says only which is harder in one scale. It never turns one scale into another, since the published tables do not agree.
- A scale or a grade it can not read stands last, by name, and is said. Nothing is refused that is taken today.
- **Proof:** each scale in order from end to end. 40 spellings. A gym's own colours are kept, and are in no order.

### 2g. The import

| Column | Today | Then |
|---|---|---|
| Hevy `start_time`, `end_time` | the date only | `start`, `minutes` |
| Hevy `rpe` | in the note | `reps_left`, by 2c |
| Hevy `set_type` | warm-ups left out, by a choice; the rest in the note | the same choice. Kept warm-ups are marked `warm_up`. "Failure" is `reps_left` 0. A drop set stays in the note |
| Strava gear | dropped | `gear` |
| Strava Moving Time, Elevation Gain | dropped | `moving_min`, `climbed_m` |
| Strava clock time | dropped | `start` |
| A Spotter export | | every column of 2c and 2d |

- Any other file: each detail is a choice in the list a person picks from for a column.
- **The Strava columns have never been read from a real file.** The shape stays marked "check the columns" until one is.
- **A file sent again** (the owner's yes). Everyone who brought Hevy in has lost these columns, and today a second send writes nothing. The rule: a row that matches may **fill** a detail nobody has given, never change one and never add a set. It shows in the preview as its own count, "412 workouts get their times", waits for the same yes, keeps a version of each entry, and goes back with the import's undo.
- Details are in no key and no content hash, so an older import is still "already there".
- **Proof:** one Hevy file sent before the change and again after it; sent three times; sent after an edit by hand; undone. An export of each of the 12 people brought into an empty account and exported again: the same rows.

### 2h. The pictures and calculations

Each is one rule. Where two sides are compared, phase 1's numbers hold: 5 on a side for an average, 10 in 4 separate spells for a claim.

| What it answers | From | Least | Too little |
|---|---|---|---|
| **Sets by their numbers.** "Best set of five ever", "best paused single with 2 or more left" | `get_data`: a number field takes an exact figure or `from` and `to`, a label its word. One rule for every number field there is | 1 set | "No set of 5", and the nearest there is |
| **Inside a workout** | the sets of one lift, in order: weight or reps up, reps left and rest under each | 3 sets | the sets as a list |
| **Hard sets a week, by muscle** | sets with 3 reps left or fewer **P**, beside those with more, and those nobody spoke for | 1 set with it said | the counts, and that nobody said |
| **Strength beside reps left.** "Stronger, or closer to failure?" | the estimated max as now, and one with the reps left counted in: weight x (1 + (reps + left) / 30), for sets with 3 left or fewer and 10 reps or fewer in all | 3 workouts with it said at each end | how many there are |
| **Left against right** | the best set of each side, as the middle of its last 3 workouts, in 12 weeks. Each side also against its own first 3 | 3 workouts a side | the count of each side |
| **Reps by rest** | the same lift and weight: reps of a set by the rest before it, under and over the middle or a limit they name | 5 sets a side | the counts |
| **Time of day** | a limit on the start: "bench by start over 18". And how many workouts start in each hour | 5 a side; the hours from 5 workouts | the counts |
| **Workout length, and what fits** | minutes of each workout. Minutes over sets, the middle of the last 12: "45 minutes is about 14 sets at your pace" | 1; 5 for the pace | how many have a length |
| **Training a week, all kinds** | effort x minutes of each workout and cardio entry, added up by week | 4 weeks, each with both said for 3 of 4 entries | which weeks lack it |
| **Climbs by grade** | climbs done of climbed, done at the first try, and tries for each done, hardest first | 1 for the counts, 10 in a grade for a share | the counts alone |
| **Tried and never done** | climbs with a name and none done | 1 | "None with a name" |
| **By label** | what is added up (km, minutes, matches), the first and last day, for each word, and "no gear said" as its own row | 1 | "None said yet" |
| **First time, last time** | the first and last entry with a word or a number | 1 | the same |
| **Days since** | each lift and each muscle, longest ago first; those done 3 times or more | 3 times | not listed |
| **Weeks kept up** | the weeks with it, of the last 12 and of the first 12, for any lift or activity | 12 weeks | the weeks there are |
| **Next weight** | 2i | 2 workouts | which is missing |

- **Reps left is a guess of the person's.** People name about 1 rep too few, and the guess is better near failure ([Halperin 2022](https://pubmed.ncbi.nlm.nih.gov/34542869/), 12 studies). One rep is about 3% of an estimated max, which is why sets with more than 3 left are out and the 4% of phase 1 stands.
- **A "hard set" is a set close to failure** ([a review of weekly sets](https://pmc.ncbi.nlm.nih.gov/articles/PMC8884877/)). The 3 is Spotter's own, so the sentence says "3 or fewer left", not "hard".
- **Left and right:** a gap under 10% **P** is "about the same". A side is held to its own past too: of 70 people after a knee operation, 57% reached 90% of the other leg, and 29% reached 90% of what the other leg could do before the operation ([Wellsandt 2017](https://pmc.ncbi.nlm.nih.gov/articles/PMC5483854)). Nothing is said of an injury.
- **Effort x minutes** is a known measure ([Haddad 2017](https://www.frontiersin.org/articles/10.3389/fnins.2017.00612/full)). Small change 15% **P**. It is never set against injury, and this week is never divided by the last 4.
- **Rest:** on the bench press, 3 minutes gave more reps than 1, and 5 no more than 3. On leg press, chest fly and leg extension 5 gave more than 3 (15 trained men, [Senna 2011](https://pubmed.ncbi.nlm.nih.gov/21993029/)). Said only when asked why.
- **Time of day:** studies do not settle which is better ([2023 review](https://pmc.ncbi.nlm.nih.gov/articles/PMC10198889/)), so the answer is the record's alone.
- **Lacking in phase 1's shared rules:** a side that is a limit on a set, not on a day. `compare` works by days. Reps by rest gives `chance.claim` a point for each set with its workout as the spell. It needs no new rule, only a second reader of points.
- **Proof:** each on a record worked out by hand, one just short of its least, and one with nothing said. For the three with two sides: at most 8 false claims in 100 on made-up records with no difference.

### 2i. The next weight

The rule, from the American College of Sports Medicine: add 2 to 10% when the weight was done for 1 or 2 reps more than aimed for, in 2 workouts running, less for small muscles ([ACSM 2009](https://pubmed.ncbi.nlm.nih.gov/19204579/)). Its [2026 edition](https://europepmc.org/articles/PMC12965823) names no step, so an answer says "a rule of 2009". "1 rep left" is Spotter's own **P**. In Spotter:

- **Aimed for:** the reps of the routine that names the lift, or what the person says in the question. With neither, no weight is given: "How many reps are you aiming for?"
- **Read:** the last 2 workouts of the lift at the same top weight, warm-ups out.
- **Up** when every set of both reached the aim, and each last set had 1 rep more than the aim, or 1 rep left or more said. By the smallest step the person has used on that lift that is 2% or more, else the next 2.5 kg or 5 lb. Over 10%, it says that the step is a large one.
- **The same again** in every other case, with what was missing: "Set 3 was 8 of 10."
- **None** after a break (`day_rules`), for a lift with a set that waits, and for a lift with no weight.
- Said as: "The usual rule, of 2009, says 62.5 kg next: you did 3 x 10 at 60 kg twice, with 1 or more left." Never "you should".
- **Proof:** 20 pairs of workouts by hand.

### 2j. More things a goal can be

`services/goals.py` branches by kind in about 50 lines. First the 4 kinds of today become rows of one table, and nothing a person reads changes. A row says what it needs, its unit, its range, its direction, where its figures come from and how it is said. Then 4 rows more:

| Goal | Such as | Now is |
|---|---|---|
| `reps` | 10 pull-ups; 100 kg for 5 | the most reps in a set at that weight or more, best of 28 days |
| `distance` | run 10 km without stopping | the longest one session, best of 28 days |
| `climb` | climb a V6 | the hardest done in that scale, by `app/grades.py` |
| `times_weight` | squat 1.5 times my weight | estimated max over the 7-day average weight |

- What a goal needs beyond today's columns (the weight, the scale and the grade) goes in `details` of `plan_goal`: the same kind of column, in the same migration.
- `climb` has no date worked out ahead: a place in an order is no amount. Its line says where it stands.
- `times_weight` always says both parts, since it also moves when only the body weight does.
- `status` in `app/finish.py` is one rule for every kind (phase 1, 1g), so a new kind needs no row there. Each is measured as phase 1 did: on pace, at most 15 of 100 told "behind". One that misses it by far says no status but reached or not.
- **Proof:** the 4 of today byte for byte before and after the table. The first 12 goals of the 25 people asked for, set in chat.

### 2k. The index of the person in the first call

- `whoami` gets `index`: for each area with anything in it, its first and last day and the days in the last 28; which measurements and which details they use; up to 5 open goals by label, 5 routines and the program, with "and 3 more".
- **Under 2 KB, always:** 755 bytes for someone who logs all of it, 1,383 with the longest names allowed. Names are cut by count, never in the middle.
- One read for all areas, from the tables' dates alone. A test holds the number of statements.
- No private note, no word of a label, no figure of the body.
- **Proof:** the 12 people, with the 10 years one under 100 ms more than today.

### 2l. The person's own words for a lift

- The place is there (`exercise_alias`, `exercises_own.alias`, and the page). What lacks is a way from chat.
- `details.own` in `log`, which today takes names to keep, also takes `{"name": "big press", "is": "Leg Press"}`. Only on the person's say. The answer says so: "Big press is now your name for Leg Press."
- It is taken off on the page, as now.
- **Proof:** said, used in the next chat, refused when it is the name of another lift.

### 2m. What it costs an assistant to read

- The first instructions do not grow: 0 characters.
- `log` names `reps_left` and `warm_up` in a part, and one line says that `guide` has the rest. `guide` for lifts, cardio and climbs lists them from the rows, at most 900 characters each, read only when needed.
- All the functions together grow by at most 1,100 characters. Measured at the join, and anything over is cut.
- `what_is_logged` lists a detail or a label only for a person who has one. So it does not grow for the others.

## C. The database: one change, 0037

| Table | Column |
|---|---|
| `activity_session`, `activity_set`, `activity_cardio`, `activity_climb`, `plan_goal` | `details`, text, null by default, 2 to 4,000 characters |

- Plain added columns, as 0035 did it: no table is rebuilt on either database, and no row is read.
- An answer and a version hold `details` only when there are any, as they do notes.
- Down refuses while a row or a kept version holds one, a lift waits for a yes, or an import is unfinished.
- Phase 3's `aim` and its limits are names in `details` of `plan_goal` too, so phase 3 has no migration.
- The frozen parts in `migrations/details_v1.py`, one definition for the migration and the mapping.

## D. Packages

| Package | Pieces | Owns | Lines, code and tests | When |
|---|---|---|---|---|
| K1 the detail | 2a, 2b, 2c, 2d: the rows and the rules | new `app/details.py`, the second table in `shapes`, `migrations/details_v1.py`, 0037 | 350, 600 | now |
| K2 grades | 2f | new `app/grades.py` | 150, 250 | now |
| K3 the sums | 2h, 2i, pure | new `app/lifting.py` | 400, 600 | now |
| K4 kept | 2a, 2b, the counts of 2c | `services/lifts`, `entries`, `slips`, `common`, `cardio`, `context_activity`, `metrics`, `fitness_store`, `weight_store` | 500, 900 | after K1, P10 and P14 |
| K5 said | 2e, 2l | `reading`, `log_shape`, `mcp_schemas`, `mcp_server`, `agent_text`, `items`, `services/log`, `day.html`, `web` | 500, 700 | after S; against K1's rows until K4 is joined |
| K6 read | 2f, sets by their numbers, the export | `services/fields`, `data`, `export`, `context_timeline` | 450, 600 | after K1 and S |
| K7 import | 2g | `static/import.js` now; `services/imports`, `import_file`, `import_parts` after K4 | 500, 800 | half now |
| K8 figures | 2h | new `services/reads_details.py`, `app/inside.py` for the drawing, rows in `pieces` | 700, 900 | after K2, K3, K6 and S |
| K9 goals | 2j | `services/goals`, `finish`, `metrics` (goals), `goals.html`, the goal models of `mcp_schemas` | 500, 700 | after P13; before phase 3's R4 |
| K10 index | 2k | new `services/index.py`, one line in `whoami` | 120, 200 | after K6 |
| The lead | the seam S, the join, the fingerprints, the can-and-cant pages, privacy words, `library/`, dated notes in older contracts | | | |

- **At once now:** K1, K2, K3, the page half of K7. Then K4 with K5, K6 and K9. Then K7's other half, K8 and K10.
- **Handed on.** K1: `check(level, sent)`, `load`, `dump`, `carried(had, sent)`, `words(details)`. K2: `place(scale, grade)`. K3: one function for each row of 2h, from plain lists. K4: sets that hold details, for K6. K6: rows of an area, for K8.
- **K4 and K9 both open `metrics`:** K4 the counts of sets, K9 `goal_now`. No function is shared.

**The seam with phase 3.** Its S is the right one, and is made once, before K5, K6, K8 and its R5 to R7. Each file below is a table to which both add rows, and neither edits a function there:

| File | Phase 2 adds | Phase 3 adds |
|---|---|---|
| `shapes` | rows of the second table, `DETAILS` | rows of `KINDS` |
| `pieces` | rows of `PIECES`; takes 4 names out of `NOT_KEPT` | rows of `PIECES`; takes 3 others out |
| `page_reads` | names in the table of readers, to `reads_details` | the same, to its own modules |
| `log_shape`, `mcp_schemas`, `mcp_server`, `agent_text`, `reading` | names from `DETAILS` in the fields of a part and of `details` | `SHAPE_...` tables for event and number |
| `services/fields`, `data` | area `climbs`; fields from `DETAILS` | areas `events`, `numbers` |
| `chance` | least changes: effort x minutes, a side | least change of a score |
| `charts` | the form `inside`, in a file of its own | marks laid over |
| `services/goals` | the table of kinds, first | `aim`, after it |
| `day.html`, `privacy.html`, `health_data.html`, `docs/can-and-cant*.md`, `library/` | one row or one include each | one row or one include each |

- Phase 3 reads three things of phase 2 when they are there: hard sets, effort x minutes, and climbs by grade. They are pieces with a figure a week, so they come in by name.
- Phase 2 alone owns `lifts`, `entries`, `slips`, `import.js` and `imports`.

## E. Tests

- Every new test fails on the code before its piece. The proofs of section B run with a fixed seed.
- The 12 people, and what each is there to show:

| Person | Must hold |
|---|---|
| logs everything | each row of 2h |
| forgets a third of workouts | days since and weeks kept up name the days nobody spoke for |
| never says what kind of day | the same, and no claim |
| half-logs weekends | nothing changes: details are of training |
| stops for 2 weeks | next weight still answers |
| stops for 5 months and returns | no next weight; left and right start again |
| has 1 entry | each "too little" sentence |
| has 10 years | labels over 10 years; the index under 2 KB; a figure in under 1 second |
| uses lb | steps of 5 lb, reps at a weight in lb, height in ft |
| crosses time zones | the clock is the one where they trained |
| imported everything | the file sent again fills, and changes nothing |
| logs nothing | every answer, figure and size as before the phase |

- Half of each person's sets have details and half do not, so that every sentence has to say its count.
- **Edits to existing tests, for the owner's yes, exact lines at build:** the last migration's number in `test_hardening_schema`, `test_consent_schema`, `test_macros_schema`, `test_rebirth_review`, `test_rebirth_memory`, `test_rebirth_stage9_counter`, `test_import_parts_schema`, `test_shapes_schema:212`, and `test_notes_schema:291`, which also wants `notes` last (all seen red in the trial); the count of rules in `test_hardening_schema` (176, plus 5); `test_calls_first_chats:351`, which says that `rpe` is not a field; names not known in `test_pieces_list` and `test_figures_words:125`; the export's columns in `test_export` and `test_import_parts_readers`; words of the privacy page in `test_policy_records`; the fingerprints in `test_rebirth_agent_surface`, `test_feedback`, `test_inputs`. A red test outside the list stops the package.

## F. Exit check

- Of the 260 questions, by my own reading of each against section B:

| | Count | Which |
|---|---|---|
| Whole answer in figures, new | 36 | 5, 7, 8, 11, 12, 38, 41, 42, 44, 47, 58, 79, 82, 86, 87, 89, 107, 111, 126, 127, 128, 131, 132, 136, 156, 159, 171, 173, 177, 181, 207, 216, 226, 233, 246, 248 |
| The facts of a question that asks for advice or a cause | 20 | 4, 6, 9, 15, 59, 84, 85, 88, 95, 100, 130, 135, 158, 160, 169, 175, 178, 184, 250, 260 |
| Still not, of the 57 whose data this phase keeps | 6 | 29, 30, 91, 120, 137, 197. Phase 3 answers 30 and 197 |

- Of the 20, only 85 and 175 get a weight.
- A detail and a kind of label added in a throwaway copy, each under 10 files under `app/`. The aim is 1.
- 0037 up, down and up on a local Postgres over written rows, by the lead, on the owner's word.
- Every changed page through `tools/ui_capture.py`, and the pictures opened.
- The 16 questions of phase 0 again. None worse.
- **Privacy:** a new row on `privacy.html`: "What you say of a set or a workout: reps left, warm-ups, side, rest, effort, start and length. Your own words for your gear, routes, climbs, matches and technique." The same in the Nevada list, in `health_data.html`, and in appendix A and B of `docs/contracts/consent-and-policy.md`. It goes live with the code. A name of another person can stand in `match`; the row says so.
- Two reviewers on a frozen copy, then the whole suite on a clean export before a push.

## G. Not in this phase

| Left out | Questions | Why |
|---|---|---|
| Total of three lifts | 1 (91) | needs which lifts and which rules of a meet count |
| Change by rep range | 1 (9) | most people have too few sets in each range to say anything |
| The biggest changes across all things | 1 (67) | a kilo, an hour and a beat have no one order; the largest of 20 is luck |
| Climbing by body weight, or the day after deadlifts | 2 (43, 129) | a share done moves with the grades tried that day |
| Fibre, sodium, alcohol from food apps | 1 (70) | phase 3 leaves them out too. They would be a food's own columns, as protein is |
| Labels on food, weigh-ins and tape | 0 | |
| Points won and lost in a match | 1 (137) | parts of a session are parked |
| Riding time ahead | 1 (120) | no rule holds for it |
| A form for details on the day page | | chat and import first |

- "Changed since workouts got shorter" needs nothing of its own: it is a lift by workout length, a limit.
- **First to go if the phase must be smaller:** time of day (1 question), reps by rest (1), then `times_weight` and `climb` in 2j.

## Notes from the build, 2026-12-25

- **2i, the smallest step used:** a step counts when it is 2 to 10% of the weight, or no bigger than the plate step, 2.5 kg or 5 lb. With none that counts, the next is the plate step. Written as "2% or more" alone, one jump from 40 to 60 kg gave 80 kg as the next weight.
- **2b, near numbers:** a set with the very same numbers comes before one that is only shown the same, since 176.4 lb is both 80 kg and 80.01 kg.
- **2b, sets that are the same:** the nearest weight comes first. Of old sets with the very same numbers the last is the one left over, however the rest moved.
- **2c, another way to say an amount:** its range is worked out from the detail's own. 20,000 m is taken as 65,617 ft.
- **2f, two scales with no order:** WI and M grades are kept and shown by name, and stand in no order.
- **E, 0037:** `weight_revision` and `measurement_revision` gain `request_id`, null for every version there is, which decision 1 of `edit-history.md` asks for.
- **C, 0037:** `import_item` gains `moment` and `zone`: when an imported row was, and the time zone its date was read in. A row brought in twice is known by them, whatever was changed of the entry since. A file of dates alone has a zone and no moment. The downgrade drops them without a question, since older code matches a row by its entry.
- **C, 0037, down:** a lift that waits for a yes stops the downgrade even when it holds no detail, and so does an open run of an import that has ended. It changes nothing then. Left so on purpose: it is the careful side of a step that is not planned.
- **2b, a set that moved:** it counts as taken out and put in, so one that moved past many does not part them from their details. Of 2 sets, one moved and one changed reads the same as one taken out and one put in: the detail goes, and the answer says so.
- **An import's day, taken from the file:** that day is the file's rows, a row the file changed among them. Every live entry of that kind and day gives way, and the undo brings each back. With no such choice an edit stands, as before.
- **2m and 3i, what it costs an assistant to read:** the words of the two phases came to 3,200 characters in descriptions and arguments, and 6,800 in the fields of the answers, over the 1,100 and 700 agreed. What was cut for it: the title of each published field, which only repeated the field's name ("At Weight" of `at_weight`). All the functions together are now 20,500 characters shorter than before phase 2.
- **2h, a warm-up and a set of one side** count as 2c says in every count of sets, the areas of the body among them.
- **2d, one word changed everywhere:** `label`, `from` and `to` go in `details` of `edit_entry` with kind `label`, with no id and no revision. Nothing else of an entry moves, a run's calorie estimate among it.
- **2j, a climb goal** goes by the hardest done in the last 28 days, else on the latest day, as every kind does, and says so. A goal to keep a grade (phase 3, 3h) needs days to look back over, and a best of years ago would keep it for good.
- **2i, the next weight** is worked out in the unit the bar is loaded in, to 0.05 of it. A set keeps kg to 0.01, and 5 lb is 2.27 of them on one day and 2.26 on another.
- **2c and 2i, hard sets and effort minutes** count a day off as 0, as sets do. A week nobody spoke for is in neither.
- **S5, 2026-12-26:** the 16 tables are the 15 the move locked and `entry_version`. `write_key` stays: a form whose write can not keep its answer in the same commit (`apart` in `app/web.py`) still writes to it. The move copied no row, so 0038 stops at a database that was moved with entries in it.

## Notes from the end review of what is written, 2026-12-26

- **2d, when two labels are one:** as a thing's name is matched, but a point or a comma between two digits counts. "Seat 4.5" and "seat 45" are two labels, "4.5" and "4,5" are one. The same rule matches the names of events and of a person's own numbers (phase 3).
- **2d, one word changed everywhere** is changed in the sets that wait for a yes too. The entries are written in groups, so a word in 1,000 entries takes about the statements of one in 3. Each still keeps its version and can be undone by itself.
- **2c, the time moving** is on the form of a run that has one. So its minutes can be made shorter than it, and the page names the field that has to change.
- **2h, a set of a lift that was hidden since** is still its workout's own: its details are read and changed by its name.
- **2g, what a file brings back:** climbs, goals, events and a person's own numbers are in the export and are not brought in by an import (`docs/rebirth.md`).
- **2g, a file read before its details were:** a row of the page says the note it had then, so what an earlier import wrote of it is found, moved, changed or deleted since.
- **2g, whose detail:** a detail goes to the set it was said of. Where the set can not be told, it goes to none. Sets with the same numbers go by their place, unless what is said of one of them is said in the file of another: then each gets only what is sure.
- **C, 0037:** `import_item` gains `said`, a digest of what a row said beside its numbers. The same offered again brings nothing, so what a person cleared stays out once the versions are gone too.
- **2g, undo:** an undo takes back what its own import gave and nothing else, whatever other imports did before or after. An entry the person changed since is kept, as before.
- **The export's README** names the two files of a weigh-in, and says that `entry_versions.csv` is empty.
- **2h, by a label, how it is asked:** also by what was measured ("km by shoe", "distance by route"), by the most or the least ("which shoes have I run the furthest in"), and by a word of the person's own with no "shoes" after it ("how many km are on my blue Pegasus"), which is read so only when the record has that word. An activity in the question is what it is asked of: "run in" leaves out the walks in the same shoes. One rule for every label.

## Note, 2026-12-28: a drop set is one set with parts

- A set has one new detail, `same_set`: the set before it going on, as a drop or a rest-pause does. A superset is 2 lifts, so it stays words on each set.
- Each part is a row of its own in the store. `lifting.whole` puts the rows together as sets, and is the one place that does. A part has its set's number, and the next set has the next one: 80 kg x 8, then 60 x 6, then 40 x 8 is set 3, and set 4 follows.
- It counts as 1 set in a week and for a muscle. All its parts are in the volume, and a part may be a best.
- A part never comes first in a lift (`lifts.begun`). When the beginning of a set is taken out, its next part is the set. A part of a set that waits for a yes waits with it.
- Every answer, page and export gives a part its set's number and `same_set`. `lifts.whole_sets` gives a page or a card each set with its parts in it.
- Hevy's `dropset` goes on the set, and so does its superset number, as words. Both stood in the note before.
- Drops logged as sets of their own before this stay so. No number of a past week changes.
