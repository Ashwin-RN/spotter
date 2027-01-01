"""The short list (app/short_list.py): the 20 functions an app reads at the start, the page of each in guide, the names
that left the list and still answer, and that nothing an assistant was told before was lost on the way. Through the app's
own MCP endpoint, and through the server as it is built. Synthetic data only; no network; in-process clients only.

fixtures/told_before_short_list.json is what an assistant was told on the day before the short list, kept once and never
made again: every input of each of the 23 functions with its limits, and every sentence, by where it stood."""

import ast
import asyncio
import json
import re
from pathlib import Path

import pytest
from mcp.server.mcpserver import MCPServer
from sqlalchemy import select

from app import agent_text, db, guide, log_shape, mcp_server, short_list
from app.auth import JwksTokenVerifier, UserinfoClient
from app.models import CallLog
from app.services import common
from tests.conftest import rpc, settings
from tests.test_calls_runner import rows_of
from tests.test_mcp import set_switch
from tests.test_rebirth_memory import choose, notes, site as signed_in, switched  # noqa: F401 - fixtures
from tests.test_web import seam, web_client  # noqa: F401 - fixtures

ROOT = Path(__file__).resolve().parent.parent
BEFORE = json.loads((ROOT / "tests" / "fixtures" / "told_before_short_list.json").read_text(encoding="utf-8"))
THE_20 = ["write_log", "read_log", "get_data", "what_is_logged", "get_figures", "set_goal", "save_routine", "save_program",
          "get_routines", "find_food", "save_food", "list_exercises", "edit_entry", "delete_entry", "restore_entry",
          "import_entries", "whoami", "update_settings", "set_look", "guide", "send_feedback"]
FULL = ["write_log", "read_log", "get_figures", "guide"]
NEW_NAME = {"log": "write_log", "get_log": "read_log", "get_trends": "get_figures", "get_progress": "get_figures",
            "get_goals": "get_figures"}
CATEGORIES = ["Write it down", "Read it back", "How it's going", "Plan", "Food and names", "Put it right",
              "The person and Spotter"]
TRIED = 9_873  # characters of the list that was tried with assistants, the notebook's in it: name, words and inputs of the 20
LONGEST = 21_000  # characters the list may be: the owner's limit of 2027-01-01, a ceiling. A list this long is not tried with assistants yet
# An input that left its function's page, each with the one told in its place and what must stand beside that. The old name
# is still read (contract notebook, B).
NOW_SENT_AS = {
    ("log", "subject"): ("about", ["1 to 12 names", "a figure such as sleep, food or weight", "any word of the person's own"]),
    ("log", "body_region"): ("about", ["a part of the body"]),
    ("log", "until"): ("lasts", ["until changed", "passing", "its last day as YYYY-MM-DD"]),
    ("log", "for_date"): ("lasts", ["its last day as YYYY-MM-DD"]),
    # first-chat.md, A3 and B1: the question of 5 answers is gone, and what they work towards is put in their own order.
    ("update_settings", "focus"): ("towards", ["the most important first", "open goals as goal:3", "aims as note:12", "null skips"]),
}

GONE = {  # what no answer carries any more, so no page tells of it
    "The app the person signed in through.", "The scopes the sign-in carries.", "Who signed the sign-in.",
    "When this sign-in expires, in seconds since 1970 (UTC).", "Spotter's id for this account.",
    "The Settings page shows the same number.", "The sign-in provider's id for the person.",
    "The Settings page shows the same.", "The sign-in this call came with.", "When it was set, UTC.",
    "When it last changed, UTC.", "When it was saved, in UTC.", "When it last changed, in UTC.", "When it was logged, UTC."}
# What was told in other words, or is told no more, each with the words that stand for it now.
REWORDED = {
    "the account id, the sign-in id, email, name, time zone, today's date for the person, their targets, their units, what "
    "Claude may do, and the sign-in itself.": "their units, and what the assistant may do.",
    # no text names the maker of the assistant that reads it, 31 December 2026
    "Allowed only when the person lets Claude delete.": "Allowed only when the person lets the assistant delete.",
    "If a call returns not_allowed, tell the person what this account lets Claude do, and do not retry:":
        "If a call returns not_allowed, tell the person what this account lets an app do, and do not retry:",
    "It cannot change what Claude may do, or whether notes are kept or shared:":
        "It cannot change what the assistant may do, or whether notes are kept or shared:",
    "Only the person can change it; Claude cannot.": "Only the person can change it; the assistant cannot.",
    "What the person allows Claude to do.": "What the person allows the assistant to do.",
    # a log only adds: another value of a day is refused, and a new note takes the place of no other, 31 December 2026
    "When something in the person's life changed, save a new note with supersedes instead.":
        "When something in the person's life changed, save a new note and end the old one here.",
    "If something in the person's life changed, save a new note with supersedes, the old note's id:":
        "If something in the person's life changed, save the new note and end the old one so:",
    "the old one goes to history.": "a new note takes the place of no other.",
    "The id of the person's note this one replaces:": "a new note takes the place of no other.",
    "that one goes to history.": "a new note takes the place of no other.",
    "another value that day replaces it, which is kept, not erased.": "another that day is refused, and edit_entry changes the first.",
    "a new one takes the place of the old, and the answer says what it was.": "another is refused, and edit_entry corrects the first.",
    # what a lift of their own works is undone too, 31 December 2026
    "With undo_edit, goal, routine or program too:": "With undo_edit, goal, routine, program or exercise too:",
    # what an assistant may estimate: all that a food or a pill holds, 31 December 2026
    "Quote Spotter's numbers; never estimate your own, except a food's kcal, as the food rule says.":
        "Quote Spotter's numbers; never estimate your own, except what a food or a pill holds, marked as an estimate.",
    # a number to reach is never told as gone over, 30 December 2026
    "The goal minus g, with g as 0 while null; below 0 when over.": "The target minus g, with g as 0 while null; below 0 past it.",
    # a number to hold each day is a target, and a goal is what a person is on the way to, 30 December 2026
    "Protein goal, grams a day, or null.": "Protein target, grams a day, or null.",
    "Carbs goal, grams a day, or null.": "Carbs target, grams a day, or null.",
    "Fat goal, grams a day, or null.": "Fat target, grams a day, or null.",
    "The daily goal in grams, or null when none is set.": "The daily target in grams, or null when none is set.",
    "Null without a goal.": "Null without a target.",
    "The daily protein goal in grams, 1 to 2,500.": "The daily protein target in grams, 1 to 2,500.",
    "The daily carbs goal in grams, 1 to 2,500.": "The daily carbs target in grams, 1 to 2,500.",
    "The daily fat goal in grams, 1 to 1,111.": "The daily fat target in grams, 1 to 1,111.",
    # edit_entry's words, shortened on 2026-12-28 so that a limit's figures fit under its own ceiling
    "a lift session, a weigh-in, a measurement, a food entry, a cardio entry, a climb, a kind of day, an event, a number or "
    "a note.":
        "a lift session, weigh-in, measurement, food entry, cardio entry, climb, kind of day, event, number or note.",
    "The new notes of a lift session, a weigh-in, a measurement, a food entry, a cardio entry, a climb or a kind of day, up "
    "to 2,000 characters.":
        "The new notes of a lift session, weigh-in, measurement, food entry, cardio entry, climb or kind of day, up to 2,000 "
        "characters.",
    "Returns the entry before and after, and its new revision.": "Returns it before and after.",
    "A note's lift or activity; null clears it.": "A list of what it is about, 1 to 12 names: a lift or activity, a part of the body, kit such "
        "as dumbbell, a figure such as sleep, food or weight, or any word of the person's own, such as wedding or new job.",
    "A food entry's protein in grams, as the person stated them.": "A food entry's protein in grams, as stated.",
    "A food entry's carbs in grams, as the person stated them.": "A food entry's carbs in grams, as stated.",
    "A food entry's fat in grams, as the person stated them.": "A food entry's fat in grams, as stated.",
    "For one thing or several, such as a lift, measurements, sleep or food, or how two go together, call get_figures.":
        "For advice, a plan, a why, or how they are doing, use get_figures once, with question.",  # one-read.md, B
    "When advising, send context true to get_progress, get_trends or get_goals.":
        "For advice, a plan, a why, or how they are doing, use get_figures once, with question.",  # the notes come with it
    # The first chat, 2026-12-28: first-chat.md, A7 and A8 (no link to a page on setting up their AI: the rule is on the notes page),
    # and B1 (what matters most is no question with 5 answers).
    "How the person sets up their own AI for Spotter:": "and the rule for their own AI.",
    "what to paste, and where.": "The Private notes page under Settings: where the person turns Keep my notes on or off, and the rule",
    "What matters most to you right now?": "What they work towards, the most important first:",
    "lift_heavier, put_on_muscle, lose_weight, get_fitter, stay_consistent.": "open goals as goal:3, aims as note:12, by id.",
    "Read import_entries' description first.": "Read import_entries' page first.",
    "Bodyweight and measurement.":  # the kinds that take details.mode, in a list's item: its words in a call of one say it
        "mode (text): Bodyweight: leave out. Measurement: for water and steps alone.",
    "How to log one kind of entry:": "A kind's page says how to log it:",
    "Or log, for every kind.": "With topic write_log, every kind Spotter logs too.",
    "log, one of the kinds, guides, or a guide such as plateau.":
        "a function, index, one of the kinds, guides, or a guide such as plateau.",
    "How the kind is logged, with topic log what log records, or a guide's own text.":
        "A function's full words and inputs, how the kind is logged, or a guide's own text.",
    "Records one entry of a kind:": "one entry of a kind (lifts, bodyweight, measurement, food, cardio, climb, day, event or number)",
    "Lifts and cardio send their numbers in parts.": "Lifts and cardio take their numbers in parts.",
    "A kind's own fields go in details, as guide gives them for that kind.":
        "Every other field goes in details.",
    "A message about several kinds takes one call for each, and each measurement its own call.":  # from before items
        "or with items up to 20 entries of any of these kinds in one call.",
    "Returns what the kind's own log returns.": "The answer gives each entry's id and revision",
    "its id, from set_goal, get_goals or get_progress.": "To change a goal: its id, from set_goal or get_figures, with show goals.",
    "Before advice about training, food or the body, the notes that fit also come with context true on get_progress, "
    "get_trends and get_goals.":
        "Before advice about training, food or the body, the notes that fit also come with context true on get_figures.",
    "Before advice about training, food or the body, the notes that fit come with context true on get_progress, get_trends or "
    "get_goals, when the person shares them; get_data with area context reads them, and finds an older loose one by query or "
    "by dates.":
        "the notes that fit come with context true on get_figures, when the person shares them. get_data with area context "
        "reads them by filters.about, any name a note is about, and finds one past its last day too, as query and dates do.",
    "when a weight may be reached comes from get_figures, with show weight to 78 kg, or from get_goals when it is a goal.":
        "when a weight may be reached comes from get_figures, with show weight to 78 kg, or with show goals when it is a goal.",
    "get_progress, of a lift:": "A lift:",
    "get_progress, of a cardio activity:": "A cardio activity:",
    "get_progress, of climbing:": "climbs:",
    "A lift's trend in get_progress is the last 6 weeks only, so the two can differ:":
        "A lift's trend is the last 6 weeks only, so the two can differ:",
    # The notebook, 2026-12-27: what a note says it is about and how long it holds, its kinds, and how one is kept and dropped.
    "A lasting training, food or body fact the person asks to remember is a Spotter note:":
        "What they say of themselves for later advice is a note: write_log, kind context.",
    "save it with log, kind context.":
        "What they say of themselves for later advice is a note: write_log, kind context.",
    "The first delete_entry call deletes nothing:":
        "Else show the person the entry and its link",
    "a lasting fact about the person's training, food or body that they asked to be remembered.":
        "what the person says of themselves that later advice should know, saved without being asked.",
    "A remark on a day that the person asks to keep is a note too, with its date, today included.":
        "For a note, the day it became true.",
    "A note takes its own call.":
        "It goes in items with the entries of the same message.",
    "leave out unless the person's words give one:":
        "or fact. Leave out when unsure.",
    "Leave out unless the person's words give one:":
        "or fact. Leave out when unsure.",
    "constraint (something to work around), fact, preference, or intention (something the person means to do).":
        "limit (what they cannot do, or do not want), aim (what they work towards, with no number), trying (a change they "
        "make to see if it helps), or fact.",
    "what a lasting fact is about:":
        "a list of what it is about, 1 to 12 names: a lift or activity, a part of the body, kit such as dumbbell, a figure "
        "such as sleep, food or weight, or any word of the person's own, such as wedding or new job.",
    "What a lasting fact is about:":
        "A list of what it is about, 1 to 12 names: a lift or activity, a part of the body, kit such as dumbbell, a figure "
        "such as sleep, food or weight, or any word of the person's own, such as wedding or new job.",
    "aims, body, food, training, or gaps (what the logged data misses).":
        "A list of what it is about, 1 to 12 names: a lift or activity, a part of the body, kit such as dumbbell, a figure "
        "such as sleep, food or weight, or any word of the person's own, such as wedding or new job.",
    "the part of the body it is about:":
        "a list of what it is about, 1 to 12 names: a lift or activity, a part of the body, kit such as dumbbell, a figure "
        "such as sleep, food or weight, or any word of the person's own, such as wedding or new job.",
    "The part of the body it is about:":
        "A list of what it is about, 1 to 12 names: a lift or activity, a part of the body, kit such as dumbbell, a figure "
        "such as sleep, food or weight, or any word of the person's own, such as wedding or new job.",
    "a muscle, such as shoulders or lower back, or knee.":
        "A list of what it is about, 1 to 12 names: a lift or activity, a part of the body, kit such as dumbbell, a figure "
        "such as sleep, food or weight, or any word of the person's own, such as wedding or new job.",
    "The lift or activity the note is about, as list_exercises gives it.":
        "A list of what it is about, 1 to 12 names: a lift or activity, a part of the body, kit such as dumbbell, a figure "
        "such as sleep, food or weight, or any word of the person's own, such as wedding or new job.",
    "Leave out for a general note.":
        "A list of what it is about, 1 to 12 names: a lift or activity, a part of the body, kit such as dumbbell, a figure "
        "such as sleep, food or weight, or any word of the person's own, such as wedding or new job.",
    "an intention's day, YYYY-MM-DD.":
        "An aim's own day, YYYY-MM-DD. null clears it.",
    "An intention's day, YYYY-MM-DD.":
        "An aim's own day, YYYY-MM-DD, when it has one.",
    "the note's last day, YYYY-MM-DD, only when the person gave one.":
        "or its last day as YYYY-MM-DD, such as the day a trip ends.",
    "The note's last day, YYYY-MM-DD, only when the person gave one.":
        "or its last day as YYYY-MM-DD, such as the day a trip ends.",
    "Set until only when the person states a last day.":
        "or its last day as YYYY-MM-DD, such as the day a trip ends.",
    "A note with a remark on a day always takes its day:":
        "For a note, the day it became true.",
    "today is written as today.":
        "The day the note became true, YYYY-MM-DD. Leave out for today.",
    "Send it with a remark on a day, today's too.":
        "The day the note became true, YYYY-MM-DD. Leave out for today.",
    "Otherwise leave out for today.":
        "The day the note became true, YYYY-MM-DD. Leave out for today.",
    "Its kind and its subject may be none.":
        "Its kind may be none.",
    "fact, constraint, preference or intention, or null when the note has none.":
        "limit, aim, trying or fact, or null when the note has none.",
    "aims, body, food, training, life or gaps, or null when the note has none.":
        "What it is about: names Spotter knows, and the person's own words.",
    "The lift or activity it is about, as list_exercises names it.":
        "What it is about: names Spotter knows, and the person's own words.",
    "The family of lifts it is about, named by its first lift.":
        "What it is about: names Spotter knows, and the person's own words.",
    "The part of the body it is about.":
        "What it is about: names Spotter knows, and the person's own words.",
    "Its last day, YYYY-MM-DD, when the person gave one.":
        "The last day it goes along with answers, YYYY-MM-DD. null: until they change it.",
    "the person's notes that fit this answer, each whole, constraints first.":
        "the person's notes that fit this answer, each whole, limits first.",
    "the person's notes that fit the question, each whole, constraints first.":
        "the person's notes that fit the question, each whole, limits first.",
    "active constraints that fit but are not on this page yet.":
        "active limits that fit but are not on this page yet.",
    "resolved when it is no longer true, done or cancelled for an intention, active to open it again.":
        "resolved when it is no longer true, done or cancelled for an aim or something they tried, active to open it again.",
    "A note's or an event's last day, YYYY-MM-DD, only when the person gave one.":
        "An event's last day, YYYY-MM-DD, only when the person gave one. null clears it. For a note, send lasts.",
    "fact, constraint, preference or intention.":
        "A note's kind: limit, aim, trying or fact. null clears it.",
    "A note's subject:":
        "What a note is about: all of its names, as a list or one text with commas. Takes the place of the old ones.",
    "aims, body, food, training, life or gaps.":
        "What a note is about: all of its names, as a list or one text with commas. Takes the place of the old ones.",
    "A note's part of the body, such as shoulders or knee.":
        "An older name for part of about: send about.",
    "Area context reads the person's notes that fit, constraints first, by filters exercise, subject, on, history and "
    "query, the words to find, when they share them.":
        "Area context reads the person's notes that fit, limits first, by filters about, on, history and query, the words "
        "to find, when they share them.",
    "exercise, subject, on, history, or query, the words to find in the notes, 1 to 200 characters.":
        "about, a name or a list, such as a lift, a part of the body, kit, a figure or a word of the person's own; on, "
        "history, or query, the words to find in the notes, 1 to 200 characters.",
    "Saves a note the person asked to be kept:":
        "Saves what the person says of themselves that would change a later answer, in their words, without being asked:",
    "Save one only when the person asks to remember something about themselves that will matter later.":
        "Saves what the person says of themselves that would change a later answer, in their words, without being asked:",
    "a fact, a constraint, a preference or an intention about themselves that changes what good advice is for them.":
        "a limit, an aim, something they try, a fact.",
    "A joke, a passing remark or a friend's injury stays out of notes.":
        "Unless they ask for it, never a joke, a mood, somebody else's business, or your own guess.",
    "A remark on a day, when the person asks to keep it, is a note with that date, today's too, with no kind or subject.":
        "'passing' (a sore knee, a cold: gone in 2 weeks)",
    "A lasting fact is a note with a subject, so it stays with advice after 14 days.":
        "'until changed' (an aim, a rule, a habit)",
    "If a note was wrong, change that note with edit_entry, with its revision.":
        "If a note was wrong, change it with edit_entry, with its revision.",
    "a note, with log, kind context, once they ask for it to be remembered.":
        "a note, with write_log, kind context, without being asked.",
    "a goal to bench 100 kg for a meet in June is a goal, and the meet a note if they ask.":
        "a goal to bench 100 kg for a meet in June is a goal, and the meet a note.",
    # 2026-12-28: weight is the last weigh-in, never an average or a smoothed figure (the owner, 2026-12-28)
    "the 7-day average, else the latest weigh-in.":
        "body weight, the latest weigh-in;",
    "The 7-day average body weight ending today less the one ending 84 days before, in kg, or null when either "
    "has no weigh-in.":
        "The latest weigh-in less the one nearest to 84 days before today, in kg",
    "Arithmetic mean of this day's live readings.":
        "The mean of the day's readings, for a sum alone:",
    "the smoothed body weight trend and its rate per week, calories a day over the last 7 and 28 days, workouts "
    "and cardio minutes this week against their targets, the Monday-to-Sunday weeks in a row with a workout and "
    "how many of the last 12 had one, and an estimate of their maintenance calories once enough food and "
    "weigh-ins are logged, else what it still needs, then their main lifts, open goals and missed targets.":
        "body weight as last weighed and its rate per week, calories a day over the last 7 and 28 days",
    "The reference weigh-in's date, 14 to 42 days before today.":
        "The first day the rate is worked out from, YYYY-MM-DD.",
    "The latest weigh-in's date, in the last 7 days.":
        "The day of that weigh-in, YYYY-MM-DD.",
    "The latest weigh-in, in kg, one reading and no average.":
        "the latest weigh-in, in kg, as logged.",
    "A goal's latest and a cardio estimate use the 7-day average instead.":
        "A goal goes by it too.",
    "The smoothed trend at the latest day with a weigh-in, in kg:":
        "the latest weigh-in, in kg, as logged.",
    "each day's average moves it a tenth of the way (an exponentially weighted average, alpha 0.1).":
        "the latest weigh-in, in kg, as logged.",
    "How fast the smoothed line moves, in kg per week.":
        "How fast body weight moves, in kg per week, by a straight line through the weigh-ins of the last 6 weeks.",
    "Null without a weigh-in in the last 7 days and one 14 to 42 days ago.":
        "Null with weigh-ins on fewer than 4 of those days.",
    "The two days the rate is worked out between, or null.":
        "The days the rate is worked out from, or null.",
    "The days of the last 28 with a weigh-in, each with the smoothed line.":
        "The days of the last 28 with a weigh-in.",
    "That day's weigh-in, or the average of its weigh-ins, in kg.":
        "That day's weigh-in, of two the later, in kg.",
    "The smoothed line at that day, in kg.":
        "That day's weigh-in, of two the later, in kg.",
    "The smoothed body weight trend and its rate, or null with no weigh-in.":
        "Body weight now and its rate, or null with no weigh-in.",
    "smoothed is an exponentially weighted moving average over each daily mean in date order (alpha 0.1:":
        "rate_per_week is the straight line through the days' weigh-ins of the last 6 weeks",
    "each step moves a tenth of the way to the new weigh-in), at the latest one.":
        "rate_per_week is the straight line through the days' weigh-ins of the last 6 weeks",
    "rate_per_week is the smoothed weight's change between the latest weigh-in, which must be in the last 7 "
    "days, and the last weigh-in 14 to 42 days ago, scaled to 7 days; rate_window names them.":
        "rate_per_week is the straight line through the days' weigh-ins of the last 6 weeks",
    "a lift, the best session estimated max (Epley) in the last 28 days, else the latest session; body weight, "
    "the 7-day average, else the latest weigh-in; a measurement, its latest value; a cardio best, the best "
    "(lowest) time in the last 28 days, else the latest, from sessions at or over the goal's distance, each "
    "one's pace x the goal distance.":
        "body weight, the latest weigh-in; a measurement, its latest value.",
    "the estimated max, as a lift goal's, over the 7-day average weight, else the latest weigh-in.":
        "the estimated max, as a lift goal's, over the latest weigh-in.",
    # 2026-12-28: any goal goes in by set_goal: with no date, an amount for each day or week, or words (one-way-in.md)
    "Sets a goal with a target and a date:":
        "a goal, with set_goal, and so is one with no date.",
    "A weekly amount, such as sessions or cardio minutes a week, is a target for update_settings, not a goal.":
        "An amount each day or week, such as 10,000 steps, 8 hours of sleep or 4 workouts:",
    "Needed for a new goal; leave out with goal_id.":
        "For a target to reach or limits to keep; leave out with goal_id, amount_of, or words",
    "Not steps, sleep_hours or water_ml:":
        "An amount each day or week, such as 10,000 steps, 8 hours of sleep or 4 workouts:",
    "those are a day's amount, not a goal.":
        "An amount each day or week, such as 10,000 steps, 8 hours of sleep or 4 workouts:",
    "A daily or weekly amount, such as 2,000 kcal a day or 3 sessions a week:":
        "An amount to keep to, such as 2,000 kcal or 10,000 steps a day, or 3 workouts a week: set_goal too, "
        "with amount_of.",
    "a target, with update_settings.":
        "An amount to keep to, such as 2,000 kcal or 10,000 steps a day, or 3 workouts a week: set_goal too, "
        "with amount_of.",
    # 2026-12-28: nobody is told they are behind: what is left, and by when
    "Positive is ahead, negative is behind.":
        "Positive is ahead and negative is behind, whichever way the goal points.",
    "2.7 kg ahead.' On the line only the now figure prints:":
        "2.7 kg ahead.', with one more decimal when two figures would read the same.",
    "'On the plan line today, at 80.3 kg.' When the now and plan figures would otherwise read the same, all "
    "three carry one more decimal here.":
        "2.7 kg ahead.', with one more decimal when two figures would read the same.",
    "Once the target date has passed, or when the line has no length, it compares latest with the target, such "
    "as '76.4 kg now against the target of 75 kg:":
        "Once the target date has passed, or when the line has no length, it compares latest with the target:",
    "1.4 kg behind.', and at the target it reads '78 kg now, at the target.' Null when ahead_by is null.":
        "'78 kg now, at the target.' Null with nothing logged to compare.",
    "where it started, where it is now, the target and its date, the pace it needs per week against the pace so "
    "far, when it may be reached, and its status (reached, on track, behind or not enough data).":
        "the pace it needs per week against the pace so far, when it may be reached, and its status.",
    "Say line as written, and never that a limit is reached or behind.":
        "Say line as written, and never that a limit is reached.",
    # 2026-12-28: a name Spotter does not know is kept, with no word that it lacks it
    "A name not here is refused, and its fix says how to keep it as the person's own when they say so.":
        "A name not here is kept as the person's own by the log, routine or goal that says it.",
    "A name from the export that is not on the exercise list, once.":
        "A name from the export that could not be placed, once.",
    "Present when a name is not on the list:":
        "Present when a name could not be placed:",
    "Every name not on the exercise list, once each.":
        "Every name that could not be placed, once each.",
    "Or their word for a listed one.":
        "A name not here is kept as the person's own by the log, routine or goal that says it.",
    # 2026-12-28: "undo that" goes in the chat
    "A confirm that does not match the entry as it stands deletes nothing and returns the preview again.":
        "On a preview that is confirmed on a page.",
    "the entry was deleted.":
        "the entry is deleted.",
    "On a preview for an account that confirms deletes on a page:":
        "On a preview that is confirmed on a page.",
    "the page where the person deletes the entry.":
        "a Spotter page where the person deletes the entry",
    # 2026-12-28: said in fewer words, or once where it was said twice, to make room for the above
    "When their words fit more than one, ask which first:":
        "Spotter picks it.",
    "After a delete, say what was deleted and that restore_entry brings it back.":
        "Say what was deleted and that restore_entry brings it back.",
    "As in a call of one.":
        "each an object of this function's fields",
    "A goal by the end of a month, such as by the end of March, takes the last day of that month as target_date:":
        "A goal by the end of a month, such as by the end of March, takes that month's last day as target_date, "
        "the next one after today.",
    "the next such day after today, worked out from today's date.":
        "takes that month's last day as target_date, the next one after today.",
    "Each exactly as list_exercises gives it.":
        "The exercise name, exactly as list_exercises gives it.",
    "the fitted change per week, the same as the goal's actual_per_week.":
        "The same as the goal's actual_per_week.",
    "Where the person is now, in the goal's unit:":
        "Where the person is now.",
    "the same value as the goal's latest.":
        "The same as the goal's latest.",
    "The steady change per week that reaches the target by its date, in the goal's unit.":
        "The steady change per week from latest that reaches the target by its date, in unit.",
    "The goal in a few words, in the person's units, such as 'Back Squat 100 kg', 'Body weight 75 kg', 'Waist 80 "
    "cm' or 'Outdoor Run 5 km in 28:00'.":
        "The goal in a few words, in the person's units, such as 'Back Squat 100 kg' or 'Outdoor Run 5 km in 28:00'.",
    "reached (latest is at or past the target), on track (the target can still be reached by the date), behind "
    "(the chance to reach it by the date is under 1 in 4, going by the entries so far and how much they swing; a "
    "pace that is flat or points away has no chance), or not enough data (too few entries, or a goal under 4 "
    "weeks old that would read behind).":
        "reached (latest is at or past the target), on track (it can still be reached by the date), behind (the "
        "chance of that is under 1 in 4",
    "Worked out with or without a trend line; 0 once reached; null once the date has passed.":
        "0 once reached; null once the date has passed.",
    "the straight line from start_value on start_date to target_value on target_date.":
        "straight from start_value on start_date to target_value on target_date.",
    "Otherwise the start before the start date.":
        "the first one before its start.",
    "It never carries an extra decimal.":
        "Rounded to the unit's step:",
    "Rounded as should_be_today is, with one more decimal when latest and should_be_today would otherwise read "
    "the same (never for a cardio_best time).":
        "with one more decimal when two figures would read the same.",
    "ahead_by as days of the plan line's change, in whole days.":
        "ahead_by as whole days of the plan line's change, signed.",
    "read vs_plan, not this field, for whether the goal is on the line.":
        "latest against the plan line, or against the target once the target date has passed or when the line "
        "has no length.",
    "where latest sits against the plan line, or against the target once the target date has passed or when the "
    "line has no length.":
        "latest against the plan line, or against the target once the target date has passed or when the line "
        "has no length.",
    "On the line when the gap rounds to 0 at the unit's step:":
        "On the line when the gap rounds to 0:",
    "It can disagree with status, which asks if the target can still be reached by its date.":
        "needed_per_week is the steady change that reaches the target by its date.",
    "Where the goal stands against the plan line, in one sentence ready to say as written:":
        "Where the goal stands against its plan line, ready to say as written.",
    "the now figure, the plan figure and the gap, such as '107.9 kg now against 105.2 kg on the plan line today:":
        "'107.9 kg now against 105.2 kg on the plan line today:",
    "Present once, when a goal is reached:":
        "One thing to offer the person, once: how it follows from where the goal stands.",
    "what to offer the person.":
        "One thing to offer the person, once: how it follows from where the goal stands.",
    "The entry's current revision, the same as the entry's own in this answer:":
        "The entry's current revision:",
    "the person's notes that fit this answer, whole, when the person shares notes.":
        "the person's notes that fit this answer.",
    "Absent when none fit or notes are not shared.":
        "Absent when none fit or the person does not share notes.",
    "Present when a target is set and left out of this answer, so its field is null though one is set:":
        "Where a target is that is set and left out of this answer, its field null.",
    "If that would put two of a kind on a day that keeps one, the two swap:":
        "On a day that keeps one of a kind, the live one is set aside, and can be restored itself.",
    "the live one is set aside and can itself be restored.":
        "On a day that keeps one of a kind, the live one is set aside, and can be restored itself.",
    "every value from before it comes back.":
        "the values from before it come back.",
    "The lift or the cardio activity, exactly as list_exercises gives it.":
        "A lift or a cardio activity, as list_exercises gives it.",
    "The goal in a few words, in the person's units, as get_goals gives it.":
        "The goal in a few words, in the person's units.",
    "reached, on track, behind or not enough data, as get_goals gives it.":
        "reached, on track, behind or not enough data.",
    "A set over 1.5 times the heaviest of its lift in the last 365 days is not saved with the rest, and an edit "
    "with one is not made at all:":
        "is not saved, nor an edit with one:",
    "held says what to ask the person, and what to send for their yes and for their no.":
        "held says what to ask and what to send for yes or no.",
}


@pytest.fixture(scope="module")
def server():
    made = settings()
    return mcp_server.build_server(made, JwksTokenVerifier(made), UserinfoClient(made))


@pytest.fixture(scope="module")
def full(server) -> dict:
    """Every function in full, as it is registered, by its registered name."""
    return {tool.name: tool for tool in asyncio.run(MCPServer.list_tools(server))}


@pytest.fixture(scope="module")
def given(server) -> list[dict]:
    """The list as an app is given it."""
    return [tool.model_dump(mode="json", by_alias=True, exclude_none=True) for tool in asyncio.run(server.list_tools())]


@pytest.fixture(scope="module")
def page(server):
    """guide's answer for a topic, or with none."""
    def read(topic=None) -> dict:
        sent = {} if topic is None else {"topic": topic}
        return mcp_server.guide_work(sent, 0, server._tool_manager.get_tool)
    return read


@pytest.fixture(scope="module")
def told(given, page) -> dict[str, str]:
    """Everything an assistant can be told now, by where: the opening text, the list and every page."""
    topics = [*THE_20, *NEW_NAME]
    topics += [f"{name} answer" for name in topics if name not in ("log", "write_log")]
    topics += [*log_shape.FOLDED_KINDS, "context", *guide.LONGER]
    return {"the opening text": agent_text.INSTRUCTIONS, "the index": page()["how"],
            **{f"{tool['name']} in the list": "\n".join(texts(tool)) for tool in given},
            **{f"page {topic}": "\n".join(texts(page(topic))) for topic in topics}}


def texts(value):
    """Every text inside a value."""
    if isinstance(value, str):
        yield value
    elif isinstance(value, dict | list):
        for held in value.values() if isinstance(value, dict) else value:
            yield from texts(held)


def inputs_on(page: dict) -> list[str]:
    """The lines of a function's page that say its inputs."""
    return page["how"].split("\n\nInputs:\n", 1)[1].split("\n\n", 1)[0].splitlines()


def said(text: str) -> str:
    """A sentence as it is compared: its names as they are now, its words alone."""
    for old in ("get_trends", "get_progress", "get_goals"):
        text = re.sub(rf"\b{old}\b", NEW_NAME[old], text)
    text = re.sub(r"\b(write_|read_|get_)log\b", "log", text.replace("get_figures, with show goals", "get_figures"))
    return " ".join(re.sub(r"\W+", " ", text).split()).lower()


def size(tools) -> int:
    return len(json.dumps([{key: tool[key] for key in ("name", "description", "inputSchema")} for tool in tools],
                          separators=(",", ":"), ensure_ascii=False))


@pytest.fixture
def site(signed_in):  # noqa: F811
    """A signed-in account on every new store, whose app has had its first answer."""
    client, token, *_ = signed_in
    assert "error" not in ask(client, token, "whoami")
    return signed_in


def ask(client, token, function, **arguments) -> dict:
    """One call through the app's own endpoint: its answer."""
    r = rpc(client, "tools/call", {"name": function, "arguments": arguments}, token=token)
    assert r.status_code == 200, r.text[-400:]
    result = r.json()["result"]
    assert bool(result.get("isError")) == ("error" in result["structuredContent"])
    return result["structuredContent"]


def last_rows(n: int) -> list[CallLog]:
    with db.new_session() as s:
        return list(s.scalars(select(CallLog).order_by(CallLog.id.desc()).limit(n)))[::-1]


# ---------------------------------------------------------------- the list

def test_an_app_is_given_the_20_in_the_order_of_the_categories(site):
    client, token, *_ = site
    r = rpc(client, "tools/list", {}, token=token)
    assert [tool["name"] for tool in r.json()["result"]["tools"]] == THE_20 == list(short_list.NAMES)
    assert list(short_list.LIST) == CATEGORIES
    assert [name for name, row in short_list.ROWS.items() if row.open] == FULL


def test_the_list_is_about_the_size_of_the_one_that_was_tried(given, full):
    assert size(given) <= LONGEST, size(given)
    assert all(tool["outputSchema"] == {"type": "object"} for tool in given)
    before = sum(len(json.dumps(tool.model_dump(mode="json", by_alias=True, exclude_none=True))) for tool in full.values())
    assert before > 15 * size(given)


def test_a_line_shows_every_input_its_function_takes(given, full):
    for tool in given:
        name, whole = tool["name"], full[short_list.registered(tool["name"])]
        takes, shows = whole.input_schema.get("properties", {}), dict(tool["inputSchema"].get("properties", {}))
        hidden = set(takes) - set(shows)
        if name not in FULL:
            assert "Its page in guide" not in tool["description"], name
            assert not hidden or set(shows.pop("details")["properties"]) == hidden | ({"details"} & set(takes)), name
        assert set(shows) <= set(takes), name
        for shown, node in shows.items():
            types = {option.get("type", "object") for option in takes[shown].get("anyOf", [takes[shown]])} - {"null"}
            assert node.get("type", "object") in types or node == takes[shown], (name, shown)
        assert set(tool["inputSchema"].get("required", ())) <= {*whole.input_schema.get("required", ()), "items"}, name


def test_the_notes_of_what_a_function_may_do_are_those_it_is_registered_with(given, full):
    for tool in given:
        whole = full[short_list.registered(tool["name"])].model_dump(mode="json", by_alias=True, exclude_none=True)
        assert tool["annotations"] == whole["annotations"] and tool["title"] == whole["title"], tool["name"]


def test_a_function_needs_one_line_in_the_table_and_a_line_needs_a_function(full):
    short_list.check(full)
    with pytest.raises(RuntimeError, match="a_new_one"):
        short_list.check([*full, "a_new_one"])
    with pytest.raises(RuntimeError, match="set_goal"):
        short_list.check(set(full) - {"set_goal"})


# ---------------------------------------------------------------- nothing that was told is lost

def test_every_input_told_before_is_on_its_functions_page_with_its_limits(page):
    for function, inputs in BEFORE["inputs"].items():
        lines = inputs_on(page(function))
        for name, limits in inputs.items():
            if (function, name) in NOW_SENT_AS:
                assert not [line for line in lines if re.search(rf"^\s*- ([\w, ]*\b)?{name}\b[\w, ]*[(:]", line)], (function, name)
                name, limits = NOW_SENT_AS[function, name]
            at = " ".join(line for line in lines if re.search(rf"^\s*- ([\w, ]*\b)?{name}\b[\w, ]*[(:]", line))
            assert at, (function, name)
            assert not [limit for limit in limits if limit not in at], (function, name, at)


def test_every_sentence_told_before_is_in_the_list_or_on_a_page(told):
    now = said("\n".join(told.values()))
    lost = [(where, sentence) for where, sentences in BEFORE["told"].items() for sentence in sentences
            if said(sentence) not in now and sentence not in REWORDED and sentence not in GONE]
    assert not lost, lost
    everything = "\n".join(told.values())
    assert [sentence for sentence, stands in REWORDED.items() if stands not in everything] == []
    before = {sentence for sentences in BEFORE["told"].values() for sentence in sentences}
    assert set(REWORDED) <= before


# ---------------------------------------------------------------- the pages

def test_guide_with_no_topic_is_the_index_of_every_page(page):
    out = page()
    assert out["topic"] == "index"
    rows = [line.split(": ", 1) for line in out["how"].splitlines()[1:]]
    assert [row[0] for row in rows] == [*CATEGORIES, "Longer pages"]
    pages = [name.strip(". ") for _, names in rows for name in re.split(r", |\. Kinds it takes, each a page too: ", names)]
    assert [name for name in pages if name in THE_20] == THE_20
    assert {*log_shape.FOLDED_KINDS, "context", *guide.LONGER} == set(pages) - set(THE_20)
    for name in pages:
        assert "error" not in page(name), name


def test_every_function_has_its_page_by_one_rule(page, full):
    for name in (*THE_20, *NEW_NAME):
        registered = short_list.registered(name)
        out = page(name)
        assert out["topic"] == short_list.said(registered), name
        assert out["how"].startswith(f"{full[registered].description}\n\nInputs:\n"), name
        assert set(out) <= {"topic", "how", "kinds", "note"}  # an app may check it against the fields it was given before
        for given_as in (name.upper(), name.replace("_", " "), f"  {name} "):
            assert page(given_as) == out, given_as
        for field in full[registered].input_schema.get("properties", {}):
            assert re.search(rf"^- ([\w, ]*\b)?{field}\b", "\n".join(inputs_on(out)), re.M), (name, field)
        if name != short_list.said(registered) or registered in short_list.REGISTERED:
            assert "note" not in out
        else:
            assert "get_figures answers for it now" in out["note"]


def test_the_page_of_write_log_has_its_words_its_inputs_and_every_kind(page):
    out = page("write_log")
    assert page("log") == page("kinds") == out
    assert [kind["kind"] for kind in out["kinds"]][:5] == ["lifts", "bodyweight", "measurement", "food", "cardio"]
    assert "One refused item means nothing was written" in out["how"] and "saved_food_id" in "\n".join(inputs_on(out))


def test_a_kind_and_a_longer_page_are_what_they_were(page):
    for topic in (*log_shape.FOLDED_KINDS, "context", *guide.LONGER):
        assert page(topic) == agent_text.guide_answer({"topic": topic}, mcp_server._guide_file), topic


def test_a_topic_that_is_no_page_is_refused_with_the_way_to_the_index(page):
    out = page("nonsense")
    assert out["error"] == "invalid_field" and "Leave topic out for the index of every page." in out["fix"]


def test_the_page_of_an_answer_has_every_field_of_it(page, full):
    for name, tool in full.items():
        if tool.output_schema:
            lines = page(f"{name} answer")["how"]
            assert page(name)["how"].endswith(f"guide with topic {short_list.said(name)} answer.")
            for field in tool.output_schema["properties"]:
                assert re.search(rf"^- ([\w, ]*\b)?{field}\b", lines, re.M), (name, field)


# ---------------------------------------------------------------- the names it uses

def test_nobody_is_sent_to_a_name_that_is_not_on_the_list(told):
    gone = re.compile(r"\b(get_log|get_trends|get_progress|get_goals)\b|\b(call|send|with|topic|function|from) log\b")
    for where, text in told.items():
        if where.startswith("page ") and where.split()[1] in ("get_trends", "get_progress", "get_goals"):
            topic = where.split()[1]  # its own page: it names itself as its topic, and nowhere else
            text = text.replace(f"guide with topic {topic} answer", "").replace(f"\n{topic} answer", "")
            text = re.sub(rf"^{topic}( answer)?$", "", text, flags=re.M)
        found = gone.search(text)
        assert found is None, (where, text[max(0, found.start() - 60):found.end() + 40])


def test_no_sentence_in_the_code_names_a_function_that_left_the_list():
    """Answers, refusals and pages take their words from the code. A name alone is how the code tells its functions apart,
    and pieces.py's sources ("get_log food | ...") are read by no one but it."""
    gone = re.compile(r"\b(get_log|get_trends|get_progress|get_goals)\b")
    for path in sorted((ROOT / "app").rglob("*.py")):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        notes_ = {id(node.body[0].value) for node in ast.walk(tree)
                  if isinstance(node, ast.Module | ast.ClassDef | ast.FunctionDef | ast.AsyncFunctionDef) and node.body
                  and isinstance(node.body[0], ast.Expr)}
        for node in ast.walk(tree):
            if isinstance(node, ast.Constant) and isinstance(node.value, str) and id(node) not in notes_:
                text = node.value
                if gone.fullmatch(text) or (path.name == "pieces.py" and text.startswith("get_log ")):
                    continue
                assert gone.search(text) is None, (path.name, node.lineno, text)


# ---------------------------------------------------------------- the opening text and the one line

def test_the_opening_text_fits_and_its_first_512_characters_stand_alone():
    text = agent_text.INSTRUCTIONS
    assert len(text) < 4_096
    first = text[:512].rsplit(". ", 1)[0] + "."
    for name in FULL:
        assert name in first, name
    assert first.startswith("Spotter is the person's own record")


def test_the_one_line_is_in_the_opening_text_in_get_figures_and_on_the_two_pages(given, page):
    line = short_list.PAST_RULE
    assert "first find what happened the last times" in line and line.endswith("and answer in the same reply.")
    listed = {tool["name"]: tool["description"] for tool in given}
    assert line not in listed["get_figures"]
    for text in (agent_text.INSTRUCTIONS, *(page(name)["how"] for name in (
            "get_figures", "get_data", "what_is_logged"))):
        assert text.count(line) == 1


# ---------------------------------------------------------------- a call by an old name, and by the new one

@pytest.fixture
def filled(site):
    """An account with a little of everything the reads answer from."""
    client, token, uid, _ = site
    for n, back in enumerate((21, 14, 7, 0)):
        day = "today" if back == 0 else f"{back} days ago"
        out = ask(client, token, "write_log", items=[
            {"kind": "lifts", "date": day, "parts": [{"movement": "bench press", "weight_kg": 60 + n, "reps": 5}] * 3},
            {"kind": "waist", "date": day, "details": {"value": 90 - n}},
            {"kind": "cardio", "date": day, "parts": [{"movement": "walk", "minutes": 30 + n}]}])
        assert "error" not in out, out
    out = ask(client, token, "set_goal", kind="lift", exercise="Bench Press", target_value=100, target_date="2027-06-30")
    assert "error" not in out, out
    return client, token, uid


def test_the_two_that_were_named_again_give_the_same_answer_by_either_name(filled):
    client, token, uid = filled
    assert ask(client, token, "get_log") == ask(client, token, "read_log")
    ranged = dict(from_date="2026-11-20", to_date="2026-12-17")
    assert ask(client, token, "get_log", **ranged) == ask(client, token, "read_log", **ranged)
    old = ask(client, token, "log", kind="waist", details={"value": 80}, date="2 days ago")
    new = ask(client, token, "write_log", kind="waist", details={"value": 81}, date="3 days ago")
    assert "error" not in old and set(old) == set(new)
    assert [row.function for row in last_rows(2)] == ["log", "log"]


@pytest.mark.parametrize("function, sent, show", [
    ("get_trends", {}, ["trends"]), ("get_progress", {"exercise": "Bench Press"}, ["bench press"]),
    ("get_progress", {}, ["progress"]), ("get_goals", {}, ["goals"])])
def test_the_three_that_left_answer_as_before_and_get_figures_beside_them(filled, function, sent, show):
    client, token, uid = filled
    old, new = ask(client, token, function, **sent), ask(client, token, "get_figures", show=show)
    assert "error" not in old and "error" not in new
    [answer] = new["results"]
    assert old["summary"] and answer["says"]
    if function == "get_goals":  # the figures a person acts on are the same in both
        [goal] = old["goals"]
        text = json.dumps(answer)
        assert "100 kg" in old["summary"] and "100 kg" in text and str(goal["goal_id"]) in text
    if sent:
        assert "63 kg" in old["summary"] or "63" in json.dumps(old)
        assert "63" in json.dumps(answer)
    assert last_rows(2)[0].function == function
    for text in texts([old, new]):
        assert not re.search(r"\b(get_log|get_trends|get_progress|get_goals)\b", text), text


def test_a_key_sent_again_under_the_other_name_writes_nothing_twice(site):
    client, token, *_ = site
    sent = {"items": [{"kind": "waist", "details": {"value": 84}}], "key": "one-waist-0001"}
    assert ask(client, token, "log", **sent) == ask(client, token, "write_log", **sent)
    assert len(ask(client, token, "read_log")["days"][0]["measurements"]) == 1


def test_both_names_count_towards_one_limit(site):
    client, token, uid, _ = site
    rows_of(uid, common.WRITE_LIMIT, "log")
    sent = {"kind": "waist", "details": {"value": 84}}
    old, new = ask(client, token, "log", **sent), ask(client, token, "write_log", **sent)
    assert old["error"] == new["error"] == "too_many_writes"
    assert [int(out["message"].split()[0]) for out in (old, new)] == [common.WRITE_LIMIT + 1, common.WRITE_LIMIT + 2]


# ---------------------------------------------------------------- a call as the list shows it

def test_what_a_line_takes_in_details_is_read_as_if_it_stood_beside(site):
    client, token, *_ = site
    shown = dict(kind="lift", exercise="Bench Press", target_value=100, target_date="2027-06-30")
    out = ask(client, token, "set_goal", **shown, details={"start_value": 80})
    assert "error" not in out, out
    row = last_rows(1)[0]
    assert "start_value" in row.tried and "details" not in row.tried
    beside = ask(client, token, "set_goal", **{**shown, "exercise": "Back Squat"}, start_value=80)
    assert "error" not in beside and out["goal"]["start_value"] == beside["goal"]["start_value"] == 80


def test_details_are_opened_for_every_line_by_one_rule(full):
    for name, row in short_list.ROWS.items():
        registered = short_list.registered(name)
        schema = full[registered].input_schema
        if not short_list.rest_of(row, schema):
            assert short_list.sent(registered, schema, {"details": {"a": 1}}) == ({"details": {"a": 1}}, []), name
            continue
        whole = {field: n for n, field in enumerate(schema["properties"]) if field != "details"}
        if "details" in schema["properties"]:  # its own: the reader shares them out by the entry's kind
            own = {"minutes": 50, "effort": 6}
            assert short_list.sent(registered, schema, {"kind": "lifts", "details": {**own, "key": "k", "items": []}}) == (
                {"kind": "lifts", "details": own, "key": "k", "items": []}, []), name
            continue
        for held in (whole, json.dumps(whole)):
            assert short_list.sent(registered, schema, {"details": held}) == (whole, []), name
        shown = next(iter(whole))
        assert short_list.sent(registered, schema, {shown: 1, "details": {shown: 1}}) == ({shown: 1}, []), name
        assert short_list.sent(registered, schema, {shown: 1, "details": {shown: 2, "nonsense": 3}}) == (
            {shown: 1, "nonsense": 3}, [shown]), name


def test_a_value_sent_twice_is_refused_and_writes_nothing(site):
    client, token, *_ = site
    out = ask(client, token, "set_goal", kind="lift", exercise="Bench Press", target_value=100, target_date="2027-06-30",
              details={"target_value": 120, "start_value": 80})
    assert out["error"] == "invalid_field" and "target_value is sent twice" in out["message"]
    assert "error" not in ask(client, token, "get_goals") and ask(client, token, "get_goals")["goals"] == []


def test_what_no_function_takes_is_not_taken_in_details_either(site):
    """What an account lets an assistant do is set on its Settings page alone, and who logged an entry is never sent."""
    client, token, uid, *_ = site
    set_switch(uid, "log")
    asked = {"time_zone": "Asia/Tokyo", "claude_can": "log_delete"}
    for held in ({"claude_can": "log_delete"}, asked, json.dumps(asked)):
        out = ask(client, token, "update_settings", details=held)
        assert (out["error"], out["message"]) == ("invalid_field", "'claude_can' is not a field of update_settings."), held
    who = ask(client, token, "whoami")
    assert who["claude_can"] == "log" and who["time_zone"] != "Asia/Tokyo"
    [logged] = ask(client, token, "write_log", items=[{"kind": "bodyweight", "details": {"kg": 80}}])["results"]
    sent = {"kind": "bodyweight", "entry_id": logged["id"], "revision": logged["revision"], "confirm": True}
    assert ask(client, token, "delete_entry", details=sent)["error"] == "not_allowed"
    out = ask(client, token, "write_log", items=[{"kind": "bodyweight", "details": {"kg": 81, "source": "web"}}])
    assert out["message"] == "items[0]: 'details.source' is not a field bodyweight takes in details."
    assert [x["kg"] for day in ask(client, token, "read_log")["days"] for x in day["readings"]] == [80]


def test_edit_entry_takes_its_fields_and_what_was_said_of_the_entry_in_details(site):
    client, token, *_ = site
    [logged] = ask(client, token, "write_log", items=[
        {"kind": "cardio", "parts": [{"movement": "walk", "minutes": 30}]}])["results"]
    out = ask(client, token, "edit_entry", kind="cardio", entry_id=logged["id"], revision=logged["revision"],
              details={"minutes": 35, "effort": 6})
    assert "error" not in out, out
    assert out["after"]["minutes"] == 35 and out["after"]["details"]["effort"] == 6
    [squats] = ask(client, token, "write_log", items=[
        {"kind": "lifts", "parts": [{"movement": "squat", "weight_kg": 100, "reps": 5}]}])["results"]
    out = ask(client, token, "edit_entry", kind="lifts", entry_id=squats["id"], revision=squats["revision"],
              details={"minutes": 50})  # a workout's length is said of it, and a cardio entry's is its own field
    assert "error" not in out and out["after"]["details"]["minutes"] == 50


def test_a_note_sent_as_the_one_item_is_that_note_and_beside_an_entry_both_are_written_or_neither(site):
    client, token, uid, _ = site
    choose(uid, True, True)
    note = {"kind": "context", "details": {"text": "Left knee is sore", "about": ["knee"], "lasts": "passing"}}
    out = ask(client, token, "write_log", items=[note])
    assert "error" not in out and out["note"]["text"] == "Left knee is sore" and notes(uid) == 1
    other = {**note, "details": {**note["details"], "text": "Right knee clicks"}}
    waists = lambda: len(ask(client, token, "read_log")["days"][0]["measurements"])  # noqa: E731
    for bad in ([other, {"kind": "waist", "details": {"value": 9999}}],
                [{"kind": "context", "details": {"text": "Right knee clicks"}}, {"kind": "waist", "details": {"value": 84}}]):
        assert "error" in ask(client, token, "write_log", items=bad) and (notes(uid), waists()) == (1, 0)
    beside = ask(client, token, "write_log", items=[other, {"kind": "waist", "details": {"value": 84}}])
    assert [row["kind"] for row in beside["results"]] == ["context", "measurement"] and (notes(uid), waists()) == (2, 1)


# ---------------------------------------------------------------- a refused call names its page

def test_a_refused_call_names_the_page_of_its_function(site, page):
    client, token, *_ = site
    for name in (*THE_20, *NEW_NAME):
        out = ask(client, token, name, nonsense=1)
        now = short_list.said(short_list.registered(name))
        assert out["error"] == "invalid_field" and out["page"] == f"guide with topic {now}", (name, out)
        assert "error" not in page(out["page"].removeprefix("guide with topic "))
        if name != "guide":
            assert f"is not a field of {now}." in json.dumps(out), (name, out)
    missing = ask(client, token, "write_log", items=[{"kind": "lifts", "parts": [{"movement": "squat"}]}])
    assert "error" in missing and missing["page"] == "guide with topic write_log"


def test_a_refusal_that_no_page_helps_with_names_none(site):
    client, token, uid, _ = site
    gone = ask(client, token, "edit_entry", kind="cardio", entry_id=999, revision=1, minutes=3)
    assert gone["error"] == "not_found" and "page" not in gone
    [logged] = ask(client, token, "write_log", items=[{"kind": "waist", "details": {"value": 84}}])["results"]
    asked = ask(client, token, "edit_entry", kind="measurement", entry_id=logged["id"], value=85)
    assert "error" in asked and asked["entry"]["id"] == logged["id"] and "page" not in asked  # it has what to send
    choose(uid, False, False)
    private = ask(client, token, "write_log", kind="context", details={"text": "Left knee is sore"})
    assert private["error"] == "not_allowed" and "page" not in private
