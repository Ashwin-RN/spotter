# The library: the rules behind Spotter's answers and pictures

These files say how to answer a person's question about their fitness record, in words and in pictures.

- **Answering a person?** Start in `playbooks/`. A playbook is one page of steps, and it names the few rows it needs from here.
- **Building a chart, a card or a page?** Start here, with the table below.

On 26 December 2026 no assistant can open these files through Spotter. They are read by the people and agents who build it.

## Which file for which job

| Your job | Read | You do not need |
|---|---|---|
| Answer a question about the record | `playbooks/picture.md`. For two things in one answer, `playbooks/together.md` after it. Then `today.md` | The rest of this folder, except the rows a playbook names |
| Set a goal with a person, or say how one is going | `playbooks/goal.md`, then `today.md` | The rest of this folder, except the rows it names in `goals.md` |
| Fix something that Spotter can not do yet | `today.md`, then the page that holds the rule | |
| Build a page or card that follows a goal, or shows several years | `goals.md`, then `pictures.md` | `questions.md` |
| Build or change any other picture | `pictures.md`, and the row of `data.md` for the thing drawn | `evidence.md`, unless you doubt a rule |
| Build a figure made from two things | `mixes.md`, and both rows of `data.md` | `questions.md` |
| Let Spotter keep a new kind of data | `data.md`, then each table of `mixes.md` it would join | `evidence.md` |
| Decide which group a new question belongs to | `questions.md` | The rest |
| Change a rule or a number in a rule | `evidence.md`, then every file that quotes that source | |

## Words used in these files

| Word | Meaning |
|---|---|
| Record | Everything one person has logged in Spotter |
| Kind | One of the 16 groups a question can belong to, listed in `questions.md` |
| Form | One of the 18 ways to show an answer, listed in `pictures.md`. Two of them, sentence and list, draw nothing |
| Logged day | A day with at least one entry for the thing in question |
| Unknown day | A day with no entry. It may not have happened, or nobody wrote it down. Spotter can not tell which |
| Side | One of two groups of days being compared, such as days after a short night and days after a longer one |
| Middle | The middle value when all values are put in order. One very odd day does not move it, as it would move an average |
| Small change | A change so small that it is normal wobble. Say "about the same". `data.md` gives the size for each thing |
| Shortest time | The least time, and the fewest entries, before Spotter may say that a thing has changed. `data.md` gives it for each thing |
| Estimated max | The heaviest weight a person could lift once, worked out from a set of several reps |
| Break | A long stretch with no entry: more than 21 days, or more than 3 times the person's usual gap, whichever is longer P |
| Goal | Something the person wants to reach or keep, such as bench 100 kg by June |
| Target | A number for each day or week, such as 140 g of protein a day |
| Detail | What a person said of a set, a workout, a cardio entry or a climb beside its numbers, such as 2 reps left |
| Label | A detail in the person's own word, such as the name of their shoes |
| Event | Something that happened, with a first day and perhaps a last day, such as an illness or a trip |
| Test | The same exercise or measurement, done the same way every few months, to see a slow change |
| Main measure | For a goal: the one number that says it is reached |
| Action | For a goal: something the person does to get there, such as 3 workouts a week |
| Guard | For a goal: something that must not get worse on the way, such as strength while losing weight. Its limit is the point where it counts as worse |

## Marks beside a rule

| Mark | Meaning |
|---|---|
| [12] | The rule rests on source 12 in `evidence.md` |
| [S] | Spotter's own choice. No study proves it |
| P | A number that nobody has approved yet. Treat it as a suggestion |

## Keeping the files true

- Each rule stands in one file. Other files point to it.
- Always quote the figure that Spotter's code gives. Never work one out yourself, even when a rule here would work it out in another way. There is one exception: the limit of a guard that Spotter can not keep as a goal (`goals.md`), and then you say how you got it. `today.md` lists the differences that are known. If you find a new one, report it: either the rule or the code is out of date, and a person decides which.
- A page in `playbooks/` stays under 80 lines, and a page in this folder under 200.
- `playbooks/plateau.md` is older and not part of this set. It is the guide that assistants can open today for a lift that has stopped going up. Until the two are joined, it wins for that question.
