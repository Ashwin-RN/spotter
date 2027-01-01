# The first-time set-up

Note, 2026-12-28: read the notes at the end first. `focus`, `/start` and `/your-ai`, which the body speaks of, are gone.

Written on 26 December 2026, from the plan the owner approved that day with all 6 of its picks.

**Goal: a new person's AI uses Spotter from the first chat, Spotter knows what they want and how they like it, and its code applies that to every answer, so that no AI has to remember it.**

## A. Rules over all

1. Ask about one thing and you get all of it. Ask "How am I doing?" and the answers decide what comes first, how much is said, and what is left out.
2. What was asked for beats every answer. The 4 answers govern what Spotter adds, never what the person asks for.
3. A warning, and "this is not known", goes with the thing it is about and is never cut from it. One about the whole answer always stays.
4. An answer changes no calculation and no stored entry.
5. A question is asked once. Answered, skipped and not asked are three states. A skip is never asked again.
6. One table holds the questions, their words and what each choice does (`app/wants.py`). Every page, answer, setting and text reads it. A fifth question is one more row, with no migration.
7. One function orders and picks (`app/services/review.py`), for the chat and for the page a link opens, before charts are chosen and before a long answer is cut.
8. A behaviour rule for an assistant stands in the opening text or in the answer that needs it, never in a function's description. A field's own description says how to fill that field, as today.
9. The published answers keep every field they require. What is left out of one has the empty value its published type allows, and the answer says it was left out.
10. No special case: a rule that is true of every record, in one place. What can not be done so comes back to the owner.

## B. The pieces

### 1. The questions and what they do

| Name | Question | Choices, as value: words | A skip means |
|---|---|---|---|
| `focus` | What matters most to you right now? | `lift_heavier`: Lift heavier. `put_on_muscle`: Put on muscle. `lose_weight`: Lose weight. `get_fitter`: Get fitter, or train for a race or a sport. `stay_consistent`: Stay consistent | today's order |
| `next_step` | Should your AI suggest what to do next in training? | `no`: No, only my numbers. `program`: Only from my program or my coach. `when_asked`: Yes, when I ask about a lift or about today. `always`: Yes, without waiting | `no` |
| `detail` | How detailed should answers be? | `takeaway`: Only the takeaway. `key_numbers`: Takeaway and key numbers. `full`: Full detail | `full` |
| `missed` | If you miss a target, how should it come up? | `when_asked`: Only when I ask. `briefly`: Briefly, at the end. `straight`: Tell me straight. `push`: Push me | `briefly` |

`app/wants.py` holds, for each question: its name, its words, one line on what it changes; for each choice: its value, its words, one line on what it does (the page shows it), and its wish, the sentence an assistant is given. It holds `SKIPPED`, what a skip means, and the order of a review (piece 3) and the first goal (piece 6) for each focus. It imports nothing from `app/services`.

**A wish** is a fact about the person, in a sentence of at most 110 characters:

| Choice | Wish |
|---|---|
| any focus | What matters most to them now: lose weight. |
| `no` | They want their numbers: suggest a next step only when they ask for one. |
| `program` | They take a next step only from their program or coach. |
| `when_asked` | When they ask about a lift or about today, they want the next step given here. |
| `always` | They want the next step given here, without asking for it. |
| `takeaway` | They like only the takeaway: 1 or 2 sentences, more when they ask. |
| `key_numbers` | They like the takeaway with its key numbers, and no workings unless they ask. |
| `full` | They like full detail, with how it was worked out. |
| `missed`: `when_asked` | They want a missed target brought up only when they ask about it. |
| `briefly` | They want a missed target in one short sentence, at the end. |
| `straight` | They want a missed target said first, and plainly. |
| `push` | They want a missed target said first, with what is left to do. Not about food or body weight. |

`wishes` is a new optional field on the answers of `get_trends`, `get_figures`, `get_progress`, `get_goals` and `get_log`: the wishes of the questions they answered, in the order of the table. Absent when none is answered. A skip gives none.

**Proof:** a fifth question added in a throwaway copy of the table shows on both pages, in `update_settings`, in `whoami` and in the export, with no other file changed.

### 2. Kept, changed, given back, erased

- **Table** `person_want`, migration 0039 (`migrations/wants_v1.py`, model in `app/want_store.py`): `id`, `user_id` (goes with the account), `name` (32), `answer` (32, null for a skip), `at`. One row a person and name. No row: not asked. The database holds no list of names or answers: the table in code is the list. The upgrade adds the table and touches no other. The downgrade drops it with its answers, as 0036's drops `question_choice`: they are settings, and can be given again on one page.
- **Service** `app/services/wants.py`: `of(s, user_id) -> Wants` (one query; each name's answer or None, `unasked`, the names with no row, and `acts(name)`, the answer or what a skip means); `keep(s, user, values)`, in the caller's locked transaction; `wishes(wants)`; `answered(wants)`, the words of each answer.
- **`update_settings`** takes the 4 names, each one of its values or null. Null is a skip. The value or the choice's own words are read, in any case. It is the one way they are written: the page and the Settings card go through it. A row of `SETTABLE` each, made from the table.
- **`whoami`** gives `wants`: the question's name and the words of the answer, for those answered. That is what "Hi Spotter" reads back.
- **Export:** `your_answers.csv` with the question, the answer in words (blank for a skip) and the day, in the archive when there is a row. The readme names it. Spotter's import names it as one it does not read.
- **"Stop keeping my health data"** deletes the rows: "lose weight" says something about a person's health. The person has then not been asked. An account's delete takes them by the key.
- **Privacy:** `/privacy` and the health data page each name them in one sentence.
- **Proof:** a test each for the three states, the export, both ways to erase, another person's rows, and an unknown value refused with the values it takes.

### 3. "How am I doing?" is made of parts

`app/services/review.py`. A part has a name, its sentences, its sort (`answer`, `figure`, `missed`, `explanation`, `warning`), the fields of `get_trends`' answer that hold its figures, and the names of the things a page draws for it.

| Part | Its sentences | Its fields | Drawn |
|---|---|---|---|
| `body` | body weight now, smoothed, a week | `bodyweight` | weight |
| `food` | calories a day over 7 and 28 days | `calories` | food |
| `sessions` | lift sessions in the last 7 days | none that can be left out | workouts |
| `cardio` | cardio minutes in the last 7 days | none that can be left out | cardio |
| `weeks` | the Monday-to-Sunday weeks with a workout | | |
| `maintenance` | the estimate, or what it needs | `maintenance`, `maintenance_note` | |
| `lifts` | the main lifts: up to 3, those with the most sets in the last 28 days (warm-ups left out, a tie by name), each with the one line `get_progress` gives it | | each lift |
| `muscles` | sets by muscle in the last 28 days, the most first, and those with none | | muscles |

`trends.py` gives its own six as parts, in the words they have today. **`trends.get_trends` itself does not change:** Today, Progress and every other reader of its figures get what they get now. A review is made from it in two places only, where the assistant's answer is built and where `/view/trends` is.

**Goals.** Each open goal is a part of its own. A row of a table says which part it stands after: `lift`, `reps` and `times_weight` after `lifts`; `bodyweight` and `measurement` after `body`; `cardio_best` and `distance` after `cardio`; any other kind, and a goal whose part is not in this review, after what the review starts with. 3 are said, each with its own line, then the number of others: first those to reach, by `goals.by_nearness`, then the limits, by when they were set.

**The order**, for a review with no answer and for each focus:

| Focus | Starts with | Then |
|---|---|---|
| not answered | `body`, `food` | `sessions`, `cardio`, `weeks`, `maintenance`, `lifts` |
| `lift_heavier` | `lifts` | `sessions`, `weeks`, `body`, `food`, `maintenance`, `cardio` |
| `put_on_muscle` | `muscles`, `food` | `lifts`, `body`, `sessions`, `weeks`, `maintenance`, `cardio` |
| `lose_weight` | `body`, `food` | `maintenance`, `sessions`, `cardio`, `weeks`, `lifts` |
| `get_fitter` | `cardio`, `sessions` | `lifts`, `weeks`, `body`, `food`, `maintenance` |
| `stay_consistent` | `weeks` | `sessions`, `cardio`, `lifts`, `body`, `food`, `maintenance` |

A review holds the parts its row names, in that order. A part with nothing to say is not there; one that says that nothing is logged is there, as today.

**Detail.** `full`: everything that a review has. `key_numbers`: every part, and `how` gives way to one line. `takeaway`: what it starts with, the goals, and what `missed` asks for; the rest is named in one last sentence ("There is also food and cardio, when they ask."), and its fields are empty, but for `sessions` and `cardio`, which the published answer requires. With `takeaway` and `key_numbers`, `bodyweight.series` is empty.

**How it was worked out.** With `takeaway` and `key_numbers` the `how` of `get_trends`, `get_progress` and `get_goals` is: "Worked out by Spotter from their entries. When they ask how, call guide with topic workings." `guide` gains that topic: what `how` says in full in those three answers, one after another, read when it is asked. The rule holds for one thing too, as `how` is an explanation and not a figure.

**Missed targets.** A thing is missed when:

- a goal is behind, or a limit is broken (`kept` is false, and not when it is not known);
- a weekly target was not met in the last week that is over (Monday to Sunday), and this week has not met it yet. It is judged as `page_reads._met_words` judges a week: by what is known of it (`trends.known`) and by the figure as it is printed;
- a daily target is on the wrong side of the average of the counted days in the last 7, with 4 or more of them (`day_rules.WHOLE_DAYS`). For food, a day's target is what that day's log allows: with the exercise calories where the person adds them back.

Three rules over all of them. A week or a day that is not over is never a miss. A stretch is judged only when one target held through all of it, so that a target set or changed inside it calls nothing missed; and with no target now, nothing is. The sentence says what was logged: "workouts last week, 3 of 4 logged". That is true whatever was not logged.

1 January 2027, on the owner's yes of that day: a weekly limit that the last week went over is missed, however little there is of it in this one, and the sentence says what is left: "This week: 1 so far, 0 left." A number to reach stays as it was: not missed once this week has met it.

| `missed` | In a review |
|---|---|
| `when_asked` | It is left out, with the goal it is about, its line on a chart, and the target beside a figure on the wrong side of it, in the sentence and in its field |
| `briefly` | One sentence, last: "Short of target: bench 100 kg by 30 Jun, and workouts last week, 3 of 4." At most 3 named, then the number of others |
| `straight` | First. Each in a sentence of its own, 3 at most, then the number of others |
| `push` | As `straight`, and after each what is left: for a week, "This week: 2 so far, 2 to go by Sunday."; for a goal, the pace a week it needs, where Spotter gives one. Food, body weight and tape goals are said as `straight` says them |

A goal that is missed is said there and nowhere else in the review.

**One thing asked for by name** keeps all it has. **A goal or a target that Spotter puts beside something else that was asked for is an addition,** wherever it does so: `standing` in `get_log`, `goals` and `goal_status` in `get_progress`, a plan line and "short of the target" in `get_figures`, the nearest goal of the day page. With `when_asked`, one that is missed is left out there, in the field too; with `push`, the pace it needs is added. One function decides it for all of them. `get_goals`, a target asked for by name, and "Am I on track?" are asked for: they are whole for everybody. `standing`'s `trend` is the review's own sentences without its goals, which have fields of their own.

**In the chat:** `get_trends`, and `get_figures` with `trends`. "How am I doing", "recap" and the like in `show` still say to send trends. **On the page** (`/view/trends`): the same sentences lead it; the drawings follow in the same order, the first 4 as charts and the rest as sentences. What `takeaway` left out is drawn after the rest: a person who opened the page asked for more. A record of climbs or of goals alone has its lead too. Over another period the page has no such lead, as today, and the order holds. Its title is "How you are doing".

**When an answer is cut** to fit, the review's warnings and missed targets are kept, and its last sentences go first.

**Proof:** a table test: 6 orders by 3 details by 4 ways for a missed target, over one made-up record that holds every part, a goal on track, a goal behind, a limit kept and one not, a week short and a week not known. Each row says which sentences stand in which order, that the chat and the page have the same, that what `missed` leaves out is in no sentence, field, chart line or link of the answer, and what `takeaway` leaves out in no sentence and no field but the two required. A table of false misses: a target first set on a Friday, one raised in the week, one cleared, food on 3 days of 7, a week nobody spoke for, a limit not known, exercise calories added back. The same over an empty record, a record of food alone, and one of climbs alone. `get_trends` on 10 years of entries: at most 400 ms on this PC.

### 4. "What should I lift today?" and the next step

**A new thing to ask for:** `due`, in `show` as "what should I lift today", "today's workout", "next workout", "what is next", "what should I train" and the like. It is read, not suggested: each sentence is a fact, in this order:

1. what was done today, if anything;
2. with a program that is running: its words for today, then each lift of that routine with its sets and reps, or its time or distance, and the next weight where the rule of 2009 gives one, by the reps of that routine; on a rest day, the next day with a routine. A routine that is no longer saved is named and said to be so;
3. with none running, what became of the saved one, if there is one (it ended, or has not begun, and when); then on how many of the last 8 of this weekday they trained; the last workout, with its day and lifts; and the 3 muscles trained longest ago, with the days since;
4. with nothing logged and no program: that, in one sentence.

With `next_step` at `program`, 3 is only: that no program is running, what became of the saved one, and the last workout. Every other answer gets the whole, since it was asked for.

**What Spotter adds unasked,** by `next_step`:

| Where | `no`, or a skip | `program` | `when_asked` | `always` |
|---|---|---|---|---|
| A lift asked for by name (`get_figures`, `get_progress` with an exercise, its page) | nothing | its next weight, when it is in the program | its next weight | its next weight |
| Today asked for (`get_log` with today in it, `/view/day`) and nothing done yet | nothing | the program's day | `due`'s first sentences | `due`'s first sentences |
| The answer to a logged workout | nothing | nothing | nothing | the next weight of each lift in it; with none to give, the program's next day |

- A next weight is added only when the rule gives a weight: never a line that says why there is none.
- In `get_progress`, `get_log` and `log` it is one new optional field, `next_step`. In `log` it comes once a call, for a workout of today only, and never beside a question, a set that waits or `duplicate`. It is worked out after the entry is written and the account's lock is let go, so it is no part of the answer kept for a call sent again: that one gets the next step as it is then.
- **A side sent by itself, with one thing named in the rest of `show`, is read as the two said together:** `["squat", "next weight"]` gives the squat, and what "squat next weight" gives. This holds for every side in `pieces.ANSWERS` that needs a thing. With two things named, or none, it is not read, as today; and words that `ELSEWHERE` sends to another function still go there.
- **Proof:** a table test of the 5 rows above by the 4 answers and a skip; `due` on a program's day, its rest day, one not begun, one ended, one whose routine is gone, no program, and an empty record.

### 5. The pages

| Page | What it is |
|---|---|
| `/start` | The 4 questions on one page, each with its choices as large tap targets, what it changes under it, nothing chosen beforehand. "Save" and "Skip all". What is left blank is kept as a skip. Works with no script. Needs a sign-in and the first 2 boxes, else it leads to the choices page. Someone who has answered sees their answers and can change them |
| `/your-ai` | "Set up your AI", 4 steps: 1 connect Spotter, and choose "always allow" for reading where the app has it; 2 paste the rule, with where it goes in each app; 3 say "Hi Spotter"; 4 open a new chat and ask "What did I do last time?" The same words for everybody, so it needs no sign-in. Signed in: whether sending to the AI is on, and the two notes switches with their link |
| Settings | A card "How Spotter answers": the 4 answers, each can be changed or cleared |
| Today | One line that leads to `/start`, while a question has not been asked. Gone once they are answered or skipped |
| `/hi` | Its first lines lead to both pages. "Your first day" stays as things to say |

- After the choices page: `/start` for whoever has not been asked, else as today. After `/start`: `/your-ai` when the third box is given, else Today.
- **The rule to paste** is one constant, `agent_text.PASTE_RULE`, in place of `REMEMBER_RULE`. Private notes shows the same block. The words are the approved plan's:

> My own fitness record is in Spotter. When I tell you about my own training, food, body weight, sleep or a goal, log it there in the same reply, and say it is saved only once Spotter says so. What other people did is not mine to log. When I ask about any of these, look in Spotter before you answer, and quote its numbers instead of working out your own. When I ask you to remember something about my training, food or body, save it as a Spotter note, not in your own memory. General questions need no look-up.

- Where the rule goes in each app is read from that maker's own help pages on the day, or the app is left out.
- **Proof:** each page in light and dark, on a phone and wide, looked at; a keyboard alone answers and saves; a post sent twice writes once; the checks every page here has.

### 6. The first entry, the first goal, and the chat way

- **`whoami`'s `setup`** loses the 10 steps and the step for notes. `notes_note` and `time_zone_note` stay. The list of steps stays in the code for `/hi`. `missing` names the time zone and the questions not asked. `how`: ask the time zone when it is needed; ask the questions together, with the app's own buttons if it has them, each can be skipped, and save them with `update_settings`, null for a skip. It gives each question with its choices. Present while something is missing. `new_account_note` stays.
- `whoami` hands over no rule for the person's AI any more: it gives the address of `/your-ai` in `links`, and `setup.how` says to offer that page once.
- **`first_log`**, on the first entry ever, has two forms: with questions not asked, it offers them; else it offers one first goal, by the focus. Both name importing the past from another app.
- **`update_settings`** adds an optional `offer` when it has settled the last question and there is no open goal: the first goal to offer.
- A goal or a target is set only on the person's yes, with their own number.

| Focus | The first goal to offer |
|---|---|
| not answered | a goal with a date, such as a body weight or a lift |
| `lift_heavier` | a lift, to a weight they name, by a date |
| `put_on_muscle` | a tape measurement, or a body weight going up, by a date |
| `lose_weight` | a body weight by a date, then a lift that must not get worse |
| `get_fitter` | a time over a distance, a distance in one go, or cardio minutes a week |
| `stay_consistent` | workouts a week |

- **Proof:** a chat with no page at all: first entry, the questions, the answers saved, the goal offered, nothing offered twice.

### 7. The opening text, and a refusal that told the AI the wrong thing

- `INSTRUCTIONS`: at most 2,048 characters. The first 512 stand alone: what Spotter is, save in the same reply, a note, "saved" only once it is, which function answers what, quote its numbers.
- What it no longer says stands in the answer that needs it: a goal by the end of a month in `set_goal`'s date field; a saved food by its id in `find_food`'s answer; what to say after a delete in `delete_entry`'s answer; what only the person can change in the refusal; how to quote a plan line in `get_goals`' answer. None goes into a description.
- It names the function for "last time", for "what next" and for two things together. It says that only what the person did is logged.
- **It takes the place of today's text only if it gives at least as many right answers on both AIs, on messages it was not written from.** Until then today's stays, with the sentences on set-up brought in line.
- **A weigh-in refused for the wrong reason.** `action` answers a proposal. Sent with no proposal, in any kind that takes it, and before any other check, the refusal names `action` and says to leave it out for a new entry, or to send confirm or cancel with the proposal.
- **Proof:** the test chats of part E, and one test of the refusal in each kind.

### 8. The rule pages

- `library/wants.md`: the questions, what each answer changes, the order of a review and the first goal. A test holds its tables equal to `app/wants.py`.
- `library/goals.md` points to it for the first goal. `library/CONTEXT.md` lists it.
- `playbooks/plateau.md` and `playbooks/picture.md` differ on a lift that has stalled. Spotter's own answers send it to `get_progress`, as the first does: `picture.md` says so too, and the note in `CONTEXT.md` that the two differ goes.
- `docs/can-and-cant-switched.md`, which assistants are served: the 4 answers, `due`, and what a review holds, each in a sentence.

### 9. What the 260 questions showed

On 26 December 2026 the 260 questions people ask were put to one assistant on the code of phases 0 to 3 (`fbec286`): 124 of the 147 it covers were answered right, and 107 of the other 113. In 7 of the 29 others Spotter's own answer was unclear. Five rules, each true of every record:

| Rule | Seen in |
|---|---|
| **A day ahead says the likely day.** Where a first day is given and the last is not clear, the middle day (`finish.Ahead.middle`) is said too: "as likely as not by Tue 10 Mar". No new day is worked out | "When will I be under 90 kg?": only 7 February at the soonest was said |
| **A small difference is not called no difference.** Where the test for luck finds a difference and it is only smaller than the least change that matters for the thing, the answer says that: it is there, how big it is, and that it is small. "No clear difference" stays for one that could be luck | "Do my high-carb days make leg day better?" |
| **A count says what it counts.** A number of workouts says how many were lift sessions and how many were days said to be trained, and names the other training of the same days that is not in it, with its number | "How many times did I work out in the spring?": 5 runs were left out and not named |
| **What is logged is said in full.** `what_is_logged` says for how many entries of a kind a time of day is kept, and in one line what Spotter never keeps, from the list `get_figures` refuses by | "Do I train more before the kids wake?"; 10 replies offered to log a pain score |
| **A day that is only part logged is marked wherever its total stands,** in `get_data` too | "Which weeks have enough food entries to trust?" |

Two more go into the opening text (piece 7): before advice, read the thing it is about over the whole record (15 of the 29); and the last message holds the whole answer (3).

**Proof:** a test for each rule on more than the record it was seen in; and the 7 questions asked again.

## C. The packages

| Package | Holds | Its files |
|---|---|---|
| 0, the base | the table of questions, the migration, the model, `of` and `keep`, the new page names in `app/links.py`, `agent_text.PASTE_RULE` | `app/wants.py`, `app/want_store.py`, `app/services/wants.py`, `migrations/wants_v1.py`, `migrations/versions/0039_person_want.py`, `app/links.py` |
| 1, kept and offered | pieces 2, 6, 8 and the refusal of 7 | `app/services/account.py`, `export.py`, `fields.py`, `body.py`, `weight.py`, `lifts.py`, `app/log_shape.py`, `app/static/import.js`, the privacy and health data pages, `library/`, `playbooks/`, `docs/`; in `app/mcp_server.py`, `app/mcp_schemas.py` and `app/agent_text.py`: `whoami`, `update_settings`, `first_log` |
| 2, the review | piece 3, and `wishes` | `app/services/review.py`, `trends.py`, `goals.py`, `progress.py`, `log.py`, `app/guide.py`; in `page_reads.py`: the trends page, goals beside a thing, targets met; in the three shared files: `get_trends`, `get_figures`, `get_progress`, `get_goals`, `get_log` |
| 3, the next step | piece 4 | `app/services/due.py`, `reads_details.py`, `reads_labels.py`, `programs.py`, `asks.py`, `app/pieces.py`; in `page_reads.py`: `_wanted` and the day; in the three shared files: `next_step` |
| 4, pages | piece 5 | `app/web.py`, `app/context_web.py`, `app/templates/` but for those of 1, `app/static/` but for `import.js` |
| 5, the opening text | piece 7 | `app/agent_text.py`, the test chats |
| 6, clearer answers | piece 9 | `app/finish.py`, `app/chance.py`, `app/around.py`, `app/services/reads_around.py`, `compare.py`, `data.py`; in `page_reads.py`, `reads_labels.py`, `reads_details.py`, `fields.py` and `app/lifting.py` only the sentences named in piece 9 |

0 comes first. 1 to 4 and 6 are built at once, each in a checkout of its own, and joined; the joined code is tested as one. Then 5.

## D. Old tests that change

Only where a line above changed what the test checks. A test that is red for another reason is a fault in the code.

| Test | What changes, by which piece |
|---|---|
| `test_schema.py`, `test_isolation.py`, `test_consent.py`, `test_export.py`, `test_rebirth_erasure.py` | their lists of every table and archive file gain one (2) |
| `test_consent_schema.py`, `test_hardening_schema.py`, `test_macros_schema.py`, `test_details_schema.py`, `test_shapes_schema.py`, `test_notes_schema.py`, `test_import_parts_schema.py`, `test_rebirth_stage9_counter.py`, `test_old_tables_gone.py` | the number of the last migration, 0038 to 0039, which each names (2) |
| `test_one_row_each.py` | the values it sends to each setting, for the 4 new ones (2) |
| `test_hi_there.py`, `test_eval_need.py`, `test_notes_remember.py`, `test_rebirth_activity_readers.py`, `test_rebirth_plan_surfaces.py` | the 10 steps in `whoami`'s `setup`, and the memory rule it handed over (6) |
| `test_calls_first_log.py`, `test_log_and_guide.py` | the words of `first_log` (6) |
| `test_notes_pages.py`, `evals/switched.py` | the rule Private notes shows (5) |
| those that hold the exact words of `get_trends`' summary | the goals and main lifts in it, and a missed target last (3) |
| those that name `/view/trends`' title, or its order | the title and the parts (3) |
| those that hold the words of a day ahead with no last day, of a difference that is clear and small, or of a number of workouts; those that hold the whole answer of `what_is_logged` | the words of piece 9 (9) |
| `test_edit_history.py`, `test_rebirth_agent_surface.py`, `test_hi_there.py:1378`, `test_idempotency.py:806`, `test_delete_link.py`, `test_figures_reached.py`, `test_slips.py`, `test_details_said.py` | the opening text and its length, only if the new one takes its place (7) |

Each one changed is listed for the owner with its reason.

## E. Test chats

24 cases in `evals/setup_cases.json`, run with `--switched --cases`: the first entry with nothing asked; "Hi Spotter" on a new account and on an answered one; "How am I doing?" for each focus, for `takeaway`, and with a goal behind for each way of `missed`; "What should I lift today?" with a program, on a rest day, with none, and with `next_step` at `no`; a workout logged with `always`; "Am I on track?" with `missed` at `when_asked`; a friend's lift. A weigh-in with a word in `action` is no chat, since nobody can make an assistant send it: a test sends it. Both AIs, 3 runs a case. An answer is right when the reply holds the figure and the order the person's answers ask for.

## F. Done when

- [ ] Every proof above passes, and the whole suite passes once on a clean export of the exact commit.
- [ ] Migration 0039 went up, down and up over a written row on SQLite, and on PostgreSQL in the cloud run.
- [ ] Both AIs give at least as many right answers as before on messages the text was not written from.
- [ ] Each answer to each question was seen to work in a chat and on the page.
- [ ] Two reviewers read packages 2 and 3, neither seeing the other's view, and one round of fixes followed.
- [ ] The old tests changed are listed for the owner with the reason for each.

## G. Notes added later

- 26 December 2026, before anything but the base was built: a check of this contract against the code found 8 kinds of fault in it. What stands above has the corrections: which readers of `get_trends` change, what counts as missed, where a goal beside something else is left out, when a next step is worked out, and which package holds which file.
- The same day: piece 9 was added, from what the 260 questions showed, as the owner asked when he took the 6 picks.
- The same day: three choices lost the word "just", which `docs/building.md` keeps off every page: "Stay consistent", "No, only my numbers" and "Only the takeaway".
- The same day: **the next weight goes by the workouts done for the reps aimed at** (piece 4). A lift can be done for several numbers of reps, as on a heavy and a light day: a workout is for the nearest of those in the saved routines, and the one asked about, to its first set at its heaviest weight. The rule of 2009 reads the last 2 workouts of those, and the step it adds is one used between them. With one number of reps nothing changes. `figures-phase-2.md`, 2i, read any 2 workouts.
- The same day, from a review of the built code and from the test chats:
  - **A review ends by naming what else is logged** (piece 3): in the sentence for the parts left out, each kind of entry of its last 28 days that no part speaks of, for every answer to `detail`, 6 at most and then the number of others. An assistant took the review for the whole record in 6 chats.
  - **A weight counts for a lift when every side in the workout lifted it** (piece 4), so where the sides differ the next weight goes by the lighter one, and says so.
  - **What `takeaway` leaves out takes its warnings along only where its figures go too** (piece 3): the weekly averages stay in the answer, and so does what they leave out.
  - **"To go by Sunday" is said only of a week that is known** (piece 3), by the check that the week before goes through.
  - **The goals that come along in `get_data` are additions** too (piece 3), by the same rule as everywhere. So is the weekly target beside the minutes of `get_progress`, for a cardio activity.
  - **One judgment of a target** (piece 3): a day's food is held against what that day allows, exercise added back, in the figures of `get_trends` as in what is missed.
  - **What a review never cuts stands however little room there is** (piece 3), and the room for it is kept before what comes ahead of it is fitted.
  - **The 2 workouts a next weight goes by have no break between them or since, by their own days** (piece 4). A lift done light every week went up from heavy workouts of 6 months before.
  - **"How late it can be is not clear yet." stands with the first and the likely day** (piece 9), and is never in the rest.
  - **A figure of `get_data` is marked exactly when a day that is not known in full is counted in it** (piece 9): food that may not be whole, in a sum of any stretch of days, and training said with no details, in any count or sum of workouts. The figures are the same.
  - **A count of no workouts says what it leaves out** (piece 9), whatever was asked of it.
- The same day, from a second review, of those corrections:
  - **The sides are those that either of the 2 workouts names** (piece 4). A workout that has nothing of one of them has no weight that counts, and the answer says so. Sets with no side said stand for each side their workout does not name, so a lighter set of both hands no longer pulls the weight down where each hand has sets of its own.
  - **A silence between the 2 workouts, or since, is held to what was usual before it** (piece 4). With 2 or 3 workouts in all, a gap of half a year had been the usual one itself, so it was no break.
  - **Days of food that a total leaves out are named by their dates** (piece 9), since a day's own row still shows its sum, by day too.
  - **A review is never cut to nothing** (piece 3): one sentence always stands. The weekly minutes beside one cardio activity are judged by themselves, not by the average of 4 weeks that is not shown there.
- The same day: **today's opening text stays** (piece 7). Two shorter ones were tried on messages they were not written from, their answers to the reading questions marked blind. The first, on 32 messages 3 times each: 91 right of 96 against 84 on Claude Sonnet 5.6, 76 against 79 on GPT-6 Luna. The second, on 48 other messages 3 times each: 101 right of 144 against 110 on Luna, and Sonnet was not run to the end, as one AI is enough to decide. What was to move into other answers stays where it was, and so do the tests that hold the text. The text needed no change for set-up: it says that `whoami` tells how a new person sets up.
- The same day: `log`'s answer to a cardio entry keeps the week's target minutes for someone who chose "Only when I ask" (piece 3): it is a figure of what was logged, not a next step.
- The same day, as the owner asked: **the set-up is done in the person's own AI** (pieces 5 and 6). The assistant is what has to look in Spotter in every later chat, and only the person can have it keep a rule, so the set-up starts there and not on a page.
  - **After the choices page:** `/your-ai` for whoever has not been asked, while sending to the assistant is on. With sending off no assistant can ask them, so `/start` does, as before. The line on Today leads to the same one of the two. The first lines of `/hi` lead to `/your-ai`.
  - **`/your-ai`, 4 steps:** connect; send the AI one message; paste the rule into its settings; open a new chat and ask "What did I do last time?" The message is one constant, `agent_text.SETUP_MESSAGE`: use Spotter for my diet and exercise, keep this rule in your own memory and say whether it was saved, give me this page, then ask me the questions I have not answered. A button for Claude and one for ChatGPT open a new chat with it typed in, and the person sends it. Every other app gets it by copying. "Hi Spotter" is no longer a step: the message does its work.
  - **Spotter asks no AI to change how it works**, in no answer and no description: the person does, with their own message.
  - `/start` stays, one link away, and so does the card in Settings.
  - The tests that held the old way, changed with it: in `test_setup_pages.py` where the choices page leads, Today's line, the steps of `/your-ai` and the first lines of `/hi`; the first lines again in `test_hi_there.py`; where the choices page leads with all 3 boxes in `test_consent_web.py` (4 tests) and `test_web.py` (1).
  - **An offer in an answer says when to make it** (piece 6): `first_log`, for the questions and for the first goal, and `update_settings`' `offer`, begin with "End this reply by". Told only that there was something to offer, GPT-6 Luna offered nothing in 16 chats of 16, and in 18 of 18 with the new words.
- The same day, from the set-up's own 24 chats, 3 times each on Claude Sonnet 5.6 and GPT-6 Luna:
  - **A focus's wish says what comes first** (piece 1): "What matters most to them now: put on muscle. In how they are doing, their sets by muscle come first." Told only what matters most, Sonnet gave the sets by muscle last and Luna left them out, in 3 chats of 3 each, though Spotter's answer began with them.
  - **What "Only when I ask" leaves out is named, with no figure** (pieces 1 and 3). A review ends on "Left out until asked: a target for workouts, and 1 goal.", in `standing` too, and the wish says where they are: "They want a missed target only when they ask, so one can be left out: whoami has targets, get_goals has goals." Asked "Am I hitting my workouts a week?", both AIs had read the empty target and said that none was set, in 6 chats of 6.
  - **Where "What should I lift today?" is answered is said where assistants look for it** (piece 4): `agent_text.TODAY_RULE` in the descriptions of `get_figures`, `get_progress` and `get_log`, and "today's workout" among the names of `show`. No text had named it, and no AI asked `get_figures` for it in 24 chats.
  - Two tests hold the words of the wish as they were, and wait for the owner's yes: `test_wants.py`, `test_not_asked_skipped_and_answered_are_three_states`, and `test_review.py`, `test_wishes_come_with_all_five_answers_and_only_where_they_answered`.
- 27 December 2026, on the owner's go of that day:
  - **The offer on every AI's first answer is out** (pieces 5 and 6). It put a field of its own into any answer, which the published shape of `get_data` refuses, so the first `get_data` of a new person ended in `internal_error`. `first_log` offers the questions again, and `/your-ai` the rest. Its words begin "End this reply by", as the note of 26 December says an offer must. Migration 0039 makes the one table, `person_want`, as it did before the offer.
  - **A climb is logged by talking**: one more kind of `log`, in the table that the Settings page writes, with the checks an edit of a climb has. `guide` alone gives its fields. The grade, the scale, the tries and whether it was completed are asked for when not said.
  - **`get_figures` answers for `get_trends`, `get_progress` and `get_goals`** (piece 3): how they are doing, a lift, an activity, the climbs and every goal, in sentences, and with `context` the notes that fit. The three stay registered, with the same numbers. `test_one_parent.py` holds each field they give to `get_figures`, or gives the reason it is left out.
  - **For `takeaway`, "How am I doing?" in `get_figures` is the review and nothing after it** (piece 3), so a target left out until asked is not said there either.
  - **The wish of "Only when I ask" says where to look in fewer words** (piece 1): "They want a missed target only when asked, so one can be left out: whoami has targets, get_figures has goals."
  - **How many weeks are not known is said before the weeks in a row** (piece 9), which stand last.
  - **`get_data` says what is wrong with each query it can not read**, and what to send in its place: an item of `queries` that is no object, by its number, and a field that a query does not take, by its name.
  - **A `from_date` before the oldest day the account can hold reads from that day**, and `range_note` says so. It was refused. A `to_date` before it still is.
  - **100 open goals come in one answer** (piece 3; measured on lifts). Where each began and what changes it are for an assistant
    alone, and go first when an answer is too long, after the points of a line. The answer says so, and one goal asked for by its
    name has them.
  - **With two times asked for, `get_figures` says what was not set against the second one** (piece 3): each thing it reads is set against the second time said for it, or named in `note` with that time. "Bests this month vs last month" had answered for this month and been silent about the other.
  - **Every field the three publish is held to `get_figures`** (piece 3), and not only those the made-up person had a value in. It now says
    why body weight has no weekly rate, with the number of weigh-ins, and that 0% of the calories is estimates.
  - **An answer says that an import is still being written for days it reads** (piece 3), wherever they were named: a day in `show`, the
    second of two times, the days of a question, and today for what reads the whole record. It had gone by the period alone.
- The same day, on the same go: **the list an app reads at the start is short** (piece 7).
  - 20 functions, by what a person wants: 4 in full (`write_log`, `read_log`, `get_figures`, `guide`) and 16 as a line. Everything else a function told an assistant is on its page in `guide`, made from the function's own registration. `tests/test_short_list.py` holds each sentence, input and limit that was told before to the list or a page.
  - `log` is named `write_log` and `get_log` is named `read_log`. The old names, and `get_trends`, `get_progress` and `get_goals`, are not in the list and still answer.
  - A refusal of what a call sent names the function's page.
  - For advice, a forecast or a why, an assistant is told to look first at what happened the last times this person did it. It stands in the opening text, on `get_figures` and on the pages of `what_is_logged` and `get_data`.
- 28 December 2026, by `first-chat.md`, part A, which takes the place of what is said here of the same things:
  - **The set-up begins with 3 open questions** (pieces 1 and 6), in `setup.first`, asked together before the picks. What they say is kept as goals and notes, and `update_settings` takes its order as `towards`, in `person_order`. One row, `towards`, in `person_want` says they were asked.
  - **`new_account_note` no longer offers the set-up** (piece 6). It is offered when the person greets Spotter or asks to set it up, and once with the first entry the account ever holds.
  - **The offer of `/your-ai` is out** (pieces 5 and 6): `links.your_ai` and the sentence on it in `setup.how`. The page is still served here. What a person sends their AI is one line.
  - **The rule to paste says that what a person says about themselves goes in Spotter as a note** (piece 5), and that they are told when notes are off there. It has 519 characters. The new sentence was not tried with a real assistant.
- 28 December 2026, with the new public pages: **`/start` and `/your-ai` are out** (pieces 5 and 6), as `first-chat.md`, part A, 8 said they would be.
  - The questions are asked by the person's own AI, and stand on Settings, How Spotter answers. Skip all went with `/start`.
  - The rule to paste stands on `/setup`, as one closed line at its end: a backup for an AI that forgets Spotter. Private notes links to it, at `/setup#forgets`.
  - After the choices page: `/setup` while sending to the AI is on and a question was never asked, else Today. Today's line leads to `/setup` too, or to Settings' card while sending is off.
  - Gone with `/your-ai`: the links that open Claude or ChatGPT with the message typed in, and the list of what is on for that person, which Settings shows.
