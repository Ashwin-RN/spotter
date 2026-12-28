# New look, slice 1: the reskin contract

Note, 2026-12-28: partly overtaken. Its colours still dress the signed-in pages. The public pages, sign-in, the choices and the policies have a frame of their own (`docs/website.md`), and the charts follow `drawn-chart-card.md`.

Note, 2026-12-28: its fonts are gone. The pages it dressed that keep the older look are in DM Sans. Today, Progress, Goals and Settings are in Bebas Neue alone (`signed-in-look.md`, decision 7).

**Goal: every existing page in the owner's new look, day and night by the phone's setting: the cream paper, the
sticker cards, IBM Plex, the yellow main button and lit tab by day, charcoal and grey at night. No markup, word,
form, route or data changes: the drawn layouts and every new behaviour are later items (section 9).**

Read against `main` at `32604ee`, 2026-12-02. Line numbers are from `32604ee`: the builder reads each line again on
the tree it starts from.

## 1. Decisions (the owner's, 2026-12-02)

| Decision | His answer |
|---|---|
| What slice 1 is | "A: reskin now, layouts next": today's layouts in the new paper, colours, fonts, stickers and bar, day and night, with every page's markup untouched |
| Order | "Look first, every page": every page in the one slice |
| Laptop | "Phone column, centred" is a layout change, so it comes with the layouts. Slice 1 reskins the live laptop layout as it is |
| Fonts | "Drop it, use Plex Mono": IBM Plex Sans 400 600 700, IBM Plex Mono 500 600, Caveat 600; self-served, his word "download the fonts if we need it" |
| Night | His pick of the charcoal palette; grey with black text only on the main button, the lit tab and chips that are on; cards dark ("Yes, buttons and tabs only") |
| Day and night | Follow the phone's setting |
| This contract | "Yes, on the draft", 2026-12-02: the test edits of section 6, rows 14 and 15 included |

No word a person reads changes in slice 1. The token values the drawings do not give (by day `--warn`, `--up`,
`--text-3`, `--surface-hover`, `--raised-2`, `--line`, `--primary-hover`; at night `--warn`, `--text-3`,
`--raised-2`, `--surface-hover`, `--line`, `--primary-hover`, `--on-err`) were set for contrast in this contract.
`--warn` is the same red as `--err`: the drawings mark an estimate in red.

## 2. What exists (read at `32604ee`)

- One stylesheet, `app/static/style.css` (57,972 bytes, 1,391 lines), every colour a token in `:root` (lines 9-46),
  dark only, the system font, two width queries (960 laptop, 720 row tables).
- `base.html` holds the frame once: brand, `nav.tabs` (lines 18-28), Sign out. On phones the tabs are already a
  fixed bottom bar (style.css 87-91, `--tabbar-room` 42); from 960 px they move to the top (1159-1189).
- Charts carry classes only (`app/charts.py`), so their colours are CSS. Chart text is set in `var(--font)`, and
  `app/charts.py` sizes labels by its own width table (`EMS`, line 54), worked out for the system fonts.
- The security policy (`PAGE_HEADERS`, `app/web.py` 556-563): `default-src 'none'; script-src 'self'; style-src
  'self'; img-src 'self'; base-uri 'none'; frame-ancestors 'none'`. Static files are cached an hour (web.py 568).
- One script, `time-zone.js`. No font files.

## 3. The rule the build keeps: markup unchanged

Every element keeps its class, id, attributes, their order and its place. No template changes but the head's two
metas. No form, field, action, route or word changes. The reskin is the stylesheet, the head metas, the font files,
the policy's `font-src` and the chart width table. Scoping: under this rule 1,770 markup pins and 695 parser pins
stay green; only the pins in section 6 change.

## 4. What changes

| Part | Change |
|---|---|
| Colours | The token table below: day values in `:root`, night values in one `@media (prefers-color-scheme: dark)` `:root`. `color-scheme: light dark` |
| Rules that change colour role | `.tab[aria-current="page"]` (style.css 132) and `.segments a[aria-current="true"]` (862) fill `--tab-on`; `.primary` (359) fills `--primary`, its hover (361) `--primary-hover`; `button.danger` (364) text `--on-err`; the laptop `.top` bar's black at 82% becomes a mix of `--bar`; chart bars and lift-day marks `--fill`; `a.aside`, `.plain-link` and the Undo link `--link`. By day `--text` is ink, so a fill of `--text` under `--on-primary` would vanish. |
| Fonts | `app/static/fonts/`: the four woff2 files and the three OFL files, unmodified (Plex's Reserved Font Name). `@font-face` with `font-display: swap`. `--font`: "IBM Plex Sans", then the system stack; `--mono`: "IBM Plex Mono", then the system stack. Latin only: other scripts fall back to the system font. Caveat on no live element in slice 1 (the hand notes come with the layouts); its file ships for them |
| Policy | `font-src 'self'` added to `PAGE_HEADERS`. Nothing else |
| Head | `<meta name="color-scheme" content="light dark">`; two theme-color metas, `#fff3dc` with `media="(prefers-color-scheme: light)"` and `#101010` with `media="(prefers-color-scheme: dark)"` |
| Paper | The page the cream paper with the faint dot grid (`--dot`, a CSS gradient, no file); cards stickers: `--surface`, the thin outline, a hard offset shadow by day (`--shadow`), none at night. The rough cut is uneven corner radii (`7px 13px 9px 12px / 12px 8px 13px 7px`, as the drawings), no `clip-path`. Secondary buttons, tiles and chips get a visible edge by day (the trial found none on cream) |
| Bar | Where it is now (bottom on phones, top from 960 px); the lit tab `--tab-on` with a tick drawn as a CSS shape (borders on `::after`): no character, no `url()` |
| Chart widths | `app/charts.py` `EMS` set to Plex Sans as measured (section 6 rows 14 and 15) |
| Motion | As now. The save pulse waits for the layouts: no saved row is marked in the markup |
| Not in slice 1 | Spots on pages (needs markup), Caveat notes, the marks drawn as ‹ › or ✓, every layout of the drawings, the laptop column, any script |

### Colour tokens

| Token | Day | Night |
|---|---|---|
| `--bg` | `#fff3dc` | `#101010` |
| `--surface` | `#fffaf0` | `#1b1a19` |
| `--surface-hover` | `#f8eedb` | `#222120` |
| `--raised` | `#ffffff` | `#292726` |
| `--raised-2` | `#f3e8d2` | `#33312f` |
| `--sheet` | `#fffaf0` | `#292726` |
| `--bar` | `#fffaf0` | `#1b1a19` |
| `--line` | `#ddd0b8` | `#3a3836` |
| `--line-strong` | `#14120f` | `#777470` |
| `--text` | `#14120f` | `#ddd8d2` |
| `--text-2` | `#4a463f` | `#a9a39d` |
| `--text-3` | `#5c574e` | `#9d9791` |
| `--on-primary` | `#14120f` | `#000000` |
| `--up` | `#1f3fa8` | `#91b3ff` |
| `--today` | `#315de2` | `#91b3ff` |
| `--warn` | `#b4201c` | `#ff8d83` |
| `--err` | `#b4201c` | `#ff8d83` |
| `--primary` | `#ffc400` | `#c4c2bf` |
| `--primary-hover` | `#ffd23f` | `#d4d2cf` |
| `--tab-on` | `#ffc400` | `#a7a5a2` |
| `--on-err` | `#ffffff` | `#000000` |
| `--link` | `#1f3fa8` | `#91b3ff` |
| `--fill` | `#315de2` | `#4169e1` |
| `--dot` | `#e8dbc1` | `#252322` |
| `--shadow` | `#14120f` | `#101010` |

Every pair a rule paints, day and night, is in the tables below, computed with the test's own formula (`tests/test_css.py` `ratio`). Every
text pair is 4.5 or more; the two banned by role stay banned (`--text-3` and `--line-strong` on `--raised-2`: 4.48
and 2.79 at night). Black on the main button 11.71 by day, 11.82 at night; on the lit tab 11.71 and 8.55; white on
the danger red 6.64 by day, black 9.39 at night; Day `--primary` on the card is 1.54:
the yellow button always carries the outline.

### Contrast tables (row 4's edit)

The two banned pairs are under the need at night and banned by role in both schemes.

```python
DAY_TABLE = {
    "--text": (17.01, 17.97, 18.70, 17.97, 15.39), TEXT),
    "--text-2": (8.53, 9.01, 9.38, 9.01, 7.72), TEXT),
    "--text-3": (6.52, 6.89, 7.17, 6.89, None), TEXT),
    "--up": (8.18, 8.65, 8.99, 8.65, 7.40), TEXT),
    "--today": (5.04, 5.32, 5.53, 5.32, 4.56), TEXT),
    "--warn": (6.04, 6.38, 6.64, 6.38, 5.46), TEXT),
    "--err": (6.04, 6.38, 6.64, 6.38, 5.46), TEXT),
    "--link": (8.18, 8.65, 8.99, 8.65, 7.40), TEXT),
    "--line-strong": (17.01, 17.97, 18.70, 17.97, None), BORDER),
}
DAY_BANNED = {("--text-3", "--raised-2"): 5.90, ("--line-strong", "--raised-2"): 15.39}
DAY_OTHER_PAIRS = {("--on-primary", "--primary"): (11.71, TEXT), ("--on-primary", "--primary-hover"): (12.95, TEXT), ("--on-primary", "--tab-on"): (11.71, TEXT), ("--on-err", "--err"): (6.64, TEXT), ("--text-2", "--surface-hover"): (8.15, TEXT), ("--text-3", "--surface-hover"): (6.23, TEXT)}
DAY_TAB_BAR = 7.34  # --text-2 under --bar at 90% over --text
```

```python
NIGHT_TABLE = {
    "--text": (13.44, 12.27, 10.50, 10.50, 9.15), TEXT),
    "--text-2": (7.62, 6.96, 5.96, 5.96, 5.19), TEXT),
    "--text-3": (6.59, 6.02, 5.15, 5.15, None), TEXT),
    "--up": (9.15, 8.35, 7.15, 7.15, 6.23), TEXT),
    "--today": (9.15, 8.35, 7.15, 7.15, 6.23), TEXT),
    "--warn": (8.51, 7.77, 6.65, 6.65, 5.79), TEXT),
    "--err": (8.51, 7.77, 6.65, 6.65, 5.79), TEXT),
    "--link": (9.15, 8.35, 7.15, 7.15, 6.23), TEXT),
    "--line-strong": (4.09, 3.74, 3.20, 3.20, None), BORDER),
}
NIGHT_BANNED = {("--text-3", "--raised-2"): 4.48, ("--line-strong", "--raised-2"): 2.79}
NIGHT_OTHER_PAIRS = {("--on-primary", "--primary"): (11.82, TEXT), ("--on-primary", "--primary-hover"): (13.92, TEXT), ("--on-primary", "--tab-on"): (8.55, TEXT), ("--on-err", "--err"): (9.39, TEXT), ("--text-2", "--surface-hover"): (6.44, TEXT), ("--text-3", "--surface-hover"): (5.56, TEXT)}
NIGHT_TAB_BAR = 5.51  # --text-2 under --bar at 90% over --text
```

## 5. Pages

Every page keeps today's layout, words and forms, in the new paper, colours, type, cards and bar. The owner pages
(`owner_accounts.html`) and the error pages take the same sheet. The drawn layouts are section 9.

## 6. Test edits (the owner's yes, 2026-12-02)

Each replaces a pin of the old look with the same pin of the new one, as tight; none is dropped. Checked by the main
chat at the files.

| # | File:line | Test | Now | Becomes |
|---|---|---|---|---|
| 1 | tests/test_css.py:185-190, 210 | `test_the_colour_tokens_are_section_ls_table` | 18 dark values; `color-scheme: dark`; no token outside bare `:root` | The day column above in `:root`; the night column in exactly one `@media (prefers-color-scheme: dark)` `:root`; `color-scheme: light dark`; no token elsewhere |
| 2 | tests/test_css.py:218 | `test_dark_only` | No `prefers-color-scheme` | Renamed `test_day_and_night`: exactly one `prefers-color-scheme: dark` block, holding only token lines |
| 3 | tests/test_css.py:227-250 | `test_colours_only_through_tokens` | No hex outside bare `:root` | No hex outside the two `:root` blocks; the black-alpha list as row 8 |
| 4 | tests/test_css.py:283-311 | `test_contrast_..._matches_section_ls_table` | `L_TABLE`, `BANNED`, `OTHER_PAIRS`, the 5.42 tab bar figure | The `DAY_` and `NIGHT_` tables in section 4, each checked against its own scheme's tokens; the banned pairs under the need at night and banned by role in both. `allowed_pairs()` reads the new tables, so `test_every_pair_one_rule_paints_is_an_allowed_pair` (337) changes in no line and checks a pair in both schemes |
| 5 | tests/test_css.py:402 | `test_the_system_font_and_no_font_file` | System stacks, no `@font-face` | Renamed: exactly the four `@font-face` rules, each `url(/static/fonts/<file>.woff2)`, `font-display: swap`; `--font` and `--mono` as section 4, each ending in the system stack; each OFL file present |
| 6 | tests/test_css.py:474 | `test_every_icon_url_names_a_file_that_exists` | Every `url()` an icon | Every `url()` an icon or one of the four fonts, and each file exists |
| 7 | tests/test_css.py:124 | The stylesheet reader, `Sheet._block` | An at-rule other than `@view-transition` opens a nested context, so `@font-face` is read as a context and every style test errors at setup (79 in the trial) | `@font-face` read like `@view-transition`: its block is a rule of its own. No check is loosened; row 5's test needs it to read the four rules |
| 8 | tests/test_css.py:236-250 | `test_colours_only_through_tokens`, the black-tint list | Black at 82% allowed on the laptop `.top`; `seen == {"shadow", "backdrop", "top bar"}` | The `.top` branch goes; `seen == {"shadow", "backdrop"}`; and a new assertion pins the laptop `.top` background to `color-mix(in srgb, var(--bar) 82%, transparent)` |
| 9 | tests/test_css.py:987 | `test_the_set_a_goal_forms_parts_each_have_their_rule` | The current segment `background` `var(--text)` | `var(--tab-on)` |
| 10 | tests/test_css.py:1065 | `test_the_landings_parts_each_have_their_rule` | `.primary` `background` `var(--text)` | `var(--primary)` |
| 11 | tests/test_page_rules.py:157-158 | `HEAD` | `color-scheme` dark, one theme-color `#000000` | `color-scheme` "light dark"; two theme-color metas as section 4, in that order |
| 12 | tests/test_page_rules.py:723-724, 792 | `HEAD_HTML` and the theme-color row | The same two tags | The same new tags |
| 13 | tests/test_web.py:1304-1305 | `CSP` | No `font-src` | `... img-src 'self'; font-src 'self'; base-uri 'none'; frame-ancestors 'none'` |
| 14 | tests/test_charts.py:257-261 | `EMS`, `WIDE_EMS`, `BOLDER` and their comments | Segoe UI widths: digit 0.55, narrow 0.27, upper 0.64, lower 0.5; M 0.9, W 0.94, m 0.87, w 0.73; 1.04 | Plex Sans 400 as measured 2026-12-02, widest of each kind: digit 0.6, narrow 0.4, upper 0.71, lower 0.58; M 0.82, W 0.9, m 0.88, w 0.77; `BOLDER` 1.05 (Plex 700 over 400: lower case 1.05, capitals 1.02, digits 1.0). App side: `charts.EMS` becomes digit 0.6, narrow 0.4, upper 0.71, lower 0.58, wide 0.94 (`BOLDER` 1.06 stays). Tried on an export of `32604ee` 2026-12-02: the 22 chart and page files 2,286 passed with the app change; test_charts.py with both, passed |
| 15 | tests/test_page_rules.py:2324 | The comment on `CHAR_EM` | "an assumed upper bound on the system font's digit and letter width ... not measured" | "Plex Sans as measured 2026-12-02: digits 0.6, lower case at most 0.58, capitals up to 0.71". The value stays 0.62: it bounds digits and lower case, as it did for the system font. Tried at 0.71: one fail, a screen-reader-only legend on Settings, which is not drawn |

Rows 14 and 15 are green without the edit: they are made because the old figures describe the system font, and a
test that says it measures the font should hold the font's numbers.

**Measured 2026-12-02:** this reskin applied to an export of `32604ee` with no test edit turned red rows 1 to 11 and
13 and nothing else in test_css, test_page_rules, test_web, test_charts, test_hi_there, test_web_goals,
test_web_account, test_pages_text, test_text_rules and test_edge. With rows 7, 11, 12 and 13 applied: test_web 820 passed, test_web_account 218
passed, test_page_rules 196 passed. The list is whole.

Kept as they are (checked): the focus ring stays `2px solid var(--text)` (ink by day, light at night); the press
scales, sheet slide, gaps, paddings, chart caps, the eleven icons and the 960 query stay, so the seventeen tests
that pin them stay green. A red test not on this list stops the builder and comes to the owner with the exact edit.

## 7. New tests

- The night block holds every colour token, each at its value in the table.
- The fonts: each woff2 served from `/static/fonts/` with status 200 and the policy header; each OFL file served.
- The head on every page carries the two theme-color metas.
- `charts.EMS` is at least the test's `EMS` for each kind, and `charts.EMS["wide"]` at least each of `WIDE_EMS`, so a
  chart label is never set narrower than Plex draws it.

## 8. Package, checks, exit

One builder package, high effort: `app/static/style.css`, `app/static/fonts/*`, `app/templates/base.html` (the two
head metas only), `app/web.py` (`PAGE_HEADERS` only), `app/charts.py` (`EMS` only), the test files of section 6 and
the new tests. Reviewer on a frozen copy with the diff of the existing tests. No model-read text: `python -m
evals.need main` is expected to say no (checked at the build). No migration.

Exit: the touched test files plain and `-W error`; the whole suite on a clean export; a look on a local server at 390
and 1280 px, day and night (Chrome, screenshots for him); the four live checks after a merge on his word.

## 9. Later items, each its own contract

Each page's drawn layout (glance card, food by meal, folds, one-tap units, reorders, the words, Spots, Caveat notes,
the ‹ › and ✓ marks drawn in CSS or SVG); the laptop phone column; the month grid with month buttons (a month read);
Progress ranges, measurement rows, the 4-week change, 7-day averages, the body map; the target page (a new route);
sheets for food and the amounts; cutting Today's add forms, Set a goal, Save a food, the time zone form and Targets
(the form count at test_idempotency.py:1143); tabs hidden by account status; the half-done delete state; the chart
scrub, notch and Copy (the first script); the delete page's Keep first (approved edit at test_web_account.py:1601);
the consent pages (after her read).
