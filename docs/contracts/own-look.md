# The own look contract

**Goal: a person says how the 2 chat cards and the 4 signed-in pages look, in a few choices, once, and it holds in every chat app and on the site. The figures stay Spotter's.**

Written 29 December 2026 against `main` at `c96b333`. The owner's yes to the scope: 29 December 2026.

## The choices

| Choice | Kept as | Standard | Where |
|---|---|---|---|
| `colour` | `look_colour`, `#rrggbb` | gold on blue, an area its own colour on the pages | both cards, 4 pages |
| `hide` | `look_hide`, some of calories, protein, carbs, fat | none | the card after a meal, the 3 rows on Today |
| `lead` | `look_lead`, one of the same 4 | calories | the same |
| `chart` | `look_chart`, bar | dial | the card after a meal, Today |
| `size` | `look_size`, short | full | the card after a log |
| `cards` | `look_cards`, questions or never | always | both cards |

They are rows of `person_want`, so there is no migration. A choice put back to standard keeps its row with no answer. `app/look.py` is the one table of them, and pure. `app/services/looks.py` reads and keeps them.

## Decisions

1. **The look never changes a figure.** It says which figures are drawn, in what order and how, and works out no number.
2. **Standard is today's card, to the byte.** A person with no choice is sent what they were sent before.
3. **1 colour makes them all.** What was just logged takes the colour, at 6 to 1 or more on the card's ground. What came before is the same hue, 2.9 times darker, as blue is to gold, and never lighter than that blue is. A colour too dark is made just light enough, and the answer says so. The goal's mark, the words and the red stay.
4. **Over a goal is told by stripes,** in every look, the standard one too, on a dial and on a bar. Only a goal to stay under has an over (`targets.OF`): the drawing follows the kind of goal, on the cards and on the pages.
5. **Leaving out is of the drawing.** A figure left out is not on the card after a meal, nor on the line of a correction, nor are the calories of a run. The words of an entry stay: a food named Protein Bar keeps its name. The assistant can still say the figure. A limit note is what stops the words, and it wins over any look: a figure that a limit holds back is not drawn, whatever leads.
6. **At least 1 of the 4 stays.** Leaving out all is refused. Naming a figure to lead brings it back.
7. **What leads is the large figure and the first dial.** Protein, carbs or fat that leads says "Estimated" when its grams were guessed, and "Protein not logged for 1 food" when a food has none. One that is not tracked (no goal, and no grams of the person's own) can not lead: the next one does, and the answer says why.
8. **Short has no graph**: what was logged, a new best, what is left of what leads. The sets of several lifts stay.
9. **"Draw nothing" is a word of its own** (`nothing`), in place of the figures. Every answer of a function with a card carries it while the person's cards are off for that function: a refusal, a repeat, an answer over the limit and a crash too. An answer to somebody whose account is not known, or is closed, does not.
10. **An example before the yes.** Asked with no `keep`, nothing is kept, and the card is an example meal and an example lift in that look, each drawn as if alone. The meal goes through the same code as a real one. Asking for `standard`, or only for `cards`, needs no example first, so it is kept at once unless `keep` is false. A call that changes only `cards` draws nothing.
11. **Each call changes only what it names**, and the answer says every choice as it stands. `hide` adds to what is left out already and `show` brings back, so "drop the carbs too" is right in a new chat, where nobody knows what was left out before.
12. **1 script before both cards' own** (`app/cards/look.js`) takes the colours and "draw nothing", so neither card knows of a look but for the bar, which the logging card draws.

## The packages

| # | What | When |
|---|---|---|
| 1 | `app/look.py`, `app/services/looks.py`, both cards, `nothing`, stripes on the card | now |
| 2 | `set_look` on the list of functions, its words and page, the card taken off the list of a person who has none | on top of the fixes' branch |
| 3 | The export and the health check read the answers of the set-up by name, not every row | on top of the fixes' branch |
| 4 | The pages: colour, stripes, protein over its goal, the 3 rows, bar. Settings: the choices, and the way back | after the pages' other changes |
| 5 | The cues | with 4 |
| 6 | A second font | last, and the first to be left out |

## Tests

New: `tests/test_look.py` (the choices and the colours), `tests/test_looks.py` (kept, read, on the cards, through the endpoint), `tests/browser/test_look.py` (drawn). No old test changes for package 1.

## Done when

A person with no choice gets the bytes they got before. Each choice is seen on both cards at 320, 375 and 700 px. The first picture of a logging card with a look comes in under 200 ms on a processor slowed 4 times.

## Built since

**29 December 2026, packages 2 and 3.** `set_look` is on the list of functions, with its page in `guide`. Its card is the example of decision 10.

- The list an app reads at the start has no card on a function whose sort of card the person wants none of. `set_look` keeps its own. When the look cannot be read, the list goes out as it is.
- `your_answers.csv` has a row a choice, such as "Look of the cards: colour".
- A look is no health data: a person who holds nothing else is not told that Spotter holds any. Taking back the yes to health data still erases the look with the other answers.
- No read shows a look, so a call whose answer was lost is told to send it again.

**29 December 2026, package 4.** The 4 pages and Settings.

- On a page nothing is "just logged". So every area takes the person's colour, and what is picked and a new best are the same hue, 1.7 times as far from the ground. The card's darker shade (decision 3) can not be read on a panel. A colour with no room over it is drawn a little darker. `look.sheet` makes the names, and `/settings/look/<colour>.css` gives them, after the pages' own sheet. The address says a colour and not whose it is.
- `hide` and `lead` rule the rows under the day's food. The calories stay on Today, also when a card leaves them out.
- `chart` as a bar puts the calories among those rows, and draws no dial.
- What is past a goal to stay under is striped on the dial and the bars, over a picked meal too. Past a goal to reach, the bar runs on. `targets.OF` says which. This holds for the 2 targets of a week too.
- Settings has Your look, a row a choice, each through `set_look`, and one button back while a choice is not the standard one.
- Package 5, the cues, is not built.
- The choice between a dial and a bar was first called `day`. It is `chart`, since `day` is a date in every other function.

**30 December 2026, the bar is the standard and the dial is the choice.** `chart` is kept as `dial`, and has no answer for a bar. The table above and decisions 2 and 7 say the old way round. The dial is for the calories alone, where they have a target, on the card after a meal and on Today. Past a limit it is cut into stripes in the colour each part has, with no red. It has no needle.

**30 December 2026, anything a person follows.** What stands first and what is left out were 1 of 4: calories, protein, carbs and fat. They take anything the person follows now, by its id.

- `places.follows` gives the list, food first, then what adds up over a day and has a target: water and steps. It is handed to the look, and no other list of them is left. Settings has a box and a choice for each.
- Each thing left out is a row of its own, `look_hide:` and its id, so no number of them is too many. The row goes when the thing is shown again. No migration.
- A thing they stopped following is passed over, and its row stays for when they follow it again.
