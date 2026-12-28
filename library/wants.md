# What a person wants: 3 questions, and what the answers change

A new person is asked 3 questions, once. This file holds the questions, what each answer changes, the order of a review and the first goal to offer. None of the 3 asks what they work towards: they say that in their own words, and it is kept as goals and aims. The wording comes from `app/wants.py`. A test checks that the tables here match that file. Make changes in that file first.

## Rules over all

- What the person asks for beats every answer. The answers decide only what Spotter adds, what comes first and how much is said.
- A warning, and "this is not known", stays with the thing it is about, whatever the answers.
- An answer changes no calculation and no entry.
- Answered, skipped and not asked are three states. A question the person skipped is never asked again. A person changes an answer on Settings, or by saying so.

## The questions, and what each answer changes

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
| Tell me straight | `straight` | Said plainly: a goal in its place, a target after your goals. |
| Push me | `push` | Said plainly, with what is left to do. Never about food or body weight. |

A skip means: the same as `briefly`.

## The order of a review, and the first goal

A review answers "How am I doing?". It says, in this order:

1. What they work towards, up to 3 of them: open goals, goals to stay inside of, and aims. The person's own order comes first. Those with no place in it follow: goals by the nearest end, then aims, the newest first. The others are counted.
2. The parts below that their goals and aims are about, in that order.
3. The other parts, by how many entries they had in the last 28 days, the most first. With no goal and no aim a review starts here.

- Each goal is given with where it stands. With nothing logged for it, nobody can tell yet, and the review says what to log.
- Each aim is given in the person's own words, in quotes, with the number of days it was logged and the last of them. Never a score.
- One that is behind stays in its place. The answer to `missed` says how it comes up: its name alone, its name with where it stands in the one sentence at the end, where it stands, or that with what is left to do.
- A figure they never want to hear is left out of the whole review, and so is a goal about it.
- The answers for a week, a month or any other days start the same way, and a page draws the parts in the same order.

| Part | What it says |
|---|---|
| `body` | The latest weigh-in, the line of the weigh-ins and the change a week |
| `food` | Calories a day over 7 and 28 days |
| `sessions` | Lift sessions in the last 7 days |
| `cardio` | Cardio minutes in the last 7 days |
| `weeks` | The weeks in a row with a workout |
| `maintenance` | The estimate of maintenance calories, or what it still needs |
| `lifts` | The main lifts, 3 at most |
| `muscles` | Sets by muscle in the last 28 days |

A review is not the whole record. Its last sentence names the parts that the answers leave out, and what else was logged in the last 28 days that no part speaks of, such as sleep, waist, energy, climbs or events: at most 6 of these, then the number of others.

Offer the first goal once, after the questions are settled and while no goal is open. Set it only on the person's yes, with their own number. An amount a day or a week, such as workouts a week, is a target and not a goal: `goals.md` says which is which.
