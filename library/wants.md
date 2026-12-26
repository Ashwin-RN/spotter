# What a person wants: 4 questions, and what the answers change

A new person is asked 4 questions, once. This file holds the questions, what each answer changes, the order of a review and the first goal to offer. The words are those of `app/wants.py`, and a test holds the tables here equal to it: change them there first.

## Rules over all

- What the person asks for beats every answer. The answers decide only what Spotter adds, what comes first and how much is said.
- A warning, and "this is not known", stays with the thing it is about, whatever the answers.
- An answer changes no calculation and no entry.
- Answered, skipped and not asked are three states. A skip is never asked again. A person changes an answer on Settings, or by saying so.

## The questions, and what each answer changes

### `focus`: What matters most to you right now?

What comes first when you ask how you are doing, and the first goal your AI offers.

| Answer | Kept as | What Spotter then does |
|---|---|---|
| Lift heavier | `lift_heavier` | Starts with your main lifts. |
| Put on muscle | `put_on_muscle` | Starts with your sets for each muscle, then food. |
| Lose weight | `lose_weight` | Starts with your body weight, then food. |
| Get fitter, or train for a race or a sport | `get_fitter` | Starts with your cardio, then lifting. |
| Stay consistent | `stay_consistent` | Starts with your weeks in a row. |

A skip means: nothing is put in another order.

### `next_step`: Should your AI suggest what to do next in training?

Whether a next step comes with an answer. You can always ask for one.

| Answer | Kept as | What Spotter then does |
|---|---|---|
| No, only my numbers | `no` | Adds no next step. |
| Only from my program or my coach | `program` | Goes by the program you saved, and nothing else. |
| Yes, when I ask about a lift or about today | `when_asked` | The answer brings the next step with it. |
| Yes, without waiting | `always` | Also after each workout you log. |

A skip means: the same as `no`.

### `detail`: How detailed should answers be?

How much Spotter hands your AI when you ask how you are doing.

| Answer | Kept as | What Spotter then does |
|---|---|---|
| Only the takeaway | `takeaway` | The few sentences that answer you. |
| Takeaway and key numbers | `key_numbers` | Those, and the figures behind them. |
| Full detail | `full` | Also how each number was worked out. |

A skip means: the same as `full`.

### `missed`: If you miss a target, how should it come up?

Where a missed target stands when you ask how you are doing.

| Answer | Kept as | What Spotter then does |
|---|---|---|
| Only when I ask | `when_asked` | It is left out until you ask about it. |
| Briefly, at the end | `briefly` | One sentence, last. |
| Tell me straight | `straight` | It comes first, said plainly. |
| Push me | `push` | It comes first, with what is left to do. Never about food or body weight. |

A skip means: the same as `briefly`.

## The order of a review, and the first goal

A review answers "How am I doing?". It holds the parts its row names, in that order, and no other. The person's goals stand beside the part they are about.

| `focus` | A review starts with | Then | The first goal to offer |
|---|---|---|---|
| not answered | `body`, `food` | `sessions`, `cardio`, `weeks`, `maintenance`, `lifts` | a goal with a date, such as a body weight or a lift |
| `lift_heavier` | `lifts` | `sessions`, `weeks`, `body`, `food`, `maintenance`, `cardio` | a lift, to a weight they name, by a date |
| `put_on_muscle` | `muscles`, `food` | `lifts`, `body`, `sessions`, `weeks`, `maintenance`, `cardio` | a tape measurement, or a body weight going up, by a date |
| `lose_weight` | `body`, `food` | `maintenance`, `sessions`, `cardio`, `weeks`, `lifts` | a body weight by a date, then a lift that must not get worse |
| `get_fitter` | `cardio`, `sessions` | `lifts`, `weeks`, `body`, `food`, `maintenance` | a time over a distance, a distance in one go, or cardio minutes a week |
| `stay_consistent` | `weeks` | `sessions`, `cardio`, `lifts`, `body`, `food`, `maintenance` | workouts a week |

| Part | What it says |
|---|---|
| `body` | Body weight now, the smoothed line and the change a week |
| `food` | Calories a day over 7 and 28 days |
| `sessions` | Lift sessions in the last 7 days |
| `cardio` | Cardio minutes in the last 7 days |
| `weeks` | The weeks in a row with a workout |
| `maintenance` | The estimate of maintenance calories, or what it still needs |
| `lifts` | The main lifts, 3 at most |
| `muscles` | Sets by muscle in the last 28 days |

A review is not the whole record. Its last sentence names the parts that the answers leave out, and what else was logged in the last 28 days that no part speaks of, such as sleep, waist, energy, climbs or events: at most 6 of these, then the number of others.

Offer the first goal once, after the questions are settled and while no goal is open. Set it only on the person's yes, with their own number. An amount a day or a week, such as workouts a week, is a target and not a goal: `goals.md` says which is which.
