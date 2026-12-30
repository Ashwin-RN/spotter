# The 18 ways to show an answer

This file holds each way an answer can be shown (its "form"), how much data it needs, and how to draw it. Which question gets which form is in `library/steps/picture.md`. Words, and marks such as P, [S] and [17], are explained in `CONTEXT.md`.

## Rules for every picture

1. Choose in this order: the question picks the form, the amount of data says whether it can be drawn, the space sets its size, and colour comes last.
2. Dates keep their true distance. A break of two weeks is drawn two weeks wide [S].
3. A day with nothing logged is unknown. Draw a gap, a short dash or, in a calendar, an empty outline. Never draw a 0 [6, S].
4. One picture has one scale. For two units, draw two charts on the same dates, one above the other [4, S].
5. Bars start at 0. A line chart never zooms in so far that normal wobble fills it: its height covers at least 4 small changes (`data.md`). The words give the change with its unit [9, 10, S].
6. Draw day by day readings, such as body weight, as they are: the line goes through the readings themselves. Show the days behind an average, with dots instead of two average bars [13, 14]. This rule used to ask for faint dots under a trend line, from the same two sources. The owner chose otherwise on 28 December 2026, because a smoothed weight ran behind the scale.
7. Say how much data it rests on: "18 of 28 days logged" [6, S].
8. Call an estimate an estimate, on the picture too [S].
9. A title gives the thing and the dates. It does not give a verdict [11].
10. Use colours for good and bad only when the person's own goal says which way is good [S].
11. Never let colour be the only sign. A goal is a dashed line, an estimate is a hollow mark, a chosen point is a filled mark [15]. A hollow mark can also be a planned day, a day still going on, or the older of two values, so the line under the picture says what it means there.
12. Text has a contrast of at least 4.5 to 1 against its background, and marks at least 3 to 1. The main figure can be read without pointing at anything [15].
13. The answer in words is complete without the picture, because some apps show no pictures [S].
14. The words and the picture use the same figure, worked out once [S]. In practice:
    - Today's value is the same in both, and so are the first and last day.
    - The number of days in the sentence is the number of marks on the picture.
    - "Then" and "now" cover the same length of time.
    - A rate given beside its start and end is worked out from that start and end.

## The forms

The last column says where Spotter draws the form on 26 December 2026. "Page" is the web page a link opens. "Card" is the design for a card inside the chat. Since 28 December 2026 Spotter has two, one after a log and one for an answer, and `docs/card.md` says what each draws today: less than this column does.

| Form | Use it to show | What it looks like | Data it needs | Drawn in |
|---|---|---|---|---|
| sentence | One fact | Words only | 1 entry | page, card |
| list | The entries that match a search | Rows, newest first | 1 entry | page, card |
| line | How a value moved over time | Dates across, value up | 2 entries | page, card |
| bars | An amount for each day or week | Dates across, bars up from 0 | 2 logged days | page, card |
| days | Which days something was done, planned or logged | A calendar grid, one mark a day | 1 week | card |
| clock | Which weekday or hour something happens | A column for each weekday, or a grid of weekday by hour | 5 days in a column to mark its middle, fewer as dots | page, as a row of dots for each weekday or a bar for each hour. Card, weekday only |
| ranking | The parts of a whole, largest first | A row and a bar for each part | 2 parts | page, card |
| body | Which muscles were trained | A front and back figure, shaded | 4 weeks | page, card |
| path | A goal: the plan, what happened, and what may come | A dashed plan line, the real line, and a widening range ahead | A goal, and 4 entries in 6 weeks | page and card, but with no range |
| band | What is normal for the person, and today against it | Dots over a shaded normal range | 20 logged days in 28 | page |
| pair | Then and now, or left and right | For each item, two dots joined by a line | 1 figure for each dot | nowhere yet. Left and right are 2 bars |
| lineup | Two stretches of time laid over each other | Both start at week 1 | 3 weeks in each | page |
| sides | Whether one thing goes with another, when one of them is yes or no | Two rows of dots, one for each side, with the middle marked | 5 days on each side | page, with the average marked and not the middle |
| points | Whether one thing goes with another, when both are amounts | One dot for each day or session, one amount across and the other up | 20 days or sessions with both | nowhere yet |
| strips | Several things on the same dates | Small charts stacked, sharing one row of dates | 2 things | page, card |
| around | What came before and after something that happened | Days counted from the event, with the event in the middle | 7 days before and 7 after, and 5 with a figure on a side for its average | page |
| inside | What happened during one session | Kilometres, minutes, sets or tries across, value up | 3 parts | page, for the sets of one lift |
| board | A whole goal at a glance | The main measure on top, the guard under it, then this week's actions in words | A goal with a guard, and 4 weeks | nowhere yet |

## How to draw each

**sentence.** Give the figure, its unit, its date and what it rests on. A count, a total and a best are always sentences.

**list.** Date, thing, figure. Show 5 rows in a chat and the rest on the page. Show the word that matched the search.

**line.** Draw one solid line, 2 px wide, through the readings themselves. Each reading is a small dot where there is room, and where the dots would run together it is the plain line: the space between the points decides, not the range. Only for a range over 3 months (92 days), draw one point a week, that week's plain average, and say so on the picture: "Average of each week". Print the figure at the first and the last point. When a gap is over 3 times the usual gap, break the line there and say how many days are missing. On a page the line joins the readings from the 2nd on: it is the readings themselves, and claims no trend. On a card it is drawn from the 5th point on, after a log and after a question alike, and with fewer the card says the latest figure in words. A figure that only wobbles goes straight up or straight down by chance 1 time in 3 with 3 points, and 1 in 60 with 5. A point is a mark with at least 1 entry behind it: a week with nothing in it is none. A session result, such as an estimated max, is drawn as joined dots with the best one marked. It is never smoothed.

**bars.** Draw one bar a day for up to 4 weeks, and one bar a week for longer. For food, sleep, steps and water, a week's bar is the average of its logged days. For minutes, kilometres and sets it is the total. The target is a dashed line across. The day or week still going on is hollow. On a page, a bar over the target keeps its colour. On a card in the chat, the part that is over a target to stay under, such as calories, is red. Past any other target it keeps its colour there too.

**days.** A calendar grid of weeks, Monday first. Filled means done. A ring means planned, with nothing logged. A small dot means nothing planned and nothing logged. When the question is whether enough was logged, filled means something was logged and an empty outline means nothing was. Where the person said how much of the day is logged, filled means everything and half means part of it. Do not count streaks and do not show a broken chain [16, S].

**clock.** For weekdays, draw one dot for each day in seven columns. From 5 days in a column, mark the middle with a short line. Use bars only from 10 days in each column. For the time of day, draw a grid of weekday by hour. Print the number of days under each column, or in each cell of the grid, because people judge amounts badly from colour [3]. With fewer than 10 days in a column, compare weekends with weekdays and do not rank the seven days [S].

**ranking.** Sort the rows by size and print the figure at the end of each. Grades, rep ranges and meals keep their natural order. Show 7 rows, then "and 4 more". A target or last period is a small mark on the same row. Do not use pie or radar charts: bars that start on one line are read more exactly than slices or areas [1, 2].

**body.** Draw the front and back of a body in 3 steps of one colour, with sets a week in words beside each part. Use it only for weeks or months, and only when the question is about muscles [S].

**path.** The plan is a dashed line from start to target. What happened is drawn as **line** says: through the entries themselves. What may come is a widening range, never one line to one date: a narrow range for what is likely, inside a wide one for what is possible [12, S]. Both stop at the target, or after twice the length of time they are based on. In words: "between 3 and 24 March, if it goes on like the last 6 weeks".

**band.** For a goal to stay inside a range, shade the goal's own range (`goals.md`). For any other question, shade the person's usual range: their own last 28 days before today, without about the lowest tenth and the highest tenth P. With 28 days it runs from the 3rd lowest to the 3rd highest. Under 20 days there is no range. Today is a filled dot. Say what was, never a chance: "between 52 and 58 on 24 of your last 28 days". Days close together are alike, so a day outside the range is common. State it without alarm. State three in a row too, and never call it a sign of anything. Use the person's own range and no other: people differ by up to 70 beats in resting heart rate [81].

**pair.** One row for each item, with two dots on one scale joined by a line. The older dot is hollow. Print the difference at the end and sort by it. For left and right, also compare each side with its own past: the two sides can match because both have got worse [31, S].

**lineup.** Both stretches start at week 1. The current one is a solid line, the older one is thin and grey. Three at most. Give the dates of each. When both lead up to a race or a competition, line them up on the last day instead of the first. What may be compared is in `mixes.md`, "Two or three stretches side by side".

**sides.** Two rows of dots on one scale, one dot a day. Mark the middle of each row and print its figure and its number of days: "12 nights under 6 hours, 31 others". Do not use two average bars: people read them as one thing causing the other more often than they do with single days [13].

**points.** One dot for each day or session, the newest darkest. Draw no trend line with fewer than 20 dots, and never print its equation.

**strips.** Small charts stacked on the same dates. The thing asked about is on top and is the tallest. Show 4 at most in a chat. Each has its own scale and unit. Touching one day reads that day on all of them. Something that happened is marked through every strip, as the row Event in `data.md` says.

**around.** Day 0 is the day it happened. Show the same number of days before and after, drawn alike. If it happens again and again (a trip, a race), draw each time as a thin line and their middle as a thick one, and say how many there were. Days left out of the average are hollow. How the days are cut is in `mixes.md`, "Before, during and after".

**inside.** The start of the session is on the left. Sets stay in the order they were done, and warm-up sets are lighter. Reps left and rest stand under each set, where they were said. Put two sessions on one picture only when they are the same kind of session.

**board.** At the top, the main measure, drawn as a path or a band, is the tallest part. Under it is the guard on the same dates, with its limit as a dashed line. Under both, in words, are this week's actions: how many done of how many planned. If the guard is past its limit, say so first. If it is not, say so last. Draw two charts at most, and give anything else in words. Never join them into a total or a score. For a goal made of several steps, show the current step and not the whole plan.

**Several years.** Use the same forms with a longer step between marks (`goals.md`, "Looking back over years"). A period of life, such as a pregnancy or an injury, is a shaded period with the person's own word on it. Where the way of measuring changed, break the line and say so. Lay years over each other as a lineup, never around a circle [65, S].

## What Spotter's code hands to a drawing

The code works out every figure and hands it over as one record. A drawing never works anything out.

| Field | What it holds |
|---|---|
| thing, unit | The thing's name in `data.md`, and the person's own unit |
| points | For each point: its first day, its value, and the value in words. A gap has no value |
| from, to | The dates asked for |
| days, of | How many days have an entry, out of how many |
| basis | One short sentence on how the figure was worked out |
| estimate | Yes or no |
| stage | How much there is to go on: none, first (1 entry), few (2 to 4), now and then, often, break, or back after a break P |
| marks | Things that happened: a day, or a first and last day, with a word |
| against | What it is held against (goal, target, normal range or last period), and that value |

A form that needs more, such as two sides, a second stretch, or the day of an event, adds only that.

## On a phone

Show one main picture and at most 2 extra lines of text. At 320 px wide, figures are still 13 px or larger, a touch counts when it is within 44 px of a mark, and nothing scrolls sideways. Charts stack and never sit side by side [S]. Do not animate a picture to make a point. It may slide when the period changes [5].
