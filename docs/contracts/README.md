# The contracts, sorted

A contract is what was agreed for one piece of work, written before it was built. It stays as a record: a later change adds a dated note at its top or its end, so read the notes first. Where a contract and the code disagree, the code is what runs.

20 older contracts and the build log left the repo on 1 January 2027. Where a file names one, it is in git: `git show 56d7812c:docs/contracts/<name>.md`, or `56d7812c:BUILD_LOG.md`.

Sorted on 28 December 2026. **Start here** names what to read first in an area; most jobs need nothing more.

## Website and being found

**Start here:** `docs/website.md`.

| Contract | What it holds |
|---|---|
| [icon-addresses](icon-addresses.md) | The icon at `/favicon.ico` and on the server's card |

## The pages behind sign-in

**Start here:** `docs/pages.md`.

| Contract | What it holds |
|---|---|
| [drawn-chart-card](drawn-chart-card.md) | The body weight card and the chart card of a lift |
| [time-frames](time-frames.md) | 1W, 1M, 3M, 1Y and All on those two charts |
| [signed-in-look](signed-in-look.md) | The look of Today, Progress, Goals and Settings, and where the amounts are set |

## Notes, and what goes along with an answer

**Start here:** `notebook.md`, then `one-read.md`, then `first-chat.md`.

| Contract | What it holds |
|---|---|
| [notebook](notebook.md) | What a note is, how it is kept and dropped |
| [one-read](one-read.md) | What goes along with an answer: limits, goals, notes |
| [first-chat](first-chat.md) | The 3 questions of a first chat, and what an answer starts with |
| [first-time-set-up](first-time-set-up.md) | Every question Spotter may ask, missed targets, the next step |

Read this only for how a thing came to be: [first-day](first-day.md). It says at its top what took its place.

## The record and the figures

**Start here:** `docs/logging.md` for what happens to a log, `docs/exercises.md` for the names of lifts, `docs/rebirth.md` for how an entry is kept, `library/CONTEXT.md` for the figures.

| Contract | What it holds |
|---|---|
| [figures-phase-1](figures-phase-1.md) | Kinds of day, luck, comparisons, a goal's range of days |
| [figures-phase-2](figures-phase-2.md) | Details of an entry, labels, the next weight |
| [figures-phase-3](figures-phase-3.md) | Events, a person's own numbers, before and after |
| [exercise-list](exercise-list.md) | The list of lifts, and how a plain word is matched |
| [units](units.md) | kg and km kept, lb and miles shown |
| [data-on-request](data-on-request.md) | `get_data`: areas, fields, totals |
| [macros-and-asking](macros-and-asking.md) | Protein, carbs and fat, the portion asked first, saved meals |
| [plateau-read](plateau-read.md) | How a lift has moved, and for how long it has not |
| [workout-streak](workout-streak.md) | Weeks in a row with a workout |

## Goals

**Start here:** `docs/goals.md`.

| Contract | What it holds |
|---|---|
| [one-way-in](one-way-in.md) | Where each kind of wish is kept, no word for behind, and what was left for later |

## The functions an assistant calls, and the cards

**Start here:** `docs/architecture.md`, then `docs/card.md` for the 2 cards.

| Contract | What it holds |
|---|---|
| [card-says](card-says.md) | What stands where on a chat card, and which card comes |
| [own-look](own-look.md) | How a person picks the look of the cards and the pages |
| [log-and-guide](log-and-guide.md) | One function for every entry, and `guide` |
| [routines-and-programs](routines-and-programs.md) | Workouts and the program over weeks |
| [switch](switch.md) | "Read, log and delete" or "Read and log"; a delete that asks first |
| [edit-history](edit-history.md) | An edit keeps the old value |
| [gym-logging](gym-logging.md) | A day's sets go into that day's session |
| [idempotency](idempotency.md) | A write sent twice is done once |
| [inputs](inputs.md) | What is refused, and the words |
| [usda-steady](usda-steady.md) | The food lookup at USDA |

## Privacy and security

**Start here:** `consent-and-policy.md`.

| Contract | What it holds |
|---|---|
| [consent-and-policy](consent-and-policy.md) | The 3 boxes, and the policy pages word for word |
| [security-edge](security-edge.md) | The session key, the logs, `/ready`, the headers |
| [security-part-2](security-part-2.md) | Sign-in, floods, the account pages |
| [safety](safety.md) | Limits on writes, reads and pages |

## Running it, the owner's pages, the evals

**Start here:** `docs/building.md`, `docs/evals.md`.

| Contract | What it holds |
|---|---|
| [trace](trace.md) | What is kept of a call |
| [owner-pages](owner-pages.md) | `/owner/calls` and `/owner/feedback` |
| [owner-accounts](owner-accounts.md) | The list of accounts, and suspending one |
| [feedback](feedback.md) | `send_feedback` |
