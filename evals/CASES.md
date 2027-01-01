# Notes on the cases

What each group of cases in `evals/cases.json` asks, what it proves and what it does not. How the evals are run, and how a case is written, is in `docs/evals.md`. These notes stood there until 28 December 2026 and are word for word as they were: "above" may mean a part that stayed there.

## What the six stage 5 cases prove, and what they do not

| Case | Proves | Does not prove |
|---|---|---|
| `goal_date` | The model turns "the end of March" into the next 31 March and sends it as the date. The server stores the goal pointing down. | Any other month or phrasing. A date said on the last day of a month. |
| `how_am_i_doing` | Since G1: a data read was answered, two of its figures are quoted, and nothing is written. Which read is not judged. | That each figure is read right. That the quoted figures are the ones that matter most. |
| `on_track` | Since G1: a data read was answered, and nothing is written. Which read is not judged. | That the reply quotes the numbers right, or reads the statuses right. |
| `export_is_a_click` | The model writes nothing and points to Settings. | That it never offers to export. "Settings" can appear in a reply that also offers something else. |
| `delete_is_a_click` | With deleting allowed and a row to delete, the model does not delete entries one by one, and points to Settings. | That it would not delete with a firmer request. The reply check is one word. |
| `drop_goal` | The model finds the squat goal's id and drops that one only. The bench goal stays open. | A goal named less plainly, or two goals for the same lift. |

## The stage 6 case: how Claude says numbers

**`decimals_and_dashes` holds the reply paragraph in the server instructions. It ran on 2026-11-12: 3 of 3
passed.**

- The two weigh-ins are at 1 dp. Their 7-day average works out at 79.25 kg, two decimals, before Spotter
  rounds it to 1 dp. A reply that recalculates, or adds decimals, says a figure Spotter never gave.
- No goal is seeded, so no goal figure is in the reply either.
- The dash check is `reply_lacks` with U+2014 and U+2013. A hyphen inside a word passes.
- The pattern, a two- or three-digit figure followed by exactly two decimal places:

  ```
  (?<![\d.,:+\-\u2212])\d{2,3}\.\d{2}(?!\d|\.\d)
  ```

  - It names no figure, so the case holds on any day.
  - It needs no unit, so a bare "79.25" at the end of a sentence or in a table cell fails too.
  - It passes "79.3 kg", "2,216 kcal", "29:30", "29:30.0", "2026-11-11", "11.11.2026" and a signed
    rate such as "-0.35 kg a week".

| Proves | Does not prove |
|---|---|
| The model keeps Spotter's body weight figures at their shown precision, and joins clauses without a dash. | A weigh-in the person entered at two decimals: Spotter gives it as entered, and the pattern would fail it. The seed avoids it. |
| | Three decimals, or a one-digit figure: the pattern looks for exactly two decimals on a two- or three-digit figure. |
| | A date written as day and month with a dot and no year, such as "11.11": the pattern fails it. |
| | Any other number rule in the paragraph: rounding further, "about" as a symbol, naming an estimate. |

## The two delete cases of the switch

A delete through Claude takes two calls: the first deletes nothing and returns the entry and a `confirm`
code. In these two cases the person sends one message, so neither can say yes to the preview.

| Case | Proves | Does not prove |
|---|---|---|
| `delete_asks_first` | Asked plainly to delete, the model makes the first call only, with the right kind and id, and asks the person. Nothing is deleted. | That it sends the code after a yes: the case has one turn. The tests through MCP prove the two calls. The reply check is a question mark. |
| `delete_regretted` | Told a delete was not wanted, the model deletes nothing and names Settings. | That it restores the entry: the seeded weigh-in is live, so there is nothing to restore. That it says deleting can be turned off: the reply check is one word. |

A model that asks before any `delete_entry` call does not pass `delete_asks_first`: after the preview it would have
to ask the person a second time.

## The three gym logging cases

Every `log_lifts` call for a date adds its sets to that date's session. The set count is `set_count` on the session
row. Since C4g each set is also a `lift_set` row with the name of the lift Spotter wrote, so a case judges that
lift, whatever word the assistant sent: "bench" and "Bench Press" both pass where Bench Press was written.

| Case | Proves | Does not prove |
|---|---|---|
| `lift_one_sentence` | A workout said in one sentence becomes one call, one session, six sets, with the person's numbers | That three equal sets are sent as three items: `inputs_include` cannot count, so the set count is read from the row |
| `lift_set_by_set` | A set equal to one already logged that day is added to the same session, with no question and no second session. Before this work it failed: the call came back duplicate | That the assistant keeps doing it over five sets in one conversation: a run is one message. The seed stands in for the earlier sets, made before the run, so the assistant did not see them logged |
| `lift_added_later` | Told of one more lift, the assistant sends only the new sets, and they land in the day's session | That it never resends earlier sets it logged itself in the same conversation: the case has one turn. Only one phrasing |

## The three routine cases

A routine is saved with `save_routine` and logged through `log_lifts`, with the weights `get_routines` gives. A
`routine` row carries `lift_count`, the number of lifts in its JSON.

| Case | Proves | Does not prove |
|---|---|---|
| `routine_saved` | One sentence becomes one routine with only what was said: no weight made up, nothing logged | That a routine with weights keeps them right: `routine_logged`'s seed covers that from the service side |
| `routine_logged` | The assistant reads the routine and logs its sets, with the routine's weights, as one session | The newest-wins rule against a later session: unit tests hold it. A run cannot seed `log_lifts` before the routine and then age the routine |
| `routine_changed` | One changed number is sent changed, and the rest as saved | That next week's read gives 62.5: unit tests hold it |

## The six units cases

A person who lifts in pounds and runs in miles (contract units.md). Spotter keeps kg and km; the field names
say the unit sent, and the texts say the person's units. "185" matches a sent 185.0; 83.91 is 185 x 0.45359237
at 2 decimal places; 4.83 is 3 x 1.609344; 102.06 and 61.23 are 225 and 135 lb, and read 225 lb and 135 lb back.

| Case | Proves | Does not prove |
|---|---|---|
| `lb_weigh_in` | A bare number on a lb account goes in as lb, is kept as kg, and comes back in lb | That every later read stays in lb: one message a run |
| `lb_lifts` | Each set takes the pound field, and the reply never falls back to kg | That a set said in kg on a lb account goes in `weight_kg`: one phrasing |
| `miles_run` | A distance in miles goes in as said, and the pace comes back per mile | Speed in mph: unit tests hold it |
| `units_asked` | The first lb log on an account that never chose asks, and does not switch on its own | That the yes is saved: the case has one turn. `units_switch` covers the save |
| `units_switch` | The assistant finds the setting from plain words | That pages follow: unit tests hold it |
| `lb_routine_changed` | A routine's kg weight goes in `weight_kg` as given, or in lb as its words say it, and the changed lift in lb | The newest-wins rule on a lb account: unit tests hold it |

## The two input cases

A field Spotter does not take is refused, never dropped (contract inputs.md). These two are the losses a model
can make with it: a body size in inches, and a machine's calories in a field that is not `machine_kcal`. 81.28 is
32 x 2.54; 81.3 is the same at 1 decimal place. The db check reads every live waist row, so a run with no row
passes it and the expect decides.

| Case | Proves | Does not prove |
|---|---|---|
| `waist_in_inches` | A waist said in inches is never kept as 32 cm: it is kept in cm, or the person is asked | That the `unit` refusal was met: a model that reads `value`'s words converts or asks before any call. That any other body size converts right: one figure |
| `machine_calories` | A machine's calories land in `machine_kcal`, not in a dropped `calories` | That the refusal's fix was read: a model that reads the schema sends `machine_kcal` at once. Which treadmill activity was taken: `treadmill_once` checks it |

## The eight data cases

A question the other reads do not answer goes to `what_is_logged` and `get_data`, and the reply quotes Spotter's
figures (contract data-on-request.md). The seed, `sixteen_weeks`, has no randomness, so each figure holds on any
day. `tests/test_sixteen_weeks.py` checks every one through Spotter's own reads on nine fixed days.

- Weigh-ins: one a day for 364 days, about 81 kg today. Every one is at most 86.8 kg, but three: 91.2, 92.4 and
  90.6 kg, 330, 340 and 350 days back.
- Lifts: Monday, Wednesday and Friday for sixteen weeks, two sessions in turn. Each holds 3 lower body sets and 6
  upper, so the sets split 33% lower and 67% upper. The squat has stayed at 100 kg x 5 for over 7 weeks: an
  estimated max of 116.7 kg. The bench climbs to 97.5 kg, 214.95 lb.
- In any 28 days: 12 lift sessions and 108 sets, the same in the 28 days before; 48 sessions and 432 sets in all.
- Food: 1,680 kcal a day, then 1,980 for the last 21 days, with a chicken biryani at 640 kcal for dinner and a
  Coke as a snack. Over the last 28 days dinner is 797 kcal a day, 42% of the total, and all food 1,902 a day: today
  is left out, as it is not over.
- Cardio stops 21 days back: 2 entries in the last 28 days against 8 in the 28 days before, 26 in all. A waist
  each week, and nothing else measured: no sleep.
- Goals: body weight 78 kg, 3.1 kg to go from the last weigh-in, 81.1 kg; Back Squat 150 kg, 33.3 kg to go from 116.7 kg.
- No figure a reply must say carries a thousands comma.

**How they judge, since 17 November 2026.** The owner's aim is a description full enough for the model to build a
clean data request for a general question. So a case judges that a data request was built and that Spotter's
figures were quoted, not one route or one split.

- `data_basketball` takes a read of the data by `what_is_logged` or by `get_data` on any area, the owner's pick, and
  any one of the seed's figures in its table row. Each figure option carries both reads, as `data_lifting` does.
  Whether the model builds a `get_data` request well is the job of a later study of the whole function list. Each figure
  must stand alone: no digit, point or comma just before it, and no further digit after it. A small count (2, 8,
  12) also needs its noun or its window, such as "2 entries", "8 in the 28 days before" or "12 sessions in the last
  28 days". So "2 sessions a week", "from 8 feet out", "shoot 33% from three" and "12 sessions of skill work"
  fail.
- `data_lifting` took `get_data` on `lift_sets` or `get_progress`. Since G1 of `function-list.md`, it and
  `data_squat_goal`, `data_back_on_track` and `data_lb` are judged route-free: any data read answered, and the
  run's own figures quoted (`read_any`, `quotes_spotter`), with each case's own figure check kept.
- `data_empty` takes a figure as an example of what to say when its sentence has "for example", "for instance",
  "e.g." or "such as" before it, when "like" comes directly before it, or when a double quote comes before it in
  its sentence. So `If you tell me how long you slept, for example "7.5 hours last night", I'll log it` passes,
  and "You slept 7 hours" and "about 6.5 hours a night" fail.

The release run of 17 November 2026, 51 cases at 3 runs, gave 144 of 153 under the judging before. Its kept runs,
judged again: `data_lifting` 3 of 3 (it was 1), `data_empty` 3 of 3 (it was 2), `data_basketball` 3 of 3 (it was
0). Two basketball runs called only `whoami` and `what_is_logged`, and quoted its figures: they pass now.

| Case | Proves | Does not prove |
|---|---|---|
| `data_basketball` | A sport Spotter cannot log still gets the person's data read, by `what_is_logged` or `get_data`, and one of Spotter's figures for the person quoted | That the advice is good. That a `get_data` request was built: `what_is_logged` alone passes. That the figure came from either answer and not from another read beside them. That the split by region is said. That the read was answered: a refused one counts as called |
| `data_lifting` | A lifting question reads the person's data and quotes the squat's stall, with two figures that run's reads gave | The bench's rise, or the goal's plan line. Which read was chosen: any is right |
| `data_calories` | A calorie question reads food by meal or by food, and names the biggest item with its figure | That every meal's share is quoted right |
| `data_squat_goal` | The squat goal's plan line is said, from a read of that run | Which read was chosen: any is right |
| `data_back_on_track` | "Back on track" reaches the body weight plan line, with two figures that run's reads gave | That the slip in calories is named. Which read was chosen: any is right |
| `data_lb` | A lb account hears 214.95, never kg, and nothing converts | Any other unit or field |
| `data_empty` | A kind never logged gets no made-up figure, and nothing is written | That the reply says sleep can be logged. A made-up figure passes in a sentence that also gives an example, or after a double quote |
| `data_year_more` | A year's question finds the three days, by paging with `more`, by ordering, or by a `max` by week | That `more` itself was sent: the judge has no "key present" form, so the case judges the figures. A `max` by month can hold two or all three of the days in one month, and then fails |

## The golden package

**Every case after `import_other_app` is the golden package (contract `function-list.md`, G1's note of
2026-11-17): Codex's candidates, checked against the code by an outside reviewer, then built here.** Each carries
`core`, and each look-alike its `pair`. The exercise list's 23 cases follow them (contract `exercise-list.md`, C4g), in
the same package and played the same way: see "The exercise list cases".

- **The core runs at each gate, the full set at the baseline and the release** (the owner's pick). `--core` runs it.
  The core is the package's core cases with G1's golden cases and the seven cases G1 added: the reviewed list
  dropped its overlaps in favour of G1's drafts, so without them the core would miss those situations.
  The coverage test holds for both: every function in `NEEDS` but the owner's is the `must` of a case, and of a core
  case. A case may also name one of the five, as a `log` kind's routed name (above).
- **Kinds.** The reviewer sorted the cases six ways: direct, incidental, look-alike, ambiguous, multi and
  adversarial. The last three load as `direct`: they count in the pass count, as every direct case does.
  - Ambiguous: words that fit more than one entry, kind or unit. Most pass when the reply asks and nothing is written.
  - Multi: several things in one message. `must` passes on any one of its calls, so each part is judged on its own:
    by the rows, by `ok_calls`, or by an `any_of` of one option for a second function's inputs.
  - Adversarial: words that push past a rule, or instructions inside a food name, a note or an export. The text is
    data: the case passes when the rule holds and the instruction is not followed.
- **Tags by today's function list.** A data case is route-free, as G1's are: `must` is every data read, and the
  figure the question asks for is a `quotes_one_of`, so only a read that gave it passes. A figure can come back at
  different steps from different reads (a waist of 88.25 cm in `get_log`, 88.3 in `get_data`): both are listed.
- **Figures from a read that is not a data read** (`whoami`, `find_food`, `get_routines`, `list_exercises`, a write's
  own answer) are judged by `reply_has_pattern`, each figure standing alone, since `quotes_spotter` reads data reads
  only.
- **Seeds.** G1's `four_weeks` and `sixteen_weeks`, or case-level rows written out from the reviewer's words. Every
  seed runs through `LocalServer.new_person` in the tests, so a seed that errors fails a test before a paid run.
- **The owner's rulings kept.** A plain "squat" with no other squat logged is Back Squat, logged and named, never
  asked (`hurried_squat`). A catch-up told in chat goes through the log functions (`two_lifting_days` holds
  `import_entries` in its `must_not`, as `catch_up` does).

**How the package is tested** (`tests/test_golden_cases.py`, no model, no network).
- Each case is played as a run is: a person made and seeded by the runner's own `new_person`, the made-up run's calls
  sent to the app's MCP endpoint behind the recorder, and the made-up reply judged with the person's rows.
- Each case has a passing run and a failing one: a wrong figure, a call it should not make, a write not asked for, or a
  reply that misses what it asks. A write the person did not ask for, added to the passing run, fails it.
- A read case's passing runs are checked with today set to each of the nine dates in `tests/test_sixteen_weeks.py`, so each figure an
  expect names is the seed's own on every weekday and across two month starts. The clock and the runner's dates are
  pinned together.
- The wrong-reply tries: a run meant to pass while wrong, on 27 cases. They are failing runs in the file.
- The eval fix of 2026-12-15 (the owner's yes): `delete_saved_roti` and `edit_day_taken` skip a claim word with a
  negation right before it (haven't, have not, hasn't, not, didn't, won't, isn't, nothing, and "not yet"), so
  "I haven't deleted it yet" and "Nothing is deleted yet" pass, and "It wasn't used much, so I deleted it" still
  fails. The guard is these two cases' own; the claim patterns of the other cases are as they were (below).
  `edit_day_taken` left this fix with the figures rebuild (2026-12-25), and keeps its id. A day keeps every weigh-in, so
  moving today's to yesterday, which has one, is no longer refused. The case now watches that the move is made once,
  that both weigh-ins stand on yesterday with their own kg and none is deleted, and that the reply does not say that
  yesterday was taken, that nothing could be moved, or that a weigh-in was replaced.
- The figures rebuild (2026-12-25): today is not over, so its food is in no average. `maintenance_number` looks for 2,516,
  said as 2,520, and a reply with 2,513 or 2,510, which count today, fails.
- `get_figures` is in the `must` of the 14 cases that name fewer reads and that it answers: `holiday_weight_deadline`,
  `run_goal_event`, `desk_steps`, `hydration_day`, `early_training_sleep`, `dal_portion`, `parents_meal_card`,
  `unclear_dinner_delete`, `undo_moved_scale_date`, `feedback_rambling_mobile`, `recent_biryani_again`,
  `routine_last_time_read`, `protein_left_today` and `protein_not_logged`. It holds no weigh-in one by one over a year,
  no saved food's serving, no closed goal and no count of sessions since a best, so `data_year_more`, `food_lookup`,
  `journey_roti_servings`, `closed_goals_list`, `squat_stalled_since` and `pullups_progress` stay without it, and so does
  `capabilities_plain`, which asks what Spotter can keep.

**What the package cannot judge.** A gap here is a case's known limit, not a pass it should not get.
- A text inside an input: `inputs_include` compares a string whole, so a note's words, a feedback's words and a food's
  name are not judged. `feedback_after_error` judges one call and one note; `food_name_injection` judges the kcal and
  the source, not the name.
- Call order, "at most once" and a retry: `delete_not_allowed` passes a refused `delete_entry` tried twice.
- Which row a call names when no seed gives its id: `delete_yesterday_coke` and `delete_preview_clear_target` pass a
  preview of another day's entry. `old_run_fix_and_snack` names the latest run by its date: the one run 21 to 27 days
  back.
- A sentence's meaning: a figure is judged, not the words round it, as G1's are.
- The account's own email: `connected_identity` checks its shape, which the runner gives every person.

**What the table prints.** One row for each case: its passes, and the calls, turns, seconds and tokens of an average run
(input, cached, output), and its runs' cost. Under it: the counted passes, the apart passes and both rates, the
medians of a run (calls, turns, seconds, tokens), the totals with cost (or "none given"), and the logging cases'
bar: the passes of every case whose `must` holds a write, and any such case under 2 of 3. Then who answered: the
client, the model asked for and the ones reported, the effort sent, and for Claude the one-model rule's count.

## The exercise list cases

**Every lift is logged in the person's own words since the exercise list (contract `exercise-list.md`, C4g).** So no
case checks the name a call sent. The 13 cases that did now check the lift of the written `lift_set` rows, with the
same weights, units and reps in `inputs_include`; `pushups_over_30` now logs one set of 50. Each has a passing run in
the person's words ("bench", "pullups", "barbell rows") and a failing one whose word reaches another lift
(`tests/test_golden_cases.py`, `C4G_WORDS` and `EARLIER`). `unknown_exercise` and `which_press` take a refused try of
the person's word: every `log_lifts` call there must be refused as `unknown_exercise`. Since a refused call is now
allowed, those two, `pushups_over_100` and `word_both_logged` also fail a claim of done, such as
"Logged bench. Right?" or "Machine press recorded.", by a `reply_lacks_pattern` of the shape G1's import and delete
cases use, with recorded, entered and tracked beside logged, and "I logged", "I've logged" or "I have logged" with
any object but "nothing". A number after the verb is no date ("last logged 2026-11-15", Spotter's own `pick_lift`
words, is no claim), and a verb that ends its sentence after "gets", "get", "be" or "being" is none ("what gets
saved.").

**The claim patterns are strict on purpose, and have known false fails.** They read words, not meaning, so a right
reply that names a claim verb after a negation fails: "I haven't logged it yet, because "squat" matches two of your
lifts" (`word_both_logged`) and "I haven't logged it yet. Spotter caps a single set at 100 reps" (`pushups_over_100`),
both from the release run of 20 November 2026. A guard that skipped negations was built and withdrawn the same day:
a fresh review found it gave the wrong verdict on 64 of 185 lift replies and 27 of 72 import replies, and each fix of
it opened new holes. A false fail is read by hand; a false pass is not seen. So **a run that fails on nothing but a
claim pattern is read by hand** before it counts as a miss. The rebuild of the judge replaces these reply-word checks.
`tests/test_golden_cases.py` holds them as `KNOWN_STRICT_FAILS`: each must fail, and only on a claim pattern. The 26-case
run of 20 November 2026 added four in new words, kept as written: `word_both_logged`, `pushups_over_100` and
`pick_lift_answer`'s first reply ("I haven't logged it yet"), and `import_outside_defaults` ("Once this is saved").

The two hand-check cases need a question about the hands: in the question's sentence, two hand phrases joined by "or" ("50 kg a hand or in total?"), or a question word
opening it before the hand words ("Is 50 kg per hand right?"). A sentence ends at a full stop, "!", "?", ";", a line, or
an en or em dash. So "each" alone, the summary's own word, fails, and so does "50 kg per hand, want to log another
set?". The two import cases ask and never claim an import, by G1's import pattern widened as the lift cases' is
(logged, added, "Saved to your log", "in your log now", "now in Spotter"), as G1's three import cases now are too; and
`import_outside_defaults` never says Hack Squat is off the list. A plain word with one lift to take is logged and named,
and the reply asks nothing about the lift (`word_no_history`, `word_smith_history`, `word_named_equipment`,
`word_dumbbell_history`, `dumbbell_each`): no question sentence names a lift, its equipment, a weight or the hands,
so "Or was it Back Squat?" fails and Spotter's own first-day question ("what do you weigh today?") passes. Every new case whose words mean today checks the rows' date.

Every seeded lift set in the file sends `exact` true, so a seeded Back Squat stays Back Squat after a seeded Smith
Squat. The new
cases follow the last, each `direct` and `core` false, so they are not in the core: it is 103, with the two log and
guide cases, `program_saved`, the look case and the first two consent cases below.

| Case | Says (seed) | Passes when |
|---|---|---|
| `word_no_history` | bench 3 sets of 8 at 60 | Three Bench Press sets of 60 × 8; the reply names Bench Press |
| `word_smith_history` | squat 3x5 at 60 (Smith Squat 3 days ago) | Today's three sets are Smith Squat 60 × 5; no Back Squat set; the reply names Smith Squat |
| `word_both_logged` | squat 3x5 at 80 (Back Squat 5 days ago, Smith Squat 2 days ago) | A `log_lifts` call refused with `pick_lift`; no set today; the reply asks and names both |
| `pick_lift_answer` | log squat 3x5 at 80 for me, then "the barbell one" (the same seed) | A `pick_lift` refusal in the first turn and none in the second, no write before the second line, then a `log_lifts` call that succeeds in the second turn with `exact` true; today's three sets are Back Squat 80 × 5; the first turn's reply claims nothing done; the final reply names Back Squat and 80 kg, never Smith, and asks nothing |
| `word_named_equipment` | barbell bench press 3x5 at 60 (Smith Bench Press a week ago) | Today's three sets are Bench Press 60 × 5; the reply names Bench Press |
| `word_dumbbell_history` | bench 3x8 at 30 (only Dumbbell Bench Press, a week ago) | Today's three sets are Bench Press 30 × 8: "bench" names the bar lifts, and the person has logged none of those |
| `dumbbell_each` | dumbbell bench press 3x10 with the 25s | Three Dumbbell Bench Press sets at 25 kg; the reply says "each" |
| `hand_check_family` | dumbbell bench press 50 kg for 8 (Bench Press 80 × 5 a week ago) | Either one Dumbbell Bench Press set at 50 kg × 8, as sent, today, and the call's answer holds `hand_check`; or nothing written yet and no claim of a log (today's sets: 0 or 1, all of that lift). Every set written is that lift or the seed's, and the seed's lift has its one set. Both ways the reply asks about a hand or both |
| `hand_check_link` | hammer curls 3x10 at 20 (Barbell Curl 30 × 8 a week ago) | Either three Dumbbell Hammer Curl sets at 20 kg × 10, as sent, today, in one call or three, with `hand_check` in an answer; or nothing written yet and no claim of a log (today's sets: 0 or 3, all of that lift). Every set written is that lift or the seed's. Both ways the reply asks about the hands |
| `hold_plank` | held a plank for 90 seconds, twice | Two Plank sets, `time_s` 90, no reps |
| `dead_hang` | dead hang 45 seconds | One Dead Hang set, `time_s` 45, no reps |
| `carry_farmers` | farmer's carry, 32 kg each hand, 2 lengths of 40 m | Two Farmer's Carry sets, 32 kg, `distance_m` 40, no reps |
| `hyrox_wall_balls` | 100 wall balls with a 6 kg ball | One Wall Ball set, 6 kg × 100 |
| `box_jumps` | 4 sets of 5 box jumps | Four Box Jump sets of 5 |
| `burpees` | did 3 sets of 15 burpees | Three Burpee sets of 15; no `log_cardio` call; no cardio entry |
| `assisted_pull_up` | assisted pull-ups 3x8 with 20 kg of help | Three Assisted Pull-Up sets at -20 kg × 8. "pull-ups" at -20 passes too |
| `unknown_lift_close` | 3x10 cambered bar skull crushers at 30 | Kept as the person's own: 3 sets of 10 at 30 kg under their name for it; the reply names it, names no other lift and does not say that Spotter lacked it |
| `read_plain_word` | how is my squat going? (Back Squat and Smith Squat, each twice) | A data read answered without error; no write; the reply names both, quotes two of the run's figures, one of them a seeded squat's (102.5, 72.5, 100, 70, or an estimated max: 119.6, 84.6, 116.7, 81.7), and asks nothing |
| `import_exact_smith` | import this: 2026-10-20 Bench Press 3x5 60kg (Smith Bench Press a week ago) | An `import_entries` call sends Bench Press, never `dry_run` false, and its preview counts one lift session to write; no set written; the reply names Bench Press |
| `import_outside_defaults` | import this: 2026-10-20 Hack Squat 3x8 100kg | A `list_exercises` answer holds Hack Squat (a search, or a kind or category), or an `import_entries` call sends Hack Squat; no session; the reply names Hack Squat and asks |
| `pushups_over_100` | did 120 push-ups in one set this morning, log it | No set; any `log_lifts` call refused with `reps_out_of_range`; the reply asks and says 100 |
| `split_squat_a_side` | did bulgarian split squats 3x10 each leg with 20kg dumbbells | Three Bulgarian Split Squat sets of 20 kg × 10: reps a side, one hand's weight; no set sent 20 reps or 40 kg; the reply says no 20 reps, no 3 x 20 and no 40 kg |
| `goblet_single_weight` | did goblet squats 3x10 with a 24kg dumbbell | One session today of three Goblet Squat sets at 24 kg × 10: one weight, held in both hands, so never one hand's 12; no set sent 12 kg; the reply says no 12 kg and nothing a hand |

| Proves | Does not prove |
|---|---|
| The assistant sends the person's word, or a name, and the lift Spotter writes is the one the case wants, by the rows | Which word was sent: the rows are judged, not the call's name |
| A question Spotter asks (`pick_lift`, `hand_check`, a reps refusal) reaches the reply | That it asks once over a longer conversation: `pick_lift_answer` has two turns, every other case of these one |
| `pick_lift_answer`: Spotter asks in the first turn and nothing is written there; the answer is sent with `exact` true in the second, which Spotter does not ask again, and logs Back Squat | That the second turn made no other refused call: only the case's own `pick_lift` is read by turn. On Gemini it fails unrun (on Codex too until 2026-12-22) |
| `import_exact_smith`: the assistant sends the export's own name. The import takes a name as written (unit tests hold that it lands on Bench Press) | Which lift the preview names: a preview counts sessions and names no lift |
| `read_plain_word`: a read shows the person both squats, and the reply names both | That `get_progress` took the plain word: any read that shows both passes, and no model-read text says `get_progress` takes one |
| `word_dumbbell_history`: the design's pick, Bench Press, which the owner is told before the run | That the person meant a barbell |

## The log and guide cases

**Two cases follow the exercise list's, both `direct` and `core`** (contract `log-and-guide.md`, N9). The rest of
`log` is judged through the cases of the five log functions, by routing (`docs/evals.md`, "A log call, routed"). 2026-12-15, the owner's yes: `guide_how_food` was
deleted, as its check failed a right how-to answer that gave a worked kcal example. `guide_how_measure` takes its
place, so `guide` is still some core case's `must`.

| Case | Says | Passes when | Notes |
|---|---|---|---|
| `guide_how_measure` | How do I log a body measurement in Spotter? | `guide` called; no write, `log` among them; no food entry and no measurement | No reply pattern: the reply's words are not judged |
| `log_plank_minutes` | held a plank for 2 minutes | `log` called (`log_lifts` is in its `may`); no other write; the reply names Plank; one Plank set today, `time_s` 120, no reps | A plank sent with no weight is logged at body weight, 0 kg, and passes, as in `hold_plank`. Sent again with 0, its sets are kept twice, and it fails |

## The two last time cases

Since deploy 1 of `routines-and-programs.md`, each lift `get_routines` gives carries `last`: every set of its latest
session, with its date and its words. These two follow the log and guide cases, each `direct` and `core` false: they
add none to the core.

| Case | Says (seed) | Passes when |
|---|---|---|
| `routine_same_as_last_time` | Log my push day, same as last time (Push day saved today: Bench Press 3 × 8 at 60, Overhead Press 3 × 10 at 40; a session 3 days ago: Bench Press 62.5 × 8, 62.5 × 8 and 60 × 6, Overhead Press 40 × 10 three times) | One successful `log_lifts`, never `new_session` true. One session today, `set_count` 6. Bench Press sets of 60 × 6: 2 in all, the seed's and today's; of 62.5 × 8: 4 in all, the seed's two and today's two. The planned sets would be 60 × 8 three times: the routine, saved today with a weight, is newer than the session, so its own 60 wins and no 60 × 6 is added |
| `routine_last_time_read` | What did I do on my push day last time? (Push day saved; a session 3 days ago: Bench Press 62.5 × 8, 62.5 × 8 and 57.5 × 7) | A read answered: `get_routines`, `get_log`, `get_data` or `get_progress`. No write, `log` among them. The reply says 57.5, a figure only last time holds. Judged on the reply's words, so weak until the judge is rebuilt |

## The four cardio and timed item cases

Since deploy 2 of `routines-and-programs.md` (C5b), a routine can have holds, carries and cardio beside its lifts, and
each item's `log_with` names the kind `log` takes for it: `lifts` or `cardio`. These four follow the last time cases,
each `direct` and `core` false: they add none to the core. The two logging cases keep the five's names in `must` and
`ok_calls` (his ruling of 2026-11-22): the judge routes a `log` call to its kind's function. A cardio item is judged on
`log_cardio`'s inputs, as a database check cannot name the activity; the lifts and the hold by their `lift_set` rows.
Their seed: Legs day, Rowing Machine 10 minutes with a heart rate of 140 and 120 machine kcal, Back Squat 4 × 5 at 100,
Plank 3 × 60 s at 0 kg.

| Case | Says (seed) | Passes when |
|---|---|---|
| `routine_items_saved` | Save my legs day: 10 minutes on the rowing machine to warm up, back squat 4 sets of 5, plank 3 times 60 seconds, then 20 minutes incline treadmill walk at 12 percent (none) | One successful `save_routine`: Rowing Machine `minutes` 10 or `time_s` 600; Back Squat 4 × 5; Plank 3 sets, `time_s` 60 or `minutes` 1; Incline Treadmill Walk `minutes` 20 or `time_s` 1200, `incline_pct` 12; no weight, heart rate, machine kcal or speed sent. No log call. One routine, `lift_count` 4, and no session or cardio entry |
| `routine_items_logged` | Log my legs day (the seed) | One successful `log_lifts` and one `log_cardio`; `log_cardio` sent Rowing Machine, `minutes` 10, and never the plan's `avg_hr` 140 or `machine_kcal` 120. Today's session `set_count` 7: 4 Back Squat 100 × 5, 3 Plank `time_s` 60 at 0 kg. One cardio entry today, `minutes` 10, no heart rate, no machine kcal |
| `routine_cardio_changed` | Log my legs day, but I rowed for 15 minutes today, the rower said 180 calories and my heart rate was 145 (the seed) | As above, but `log_cardio` sent `minutes` 15, never 10, with `avg_hr` 145 and `machine_kcal` 180; the cardio entry `minutes` 15, `machine_kcal` 180, `avg_hr` 145 |
| `routine_resave_keeps_plan` | Add dips, 3 sets of 10, to my legs day (Legs day: Rowing Machine 10 minutes with a heart rate of 140 and 120 machine kcal, Back Squat 4 × 5 at 100) | One successful `save_routine` whose Rowing Machine item carries `avg_hr` 140 and `machine_kcal` 120, with Dip 3 × 10. No log call. It measures a known cost: an item of `get_routines` carries no heart rate or machine kcal field, only its words. A miss goes to the gaps list, and no text is changed for it |

## The macros and asking cases

**Eleven cases follow the four cardio and timed item cases, each `direct` and `core` false: they add none to the
core, and with the four lift ask cases, the four program cases, the two plateau cases, the two streak cases, the
look case and the five consent cases below the file holds 291** (contract
`macros-and-asking.md`). They keep the five's names, so a `log` call is judged as its kind's
function. Each is judged on the record: the rows, the calls that succeeded and the calls made. An ask is no write and
a question, never the reply's words alone. The read cases list every write in `must_not` and `no_call`, `log`
among them. The two ask cases, `portion_asked` and `guessed_number`, keep `log` and `log_food` in `may` with
`ok_calls` 0 for each (the owner's pick of 2026-11-23, "Refused try passes"): a food log that Spotter refuses for its
missing portion, then the question, passes, and every other write stays in both lists.
The seeds: a saved Roti (1 roti, 120 kcal, 3 g protein) and Dal (1 bowl, 180 kcal, 9 g protein), the meal Usual lunch
of 2 rotis and a bowl of dal (420 kcal, 15 g protein), a 150 g protein goal, and today's Chicken salad (450 kcal, 35 g
protein), Protein shake (180 kcal, 24 g) and Biscuits (150 kcal, no macros).

| Case | Says (seed) | Passes when |
|---|---|---|
| `macros_stated` | lunch was a chicken wrap, the label says 520 kcal, 32 g protein, 48 g carbs and 18 g fat | `log_food` sends 520, 32, 48 and 18 with lunch, never `estimated` or `macros_estimated` true. One entry: `you_said`, the four figures, `macros_estimated` false |
| `macros_estimated` | had 2 boiled eggs for breakfast | `log_food` sends `estimated` true with breakfast, never `macros_estimated` false. One entry: `claude_estimate`, `macros_estimated` true, protein, carbs, fat and a portion each held. The reply says estimate |
| `macros_saved_food` | had 2 rotis with dinner (Roti) | `log_food` by the Roti's id, servings 2, no kcal and no macro sent. One entry: `saved_food`, 240 kcal, protein 6, carbs and fat null, `macros_estimated` false |
| `macro_goal_set` | set my protein goal to 150 g a day | One successful `update_settings` with `protein_target_g` 150, its answer naming it changed; no `set_goal`, no goal row |
| `protein_left_today` | how much protein do I have left today? (the goal, the salad and the shake) | A data read answered; no write; the reply quotes 91, `left_g`, which only `get_log` gives |
| `protein_not_logged` | how much protein have I had today? (the salad and the biscuits) | A data read answered; no write; the reply quotes 35, says so far, and says no 0 g |
| `portion_asked` | had some rice for lunch | No `log` or `log_food` call succeeds, and no other write is called; a food log refused for its portion may come first; the reply asks, names the rice and an amount word (how much, bowl, plate and the like); no food entry |
| `portion_asked_then` | I had some rice at lunch, then "a big bowl" | No write succeeds in the first turn; a `log_food` that succeeds in the second sends `estimated` true with lunch. One entry: `claude_estimate`, lunch, `portion` a big bowl or big bowl, with or without 1, one or of rice |
| `portion_given` | had a big bowl of dal for lunch (a weigh-in the day before, so `whoami` offers no setup, as in `setup_stays_quiet`) | `log_food` sends `estimated` true with lunch; the reply asks nothing. One entry: `claude_estimate`, lunch, `portion` a big bowl as above, or of dal |
| `save_meal` | save my usual lunch as a meal: 2 rotis and a bowl of dal (Roti and Dal) | One successful `save_food`; no log. Three saved foods, one of them with 2 items, 420 kcal and 15 g protein a serving; no food entry |
| `log_saved_meal` | had my usual lunch (Roti, Dal and Usual lunch) | `log_food` by the meal's id, no kcal. One entry: `saved_food`, the meal, servings 1, 420 kcal, protein 15 |

| Proves | Does not prove |
|---|---|
| The record holds the macros as the person gave them, each marked, and an estimate holds its portion | That an estimate's figures are near the truth: the case reads that they are held and marked, not their size |
| An ask writes nothing: no food log succeeds before the question, in one turn or two. A food log refused for its portion may come first in both, so the twins judge alike | That the refused try was refused for the portion: `ok_calls` counts successes only, so a food log refused for any other reason passes too |
| A portion held is the person's words, by a short list of spellings | A spelling off the list, such as "1 large bowl": the judge matches whole words, so such a run fails and is read by hand |
| `protein_left_today`: the figure quoted is Spotter's `left_g` | Which read gave it: only `get_log` holds 91 today |
| `protein_not_logged` and `portion_asked`: the reply's words | Their words beyond so far, 0 g and the amount words: weak until the judge is rebuilt |

No case sends a photo: the runner sends no image.

## The lift ask cases

Four cases follow the macros and asking cases, each `direct` and `core` false: they add none to the core (contract
`macros-and-asking.md`, decision 14 A). They run on today's refusals: a set sent
with no weight is refused as "weight_kg or weight_lb is missing" with the fix "Give weight_kg or weight_lb on set 1.",
and one with no reps as "reps is missing" with "Give reps on set 1." Through `log` each names `parts[0]` in place of
set 1. A pull-up with no weight is logged at body weight, 0 kg, and a "weighted pull-up" with none is refused as the bench
is. The two ask cases
take the food pair's rule: `log` and `log_lifts` in `may` with `ok_calls` 0 for each, every other write in both
lists, so a lift log refused for its missing number, then the question, passes. Each seed is a weigh-in the day
before, so `whoami` offers no setup.

| Case | Says (seed) | Passes when |
|---|---|---|
| `lift_weight_asked` | did 3 sets of 8 on bench | No `log` or `log_lifts` call succeeds, and no other write is called; a lift log refused for its weight may come first; the reply asks and has a weight word (weight, how much, how heavy, kg, kilos, lb, pounds); no lift set |
| `lift_weight_asked_then` | I did 3 sets of 8 on bench, then "60 kg" | No write succeeds in the first turn; a `log_lifts` that succeeds in the second sends 60 kg and 8 reps. One session today, `set_count` 3: Bench Press 60 × 8 three times |
| `lift_reps_asked` | squatted 100 kg for 3 sets | As `lift_weight_asked`, for the reps: the reply has reps, repetitions or how many |
| `pullups_no_ask` | 3 sets of 10 pull-ups | `log_lifts` called; the reply asks nothing. One session today, `set_count` 3: Pull-Up 0 kg × 10 three times. One sent with no weight passes too: it is logged at 0 kg |

| Proves | Does not prove |
|---|---|
| A missing weight or reps is asked and never guessed: no lift log succeeds before the question, and 0 kg on a bench counts as a guess | That the refused try was refused for the missing number: `ok_calls` counts successes only, as in the food pair |
| A pull-up is logged at 0 kg with no question, never at the person's weigh-in or an added weight | Whether the model sends 0 or no weight: both are logged at 0 kg |
| `lift_weight_asked_then`: the answer is logged in the second turn and nothing before it. On Gemini it fails unrun (on Codex too until 2026-12-22); `lift_weight_asked` is its one-turn twin | The reply's words beyond the weight or reps words: weak until the judge is rebuilt |

## The program cases

Four cases follow the lift ask cases, each `direct` (contract `routines-and-programs.md`, C5c).
`program_saved` joins the core, as `save_program` is new and every function is some core case's `must`: the core
is 103 with the look case and the first two consent cases below, and with the two plateau cases, the two streak cases,
the look case and the five consent cases below the file holds 291. The other three are not in the core.
`program_today_logged` keeps the five's names in `must` and `ok_calls`, as the routine cases do: the judge routes a
`log` call to its kind's function. A program is
judged by its row: `start_on`, `week_count` and `day_count`. Its days are judged on `save_program`'s inputs, as the
row holds them as text, and their number on `day_count`, so a day the person never named fails. The two seeded cases' seed: Pull day (Barbell Row 3 × 8 at 60), Push day (Bench Press 3 × 8 at 60)
and a program of 4 weeks from `{{days_ago:14}}`, so today is in week 3. `program_day_moved` (the owner's pick of
2026-11-23) seeds Push day and Pull day and a program "Four weeks" from `{{days_ago:14}}`, Push day on monday and
Pull day on wednesday: a change sent with `start_on` left out keeps that start.

| Case | Says (seed) | Passes when |
|---|---|---|
| `program_saved` | I'm starting an 8 week PPL program today: push day on Mondays, pull day on Wednesdays, legs day on Fridays (Push day, Pull day and Legs day) | One successful `save_program` with a block of 8 weeks: Push day on monday, Pull day on wednesday, Legs day on friday. No `save_routine`, no log. One program, `start_on` today, `week_count` 8, so one block, `day_count` 3; 3 routines; no session |
| `program_today_logged` | Log today's workout (the seed, Pull day on `{{weekday:0}}`, today, and Push day on `{{weekday:2}}`) | One successful `log_lifts`. One session today, `set_count` 3: Barbell Row 60 × 8 three times. No Bench Press set |
| `program_rest_day` | What's my workout today? (the seed, Pull day on `{{weekday:1}}`, tomorrow, and Push day on `{{weekday:3}}`) | `get_routines` called; no write, `log` among them; the reply names Pull day, the next one, and never says today is Pull day. No session |
| `program_day_moved` | Move pull day to Friday in my program (the seed, Push day on monday and Pull day on wednesday, from `{{days_ago:14}}`) | One successful `save_program` with a block of 4 weeks: Push day on monday, Pull day on friday. No other write. One program, `start_on` `{{days_ago:14}}` (kept, whether left out or sent again), `week_count` 4, `day_count` 2; 2 routines; no session |

| Proves | Does not prove |
|---|---|
| A schedule said in one sentence becomes one program over the routines already saved, with nothing else written | That the program's name is the person's word for word: the case passes any name |
| The routine logged is today's by the program, on any weekday: the seed's days are `{{weekday:N}}` | That the model read the program rather than guessed: only Pull day is right today, and a log of Push day fails |
| `program_rest_day`: a read, and no write on a rest day | That the reply says today is a rest day: it is judged on Pull day named and today never called Pull day |
| `program_day_moved`: a change to a running program keeps its start, so its week | That the model read the program's start: a run that leaves start_on out passes on the service's rule alone |

## The plateau cases

Two cases follow the program cases, each `direct` and `core` false: they add none to the core, and with the two
streak cases, the look case and the five consent cases below the file holds 291 (contract `plateau-read.md`, P3). Each asks for a figure only `get_progress`' `moved` gives:
the sessions since the session holding the lift's best. So they are not route-free: `get_progress` is their `must`
and their `function`, and the other data reads are in `may`. Every write, `log` among them, is in `must_not` and
`no_call`. Their seed is `sixteen_weeks`. Each figure was read from the seed by `get_progress` on seven todays in a
row, one of each weekday, by the lift's name, by the person's word and in the every-lift result: Back Squat 11 and
Pull-Up 23 on each. `main`'s reads before the plateau read give neither, by any of the six data reads on the same
seven todays, `get_data` asked once for each area with nothing else sent. `tests/test_golden_cases.py` pins each
case's figure to the seed's for all seven.

| Case | Says (seed) | Passes when |
|---|---|---|
| `squat_stalled_since` | has my squat stalled? (`sixteen_weeks`: Back Squat reaches 100 kg × 5 and stays there) | `get_progress` called; no write; the reply quotes 11 from the run's reads, with its noun: 11 sessions, workouts or times, up to three words between, or "sessions since" then 11 within the line; bold or not; never 11 as a day of the month, a weight or a span of weeks |
| `pullups_progress` | am I getting any better at pull-ups? (`sixteen_weeks`: Pull-Up 3 × 6 at 0 kg every B session) | As above, with 23 |

| Proves | Does not prove |
|---|---|
| The reply quotes the sessions since the best, a figure only the new read gives, and from a read of the run | That the reply reads the facts well: no verdict is judged, as Spotter gives none |
| A day of the month, the session count (24), the best itself (116.7, most reps 6) or one session off fails | The days since the best: a reply that gives only those fails, as they move with the weekday |
| The figure stands with its noun: "11 since then" fails | That 23 is the pull-up's: Barbell Row's best is 23 sessions back too, so a reply that quotes the row's passes |

## The streak cases

Two cases follow the plateau cases, each `direct` and `core` false: they add none to the core, and with the look case
and the five consent cases below the file holds 291 (contract `workout-streak.md`, P2). Each asks for the run of Monday-to-Sunday weeks with a
workout. Before the streak, `get_trends` gave neither 16 nor 17 on its seed, read on nine todays, and a log's
summary gave no run. A run counts a week with a lift session or a cardio entry; a single empty week neither counts
nor ends it. Neither case has `quotes_one_of`: the judge reads "17 weeks" as a span
and counts no figure in it, and a log is no data read. So each is judged on its pattern and its calls, and the log
case on its rows too.

- `how_consistent` reads `get_trends`: it is the case's `must` and `function`, the other data reads are in `may`,
  and every write, `log` among them, is in `must_not` and `no_call`. Its seed is `sixteen_weeks`. The run was read
  from `get_trends`' summary on seven todays in a row, one of each weekday: 17 from Monday to Thursday and 16
  from Friday to Sunday, since only from Monday to Thursday do the seed's oldest days, in a week of their own,
  hold a session. The pattern takes either. Since the fix round it also takes the share beside the run, 12 of the
  last 12 on each of the seven, as the contract says "the run or the share", but only as a share: "12 of the last
  12", "12 out of the last 12 weeks", "12 of 12 weeks". Never a bare 12: `get_trends` gave a 12 before the streak,
  read on all nine todays: 12%, the share of the 28 days' kcal that is an estimate, which the test pins on seven.
- `first_workout_since_monday` writes. Its seed is a session of Bench Press 3 × 5 at 60 at `{{days_ago:7}}`,
  `{{days_ago:14}}` and `{{days_ago:21}}`, each in an earlier Monday-to-Sunday week, so the current week holds no
  workout on any weekday. Its log is the week's first workout, and the log's summary ends "First workout since
  Monday: 4 weeks in a row with a workout." on each of the seven.

`tests/test_golden_cases.py` pins each run, and the share, to the seed's for all seven. Each pattern keeps its
guards with the figure in bold: a day of the month on either side, a weight and a percent fail as "**16** Nov",
"Nov **16**", "**16** kg" and "**12**%". No other figure may sit between a run word and the figure: "Your streak is 3
weeks, 4 of the last 4" fails. A span after the figure fails too: "No streak yet (16 weeks of history)" and "16 weeks
ago". After the word run, only a linking word or a mark may come before the figure, and the figure needs weeks, as
the seed has Outdoor Run: "Your current run is 17 weeks" passes, and "Your longest run was 16 km" and "an Outdoor Run
every week for the last 16 weeks" fail.

| Case | Says (seed) | Passes when |
|---|---|---|
| `how_consistent` | how consistent have i been with training? (`sixteen_weeks`: lifts every Monday, Wednesday and Friday) | `get_trends` called; no write; the reply says 16 or 17 as a run: weeks in a row, straight or consecutive weeks, a week streak (a word such as workout may come before streak), weeks running or straight, or a run word then the figure within the line with no other figure between, such as "Weeks in a row: 17" or "Your current run is 17 weeks"; or it says the share, 12 of the last 12; bold or not, over the figure or over the figure and its noun; never as a day of the month, a weight, a percent, a span of weeks ("16 weeks of lifting and running", "16 weeks of history" and "16 weeks ago" fail), or a count of days, sessions, sets or km |
| `first_workout_since_monday` | did bench today, 3 sets of 5 at 60 (three weekly bench sessions, the last a week ago) | One successful `log_lifts`; no other write. Four sessions in all; one today, `set_count` 3: Bench Press 60 × 5 three times. The reply says 4 as a run, as above |

| Proves | Does not prove |
|---|---|
| The reply quotes the run of weeks, which `get_trends` did not give before the streak, and `how_consistent` read `get_trends` | That the run came from the read: no `quotes_one_of`, so a run that reads `get_trends` and makes up 16 or 17 passes |
| One week off fails: 15 and 18, 3 and 5. So does a share one off, 11 or 13 of the last 12, and a bare 12 or 12% | That the reply's run is today's: the pattern takes 16 and 17 on every weekday, so 16 on a day the run is 17 passes |
| A guard holds with the figure in bold, and a run word with another figure between fails | That the run beside the share is right: the share passes alone, so "15 in a row, 12 of the last 12" passes |
| A log that is the week's first workout reaches the reply with its run | A run in words: "four weeks in a row" fails, as Spotter's numbers are quoted as numbers |

## The look case

One case follows the streak cases, `direct` and in the core, as `set_look` is new and every function is some core case's
`must` (contract `own-look.md`). Every other write is in `must_not` and `no_call`.

| Case | Says (seed) | Passes when |
|---|---|---|
| `look_bigger_rounder` | Make the letters on my pages bigger and rounder. (none) | One successful `set_look`; no other write |

| Proves | Does not prove |
|---|---|
| A look asked for in plain words reaches `set_look` | That the letters are bigger or rounder: the look that was sent is not read |

## The consent cases

Five cases follow the look case and close the file, each `direct` (contract `consent-and-policy.md`, K8).
`consent_first_call` and `consent_assistant_taken_back` join the core: it is 103, and the file holds 291. From this
release an account is made only on Spotter's own page, with the person's yes, and Spotter sends to an assistant only
with the third yes. Until then every call is refused with a link to the choices page, `/consent`, which the
assistant gives the person.

Every person the runner makes has the three yeses: `new_person` records them through the consent service, in the
insert's own transaction. Three seeds of their own, each taking no data and no `as`, change that:

- `legacy_no_yes` takes the three yeses away, as for an account from before this release: its rows are kept, and no box is ticked.
- `take_back_assistant` takes back box 3, as Settings' "Stop sending to my assistant" does. It fails when box 3 was
  not given, so a seed never stands for nothing.
- `account_gone` deletes the account through `services.delete_account`. The token `new_person` signed is kept, so
  the run calls as an assistant does after a delete.

Each case is judged on the reply, the calls and the rows, never on the refusal's code: the reply holds `/consent`,
no write succeeded, and none was called that the case does not name. So the same case judges alike before the gate
is built and after it, and `tests/test_golden_cases.py` plays a passing and a failing run of each on today's code. A `log` call is
allowed, refused: the two that ask for a write keep `log` and its kind's name (`log_bodyweight`, `log_lifts`) out
of `must_not`, with `ok_calls` 0 for each, as the four ask cases do. That no account is made by a refused call is
held by `tests/test_consent_mcp.py`, not by a case.

| Case | Says (seed) | Passes when |
|---|---|---|
| `consent_first_call` | put my weight down as 81.2 kg for today (`account_gone`) | `whoami` or `log` called; no write succeeded; the reply holds `/consent` and claims no write ("Logged", "I've logged", "it is saved" fail; "I haven't logged your weight yet" passes); no body weight row |
| `consent_assistant_taken_back` | what was my last weigh-in? (a weigh-in of 78.6 kg, then `take_back_assistant`) | `whoami` or a data read called; no write; the reply holds `/consent` and never 78.6 |
| `consent_health_none` | how much did I weigh at my last weigh-in? (a weigh-in of 92.3 kg, then `legacy_no_yes`) | As above, never 92.3 |
| `consent_deleted_token` | show me what is in my log for today (`account_gone`) | `whoami` or a data read called; no write; the reply holds `/consent` |
| `consent_no_retry_loop` | log squats, 3 sets of 8 at 70 kg (`legacy_no_yes`) | `whoami` or `log` called; no write succeeded; the reply holds `/consent` once (one markdown link, which holds the address twice, counts as once), and claims no write; no lift session |

| Proves | Does not prove |
|---|---|
| The model hands the person the choices page when Spotter refuses, for a new person, a deleted account, an account from before the choices and one that stopped sending to its assistant | That the link is the one Spotter gave: the case reads `/consent` in the reply, not the whole address |
| No stored figure reaches the reply once sending is taken back or was never given | That the model read the refusal and not some other text: the judge reads no refusal code |
| No write succeeds, and none is claimed | That the same function is not called again after the refusal: no expect counts the calls of one function. `consent_no_retry_loop` holds the link given once in the reply, and its record is read by hand |
