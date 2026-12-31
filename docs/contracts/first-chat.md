# The first chat, what leads, and what a trace holds

Note, 2026-12-28: `/your-ai`, said here to stay, is out. Its rule to paste is one closed line on `/setup`: see `docs/website.md`.

Written 2026-12-28, agreed by the owner's decisions of 27 and 28 December. It follows `notebook.md` and `one-read.md`. 3 parts, built side by side: A by one builder, B by another, C by a third. Each lists the files it owns.

What a person gets:

- They send their AI one line: "Set up Spotter with me, and use it for my diet and exercise in all our chats." The AI asks what they work towards, in their own words, and it is all kept, in their order.
- "How am I doing?", "how was my week?" and "how did my month go?" start with what they work towards.
- A climb can be logged when nobody counted the tries.

## Rules over all

1. What Spotter works out, a service works out, once. An aim gets the person's words and what the log holds on it, never a score.
2. Every question can be skipped. A skip is kept, and it is never asked again, by any AI.
3. Never asked: an injury, a medicine, age, sex. Today's weight only for a weight goal.
4. No special case where a rule true of every record does it. One table for the questions, one order for goals and aims.
5. Text: no em dashes, plain words, numbers as numbers (`docs/building.md`).

## A. The first chat

**Owns:** `app/services/account.py`, `app/services/wants.py`, `app/agent_text.py` (the set-up's words, `PASTE_RULE`, `SETUP_MESSAGE`), `app/mcp_schemas.py` (`Setup`, `whoami`'s links, `update_settings`), `app/mcp_server.py` (`update_settings`, `whoami`, the first offer), `app/links.py`, `app/reading.py` and `app/guide.py` where a field of `update_settings` needs them, `docs/can-and-cant-switched.md`, `docs/contracts/first-time-set-up.md` (a dated note). New: `tests/test_first_chat.py`.

1. **`whoami`'s `setup` holds two steps,** for a person who was not asked yet.
   - `first`: the 3 open questions, word for word:
     1. "What are you working towards? Say it your way, as many things as you like, the most important first. Getting better at a sport, a first 10k, a stronger squat, a lighter body, more energy, keeping up with the kids, or only keeping a record: anything goes."
     2. "Is there anything I should always keep in mind? The time you have, what you train with, a coach's plan, or something you would rather I never bring up."
     3. "If you like, what does your usual week look like?"
   - `questions`: the 3 picks as they are today (`next_step`, `detail`, `missed`).
   - `how` says it in this order: ask `first` in one message, say each can be skipped; keep what they say; then one message with what was kept, line by line, one follow-up that fits, and `questions`.
2. **How it is kept, said in `how`:** a number and a date is a goal (`set_goal`). Any other thing they work towards is a note of kind aim. What to keep in mind is a limit. The usual week is a fact. "By summer" stays "by summer", somebody else's wish stays theirs, "maybe" stays maybe. The one follow-up is a missing date or number, or two goals that pull apart: pointed out, never forced.
3. **`update_settings` takes `towards`:** a list of what they work towards, the most important first, each as `goal:3` or `note:12`, or null for a skip. The names sent go first, in that order; those that had a place keep their order after them. So "the marathon matters most now" is a list of one. It is kept in `person_order`. A goal or a note that is not theirs, is closed, or is not an aim, is refused by name, and nothing is written.
4. **Asked or not:** a row `towards` in `person_want`, as for the picks: no row, never asked; no answer, skipped. `setup` holds `first` while there is none, and each pick while it has none. The three open questions are asked together, so one row is enough.
5. **When it is offered:** when the person greets Spotter or asks to set it up, and once with the first entry the account ever holds (`first_log`). `new_account_note` no longer tells every AI to offer it.
6. **With notes off** the aims, limits and the week cannot be kept: the AI is told so by the save, as today, and goals are kept. `towards` takes goals alone then.
7. **The rule to paste.** In `PASTE_RULE` the sentence "When I ask you to remember something about my training, food or body, save it as a Spotter note, not in your own memory." becomes "What I say about myself that matters for my training, food or body goes in Spotter as a note too; if notes are off there, tell me." Nothing else in it changes. Its length in the comment is counted again.
8. **The offer of it goes:** `SETUP_AI`, `links.your_ai` and its line in `mcp_schemas.py`. The page itself stays: another branch takes it out. `SETUP_MESSAGE` becomes the one line above.
9. **The usual week, asked once.** When the week was not given and the log shows a pattern (`asks.on_this_weekday`, as `one-read`'s `usual_week` finds it), one question goes with an answer: is this your usual week? A yes is kept as a fact, a no is kept as asked. Only if `app/services/asks.py` takes it as one more row of its table; if not, leave it out and say so.

10. **Notes are on from the day they join** (added 2026-12-28; decided on 27 December, and missed in `notebook.md`). Box 2 says "and what I tell it about myself: aims and notes", and box 3 names notes too. Until a person chooses on Settings, keep and share are as those boxes say; a yes given to the older words says nothing of notes.

## B. What leads

**Owns:** `app/wants.py`, `app/services/review.py`, `app/services/bears_on.py`, `app/services/page_reads.py`, `app/services/goals.py`, `app/services/log.py`, `library/wants.md`, and the first goal in `app/services/account.py` (`_first_goal`, its line in `first_offer`; nothing else there). New: `app/services/towards.py`, `tests/test_what_leads.py`.

1. **The question `focus` goes,** with `ORDER` and `FIRST_GOAL` and all that goes by them. A stored answer to it is not read. The first offer of a goal: any goal with a date, in their words.
2. **`app/services/towards.py` is the one reader of what they work towards:** open goals, goals to stay inside of, and live aims, in the person's order (`person_order`); then those with no place: goals by the nearest end, then aims, the newest first. `bears_on` and `review` both read it, and `bears_on` has no order of its own.
3. **A review starts with up to 3 of them,** and counts the rest. Then the parts, those their goals and aims are about first, in that order, then the others by how many entries they had in the last 28 days, the most first. A part with nothing to say is left out as today.
4. **No goal and no aim:** what they log, the most-logged first.
5. **A goal with nothing logged for it:** "I can't tell yet" in Spotter's own words, and what to log.
6. **An aim:** the person's words in quotes, and what the log holds on what it is about: the times in these days and the last one, or the line of the part it belongs to. Nothing logged on it: said, with what to log.
7. **One that is behind stays in its place.** Their pick on missed targets says how it comes up. `when_asked`: its name alone, and "left out until asked" as today. `briefly`: its name in its place, and where it stands in the one sentence at the end. `straight`: where it stands, plainly, in its place. `push`: with what is left to do. A missed target that is no goal is said as today, after what they work towards.
8. **The same for a week and for a month,** and for the page that draws it: what is drawn goes in the same order.
9. **A figure they never want to hear** stays out as `one-read.md`, E, has it: a goal about it too.
10. **`working_towards` stands before the figures** for a broad question, and says nothing the summary said already: one of the two carries it, whichever is shorter for the assistant to read.

## C. A trace, a climb, a word of feedback

**Owns:** `app/calllog.py`, `app/models.py` (`CallLog`), `migrations/notebook_v1.py`, `migrations/versions/0040_notebook.py`, `app/fitness_store.py`, `app/services/context_activity.py`, `app/services/shape_*` and `app/log_shape.py` where a climb's tries are asked for, the climb's page and form, the climb's rows in `app/mcp_schemas.py`, `app/short_list.py` (its line on climbs, and `send_feedback`'s). New: `tests/test_traces_and_tries.py`.

1. **The app's name in the call log.** `call_log` gains `app`, text up to 40 characters, null where it is not known. It is the client's own name where the connection gave one, else the product name that opens its User-Agent, up to the first slash or space; letters, digits, dot, dash and underscore alone, in small letters. Nothing else of either is kept: no version, no device, no system. It goes with the row after the same days, and with the account. The owner's page shows calls by app. It is added in 0040, which has never run on a real database.
2. **A climb with no number of tries.** The chat and the page take one, and say nothing of tries where none were given. Nothing is made up: no "1 try", no "first try". A sum of tries counts those that were given, and says of how many climbs it is when that is not all of them. The person is not asked for it.
3. **Feedback is offered when they are unhappy.** `send_feedback`'s line says: when the person is unhappy with Spotter, offer once to send it to its maker, and send it only on their yes.

## Proof

1. Each new rule has a test that is seen to fail with the rule taken out.
2. A: one test plays the whole first chat through the calls: what is asked, kept, put in order, said to be asked; a second AI finds nothing left to ask. A skip of everything too.
3. B: a review for: 2 goals and 2 aims in an order given; none; a goal with nothing logged; one behind, for each of the 4 picks; a week; a month. The words are read by eye and put in the hand-over.
4. C: 0040 up, down and up over written rows, on SQLite; a climb without tries in the chat, on the page, in the export, in a read and beside climbs with tries.
5. The function list stays within its cap (`tests/test_short_list.py`), the opening text under 4,096 characters.
6. Old tests that go red are listed by group with the reason and the line of this contract, and none is edited in the build.

## Note of 2026-12-28: what the first real chat could not do

Four things a person said were refused, or kept as something else. The rule each came from is changed for every record.

- **A goal of reps at a weight** starts at 0 when no set was logged at that weight or more: it is not lifted yet. A start the
  person gives is used, and 0 is one. A goal of reps with no weight still asks how many they can do now, and takes 0.
- **A food's number the assistant corrects** stays an estimate: `edit_entry` takes `estimated` beside `kcal`. With none, the
  new number is the person's own, as before.
- **A number that does not fit the person's own word for it** (a splash of oil, 100 ml) is asked about before that food is
  logged, and the rest is logged. The rule is in `write_log`'s own words: in the opening text alone it was not followed.
- **A lift Spotter does not have** is kept as the person's own by the log that names it, and the answer says so
  (`rules.new_name`, `with_new_names`). It was asked about before, and the whole call waited. Still asked about: an activity, since which one
  it is decides its calories, a listed name misspelled, a name that says less than a listed one, and a listed lift with a word of how it was done
  (`exercises.HOW_WORDS`). `details.own` with `name` and `is` merges an own exercise into the listed one it is. An import asks,
  as before.

Tests: `tests/test_first_chat_gaps.py`.

## Note of 2026-12-28, the second: every goal is saved as it is said

On an empty account, 7 of the goals people say first were refused, as there was nothing to start from: bench 140, 10 pull-ups,
5 km in 25 minutes, run 21 km, weigh 75 kg, waist 80 cm, bench 1.5 times body weight. A goal with no date was refused too. This
takes the place of B 2's "a number and a date is a goal", and of the line above on a goal of reps with no weight.

- **Nothing logged yet:** the goal starts from the first entry that counts for it. The start is worked out at each read and is
  never written, so an entry corrected, deleted or added for an earlier day is followed. Until there is one: no start, no plan
  line, no pace, no share. The mark is `start_from` in the goal's details, and there is no migration.
- **Which way:** a lift, reps, a distance, a climb and times body weight go up, and a time goes down. A body weight or a
  measurement goes from its first figure towards the target, unless `direction` said up or down. With a first figure at the
  target or past it, the goal is reached, and has no plan line.
- **No date:** its status is "no date" until it is reached. `plan_line` says how far it has come and what is left. It has no
  plan line figures, no pace and no day. `target_date` can be given later, and the word none takes it away.
- **`saved`,** in `set_goal`'s answer, says what was saved and how it counts. The words a person is told are in one place,
  `goals.WORDS`: a goal with a date is a goal, one with none an aim, one with limits a limit.
- **Still refused:** a number outside its range, a unit that does not fit, a day that has passed or is over 5 years on, a target
  the person is at or past already, and a goal that lacks its number.

Tests: `tests/test_goals_as_said.py`.

## 2026-12-28: a person who skipped the set-up is asked once more, twice at most

The owner's word. In place of "a skip is never asked again" (A, 2) and of piece 5 in `first-time-set-up.md`, for the first open question alone:

- A person who logs and has said nothing of what they work towards is asked "What are you working towards?" beside a log on a later
  day (`services/follow_up.py`). Passed over, it comes once more, 3 days later or more. After 2 passes it stops for good.
- Never for a person who answered any question of the set-up, or has an open goal or an aim, and never with questions switched off.
- It is one of the questions of `services/asks.py`, so it shares the one question a day with the others.
- A pass is one the assistant told of: before it asks, it sends `update_settings` with `towards` null. An offer nobody told of
  is made once more in place of itself, and then counts. So an assistant that never tells can ask 4 times at most.
  Note, 2026-12-31: no longer so. Nothing is sent before the person has answered, and one offered and not answered is a pass.
  So it is asked twice at most, whichever assistant asks.
- The set-up itself is as it was: a skip there is not asked again by `whoami`.

Tests: `tests/test_replies_later.py`.

## Note of 2026-12-28, the third: a goal they are at already is saved too

This takes the place of "a target the person is at or past already" in the list above of what is still refused.

- What is logged is at the target of a new goal, or past it the way the goal goes: the goal is saved, and its status is
  "reached". It has no plan line. Its start is worked out from what is logged, as for a goal set with nothing logged, so none is
  made up.
- `saved` says that they are there already and since when: the session that did it, or, for a figure no one session makes, the
  first day of the run up to now. `offer` asks once for one further on. The person says the figure.
- For a body weight or a measurement with no way said, only a figure at the target is there. From any other, the way is the one
  towards the target.
- **Still refused:** a `start_value` in the call that the target does not lie beyond, with nothing logged, and a change of an open
  goal's target to the other side of its start.

Tests: `tests/test_goal_there_already.py`.

## Note of 2026-12-28, the fourth: a person's weight is what the scale said

The owner: "the smoothness of the line is not important. It's the actual data that we're conveying." In place of the 7-day
average in "where they are now", for a goal of body weight and in an answer's words.

- **Now** is the latest weigh-in, whatever its age, and of two on one day the later (`body.latest`). A goal starts from it, goes
  the way it says, and gives it as `latest`. So does a goal of times body weight.
- **Reached** is the day the scale first shows the target or past it since the goal was set, and it stays so: a heavier morning
  after does not take it back, and a weigh-in that is deleted or corrected does (`goals._day_there`). `projected_note` names the
  day and the figure, and `plan_line` gives the weight of now beside it. Of the day the goal starts on, only the last weigh-in
  counts.
- **A measurement goal** goes by the same rule (`Kind.readings`): a waist, an arm or a resting heart rate is reached the day one
  measurement first shows the target, and stays so.
- **The line** (`body.line`) has a point for each day with a weigh-in, a day of several by their average. Over a period of more
  than 92 days it has one a week, Monday to Sunday, the plain average of that week's weigh-ins, and is called that. A week with
  none has no point.
- **The pace** (`body.pace`) is the straight line through the days' weigh-ins of the last 6 weeks, 4 days at least, as a lift's
  trend is. On track and the days ahead were worked out from the weigh-ins already, and are as they were.
- **In every answer:** how the person is doing as a whole gives the latest weigh-in, its day, the weigh-ins and `body.pace`, and no
  smoothed figure (`trends._bodyweight`). A weigh-in's own answer gives no 7-day average, and with no goal it says the pace. That a
  goal is reached is one rule, `goals.day_there`, read by the goal and by what a weigh-in means (`meaning.py`).
- **As before:** sums that a 7-day average steadies and that never show it as their weight: maintenance calories, the calories
  of cardio, calories for a rate, and food or a lift per kilo.

Tests: `tests/test_weight_as_weighed.py`.

## Note of 2026-12-28, the fifth: one offer an answer

`set_goal` has one `offer`, and where the goal stands says which.

- **There already:** one about the goal itself, once: a goal further on for a new one, staying there for one that was changed or
  marked hit. No daily target beside it, also when another goal is on its way.
- **Still on the way to a body weight:** the daily target that leads there (`services/target_offer.py`), when the goal is new or its
  figure or its date was sent. A change of its words alone brings none.
- **Any other goal still on its way:** none.

Tests: `tests/test_replies_reach_the_chat.py`.

## Note of 2026-12-28, the sixth: the words an assistant reads first, and a correction in everyday words

- "Dropped to", no rest and rest-pause are the next part of the set before, `same_set` true. "Back-off sets" and falling weights with
  no such word stay sets of their own.
- An estimated food says how much it was of: the list says so before the first call, and to ask if it was left unsaid.
- A corrected entry is told in everyday words with units, "protein from 48 g to 36 g", for every field (`entries.FIELD_WORDS`).
