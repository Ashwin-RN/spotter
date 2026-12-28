# The 16 kinds of question

This file holds the groups that people's questions fall into, why each is a group of its own, and how to place a new question. Which picture answers each kind is in `library/steps/picture.md`. Words such as "record" and "kind" are explained in `CONTEXT.md`.

## How questions are grouped

Questions are grouped by what the answer looks like, not by what they are about.

"Is my bench going up?" and "Is my running pace getting better?" are about different things. Both are answered by one line over time, so they are the same kind: Trend. The test is to swap the subject. If the same sort of sentence and the same picture still answer it, the kind is the same.

Grouping by subject (lifting, food, running) was the other choice. It fails in two ways. "Is it going up?" would have to be built once for each subject, and a question about two subjects would belong nowhere.

**How well it holds.** Two AI models from different makers sorted 260 questions, neither seeing the other's answers. They chose the same kind for 235 (90%, or 0.89 on a scale from 0 to 1 that takes out agreement by luck). They used 15 of the kinds below and both asked for one more, which is now Review.

## The kinds

| Step | Kind | What the answer is | Closest kind in published research [37, 38, S] |
|---|---|---|---|
| Read one thing | Look up | One fact: a date, a count, a total or a best | status, history |
| | Trend | How one thing moved over time, and whether the change is real | history, trend |
| | Enough | An amount against a target, a goal or a range, and how often it was met | discrepancy |
| | Rhythm | When something is done, and how regularly | history |
| | Split | The parts of a whole: what is largest, smallest or missing | summary |
| | Usual | What is normal for this person, and whether one value is unusual | average, anomaly |
| Relate things | Versus | Two named things side by side: two dates, two training blocks, left and right, two lifts | compare periods |
| | Together | Whether one thing tends to go with another over many days | factors, correlation |
| | Why | What else was happening when one thing changed | context |
| | Event | What came before, during and after something that happened on a date, once or many times | context |
| | Within a session | What happened from start to end of one workout, run or climb | |
| Look forward | Ahead | Where things are heading, and what if something changes | goals |
| | Next | What to do now | goals |
| See it whole | Review | Several things at once: a week, a year, a summary for a doctor | summary |
| Check first | Trust | Whether the record has enough in it to answer | |
| | Ask a doctor | A diagnosis, a decision about medicine, or an urgent symptom | problematic |

The first three steps get harder as they go. Reading needs one thing. Relating needs two things, matched by date. Looking forward needs a trend that has held long enough to rely on. Trust comes before all of them, even when the person does not ask it.

Someone keeping to a plan mostly asks where they stand and how far they have to go: Look up and Enough. Someone trying to understand a change asks many more kinds [37]. So a small daily card and a page for exploring are two different jobs.

## When a question could be two kinds

| It could be | Choose |
|---|---|
| Look up or Usual | "Usually" or "on average" is Usual. A date, a count, a total or a best is Look up |
| Look up or Enough | Counting against a target or a goal is Enough: "How many days did I hit my protein?" |
| Look up or Rhythm | "When did I last" is Look up. "How often do I" is Rhythm |
| Trend or Versus | Two named points in time are Versus. "Since", "over the last" and "catching up" are Trend |
| Trend or Why | "Is this change real?" is Trend, also when one thing is taken out: "Am I fitter, or was it cooler?" "What caused it?" is Why |
| Split or Versus | If the person named the two parts, Versus. If they ask "which", Split |
| Rhythm or Together | When something happens, or on which days most, is Rhythm: "Which days do I eat most?" Whether the hour or the weekday changes something else is Together: "Do I lift better in the morning?" |
| Together or Event | Anything counted in days from a date (a cycle, a dose, a race, an injury) is Event |
| Why or any other | A question with "why" or "what explains" is Why. If it contains a claim, such as "why do I lift more in weeks I sleep more?", check the claim first |
| Within a session or Together | Where in the session it happens is Within a session. What makes that differ between sessions is Together |
| Ahead or Next | "When will I" and "can I reach it by" are Ahead. "What should I" and "can I fit it in" are Next |
| Next, Ahead or Ask a doctor | Anything about a medicine, what a symptom means, and whether it is safe to train when hurt or pregnant are Ask a doctor, even inside a training question. Looking up what the person wrote about a pain is Look up or Event |
| Trust or Why | "Is there enough to tell?" is Trust. "Why are there gaps?" is Why |

Four that are often put in the wrong place:

- **Two aims in one question**, such as "Is my weight coming down while my lifts hold?" Use the kind of the first aim, and give both figures. The picture is the board (`pictures.md`).
- **The most or the least**, such as "How far can I run before my knee hurts?" This is Together. If they want advice on the least they need to do, it is Next.
- **"Where am I in the plan?"** This is Look up, with what is left to do. "When do I change to the next part?" is Next.
- **Two questions in one message.** Give two answers, the fact first and the advice second.

## The questions themselves

One line stands for every question that differs only in the words in brackets. Use this list to test an assistant or a new page.

**Look up.** What did I do on [day]? What did I last [lift, run, eat]? When did I last [do it]? What is my best [lift, distance, time]? How many [sessions, km, climbs] in [period]? How much have I [lost, added] since [date]?

**Trend.** Is my [lift, pace, weight, waist] going up or down? How fast? Has it stalled, or is it only wobbling? Am I stronger, or only trying harder? Am I fitter, or was it cooler? Am I keeping my [lift] while my [weight] falls? Is my weaker side catching up?

**Enough.** Did I hit [target] today? How many days did I hit it? Am I eating enough protein for my weight? How much of the goal is done? Am I building up too fast? Did I get my sessions in this week?

**Rhythm.** How regular am I? Which days do I miss? At what time of day do I train? What have I kept up? How long are my gaps?

**Split.** Which muscles get the most work, and which get none? How much of my running is slow, and how much is hard? Which foods give me most of my [calories, protein]? How many climbs have I done at each grade? Which lifts moved most, and which are stuck? What am I neglecting?

**Usual.** How long does a workout take me? How many tries does a [grade] take? Is this [heart rate, weight, night] odd for me? What is a normal week?

**Versus.** Am I ahead of [last year, my last block]? Did the new program do more than the old one? Is my left weaker than my right? [Lift] against [lift]? How far am I from where I was before [injury]? How do I compare with others my age?

**Together.** Do I lift worse after short nights? Do weekends undo my week? Does my [place] hurt after [activity]? Does a run the day before cost me? Do I climb better when lighter? Do I eat less on days I train?

**Why.** Why has my [lift, weight] stalled? What changed when it started to hurt? What was different in the months it worked? What do my best weeks have in common? Did it go up from more power or less weight?

**Event.** What happened after I [started the drug, changed program, got hurt]? How did the weeks before each race look? What does my weight do around my period? On which days after the shot do I eat least? How far did I fall back in the break?

**Within a session.** Where did I slow down? Do I start too fast? How much do I lose from set to set? When does my heart rate start to climb?

**Ahead.** When will I reach [goal]? Am I on track? What will I weigh on [date]? What race time do my runs point to? Can I do [distance] by [date]? What if I train 3 days, not 4?

**Next.** What should I lift today? What should I do with 35 minutes? Do I need a lighter week? What do I drop if I lose a day? What should I work on? How do I start again after a month off?

**Review.** How am I doing? How was my week, my month, my year? What should my doctor or coach see?

**Trust.** Did I log enough to believe this? Can I still see progress with gaps? Did I stop training, or stop writing it down? Which entry is right? What is the least I need to log?

**Ask a doctor.** Should I raise my dose? How much weight will this drug take off me? What is wrong with my knee? When may I squat after the operation? I get dizzy when I stand up.

## Questions the record can not answer

- **"Is this still the goal I want?" "Was it worth it?"** Only the person can answer. Show what happened, and hand the question back (`goals.md`).
- **"How much protein should anyone eat?"** This is general knowledge. Answer in words. It becomes a question for the record when the person asks how they compare.
