"""See a page as a person would, and check it: python tools/ui_capture.py <target> [options]

Targets:
  app            Starts Spotter in-process on 127.0.0.1 with a temporary SQLite database built by the migrations
                 and two seeded accounts: "full" (evals/four_weeks.py: four weeks of everything and three goals, the
                 28 days ending today) and "new" (an empty account). Captures the public pages, each signed-in page
                 as each account, and the not-found page. Signed in by a session cookie the tool signs itself: no
                 sign-in provider is called, and the provider functions are replaced so nothing can call one.
  file <path>    A page on disk (an .html file, or a folder holding index.html), served from its folder on
                 127.0.0.1 with the live site's page headers, the Content-Security-Policy included, so the page is
                 judged under the same rules it would meet live. --no-headers serves it bare.
  url <address>  A server already running on this machine (127.0.0.1, localhost or ::1 only).
  --switched     app only: SWITCHED_PAGES in place of the daily ones. The full account also gets private notes (active,
                 ended, replaced and deleted), and the pages are: Settings, goals, routines, the notes page, a note's delete page, the new
                 account's notes page with both choices off, and the import page: empty, a file picked into its
                 mapping step (an unrecognised file, and a Hevy file with exercise names to choose), a staged
                 file's preview and its held days; then a published import, its undo's first step, an import
                 partly undone, and a third account, the owner, on the owner's Accounts page with the shape of an
                 unrecognised file all 3 accounts brought. A picked file is picked after the page loads, in each
                 view with scripts on; with scripts off the page is captured as it loads.
                 The pages of a link (/view) are the view- ones, on a fourth account, "record", with 60 weeks of
                 everything written straight to the switched stores and ending today (switched_record), and on the
                 new account. Take them at 320 and 390 px too: --pages view- --views narrow-day,narrow-night,
                 wide-phone-day,wide-phone-night,laptop-day.
  --self-test    Runs the checks on a page with one planted fault per check and on a clean page, and says whether
                 each check goes red on its fault and stays green on the clean page.
  --copy <words> file and url: also clicks every copy button ([data-copy-for] or [data-copy]) on a phone, twice:
                 once with the clipboard allowed, where what was copied must be the text the button names and one of
                 the words file's copy lines; once with the clipboard refused (writeText rejects, execCommand fails),
                 where the text the button names must end up selected, so a person can copy it by hand. A button
                 inside a hidden part is first reached by going to the address of its nearest ancestor with an id.
                 The words file holds each copy line as a "#### copy:<name>" heading over a ```text block.

Each page is taken in each view (default: phone-day, phone-night, laptop-day, laptop-night, phone-day-noscript;
phone is 375 x 812, narrow 320 x 640, wide-phone 390 x 844, laptop 1280 x 800, night is prefers-color-scheme: dark,
noscript is JavaScript off). For each
it saves the full page as full.png, and the screens a person scrolls through as 01.png, 02.png, ...: the page
scrolled one screen at a time, each overlapping the last by OVERLAP px, so a fixed bar hides no strip of the page.
Read the slices: a very tall picture loses detail when read, and full.png shows a fixed bar only once. Animations are stopped and reduced motion is asked for, so two runs of
the same page give the same pictures. Every request that is not to this machine is refused and reported.

Faults (red; the run exits 1 when any page has one):
  overflow      an element crosses the right edge of the screen, or the page scrolls sideways
  contrast      text under WCAG AA against the background it sits on (4.5:1, large text 3:1). Read from the DOM:
                text over a gradient or an image with no solid colour under it is "not measured"; a pattern over a
                solid colour is measured against the colour; text placed over another element's background by
                positioning is measured against its own ancestors. The picture is the check there.
  console       a console error or an uncaught script error
  csp           a Content-Security-Policy violation the page reported
  requests      a request that failed or answered 400 or more (the page's own address excepted, which is held to
                its expected status), or a request to another machine
  fonts         a web font that failed to load
  other font    text drawn in a font that is neither body's nor one the page's own sheets load: read from the browser, so
                a button left in Arial, or a letter the font has not got, is seen, inside a closed fold too
  status        the page answered a status other than the one expected (200; 404 for the not-found page), or a
                signed-in page ended on /, /sign-in or /consent: its cookie did not sign it in
  copy          with --copy: a copy button copied other than the text it names, or a line not in the words file,
                or left nothing selected when the clipboard was refused, or could not be reached
Notes (reported, never red, since a rule's reach is the owner's call):
  radius        elements with rounded corners
  off-token     colours in use that are none of the page's own colour tokens (the custom properties its
                stylesheets declare, resolved in the current view)
  fonts used    the first family of each piece of visible text, with a count
  h1            the number of h1 elements

Output: report.md (read this first), report.json, and one folder per page and view, in --out (default: a new
folder under the system temp folder, printed at the end). The seeded accounts' dates move with today, so the
pictures of the app change from one day to the next; compare runs from the same day.

It is a tool, not a test: the browser never runs in the test suite. It sends nothing anywhere but 127.0.0.1.
Playwright and its Chromium come from requirements-dev.txt and `python -m playwright install chromium`.
"""

import argparse
import base64
import functools
import http.server
import json
import logging
import secrets
import shutil
import socket
import sys
import tempfile
import threading
import time
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from urllib.parse import urlparse

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:  # run as a script from anywhere: the app and the evals import from the repo root
    sys.path.insert(0, str(ROOT))

from app.config import LOCAL_HOSTS  # noqa: E402

HOST = "127.0.0.1"
OVERLAP = 120  # px each slice repeats of the last: taller than the app's fixed tab bar
SIGNED_OUT_PATHS = ("/", "/sign-in", "/consent")
START_TIMEOUT = 30
PAGE_TIMEOUT_MS = 30_000

# name: (width, height, night, scripts)
VIEWS = {
    "phone-day": (375, 812, False, True),
    "phone-night": (375, 812, True, True),
    "laptop-day": (1280, 800, False, True),
    "laptop-night": (1280, 800, True, True),
    "phone-day-noscript": (375, 812, False, False),
    "phone-night-noscript": (375, 812, True, False),
    "laptop-day-noscript": (1280, 800, False, False),
    "narrow-day": (320, 640, False, True),
    "narrow-night": (320, 640, True, True),
    "wide-phone-day": (390, 844, False, True),
    "wide-phone-night": (390, 844, True, True),
}
DEFAULT_VIEWS = ("phone-day", "phone-night", "laptop-day", "laptop-night", "phone-day-noscript")
FAULTS = ("overflow", "contrast", "console", "csp", "requests", "fonts", "other font", "status", "copy")

# The public pages, then each signed-in page as each account: (name, account or None, address, expected status).
APP_PAGES = (
    ("home", None, "/", 200),
    ("setup", None, "/setup", 200),
    ("hi", None, "/hi", 200),
    ("faq", None, "/faq", 200),
    ("why", None, "/why", 200),
    ("what-it-can-do", None, "/what-it-can-do", 200),
    ("food-photos", None, "/food-photos", 200),
    ("sign-in", None, "/sign-in", 200),
    ("privacy", None, "/privacy", 200),
    ("health-data", None, "/health-data", 200),
    ("terms", None, "/terms", 200),
    ("not-found", None, "/no-such-page", 404),
    ("full-today", "full", "/today", 200),
    ("full-progress", "full", "/progress", 200),
    ("full-lift", "full", "/progress/back-squat", 200),
    ("full-goals", "full", "/goals", 200),
    ("full-foods", "full", "/foods", 200),
    ("full-routines", "full", "/routines", 200),
    ("full-settings", "full", "/settings", 200),
    # The delete page a delete through the assistant links to (BACKLOG DELETE-LINK): {kind} is the full account's
    # newest live row of that kind, filled once the four weeks are seeded (entry_ids).
    ("full-delete-session", "full", "/entries/lift_session/{lift_session}/delete", 200),
    ("full-delete-food", "full", "/entries/food_entry/{food_entry}/delete", 200),
    ("full-delete-account", "full", "/settings/delete", 200),
    ("full-not-found", "full", "/no-such-page", 404),
    ("new-settings", "new", "/settings", 200),
    ("new-today", "new", "/today", 200),
    ("new-progress", "new", "/progress", 200),
    ("new-goals", "new", "/goals", 200),
    ("full-tracked", "full", "/tracked", 200),
    ("new-tracked", "new", "/tracked", 200),
)
# With --switched: the pages the rebuild's later stages draw, plans and private notes. {note} is the full account's
# newest live note (switched_notes).
SWITCHED_PAGES = (
    ("full-settings", "full", "/settings", 200),
    ("full-goals", "full", "/goals", 200),
    ("full-routines", "full", "/routines", 200),
    ("full-notes", "full", "/settings/context", 200),
    ("full-delete-note", "full", "/entries/context/{note}/delete", 200),
    ("new-notes", "new", "/settings/context", 200),
    # The import page (Stage 9): empty, then a staged file's preview and its held days. {batch}: switched_import's.
    ("full-import", "full", "/settings/import", 200),
    # A fifth element is a file picked into the page's file input once it loads (PICKS): the mapping step.
    ("full-import-map", "full", "/settings/import", 200, "tests/fixtures/imports/weights.json"),
    ("full-import-names", "full", "/settings/import", 200, "tests/fixtures/imports/hevy_workouts.csv"),
    ("full-import-preview", "full", "/settings/import?batch={batch}", 200),
    ("full-import-review", "full", "/settings/import?batch={batch}&review=1", 200),
    # Stage 9, P5: a published import, its undo's first step, and an import undone with one entry kept. The empty
    # import page above lists them. The owner's Accounts page with the shapes 3 accounts brought.
    ("full-import-published", "full", "/settings/import?batch={published}", 200),
    ("full-import-undo", "full", "/settings/import?batch={published}&undo=1", 200),
    ("full-import-undone", "full", "/settings/import?batch={undone}", 200),
    ("owner-accounts", "owner", "/owner/accounts", 200),
    # A person's own exercises (Stage 9, PX-B): the page with one of each kind, a hidden one, a name, and a lift for each thing
    # it says of muscles, then empty;
    # an own lift's page at its own slug.
    ("full-exercises", "full", "/settings/exercises", 200),
    ("new-exercises", "new", "/settings/exercises", 200),
    ("full-own-lift", "full", "/progress/zorbo-sled-drive", 200),
    # A lift's page in its other shapes: muscles an assistant worked out, a hold, a lift with nothing logged.
    ("full-estimated-lift", "full", "/progress/zorbo-fly", 200),
    ("record-hold", "record", "/progress/plank", 200),
    ("new-lift", "new", "/progress/bench-press", 200),
    # The page of a link (Stage 10), on the record account. {past}, {goal} and {own} are switched_record's.
    ("view-body", "record", "/view?show=body", 200),
    ("view-body-year", "record", "/view?show=body&over=1y", 200),
    ("view-area", "record", "/view?show=area:thighs", 200),
    ("view-today", "record", "/view", 200),
    ("view-past-day", "record", "/view?on={past}", 200),
    ("view-week", "record", "/view?on={past_week},{past}", 200),
    ("view-lift", "record", "/view?show=lift:bench-press", 200),
    ("view-goal", "record", "/view?show=goal:{goal}", 200),
    ("view-goals", "record", "/view?show=goals", 200),
    ("view-lifts", "record", "/view?show=progress", 200),
    ("view-trends", "record", "/view?show=trends", 200),
    ("view-tape", "record", "/view?show=waist", 200),
    ("view-by-number", "record", "/view?show=lift:bench-press~sleep", 200),
    ("view-by-weekday", "record", "/view?show=food~weekday", 200),
    ("view-two", "record", "/view?show=waist,weight&over=1y", 200),
    ("view-ten", "record", "/view?show=weight,waist,sleep,food,protein,lift:back-squat,lift:own:{own},steps,"
                           "activity:run,resting-heart-rate", 200),
    ("view-unread", "record", "/view?show=no-such-name", 404),
    ("view-new-body", "new", "/view?show=body", 200),
    ("view-new-today", "new", "/view", 200),
    # A day or a number still to come, two groups of days, and a week or 4 against the time before.
    ("view-ahead", "record", "/view?show=weight~to-{ahead}", 200),
    ("view-when", "record", "/view?show=lift:bench-press~at:120", 200),
    ("view-by-workouts", "record", "/view?show=food~workouts", 200),
    ("view-before", "record", "/view?show=food~before&over=4w", 200),
    # What was said of a set, a workout and a run, and what was going on then (contracts figures-phase-2 and -3).
    ("view-inside", "record", "/view?show=lift:bench-press~inside", 200),
    ("view-sides", "record", "/view?show=lift:barbell-row~left-right", 200),
    ("view-reps-left", "record", "/view?show=lift:bench-press~reps-left", 200),
    ("view-rest", "record", "/view?show=lift:bench-press~rest", 200),
    ("view-hard-sets", "record", "/view?show=sets~near-failure", 200),
    ("view-next", "record", "/view?show=lift:bench-press~next:5", 200),
    ("view-length", "record", "/view?show=workouts~length", 200),
    ("view-start", "record", "/view?show=workouts~start", 200),
    ("view-load", "record", "/view?show=workouts~load", 200),
    ("view-gear", "record", "/view?show=activity:run~gear", 200),
    ("view-grades", "record", "/view?show=climbs~grade", 200),
    ("view-days-since", "record", "/view?show=workouts~days-since", 200),
    ("view-weeks-kept", "record", "/view?show=workouts~weeks-kept", 200),
    ("view-first-last", "record", "/view?show=lift:bench-press~first-last", 200),
    ("view-around", "record", "/view?show=sleep~around:event-{flu}", 200),
    ("view-each", "record", "/view?show=food~each:event-{trip}", 200),
    ("view-beside", "record", "/view?show=weight~beside:event-{cut}.event-{cut_before}", 200),
    ("view-range", "record", "/view?show=sleep~usual-range", 200),
    ("view-rate", "record", "/view?show=food~rate:-0.25", 200),
    ("view-weekend", "record", "/view?show=food~weekend-and-week", 200),
    ("view-per-kilo", "record", "/view?show=protein~per-kilo", 200),
    ("view-race", "record", "/view?show=activity:run~race:10", 200),
    ("view-energy", "record", "/view?show=energy", 200),
    # The person's own pages with the long record on them. {waits}: the day of a set that waits for their yes.
    ("record-today", "record", "/today", 200),
    ("record-day", "record", "/day/{past}", 200),
    ("record-day-waits", "record", "/day/{waits}", 200),
    ("record-edit-ride", "record", "/entries/cardio_entry/{ride}/edit", 200),
    ("record-edit-guess", "record", "/entries/food_entry/{guess}/edit", 200),
    ("record-foods", "record", "/foods", 200),
    ("record-edit-food", "record", "/foods/{chutney}/edit", 200),
    ("record-progress", "record", "/progress", 200),
    ("record-lift", "record", "/progress/bench-press", 200),
    ("record-goals", "record", "/goals", 200),
    # The public pages, whose words say what the switched stores keep and do.
    ("switched-home", None, "/", 200),
    ("switched-hi", None, "/hi", 200),
    ("switched-privacy", None, "/privacy", 200),
    ("switched-health-data", None, "/health-data", 200),
    # The pages that are not behind a tab, in the signed-in look.
    ("full-erase", "full", "/settings/context?erase=1", 200),
    ("full-stop-health", "full", "/settings/stop-health", 200),
    ("full-delete-account", "full", "/settings/delete", 200),
    ("full-delete-session", "full", "/entries/lift_session/{lift_session}/delete", 200),
    ("full-delete-food", "full", "/entries/food_entry/{food_entry}/delete", 200),
    ("record-delete-saved", "record", "/entries/saved_food/{chutney}/delete", 200),
    # A suspended person: with every choice given, with one just taken back, and with nothing given and nothing logged.
    ("shut-given", "shut", "/today", 403),
    ("shut-saved", "shut", "/settings?saved=stop_assistant", 403),
    ("shut-bare", "shut-bare", "/today", 403),
    # The pages under Settings: recent climbs with a note, no climb yet, and a file with more names than there is room for.
    ("full-climbing", "full", "/settings/climbing", 200),
    ("new-climbing", "new", "/settings/climbing", 200),
    ("room-import", "room", "/settings/import?batch={no_room}", 200),
    ("room-exercises", "room", "/settings/exercises", 200),
    ("full-edit-session", "full", "/entries/lift_session/{lift_session}/edit", 200),
    ("full-weigh", "full", "/settings/weigh-in-confirm", 200),
    ("new-foods", "new", "/foods", 200),
    ("new-routines", "new", "/routines", 200),
    ("owner-calls", "owner", "/owner/calls", 200),
    ("owner-feedback", "owner", "/owner/feedback", 200),
)
# A picked file goes into this input; the page is captured once this part shows.
PICKS = ("#import-pick", "#import-map:not([hidden])")
SWITCHED_OWNER = "user_ui_owner"  # with --switched, a third account, the owner, for the owner's Accounts page


# ---------------------------------------------------------------- the checks, run in the page

CHECKS_JS = r"""
() => {
  const doc = document.documentElement;
  const vw = doc.clientWidth;
  const night = matchMedia('(prefers-color-scheme: dark)').matches;
  const cv = document.createElement('canvas'); cv.width = 1; cv.height = 1;
  const cx = cv.getContext('2d', {willReadFrequently: true});
  const seen = new Map();
  // Any CSS colour (oklch, color-mix, rgb ...) to [r, g, b, a] in sRGB bytes, through a 1-pixel canvas.
  function rgba(css) {
    if (seen.has(css)) return seen.get(css);
    let v;
    const m = /^rgba?\(\s*([\d.]+)[,\s]+([\d.]+)[,\s]+([\d.]+)(?:\s*[,/]\s*([\d.]+%?))?\s*\)$/.exec(css);
    if (m) {
      let a = m[4] === undefined ? 1 : (m[4].endsWith('%') ? parseFloat(m[4]) / 100 : parseFloat(m[4]));
      v = [Math.round(+m[1]), Math.round(+m[2]), Math.round(+m[3]), a];
    } else {
      cx.clearRect(0, 0, 1, 1);
      cx.fillStyle = 'rgba(0, 0, 0, 0)';
      cx.fillStyle = css;
      cx.fillRect(0, 0, 1, 1);
      const d = cx.getImageData(0, 0, 1, 1).data;
      v = [d[0], d[1], d[2], d[3] / 255];
    }
    seen.set(css, v);
    return v;
  }
  const key = c => c[3] === 0 ? 'transparent' : `${c[0]},${c[1]},${c[2]},${Math.round(c[3] * 100) / 100}`;
  const show = c => c[3] >= 1 ? '#' + c.slice(0, 3).map(n => n.toString(16).padStart(2, '0')).join('')
                              : `rgba(${c[0]}, ${c[1]}, ${c[2]}, ${Math.round(c[3] * 100) / 100})`;
  function over(top, under) {
    const a = top[3];
    return [0, 1, 2].map(i => top[i] * a + under[i] * (1 - a)).concat([1]);
  }
  function lum(c) {
    const f = v => { v /= 255; return v <= 0.04045 ? v / 12.92 : Math.pow((v + 0.055) / 1.055, 2.4); };
    return 0.2126 * f(c[0]) + 0.7152 * f(c[1]) + 0.0722 * f(c[2]);
  }
  function ratio(a, b) {
    const x = lum(a), y = lum(b);
    return (Math.max(x, y) + 0.05) / (Math.min(x, y) + 0.05);
  }
  function name(el) {
    const part = e => {
      let s = e.tagName.toLowerCase();
      if (e.id) return s + '#' + e.id;
      const cls = [...e.classList].slice(0, 2);
      return cls.length ? s + '.' + cls.join('.') : s;
    };
    const parts = [];
    for (let e = el; e && e !== doc && parts.length < 3; e = e.parentElement) {
      parts.unshift(part(e));
      if (e.id) break;
    }
    return parts.join(' > ');
  }
  function hidden(el, cs, r) {
    if (r.width === 0 || r.height === 0) return true;
    if (!el.checkVisibility({opacityProperty: true, visibilityProperty: true})) return true;
    if (cs.clip === 'rect(0px, 0px, 0px, 0px)' || /inset\(50%/.test(cs.clipPath)) return true;
    return r.width <= 1 && r.height <= 1;
  }
  function ownText(el) {
    let t = '';
    for (const n of el.childNodes) if (n.nodeType === 3) t += n.nodeValue;
    return t.replace(/\s+/g, ' ').trim();
  }

  // The page's own colour tokens: every custom property its stylesheets declare, resolved here and now.
  const names = new Set();
  function walk(rules) {
    for (const rule of rules) {
      if (rule.style) for (const p of rule.style) if (p.startsWith('--')) names.add(p);
      if (rule.cssRules) walk(rule.cssRules);
    }
  }
  for (const sheet of document.styleSheets) { try { walk(sheet.cssRules); } catch (e) {} }
  const tokens = new Set();
  for (const host of [doc, document.body]) {
    if (!host) continue;
    const cs = getComputedStyle(host);
    for (const n of names) {
      const raw = cs.getPropertyValue(n).trim();
      if (raw && CSS.supports('color', raw)) tokens.add(key(rgba(raw)));
    }
  }

  const rootCs = getComputedStyle(doc);
  const canvasColour = night && /dark/.test(rootCs.colorScheme) ? [18, 18, 18, 1] : [255, 255, 255, 1];
  function background(el) {
    const layers = [];
    for (let e = el; e; e = e.parentElement) {
      const s = getComputedStyle(e);
      const c = rgba(s.backgroundColor);
      // A pattern over a solid colour is measured against the colour; a picture or gradient alone is not measured.
      if (s.backgroundImage && s.backgroundImage !== 'none' && c[3] < 1) return null;
      if (c[3] > 0) { layers.push(c); if (c[3] >= 1) break; }
    }
    let base = canvasColour;
    for (let i = layers.length - 1; i >= 0; i--) base = over(layers[i], base);
    return base;
  }

  const out = {overflow: [], contrast: [], unmeasured: [], unmeasuredCount: 0, radius: [], radiusCount: 0, offToken: {},
               fontsUsed: {}, h1: document.querySelectorAll('h1').length, tokenCount: tokens.size,
               sideways: doc.scrollWidth > vw + 1 ? doc.scrollWidth : 0, viewportWidth: vw};
  const crossing = new Set();
  function note(prop, c, el) {
    if (c[3] === 0 || tokens.has(key(c))) return;
    const k = show(c);
    const entry = out.offToken[k] || (out.offToken[k] = {count: 0, example: name(el) + ' ' + prop});
    entry.count += 1;
  }
  for (const el of document.body ? document.body.querySelectorAll('*') : []) {
    const cs = getComputedStyle(el);
    const r = el.getBoundingClientRect();
    if (hidden(el, cs, r)) continue;

    // overflow: crosses the right edge, and no scroller of its own (html and body aside) holds it
    if (r.left < vw - 1 && r.right > vw + 1) {
      let held = false;
      for (let a = el.parentElement; a && a !== document.body && a !== doc; a = a.parentElement) {
        const s = getComputedStyle(a);
        if (/(auto|scroll|hidden|clip)/.test(s.overflowX) && a.getBoundingClientRect().right <= vw + 1) {
          held = true; break;
        }
      }
      if (!held) {
        crossing.add(el);
        if (!crossing.has(el.parentElement))
          out.overflow.push({element: name(el), right: Math.round(r.right), width: Math.round(r.width)});
      }
    }

    // radius
    const radii = [cs.borderTopLeftRadius, cs.borderTopRightRadius, cs.borderBottomRightRadius,
                   cs.borderBottomLeftRadius];
    if (radii.some(v => v !== '0px')) {
      out.radiusCount += 1;
      if (out.radius.length < 12) out.radius.push({element: name(el), radius: cs.borderRadius});
    }

    // colours in use
    const fill = rgba(cs.backgroundColor);
    note('background', fill, el);
    for (const side of ['Top', 'Right', 'Bottom', 'Left']) {
      if (parseFloat(cs['border' + side + 'Width']) > 0 && cs['border' + side + 'Style'] !== 'none')
        note('border', rgba(cs['border' + side + 'Color']), el);
    }
    if (el instanceof SVGGeometryElement || el instanceof SVGTextContentElement) {
      if (cs.fill && cs.fill !== 'none' && !cs.fill.startsWith('url')) note('fill', rgba(cs.fill), el);
      if (cs.stroke && cs.stroke !== 'none' && !cs.stroke.startsWith('url')) note('stroke', rgba(cs.stroke), el);
    }

    const text = ownText(el);
    if (!text) continue;
    const fg = rgba(cs.color);
    note('text', fg, el);
    const family = cs.fontFamily.split(',')[0].trim().replace(/^["']|["']$/g, '');
    out.fontsUsed[family] = (out.fontsUsed[family] || 0) + 1;

    // contrast
    if (el.matches(':disabled, [aria-disabled="true"]') || el.closest('[aria-hidden="true"]')) continue;
    const bg = background(el);
    if (bg === null || fg[3] === 0) {
      out.unmeasuredCount += 1;
      if (out.unmeasured.length < 12) out.unmeasured.push({element: name(el), text: text.slice(0, 40)});
      continue;
    }
    const seenFg = over(fg, bg);
    const size = parseFloat(cs.fontSize);
    const large = size >= 24 || (size >= 18.66 && parseInt(cs.fontWeight, 10) >= 700);
    const need = large ? 3 : 4.5;
    const got = ratio(seenFg, bg);
    if (got < need)
      out.contrast.push({element: name(el), text: text.slice(0, 40), ratio: Math.round(got * 100) / 100,
                         need, colour: show(fg), background: show(bg)});
  }
  out.webFonts = [...document.fonts].map(f => ({family: f.family.replace(/^["']|["']$/g, ''), weight: f.weight,
                                                style: f.style, status: f.status}));
  return out;
}
"""

# Collects the page's own CSP reports. Playwright injects it, so the page's policy does not apply to it.
CSP_LISTENER_JS = """
window.__spotterCsp = [];
document.addEventListener('securitypolicyviolation', e => window.__spotterCsp.push(
  {directive: e.effectiveDirective, blocked: e.blockedURI, source: e.sourceFile, line: e.lineNumber}));
"""

LOAD_FONTS_JS = "() => document.fonts.ready.then(() => document.fonts.size)"
# Every fold open, then [the page's own font, what is styled in another]: one line for each element that holds words.
FAMILIES_JS = """() => { document.querySelectorAll('details').forEach(d => { d.open = true; });
  const first = e => getComputedStyle(e).fontFamily.split(',')[0].trim().replace(/^["']|["']$/g, '');
  const own = [first(document.body), ...[...document.fonts].map(f => f.family.replace(/^["']|["']$/g, ''))], says = e => [...e.childNodes].some(n => n.nodeType === 3 && n.textContent.trim());
  const held = [...document.body.querySelectorAll('*')].filter(e => !e.matches('script, style, template, noscript, title')
    && (says(e) || e.matches('input, select, textarea, button')) && !own.includes(first(e)));
  return [own, held.map(e => `${first(e)}: <${e.localName}> "${e.textContent.trim().slice(0, 40)}"`)]; }"""


def other_fonts(page) -> list[str]:
    """The words of the page in a font it does not own, by style and as the browser drew them."""
    own, styled = page.evaluate(FAMILIES_JS)
    page.evaluate(LOAD_FONTS_JS)
    browser = page.context.new_cdp_session(page)
    browser.send("DOM.enable")
    browser.send("CSS.enable")
    found, waiting = list(styled), [browser.send("DOM.getDocument", {"depth": -1, "pierce": True})["root"]]
    while waiting:
        node = waiting.pop()
        inside = [*node.get("children", ()), *node.get("shadowRoots", ()), *node.get("pseudoElements", ())]
        waiting += inside
        said = " ".join(n["nodeValue"].strip() for n in inside if n["nodeType"] == 3).strip()
        if node["nodeName"] in ("HEAD", "SCRIPT", "STYLE") or not (said or node.get("pseudoType")):
            continue
        drawn = browser.send("CSS.getPlatformFontsForNode", {"nodeId": node["nodeId"]})["fonts"]
        found += [f"{font['familyName']} drew {font['glyphCount']:.0f} of <{node['nodeName'].lower()}> \"{said[:40]}\""
                  for font in drawn if not font["familyName"].startswith(tuple(own))]
    browser.detach()
    return list(dict.fromkeys(found))


# ---------------------------------------------------------------- one capture

@dataclass
class Capture:
    page: str
    view: str
    address: str
    status: int | None = None
    expected: int = 200
    final: str = ""
    faults: dict = field(default_factory=lambda: {name: [] for name in FAULTS})
    notes: dict = field(default_factory=dict)
    pictures: list = field(default_factory=list)

    @property
    def red(self) -> bool:
        return any(self.faults.values())


def local(url: str) -> bool:
    parsed = urlparse(url)
    if parsed.scheme in ("data", "blob", "about"):
        return True
    return parsed.scheme in ("http", "https") and (parsed.hostname or "").strip("[]").lower() in LOCAL_HOSTS


def capture(browser, address: str, page_name: str, view: str, out: Path, expected: int = 200,
            cookies: list | None = None, picked: str | None = None) -> Capture:
    """One page in one view. A page given cookies is a signed-in page, held to not ending signed out. picked: a file
    (from the repo root) put into PICKS' input once the page loads, with scripts on, and waited on as PICKS says."""
    width, height, night, scripts = VIEWS[view]
    phone = width < 600
    context = browser.new_context(viewport={"width": width, "height": height}, color_scheme="dark" if night else "light",
                                  reduced_motion="reduce", java_script_enabled=scripts, is_mobile=phone,
                                  has_touch=phone, device_scale_factor=1, service_workers="block")
    if cookies:
        context.add_cookies(cookies)
    result = Capture(page_name, view, address, expected=expected)
    outside: list[str] = []

    def refuse_outside(route):
        if local(route.request.url):
            route.continue_()
        else:
            outside.append(route.request.url)
            route.abort("blockedbyclient")

    context.route("**/*", refuse_outside)
    context.add_init_script(CSP_LISTENER_JS)
    page = context.new_page()
    console: list[tuple[str, str]] = []
    errors: list[str] = []
    retried = None
    failed: list[str] = []
    page.on("console", lambda m: console.append((m.text, m.location.get("url", ""))) if m.type == "error" else None)
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.on("requestfailed", lambda r: None if r.url in outside else failed.append(f"{r.url} ({r.failure})"))

    def answered(response):
        if response.request.is_navigation_request() and response.request.frame == page.main_frame:
            return
        if response.status >= 400:
            failed.append(f"{response.url} ({response.status})")

    page.on("response", answered)
    try:
        try:
            response = page.goto(address, wait_until="load", timeout=PAGE_TIMEOUT_MS)
        except Exception as exc:  # noqa: BLE001 - only a failed connection is tried again, once
            if "net::ERR_CONNECTION" not in str(exc):
                raise
            # A failed connection to the local server says nothing of the page: one more try, and it is noted.
            retried = str(exc).splitlines()[0][:200]
            response = page.goto(address, wait_until="load", timeout=PAGE_TIMEOUT_MS)
        result.status = response.status if response is not None else None
        result.final = page.url
        try:
            page.wait_for_load_state("networkidle", timeout=5_000)
        except Exception:  # noqa: BLE001 - a page still busy after 5 s is captured as it stands
            pass
        if picked and scripts:
            page.set_input_files(PICKS[0], str(ROOT / picked))
            page.wait_for_selector(PICKS[1], timeout=PAGE_TIMEOUT_MS)
        page.evaluate(LOAD_FONTS_JS)
        found = page.evaluate(CHECKS_JS)
        csp = page.evaluate("() => window.__spotterCsp || []") if scripts else []
        folder = out / page_name / view
        folder.mkdir(parents=True, exist_ok=True)
        full = folder / "full.png"
        page.screenshot(path=str(full), full_page=True, animations="disabled", caret="hide")
        result.pictures.append(str(full.relative_to(out)))
        total = page.evaluate("() => Math.max(document.documentElement.scrollHeight, document.body ? "
                              "document.body.scrollHeight : 0)")
        tops = list(range(0, max(1, total - height + 1), height - OVERLAP))
        if total > height and tops[-1] != total - height:
            tops.append(total - height)
        for i, top in enumerate(tops):
            page.evaluate("y => window.scrollTo({top: y, behavior: 'instant'})", top)
            part = folder / f"{i + 1:02d}.png"
            page.screenshot(path=str(part), animations="disabled", caret="hide")
            result.pictures.append(str(part.relative_to(out)))
        result.faults["other font"] += other_fonts(page)
    except Exception as exc:  # noqa: BLE001 - a page that cannot be taken is a fault of its own, not a crash
        result.faults["status"].append(f"the page could not be taken: {type(exc).__name__}: {str(exc)[:300]}")
        context.close()
        return result
    context.close()

    if result.status != expected:
        result.faults["status"].append(f"answered {result.status}, expected {expected}")
    ended = urlparse(result.final).path
    if cookies and ended in SIGNED_OUT_PATHS:
        result.faults["status"].append(f"ended on {ended}: the cookie did not sign this page in")
    if found["sideways"]:
        result.faults["overflow"].append(f"the page scrolls sideways: {found['sideways']} px wide at "
                                         f"{found['viewportWidth']} px")
    result.faults["overflow"] += [f"{o['element']}: right edge at {o['right']} px ({o['width']} px wide)"
                                  for o in found["overflow"]]
    result.faults["contrast"] += [f"{c['element']} \"{c['text']}\": {c['ratio']}:1, needs {c['need']}:1 "
                                  f"({c['colour']} on {c['background']})" for c in found["contrast"]]
    # The browser logs the page's own error status as a console error; the status check holds that status.
    own = response.url if response is not None else address
    result.faults["console"] += [text for text, where in console
                                 if not (where == own and text.startswith("Failed to load resource"))]
    result.faults["console"] += [f"uncaught: {e}" for e in errors]
    result.faults["csp"] += [f"{v['directive']} blocked {v['blocked'] or 'inline'}"
                             + (f" ({v['source']}:{v['line']})" if v.get("source") else "") for v in csp]
    result.faults["requests"] += failed + [f"refused, not this machine: {u}" for u in outside]
    result.faults["fonts"] += [f"{f['family']} {f['weight']} {f['style']}: {f['status']}"
                               for f in found["webFonts"] if f["status"] == "error"]
    result.notes = {
        "radius": {"count": found["radiusCount"], "examples": found["radius"]},
        "off_token": {"tokens_found": found["tokenCount"],
                      "colours": dict(sorted(found["offToken"].items(), key=lambda kv: -kv[1]["count"]))},
        "fonts_used": dict(sorted(found["fontsUsed"].items(), key=lambda kv: -kv[1])),
        "h1": found["h1"],
        "contrast_not_measured": {"count": found["unmeasuredCount"], "examples": found["unmeasured"]},
    }
    if retried:
        result.notes["retried"] = f"the first try did not connect ({retried})"
    if not scripts:
        result.notes["csp_reports"] = "not collected with scripts off; console errors still are"
    return result


# ---------------------------------------------------------------- the copy buttons

def words_lines(path: Path) -> dict[str, str]:
    """The words file's copy lines: each "#### copy:<name>" heading and the ```text block under it."""
    import re

    text = Path(path).read_text(encoding="utf-8")
    return dict(re.findall(r"^#### copy:(\S+)\s*\n.*?^```text\n(.*?)\n^```", text, re.S | re.M))


COPY_BUTTONS_JS = "() => document.querySelectorAll('[data-copy-for], [data-copy]').length"
# What the nth button says it copies: the text of the element it names, or its own data-copy.
COPY_NAMED_JS = """i => { const b = document.querySelectorAll('[data-copy-for], [data-copy]')[i];
  const from = b.dataset.copyFor ? document.getElementById(b.dataset.copyFor) : null;
  return {label: (b.getAttribute('aria-label') || b.textContent || '').trim().slice(0, 40),
          named: from ? from.textContent : b.dataset.copy, target: b.dataset.copyFor || null,
          seen: b.checkVisibility({opacityProperty: true, visibilityProperty: true})}; }"""
# A hidden button is reached the way a link reaches it: the address of its nearest ancestor with an id.
COPY_REACH_JS = """i => { const b = document.querySelectorAll('[data-copy-for], [data-copy]')[i];
  for (let e = b.parentElement; e; e = e.parentElement) if (e.id) { location.hash = e.id; return e.id; }
  return null; }"""
# The clipboard refused: writeText rejects as a frame refuses it, and the old way fails.
REFUSE_JS = """
if (navigator.clipboard) navigator.clipboard.writeText = () => Promise.reject(new DOMException('refused', 'NotAllowedError'));
document.execCommand = () => false;
"""
# The clipboard allowed: what the page hands to writeText is kept as it was handed, before the system clipboard
# rewrites its line ends (Windows stores CRLF), so the page's own text is held byte for byte.
RECORD_JS = """
if (navigator.clipboard) { const write = navigator.clipboard.writeText.bind(navigator.clipboard);
  navigator.clipboard.writeText = t => { window.__spotterCopied = String(t); return write(t); }; }
"""


def copy_check(browser, address: str, page_name: str, words: dict[str, str]) -> Capture:
    """Every copy button on the page, clicked with the clipboard allowed and refused, on a phone in day light."""
    result = Capture(page_name, "copy", address)
    width, height = VIEWS["phone-day"][:2]
    copied_names: set[str] = set()
    origin = "{0.scheme}://{0.netloc}".format(urlparse(address))
    buttons = 0
    for refused in (False, True):
        context = browser.new_context(viewport={"width": width, "height": height}, is_mobile=True, has_touch=True,
                                      reduced_motion="reduce", device_scale_factor=1, service_workers="block")
        context.route("**/*", lambda route: route.continue_() if local(route.request.url)
                      else route.abort("blockedbyclient"))
        if refused:
            context.add_init_script(REFUSE_JS)
        else:
            context.grant_permissions(["clipboard-read", "clipboard-write"], origin=origin)
            context.add_init_script(RECORD_JS)
        page = context.new_page()
        try:
            page.goto(address, wait_until="load", timeout=PAGE_TIMEOUT_MS)
            buttons = page.evaluate(COPY_BUTTONS_JS)
            for i in range(buttons):
                page.goto(address, wait_until="load", timeout=PAGE_TIMEOUT_MS)
                info = page.evaluate(COPY_NAMED_JS, i)
                where = f"button {i + 1} \"{info['label']}\"" + (f" (#{info['target']})" if info["target"] else "")
                if not info["seen"]:
                    page.evaluate(COPY_REACH_JS, i)
                    page.wait_for_timeout(150)
                    info = page.evaluate(COPY_NAMED_JS, i)
                    if not info["seen"]:
                        result.faults["copy"].append(f"{where}: hidden, and its part's address does not show it")
                        continue
                button = page.locator("[data-copy-for], [data-copy]").nth(i)
                if refused:
                    page.evaluate("() => window.getSelection().removeAllRanges()")
                    button.click()
                    page.wait_for_timeout(150)
                    chosen = page.evaluate("() => window.getSelection().toString()")
                    if chosen != info["named"]:
                        result.faults["copy"].append(f"{where}, clipboard refused: selected {chosen[:60]!r}, not the "
                                                     "text it names")
                    continue
                page.evaluate("() => navigator.clipboard.writeText('').then(() => { window.__spotterCopied = null; })")
                button.click()
                page.wait_for_timeout(150)
                handed = page.evaluate("() => window.__spotterCopied")
                # The system clipboard's own line ends are read back as the page's: only CRLF, nothing else.
                held = page.evaluate("() => navigator.clipboard.readText()").replace("\r\n", "\n")
                got = handed if handed is not None else held
                if handed is not None and held != handed:
                    result.faults["copy"].append(f"{where}: the page handed {handed[:60]!r} but the clipboard holds "
                                                 f"{held[:60]!r}")
                if got != info["named"]:
                    result.faults["copy"].append(f"{where}: copied {got[:60]!r}, not the text it names "
                                                 f"{(info['named'] or '')[:60]!r}")
                name = next((n for n, line in words.items() if line == got), None)
                if name is None:
                    result.faults["copy"].append(f"{where}: copied {got[:60]!r}, which is no copy line of the words "
                                                 "file")
                else:
                    copied_names.add(name)
        except Exception as exc:  # noqa: BLE001 - a page that cannot be clicked through is a fault of its own
            result.faults["copy"].append(f"the check could not run: {type(exc).__name__}: {str(exc)[:300]}")
        context.close()
    result.status = 200
    result.notes = {"copy": {"buttons": buttons, "lines_copied": sorted(copied_names),
                             "lines_not_copied_here": sorted(set(words) - copied_names)}}
    return result


def capture_all(targets: list[tuple], views: list[str], out: Path,
                words: dict[str, str] | None = None) -> list[Capture]:
    """Each target is (name, address, expected status, cookies or None[, a file to pick, as capture's picked])."""
    from playwright.sync_api import sync_playwright

    results = []
    with sync_playwright() as p:
        browser = p.chromium.launch()
        try:
            for page_name, address, expected, cookies, *picked in targets:
                for view in views:
                    one = capture(browser, address, page_name, view, out, expected, cookies, *picked)
                    print(f"{'RED  ' if one.red else 'green'}  {page_name} {view}", flush=True)
                    results.append(one)
                if words is not None:
                    one = copy_check(browser, address, page_name, words)
                    print(f"{'RED  ' if one.red else 'green'}  {page_name} copy", flush=True)
                    results.append(one)
        finally:
            browser.close()
    return results


# ---------------------------------------------------------------- the report

def report(results: list[Capture], out: Path, target: str) -> str:
    red = [r for r in results if r.red]
    lines = [f"# UI capture, {datetime.now().strftime('%Y-%m-%d %H:%M')}", "",
             f"Target: {target}. Views: {', '.join(dict.fromkeys(r.view for r in results))}.",
             f"Red: {len(red)} of {len(results)} captures. Pictures are under this folder: full.png is the whole page, "
             "01.png and on are the screens a person scrolls through, each overlapping the last.", ""]
    for page_name in dict.fromkeys(r.page for r in results):
        mine = [r for r in results if r.page == page_name]
        lines += [f"## {page_name} ({mine[0].address})", "", "| View | Result | Slices |", "|---|---|---|"]
        for r in mine:
            counts = ", ".join(f"{k} {len(v)}" for k, v in r.faults.items() if v) or "green"
            slices = len([p for p in r.pictures if not p.endswith("full.png")])
            lines.append(f"| {r.view} | {'RED: ' + counts if r.red else 'green'} | {slices} |")
        lines.append("")
        ends = {urlparse(r.final).path for r in mine if r.final and r.final != r.address}
        if ends:
            lines += [f"Ended at: {', '.join(sorted(ends))}", ""]
        for r in mine:
            for kind, items in r.faults.items():
                for item in items[:8]:
                    lines.append(f"- {r.view}, {kind}: {item}")
                if len(items) > 8:
                    lines.append(f"- {r.view}, {kind}: and {len(items) - 8} more (report.json)")
        for r in mine:
            if r.view == "copy":
                c = r.notes.get("copy", {})
                lines.append(f"- copy: {c.get('buttons', 0)} buttons, each clicked with the clipboard allowed and "
                             f"refused; words lines copied: {', '.join(c.get('lines_copied', [])) or 'none'}; not "
                             f"copied on this page: {', '.join(c.get('lines_not_copied_here', [])) or 'none'}")
        first = next((r for r in mine if r.notes and r.view != "copy"), None)
        if first is not None:
            n = first.notes
            off = n["off_token"]["colours"]
            lines += ["", f"Notes ({first.view}): h1 {n['h1']}; rounded elements {n['radius']['count']}; "
                      f"colour tokens found {n['off_token']['tokens_found']}; off-token colours {len(off)}"
                      + (": " + ", ".join(f"{c} x{v['count']} ({v['example']})" for c, v in list(off.items())[:6])
                         if off else "")
                      + "; fonts used: " + (", ".join(f"{f} x{c}" for f, c in n["fonts_used"].items()) or "none")
                      + (f"; contrast not measured on {n['contrast_not_measured']['count']}"
                         if n["contrast_not_measured"]["count"] else "")]
        lines.append("")
    text = "\n".join(lines)
    (out / "report.md").write_text(text, encoding="utf-8")
    (out / "report.json").write_text(json.dumps([r.__dict__ for r in results], indent=1), encoding="utf-8")
    return text


# ---------------------------------------------------------------- serving a folder

def serve_folder(folder: Path, headers: dict[str, str] | None, bare_under: str | None = None):
    """A threaded static server for folder on 127.0.0.1 and a free port. Returns (server, base_url)."""

    class Handler(http.server.SimpleHTTPRequestHandler):
        def end_headers(self):
            if headers and not (bare_under and self.path.startswith(bare_under)):
                for k, v in headers.items():
                    self.send_header(k, v)
            super().end_headers()

        def log_message(self, *args):
            pass

    server = http.server.ThreadingHTTPServer((HOST, 0), functools.partial(Handler, directory=str(folder)))
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server, f"http://{HOST}:{server.server_address[1]}"


def page_headers() -> dict[str, str]:
    from app.web import PAGE_HEADERS

    return dict(PAGE_HEADERS)


# ---------------------------------------------------------------- the app, seeded

class _Quiet(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        return not str(record.msg).startswith(("Web sign-in disabled", "MCP endpoint disabled"))


def _no_provider(*args, **kwargs):
    raise RuntimeError("ui_capture serves no sign-in provider")


async def _no_fetch(*args, **kwargs):
    raise RuntimeError("ui_capture fetches nothing")


def run_app(page_filter: list[str] | None, views: list[str], out: Path, switched: bool = False) -> list[Capture]:
    spotter_log = logging.getLogger("spotter")
    if not spotter_log.handlers:
        handler = logging.StreamHandler()
        handler.setFormatter(logging.Formatter("%(levelname)s %(name)s: %(message)s"))
        handler.addFilter(_Quiet())
        spotter_log.addHandler(handler)
        spotter_log.setLevel(logging.ERROR)
        spotter_log.propagate = False

    import itsdangerous
    import uvicorn
    from alembic import command
    from alembic.config import Config

    from app import config, db, exercises, web, web_auth
    from app.config import Settings
    from app.main import create_app
    from app.models import User
    from app.services import consent, update_settings
    from evals.four_weeks import four_weeks

    folder = Path(tempfile.mkdtemp(prefix="spotter-ui-db-"))
    database_url = f"sqlite:///{(folder / 'ui.db').as_posix()}"
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    sock.bind((HOST, 0))
    base_url = f"http://{HOST}:{sock.getsockname()[1]}"
    secret = secrets.token_hex(32)
    # Every setting named here, none read from the environment: a real DATABASE_URL or WorkOS key in the shell is
    # never used. The sign-in values are placeholders that only switch the web pages on.
    settings = Settings(owner_user_id=SWITCHED_OWNER, authkit_domain="example.authkit.app",
                        mcp_resource_url=f"{base_url}/mcp",
                        database_url=database_url, workos_client_id="client_ui_capture",
                        workos_api_key="ui-capture-placeholder", session_secret=secret, signups_per_day=0,
                        operator_name="Example Operator", operator_city="Example City",
                        operator_state="Example State", contact_email="contact@example.com")
    for name in ("sign_in_url", "exchange", "sign_out_url"):
        setattr(web_auth, name, _no_provider)
    config.use_settings(settings)
    alembic = Config(str(ROOT / "alembic.ini"))
    alembic.attributes["database_url"] = database_url
    alembic.attributes["skip_logging"] = True
    command.upgrade(alembic, "head")
    app = create_app(settings, fetch=_no_fetch)
    with db.session_scope() as session:
        exercises.sync(session)

    accounts: dict[str, int] = {}
    now = db.utcnow()
    with db.session_scope() as session:
        for name, person in (("full", "Sam Example"), ("new", "Ari Example")):
            user = User(provider=settings.auth_provider, subject=f"user_ui_{name}", email=f"{name}@example.com",
                        name=person, time_zone="UTC", created_at=now, updated_at=now, last_seen_at=now)
            session.add(user)
            session.flush()
            agreed = consent.agree(user.id, consent.BOXES, session)
            if "error" in agreed:
                raise RuntimeError(f"the choices failed: {agreed['error']}")
            accounts[name] = user.id
    seeded = four_weeks(accounts["full"])
    if "error" in seeded:
        raise RuntimeError(f"the four weeks failed: {seeded['error']}")
    answered = update_settings(accounts["full"], {"next_step": "when_asked", "detail": None,
                                                  "missed": "straight"}, "web")
    if "error" in answered:
        raise RuntimeError(f"the answers failed: {answered['error']}")

    if switched:
        with db.session_scope() as session:
            user = User(provider=settings.auth_provider, subject=SWITCHED_OWNER, email="owner@example.com",
                        name="Owner Example", time_zone="UTC", created_at=now, updated_at=now, last_seen_at=now)
            session.add(user)
            session.flush()
            if "error" in consent.agree(user.id, consent.BOXES, session):
                raise RuntimeError("the owner's choices failed")
            accounts["owner"] = user.id
        shaped = list(accounts.values())
        with db.session_scope() as session:
            user = User(provider=settings.auth_provider, subject="user_ui_record", email="record@example.com",
                        name="Jo Example", time_zone="UTC", created_at=now, updated_at=now, last_seen_at=now,
                        calorie_target_kcal=2300, target_sessions_per_week=3)
            session.add(user)
            session.flush()
            if "error" in consent.agree(user.id, consent.BOXES, session):
                raise RuntimeError("the record's choices failed")
            accounts["record"] = user.id
        accounts.update(suspended_people(accounts["owner"], settings.auth_provider))
        ids = {**switched_notes(accounts["full"]), **switched_import(accounts["full"]),
               **switched_history(accounts["full"]), **switched_shapes(shaped), **switched_record(accounts["record"]),
               **entry_ids(accounts["full"]), **switched_room(accounts, settings.auth_provider)}
        switched_climbs(accounts["full"])
    else:
        ids = entry_ids(accounts["full"])

    def cookie_for(account: str) -> list:
        data = {web.USER: accounts[account], web.SIGNED_IN_AT: int(time.time())}
        value = itsdangerous.TimestampSigner(secret).sign(base64.b64encode(json.dumps(data).encode())).decode()
        return [{"name": web.LOCAL_SESSION_COOKIE, "value": value, "url": base_url}]

    targets = [(name, base_url + address.format(**ids), expected, cookie_for(account) if account else None, *picked)
               for name, account, address, expected, *picked in (SWITCHED_PAGES if switched else APP_PAGES)
               if not page_filter or any(f in name for f in page_filter)]
    server = uvicorn.Server(uvicorn.Config(app, log_level="warning", access_log=False, lifespan="on"))
    thread = threading.Thread(target=server.run, kwargs={"sockets": [sock]}, daemon=True)
    thread.start()
    try:
        _wait_for(base_url)
        return capture_all(targets, views, out)
    finally:
        server.should_exit = True
        thread.join(timeout=15)
        db.dispose()
        shutil.rmtree(folder, ignore_errors=True)


def switched_notes(user_id: int) -> dict[str, int]:
    """Private notes for --switched: both choices on, then an active constraint, an intention, a fact replaced by
    another, one ended and one deleted. {note}: the newest live one, for its delete page."""
    from app.services import memory

    def done(result: dict) -> dict:
        if "error" in result:
            raise RuntimeError(f"a note failed: {result['error']}")
        return result

    done(memory.set_choices(user_id, keep=True, share=True, revision=0))
    save = functools.partial(memory.save, user_id, by="web")
    done(save({"text": "Left shoulder sore on overhead pressing.", "kind": "constraint", "subject": "body",
               "body_region": "shoulders"}))
    home = done(save({"text": "Trains at home, dumbbells only.", "kind": "fact", "subject": "training"}))["id"]
    done(save({"text": "Joined a gym with a full rack.", "kind": "fact", "subject": "training", "supersedes": home}))
    ended = done(save({"text": "Prefers evening sessions.", "kind": "preference", "subject": "training"}))["id"]
    done(memory.edit(user_id, ended, {"state": "resolved", "revision": 1}, "web"))
    gone = done(save({"text": "Skips breakfast on work days.", "kind": "fact", "subject": "food"}))["id"]
    done(memory.delete(user_id, gone, "web", revision=1))
    note = done(save({"text": "Deload next week.", "kind": "intention", "subject": "training"}))["id"]
    return {"note": note}


def switched_climbs(user_id: int) -> None:
    """3 climbs for --switched, one with a note and one that counted no attempts."""
    from datetime import timedelta

    from app import db, services
    from app.services import context_activity

    today = db.utcnow().date()
    for ago, scale, grade, attempts, completed, note in ((9, "V", "V3", 2, True, None), (4, "Font", "6b+", None, False, None),
                                                         (1, "V", "V4", 3, True, "Heel hook on the last move, left hand first.")):
        kept = context_activity.record_climb(user_id, on=today - timedelta(days=ago), scale=scale, grade=grade, attempts=attempts,
                                             completed=completed, key=f"ui-climb-{ago}", approved=True)
        if note and "error" not in kept:
            kept = services.edit_entry(user_id, "climb", kept["id"], {"notes": note, "revision": 1}, "web")
        if "error" in kept:
            raise RuntimeError(f"a climb failed: {kept['error']}")


def switched_room(accounts: dict[str, int], provider: str) -> dict[str, int]:
    """A person with room for 3 more own exercises, and a file that names 5. {no_room}: that import, which waits."""
    from app import db, exercises
    from app.models import Exercise, User
    from app.services import consent, exercises_own, import_file

    now, names = db.utcnow(), ("Zorbo Press", "Zorbo Curl", "Plim Lunge", "Yorb Raise with a much longer name than most", "Quill Hold")
    with db.session_scope() as session:
        user = User(provider=provider, subject="user_ui_room", email="room@example.com", name="Kim Example", time_zone="UTC",
                    created_at=now, updated_at=now, last_seen_at=now)
        session.add(user)
        session.flush()
        if "error" in consent.agree(user.id, consent.BOXES, session):
            raise RuntimeError("the full list's choices failed")
        accounts["room"] = user.id
        for n in range(exercises_own.CAP - 3):
            name = f"Made Up Lift {n + 1}"
            session.add(Exercise(key=exercises.key_of(name), name=name, kind="lift", category="not linked", retired=False, user_id=user.id,
                                 scope=user.id, records="reps", revision=1, created_at=now, updated_at=now))
    data, why = import_file.posted(json.dumps({
        "rows": [{"kind": "lift_session", "date": now.date().isoformat(), "sets": [{"exercise": n, "weight": 40, "reps": 5} for n in names]}],
        "units": {"weight_unit": "kg", "distance_unit": "km", "length_unit": "cm"}, "source": None, "left_out": [], "mappings": [],
        "own": [{"name": n, "kind": "lift", "records": "reps", "linked_to": None} for n in names]}))
    staged = {"error": why} if why else import_file.stage(accounts["room"], data)
    if "error" in staged:
        raise RuntimeError(f"the import with no room failed: {staged['error']}")
    return {"no_room": staged["batch"]}


def switched_import(user_id: int) -> dict[str, int]:
    """A staged import for --switched, as the page's script would send it: weigh-ins on days the four weeks hold and
    on new days, two from 3 years back, a session with a weight far above the person's own, a run and a day's food,
    and rows left out on the device. {batch}: its id. It lasts the page's 30 minutes, longer than a capture."""
    from datetime import timedelta

    from app import db, services
    from app.services import import_file

    from app.services import exercises_own

    today = db.utcnow().date()
    on = [(today - timedelta(days=d)).isoformat() for d in range(40)]
    for result in (exercises_own.create(user_id, "Zorbo Sled Drive", "reps", "Sled Push", "web"),
                   exercises_own.create(user_id, "Zorbo Rower Sprint", None, "Rowing Machine", "web", kind="cardio"),
                   exercises_own.create(user_id, "Old Wall Hold", "time", None, "web"),
                   exercises_own.alias(user_id, "big squat", "Back Squat", "web"),
                   exercises_own.create(user_id, "Zorbo Fly", "reps", None, "web"),
                   exercises_own.set_muscles(user_id, "Zorbo Fly", ["chest"], ["shoulders"], "estimate", "web"),
                   exercises_own.alias(user_id, "side fly", "Zorbo Fly", "web"),
                   exercises_own.create(user_id, "Plim Press", "reps", None, "web"),
                   exercises_own.set_muscles(user_id, "Plim Press", ["triceps"], ["chest"], "said", "web"),
                   exercises_own.create(user_id, "Yorb Row", "reps", None, "web"),
                   exercises_own.set_muscles(user_id, "Yorb Row", ["lats", "middle back", "lower back"],
                                             ["biceps", "forearms", "hamstrings", "abdominals"], "estimate", "web"),
                   services.log_lifts(user_id, {"date": on[4], "new_session": True, "sets": [
                       {"exercise": "Zorbo Sled Drive", "exact": True, "weight_kg": w, "reps": 6}
                       for w in (80, 85, 90)]}, "web"),
                   services.log_lifts(user_id, {"date": on[6], "new_session": True, "sets": [
                       {"exercise": "Old Wall Hold", "exact": True, "weight_kg": 0, "time_s": 40}]}, "web"),
                   exercises_own.hide(user_id, "Old Wall Hold", "web"),
                   services.log_bodyweight(user_id, {"kg": "80.4", "date": on[2]}, "web"),
                   services.log_bodyweight(user_id, {"kg": "80.6", "date": on[3]}, "web"),
                   services.log_lifts(user_id, {"date": on[5], "new_session": True, "sets": [
                       {"exercise": "Back Squat", "exact": True, "weight_kg": 120, "reps": 5}]}, "web")):
        if "error" in result:
            raise RuntimeError(f"the import's own entries failed: {result['error']}")
    old = (today - timedelta(days=3 * 365)).isoformat()
    rows = [*({"kind": "bodyweight", "date": on[d], "weight": 80 + d / 10} for d in (1, 2, 3, 30, 31, 32)),
            {"kind": "bodyweight", "date": old, "weight": 92}, {"kind": "bodyweight", "date": old, "weight": 92.4},
            {"kind": "lift_session", "date": on[1], "sets": [{"exercise": "Back Squat", "weight": 250, "reps": 5},
                                                              {"exercise": "Bench Press", "weight": 60, "reps": 8}]},
            {"kind": "cardio_entry", "date": on[33], "exercise": "Outdoor Run", "minutes": 32, "distance": 5.1},
            {"kind": "food_entry", "date": on[2], "entries": [{"description": "Oats", "kcal": 380, "meal": "breakfast"}]},
            {"kind": "lift_session", "date": on[34], "notes": "rpe, Moon Press: set 1 8",
             "sets": [{"exercise": "Moon Press", "weight": 40, "reps": 5}]}]
    data, why = import_file.posted(json.dumps({
        "rows": rows, "units": {"weight_unit": "kg", "distance_unit": "km", "length_unit": "cm"}, "source": "hevy",
        "left_out": [{"reason": "Warm-up sets", "rows": 6}, {"reason": "A date that does not read in the format chosen",
                                                              "rows": 1}],
        "own": [{"name": "Moon Press", "kind": "lift", "records": "reps", "linked_to": "Bench Press"}],
        "aliases": [{"words": "Bench Press (Smith)", "exercise": "Smith Bench Press"}],
        "notes_cut": {"entries": 1, "characters": 140},
        "read_as": ["Turned into the unit Spotter keeps: 6 numbers in pounds into kilograms.",
                    "These sets name no workout, so the times of the sets tell them apart: the sets of one day are one "
                    "workout, and a gap of more than 3 hours starts another."]}))
    if why:
        raise RuntimeError(f"the import send failed: {why}")
    staged = import_file.stage(user_id, data)
    if "error" in staged:
        raise RuntimeError(f"the import send failed: {staged['error']}")
    return {"batch": staged["batch"]}


def switched_history(user_id: int) -> dict[str, int]:
    """Two imports for --switched, as the page would publish them: one left published, one undone after one of its
    weigh-ins was changed, so part of it stays. {published} and {undone}: their ids."""
    from datetime import timedelta

    from app import db, services
    from app.services import import_file, import_undo

    def done(result: dict) -> dict:
        if "error" in result:
            raise RuntimeError(f"an import failed: {result['error']}")
        return result

    def published(rows: list, source: str | None) -> int:
        data, why = import_file.posted(json.dumps({"rows": rows, "source": source, "units": {
            "weight_unit": "kg", "distance_unit": "km", "length_unit": "cm"}}))
        if why:
            raise RuntimeError(f"an import send failed: {why}")
        batch = done(import_file.stage(user_id, data))["batch"]
        done(import_file.confirm(user_id, batch, import_file.view(user_id, batch, False)["version"]))
        return batch

    today = db.utcnow().date()
    on = [(today - timedelta(days=d)).isoformat() for d in range(60)]
    kept = published([*({"kind": "bodyweight", "date": on[d], "weight": 81 + d / 10} for d in (45, 46, 47)),
                      {"kind": "cardio_entry", "date": on[46], "exercise": "Outdoor Run", "minutes": 28,
                       "distance": 4.8},
                      {"kind": "measurement", "date": on[47], "measurement_kind": "waist", "value": 84}], "hevy")
    gone = published([{"kind": "bodyweight", "date": on[d], "weight": 82 + d / 10} for d in (50, 51)], None)
    edited = done(import_undo.preview(user_id, gone))["revert"][0]["id"]
    done(services.edit_entry(user_id, "bodyweight", edited, {"kg": 86.8, "revision": 1}, "web"))
    done(import_undo.confirm(user_id, gone, done(import_undo.preview(user_id, gone))["code"], "web"))
    return {"published": kept, "undone": gone}


def switched_shapes(user_ids: list[int]) -> dict:
    """The same unrecognised file's shape from each account, so 3 accounts make its names readable on the owner's
    page, as each preview would record it."""
    from app import db
    from app.services import import_file, import_shapes

    shape = import_file._shape({"file_kind": "csv", "headers": ["Day", "Body Weight (kg)", "Mood"], "kind": "body",
                                "fields": ["date", "weight", "skip"], "date_format": "iso"})
    with db.session_scope() as session:
        for user_id in user_ids:
            import_shapes.record(session, user_id, [shape], db.utcnow())
    return {}


RECORD_WEEKS = 60


def switched_record(user_id: int, weeks: int = RECORD_WEEKS) -> dict:
    """A long record for the page of a link, written straight to the switched stores and ending today: lifts 3 times a
    week, runs and rides, climbs, food, weigh-ins, sleep, steps and tape measurements, 6 goals (2 of them to keep) and an exercise of the
    person's own with no muscle listed. In the last 12 weeks they said which days they rested, and of a day a week that
    not all of its food was logged. Every value is worked out from its day, so 2 runs of one day are the same.
    {past}: the last day with a workout before today; {past_week}: 6 days before it; {goal}: the lift's goal; {own}: the
    own exercise's id; {waits}: a day with a set that waits for a yes; {ahead}: a day 8 weeks on; {flu}, {trip}, {cut} and
    {cut_before}: things that happened; {ride}: a ride with a time moving; {guess}: a snack on {past} of a saved meal with a guess in it;
    {chutney}: a saved food that is one."""
    from datetime import datetime, timedelta, timezone

    from sqlalchemy import select

    from app import db, details, fitness_store, measure_store, rules, weight_store
    from app.models import Exercise
    from app.services import day_facts, exercises_own, food as food_service, goals, happened, lifts

    def done(result: dict) -> dict:
        if "error" in result or "errors" in result:
            raise RuntimeError(f"the long record failed: {result}")
        return result

    own = done(exercises_own.create(user_id, "Sandbag Walk", "distance and time", None, "web"))["exercise"]["id"]
    now = db.utcnow()
    today, days = now.date(), weeks * 7
    by = dict(user_id=user_id, notes="", logged_by="web", dedupe_key="ui capture")
    fresh = dict(revision=1, created_at=now, updated_at=now)
    with db.session_scope() as session:
        ids = {e.name: e.id for e in session.scalars(select(Exercise).where(Exercise.user_id.is_(None)))}
    ids["Sandbag Walk"] = own
    # Each of the week's 3 workouts: (lift, kg now, kg gained over the whole record, reps, sets).
    workouts = {0: (("Bench Press", 85, 25, 5, 4), ("Incline Bench Press", 62.5, 15, 8, 3), ("Overhead Press", 47.5, 10, 6, 3),
                    ("Triceps Pushdown", 30, 7.5, 12, 3)),
                2: (("Back Squat", 115, 35, 5, 4), ("Leg Press", 160, 40, 10, 3), ("Romanian Deadlift", 90, 25, 8, 3),
                    ("Plank", 0, 0, None, 2)),
                4: (("Barbell Row", 72.5, 17.5, 8, 4), ("Pull-Up", 0, 0, 9, 3), ("Dumbbell Curl", 16, 4, 10, 3),
                    ("Lateral Raise", 10, 2.5, 15, 3))}
    meals = {"breakfast": (("Oats with milk and a banana", 420, 16, 68, 9), ("2 eggs on toast", 340, 21, 28, 15)),
             "lunch": (("Dal, rice and curd", 640, 24, 104, 13), ("Chicken wrap", 560, 36, 54, 20)),
             "dinner": (("Paneer curry with 2 rotis", 720, 31, 66, 36), ("Salmon, potatoes and beans", 650, 42, 52, 28)),
             "snack": (("Whey shake", 180, 27, 9, 3), ("Apple and peanut butter", 260, 7, 30, 14))}
    def said_of(ago: int, lift: str, at: int, sets: int, reps: int | None) -> str | None:
        """What was said of a set: the bench's first a warm-up, rests that grow, fewer reps left with each set, and rows done
        one side at a time."""
        if ago >= 112 or reps is None:
            return None
        said = {"reps_left": max(0, 4 - at - ago // 7 % 2), "rest_s": 90 + 45 * at}
        if lift == "Bench Press":
            said |= {"warm_up": True} if at == 0 else {"technique": ["paused"]} if ago // 7 % 4 == 1 else {}
        if lift == "Barbell Row":
            said["side"] = ("left", "right")[at % 2]
        return details.dump(said)

    weights, measured, rows = [], [], []
    for ago in range(days):
        day, far = today - timedelta(days=ago), ago / days
        plan = workouts.get(ago % 7)
        if plan:
            workout = fitness_store.ActivitySession(**by, date=day)
            workout.notes = "Slept badly, kept the rests long." if ago == 9 else ""
            if ago < 112:  # what was said of a workout and its sets, for the last 16 weeks
                workout.details = details.dump({"effort": 6 + ago % 5 / 2, "minutes": 55 + ago % 4 * 8})
                began = datetime(day.year, day.month, day.day, (7, 18)[ago // 7 % 2], 15, tzinfo=timezone.utc)
                workout.occurred_at, workout.original_time, workout.zone = began, began.isoformat(), "UTC"
            for lift, kg, gained, reps, sets in plan:
                for at in range(sets):
                    load = kg and 2.5 * round((kg - gained * far - (2.5 if at == sets - 1 else 0)) / 2.5)
                    workout.sets.append(fitness_store.ActivitySet(
                        user_id=user_id, exercise_id=ids[lift], set_number=at + 1, weight_kg=load,
                        reps=None if reps is None else max(1, reps - (ago // 7) % 2), distance_m=None,
                        time_s=75 - ago // 28 if reps is None else None, details=said_of(ago, lift, at, sets, reps)))
            if ago in (2, 16, 30):
                for at in range(4):
                    workout.sets.append(fitness_store.ActivitySet(user_id=user_id, exercise_id=own, set_number=at + 1,
                                                                  weight_kg=40, reps=None, time_s=45, distance_m=30))
            rows.append(workout)
        if ago % 7 in (1, 5):
            run = ago % 7 == 1
            km = 5 if run else 18
            rows.append(fitness_store.ActivityCardio(
                **by, date=day, exercise_id=ids["Outdoor Run" if run else "Outdoor Cycling"], distance_km=km,
                minutes=round(km * (5.4 + 0.9 * far) if run else km * 2.6, 1), details=details.dump(
                    {"effort": 5 + ago % 3, "gear": [("blue Pegasus", "old Brooks")[ago // 7 % 3 == 2]]} if run else
                    {"climbed_m": 140, "moving_min": 43.5}))
            )
        if ago % 14 == 6:
            for grade, tries, sent in (("V3", 1, True), ("V4", 3, ago < 100), ("V5", 4, False)):
                rows.append(fitness_store.ActivityClimb(**by, date=day, scale="V", grade=grade, attempts=tries,
                                                        completed=sent))
        for at, (meal, choices) in enumerate(meals.items()):
            if (ago == 0 and meal in ("dinner", "snack")) or ago % 11 == 10:
                continue  # today is not over yet, and a day with no food now and then
            food, kcal, protein, carbs, fat = choices[(ago + at) % 2]
            rows.append(fitness_store.FoodLog(
                **by, date=day, meal=meal, description=food, kcal=kcal + 10 * (ago % 5), source="typed",
                estimated=False, protein_g=protein, carbs_g=carbs, fat_g=fat))
        if ago % 2 == 0:
            kg = round(79.6 + 5 * far + ((ago * 7) % 9 - 4) / 10, 1)
            weights.append(weight_store.Weight(**by, **fresh, date=day, kg=kg, zone="UTC", original_value=str(kg),
                                               original_unit="kg"))
        found = {"sleep_hours": 6.25 + ((ago * 5) % 8) / 4, "steps": 5200 + (ago * 617) % 6400}
        if ago % 14 == 1:
            found |= {"waist": round(83.5 + 6 * far, 1), "chest": round(102.5 - 3 * far, 1), "arm": round(36.5 - 2 * far, 1),
                      "thigh": 58, "resting_hr": 56 + round(8 * far)}
        if ago == 58:
            found["hips"] = 97
        for kind, value in found.items():
            unit = rules.MEASUREMENTS[kind][0]
            measured.append(measure_store.Event(**by, **fresh, date=day, kind=kind, mode="total", value=value, unit=unit,
                                                original_value=str(value), original_unit=unit, zone="UTC"))
    with db.session_scope() as session:
        for held, kind in ((weights, "bodyweight"), (measured, measure_store.DOMAIN)):
            for row, new_id in zip(held, weight_store.allocate_many(session, kind, len(held))):
                row.id = new_id
        session.add_all([*weights, *measured, *rows])

    def goal(days_on: int, **wanted) -> int:
        """A goal as it stands 10 weeks after it was set: start_value is what the record said then."""
        end = (today + timedelta(days=days_on)).isoformat()
        made = done(goals.set_goal(user_id, {**wanted, "target_date": end}, "web"))["goal"]["id"]
        with db.session_scope() as session:
            session.get(fitness_store.PlanGoal, made).start_date = today - timedelta(days=70)
        return made

    lift = goal(90, kind="lift", exercise="Bench Press", target_value=110, start_value=93)
    goal(60, kind="bodyweight", target_value=77, start_value=80.6)
    goal(120, kind="measurement", measurement_kind="waist", target_value=80, start_value=84.5)
    goal(45, kind="cardio_best", exercise="Outdoor Run", distance_km=5, target_value=25, start_value=27.8)
    goal(200, kind="bodyweight", aim="between", low=78.5, high=81.5)
    goal(60, kind="lift", exercise="Back Squat", aim="hold", low=150)
    for ago in range(84):
        on = (today - timedelta(days=ago)).isoformat()
        if ago % 7 in (3, 6):
            done(day_facts.log_day(user_id, {"about": "training", "state": "rest", "date": on}, "web"))
        if ago % 7 == 3:
            done(day_facts.log_day(user_id, {"about": "food", "state": "part", "date": on}, "web"))
    def event(about: str, word: str, first: int, last: int | None) -> int:
        """Something that happened, from so many days ago to so many, or with no last day said."""
        return done(happened.log(user_id, "event", {
            "about": about, "word": word, "date": (today - timedelta(days=first)).isoformat(),
            **({} if last is None else {"until": (today - timedelta(days=last)).isoformat()})}, "web"))["entry"]["id"]

    flu, cut_before, cut = event("ill", "flu", 44, 40), event("block", "winter cut", 300, 230), event("block", "cut", 75, None)
    trip = [event("away", "work trip", first, first - 5) for first in (330, 250, 180, 120, 62)][-1]
    event("race", "city 10 km", 20, 20)
    for ago in range(0, 60, 2):
        on = (today - timedelta(days=ago)).isoformat()
        done(happened.log(user_id, "number", {"about": "energy", "value": 5 + ago * 3 % 4, "date": on}, "web"))
    past, waits = today - timedelta(days=2), (today - timedelta(days=9)).isoformat()
    slip = lifts.log_lifts(user_id, {"date": waits, "sets": [{"exercise": "Back Squat", "weight_kg": 215, "reps": 5}]}, "claude")
    if slip.get("error") != "ask_first":
        raise RuntimeError(f"no set waits: {slip}")
    done(food_service.save_food(user_id, {"name": "Roti", "serving_label": "1 roti", "kcal_per_serving": 120}, "claude"))
    chutney = done(food_service.save_food(user_id, {"name": "Mint chutney", "serving_label": "1 spoon", "kcal_per_serving": 15,
                                                    "estimated": True}, "claude"))["food"]["id"]
    meal = done(food_service.save_food(user_id, {"name": "Tea and a samosa", "items": [
        {"description": "Tea with milk", "kcal": 60}, {"description": "Samosa", "kcal": 260, "estimated": True, "portion": "1 large"}]},
        "claude"))["food"]["id"]
    guess = done(food_service.log_food(user_id, {"date": past.isoformat(), "entries": [{"meal": "snack", "saved_food_id": meal, "servings": 1}]},
                               "claude"))["ids"][0]
    Cardio = fitness_store.ActivityCardio
    with db.new_session() as s:
        ride = s.scalar(select(Cardio.id).where(Cardio.user_id == user_id, Cardio.details.like("%moving_min%"))
                        .order_by(Cardio.date.desc()).limit(1))
    return {"ride": ride, "guess": guess, "chutney": chutney, "past": past.isoformat(), "past_week": (past - timedelta(days=6)).isoformat(), "goal": lift, "own": own,
            "waits": waits, "ahead": (today + timedelta(days=56)).isoformat(), "flu": flu, "trip": trip, "cut": cut,
            "cut_before": cut_before}


def suspended_people(owner: int, provider: str) -> dict[str, int]:
    """2 accounts the owner has suspended: one with every choice given, and one with each taken back and nothing logged."""
    from app import db, services
    from app.models import User
    from app.services import consent

    now, out = db.utcnow(), {}
    with db.session_scope() as session:
        for name in ("shut", "shut-bare"):
            user = User(provider=provider, subject=f"user_ui_{name}", email=f"{name}@example.com", name="Lee Example", time_zone="UTC",
                        created_at=now, updated_at=now, last_seen_at=now)
            session.add(user)
            session.flush()
            if "error" in consent.agree(user.id, consent.BOXES, session):
                raise RuntimeError("a suspended person's choices failed")
            out[name] = user.id
    for box in ("assistant", "health"):
        consent.take_back(out["shut-bare"], box)
    with db.session_scope() as session:
        by = session.get(User, owner)
        session.expunge(by)
    for name in out:
        done = services.set_account_status(by, {"account_id": out[name], "action": "suspend", "reason": "made up"})
        if "error" in done:
            raise RuntimeError(f"a suspension failed: {done['error']}")
    return out


def entry_ids(user_id: int) -> dict[str, int]:
    """The newest live row of each kind an APP_PAGES address names, for that account: {lift_session, food_entry}."""
    from sqlalchemy import select

    from app import db
    from app.fitness_store import ActivitySession, FoodLog

    out = {}
    with db.session_scope() as session:
        for name, model in (("lift_session", ActivitySession), ("food_entry", FoodLog)):
            out[name] = session.scalar(select(model.id).where(model.user_id == user_id, model.deleted_at.is_(None))
                                       .order_by(model.id.desc()).limit(1))
    return out


def _wait_for(base_url: str) -> None:
    import urllib.request

    deadline = time.monotonic() + START_TIMEOUT
    while time.monotonic() < deadline:
        try:
            with urllib.request.urlopen(f"{base_url}/health", timeout=2) as r:  # noqa: S310 - 127.0.0.1 only
                if r.status == 200:
                    return
        except OSError:
            pass
        time.sleep(0.2)
    raise RuntimeError("the local server did not start")


# ---------------------------------------------------------------- the self-test

SELF_TEST_FILES = {
    "icon.svg": """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1 1"><rect width="1" height="1"/></svg>""",
    "tokens.css": """:root { --ink: #14120f; --paper: #fffaf0; --edge: #ddd0b8; }
@media (prefers-color-scheme: dark) { :root { --ink: #f3ead8; --paper: #17150f; --edge: #3a352b; } }
html, body { margin: 0; background: var(--paper); color: var(--ink); font: 16px/1.5 Arial; }
main { padding: 16px; border-top: 1px solid var(--edge); }
""",
    "good.html": """<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1"><title>Clean</title>
<link rel="stylesheet" href="tokens.css"><link rel="icon" href="/icon.svg"></head>
<body><main><h1>A clean page</h1><p>Every colour is a token, nothing runs off the side.</p></main></body></html>""",
    "bad.css": """@font-face { font-family: "Gone"; src: url("gone.woff2") format("woff2"); }
.wide { width: 600px; background: var(--paper); }
.faint { color: #c8c8c8; font-family: "Gone", sans-serif; }
.round { border-radius: 8px; border: 1px solid #777777; }
.other { font-family: monospace; }
""",
    "bad.js": """throw new Error("planted script fault");""",
    "bad.html": """<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1"><title>Faults</title>
<link rel="stylesheet" href="tokens.css"><link rel="stylesheet" href="bad.css"><link rel="icon" href="/icon.svg">
<script src="bad.js"></script></head>
<body><main><h1>Planted faults</h1><div class="wide">Runs off a phone.</div>
<p class="faint round">Too faint to read.</p>
<details><summary>A fold</summary><p class="other">Another font</p></details><img src="missing.png" alt="missing">
<script>document.title = "inline script the policy blocks";</script></main></body></html>""",
    "words.md": """#### copy:line

```text
alpha line
```

#### copy:lines

```text
first line
second line
```
""",
    "copy.js": """document.addEventListener('click', e => {
  const b = e.target.closest('[data-copy-for]'); if (!b) return;
  const from = document.getElementById(b.dataset.copyFor);
  navigator.clipboard.writeText(from.textContent).catch(() => {
    const r = document.createRange(); r.selectNodeContents(from);
    getSelection().removeAllRanges(); getSelection().addRange(r); });
});""",
    "copy-bad.js": """document.addEventListener('click', e => {
  const b = e.target.closest('[data-copy-for]'); if (!b) return;
  navigator.clipboard.writeText('alpha line ').catch(() => {});
});""",
    "copy-good.html": """<!doctype html><html lang="en"><head><meta charset="utf-8"><title>Copy, clean</title>
<link rel="stylesheet" href="tokens.css"><link rel="icon" href="/icon.svg"><script src="copy.js" defer></script></head>
<body><main><h1>Copy</h1><p><code id="a">alpha line</code><button type="button" data-copy-for="a">Copy</button></p>
<section id="part" hidden><p><code id="b">alpha line</code><button type="button" data-copy-for="b">Copy</button></p></section>
<pre><code id="c">first line
second line</code></pre><button type="button" data-copy-for="c">Copy</button>
<script src="copy-show.js"></script></main></body></html>""",
    "copy-show.js": """addEventListener('hashchange', () => { const p = document.getElementById(location.hash.slice(1));
  if (p) p.hidden = false; });""",
    "copy-bad.html": """<!doctype html><html lang="en"><head><meta charset="utf-8"><title>Copy, faults</title>
<link rel="stylesheet" href="tokens.css"><link rel="icon" href="/icon.svg"><script src="copy-bad.js" defer></script></head>
<body><main><h1>Copy</h1><p><code id="a">alpha line</code><button type="button" data-copy-for="a">Copy</button></p>
</main></body></html>""",
    "open/outside.html": """<!doctype html><html lang="en"><head><meta charset="utf-8"><title>Outside</title>
<link rel="icon" href="/icon.svg"></head><body><main><h1>Outside</h1>
<img src="https://example.com/outside.png" alt="outside"></main></body></html>""",
}


def self_test() -> int:
    folder = Path(tempfile.mkdtemp(prefix="spotter-ui-selftest-"))
    out = folder / "out"
    for name, text in SELF_TEST_FILES.items():
        (folder / name).parent.mkdir(parents=True, exist_ok=True)
        (folder / name).write_text(text, encoding="utf-8")
    server, base = serve_folder(folder, page_headers(), bare_under="/open/")
    try:
        views = ["phone-day", "phone-night"]
        results = capture_all([("good", f"{base}/good.html", 200, None), ("bad", f"{base}/bad.html", 200, None),
                               ("outside", f"{base}/open/outside.html", 200, None),
                               ("missing", f"{base}/no-such-page.html", 404, None)], views, out)
        words = words_lines(folder / "words.md")
        from playwright.sync_api import sync_playwright

        with sync_playwright() as p:
            browser = p.chromium.launch()
            try:
                copy_good = copy_check(browser, f"{base}/copy-good.html", "copy-good", words)
                copy_bad = copy_check(browser, f"{base}/copy-bad.html", "copy-bad", words)
            finally:
                browser.close()
    finally:
        server.shutdown()
    by = {(r.page, r.view): r for r in results}
    bad, good, outside = by[("bad", "phone-day")], by[("good", "phone-day")], by[("outside", "phone-day")]
    checks = [
        ("the clean page is green in every view", all(not by[("good", v)].red for v in views)),
        ("the clean page has no off-token colour", not good.notes["off_token"]["colours"]),
        ("the clean page found its tokens", good.notes["off_token"]["tokens_found"] >= 3),
        ("the clean page has pictures", any(p.endswith("01.png") for p in good.pictures)),
        ("overflow goes red on a 600 px box", any(".wide" in f for f in bad.faults["overflow"])),
        ("contrast goes red on #c8c8c8 text", any(".faint" in f for f in bad.faults["contrast"])),
        ("console goes red on a thrown error", any("planted script fault" in f for f in bad.faults["console"])),
        ("csp goes red on an inline script", bool(bad.faults["csp"])),
        ("requests go red on a missing picture", any("missing.png" in f for f in bad.faults["requests"])),
        ("console keeps a missing picture's error", any("Failed to load resource" in f for f in bad.faults["console"])),
        ("a page expected to answer 404 stays green", all(not by[("missing", v)].red for v in views)),
        ("fonts go red on a missing web font", any("Gone" in f for f in bad.faults["fonts"])),
        ("other font goes red on a font the page does not load, inside a closed fold",
         any("Another font" in f for f in bad.faults["other font"])),
        ("requests go red on another machine", any("example.com" in f for f in outside.faults["requests"])),
        ("the off-token note names #777777", "#777777" in bad.notes["off_token"]["colours"]),
        ("the radius note counts the rounded box", bad.notes["radius"]["count"] >= 1),
        ("the words file gives its copy lines", words == {"line": "alpha line", "lines": "first line\nsecond line"}),
        ("copy stays green on a clean page, two lines included, a hidden part reached by its address",
         not copy_good.faults["copy"] and copy_good.notes["copy"]["buttons"] == 3
         and copy_good.notes["copy"]["lines_copied"] == ["line", "lines"]),
        ("copy goes red on text that differs from what was shown",
         any("not the text it names" in f and "refused" not in f for f in copy_bad.faults["copy"])),
        ("copy goes red on a line not in the words file",
         any("no copy line of the words file" in f for f in copy_bad.faults["copy"])),
        ("copy goes red when a refused clipboard leaves nothing selected",
         any("clipboard refused" in f for f in copy_bad.faults["copy"])),
    ]
    for name, ok in checks:
        print(f"{'PASS' if ok else 'FAIL'}  {name}")
    shutil.rmtree(folder, ignore_errors=True)
    failed = [name for name, ok in checks if not ok]
    print(f"self-test: {len(checks) - len(failed)} of {len(checks)} pass")
    return 1 if failed else 0


# ---------------------------------------------------------------- main

def parse_args(argv: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(prog="python tools/ui_capture.py",
                                     description="Take a page in fixed views, save the pictures and check them.",
                                     formatter_class=argparse.RawDescriptionHelpFormatter,
                                     epilog="Views: " + ", ".join(VIEWS) + "\nApp pages: "
                                            + ", ".join(p[0] for p in APP_PAGES))
    parser.add_argument("target", nargs="?", choices=("app", "file", "url"), help="what to capture")
    parser.add_argument("where", nargs="?", help="the path (file) or the address (url)")
    parser.add_argument("--views", default=",".join(DEFAULT_VIEWS), help="comma-separated view names")
    parser.add_argument("--pages", help="app only: comma-separated parts of page names to keep, e.g. today,progress")
    parser.add_argument("--out", help="the folder for pictures and the report (default: a new temp folder)")
    parser.add_argument("--no-headers", action="store_true", help="file only: serve without the live page headers")
    parser.add_argument("--expect", type=int, default=200, help="file and url: the expected status (default 200)")
    parser.add_argument("--self-test", action="store_true", help="check the checks on planted faults")
    parser.add_argument("--switched", action="store_true", help="app only: every area switched, notes too")
    parser.add_argument("--copy", metavar="WORDS", help="file and url: click every copy button, clipboard allowed "
                                                         "and refused, and hold what it copies to WORDS' copy lines")
    args = parser.parse_args(argv)
    if not args.self_test and args.target is None:
        parser.error("name a target: app, file <path> or url <address>, or --self-test")
    if args.switched and args.target != "app":
        parser.error("--switched takes the app target")
    if args.copy and args.target not in ("file", "url"):
        parser.error("--copy takes a file or a url target")
    if args.copy and not Path(args.copy).is_file():
        parser.error(f"no words file at {args.copy}")
    if args.target in ("file", "url") and not args.where:
        parser.error(f"{args.target} needs a {'path' if args.target == 'file' else 'address'}")
    unknown = [v for v in args.views.split(",") if v not in VIEWS]
    if unknown:
        parser.error(f"unknown view: {', '.join(unknown)}. Views: {', '.join(VIEWS)}")
    return args


def main(argv: list[str] | None = None) -> int:
    args = parse_args(sys.argv[1:] if argv is None else argv)
    if args.self_test:
        return self_test()
    views = args.views.split(",")
    out = Path(args.out) if args.out else Path(tempfile.gettempdir()) / "spotter-ui" / datetime.now().strftime(
        "%Y%m%d-%H%M%S")
    out.mkdir(parents=True, exist_ok=True)
    if args.target == "app":
        results = run_app(args.pages.split(",") if args.pages else None, views, out, args.switched)
        target = "Spotter, served locally with seeded accounts (full, new)" + (
            ", every area switched" if args.switched else "")
    elif args.target == "file":
        path = Path(args.where).resolve()
        page = path / "index.html" if path.is_dir() else path
        if not page.is_file():
            print(f"No page at {page}.")
            return 2
        server, base = serve_folder(page.parent, None if args.no_headers else page_headers())
        try:
            results = capture_all([(page.stem, f"{base}/{page.name}", args.expect, None)], views, out,
                                  words_lines(Path(args.copy)) if args.copy else None)
        finally:
            server.shutdown()
        target = f"{page} ({'bare' if args.no_headers else 'with the live page headers'})"
    else:
        if not local(args.where) or urlparse(args.where).scheme not in ("http", "https"):
            print("url takes a server on this machine only: 127.0.0.1, localhost or ::1.")
            return 2
        name = (urlparse(args.where).path.strip("/").replace("/", "-") or "home")
        results = capture_all([(name, args.where, args.expect, None)], views, out,
                              words_lines(Path(args.copy)) if args.copy else None)
        target = args.where
    text = report(results, out, target)
    red = sum(r.red for r in results)
    print(f"\n{red} of {len(results)} captures red. Report: {out / 'report.md'}")
    if red:
        print("\n".join(line for line in text.splitlines() if line.startswith("- "))[:4000])
    return 1 if red else 0


if __name__ == "__main__":
    raise SystemExit(main())
