# The public pages, as they work today

Written 28 December 2026, from the code. Change this page in the same commit as a public page.

The public pages are what anybody can read without signing in, with sign-in, the consent choices a new person makes and every message in the same frame. They have a look of their own: black, two typefaces, painted pictures. The 4 pages behind the tabs share the black and one of the typefaces, Bebas Neue, from a style sheet of their own. The rest behind sign-in keep the older look: see `docs/pages.md`.

## The bar and the first load

- **One menu, on every page a visitor meets** (`MENU` in `app/site.py`, `site.menu` in `parts.html`): Your day, Switch AI, Progress and Price, which are parts of Home, then First day and Questions, then a link to sign in, and Add Spotter. On Home, somebody signed in has a link to Today in its place. From 1000 px the names stand in the bar. Under that a Menu button opens them, with no script.
- **A name of a part of Home cuts to it.** The address keeps the part (`/#progress`), so Back, a reload and a link from another page land there.
- **The one button that stops the motion** is in the corner of the story. It is not drawn for a person whose device asks for less motion.
- **Home opens as plain words** over a small still of its first painting, so it is read and scrolled before `story.js` is here, and with scripts off. The story then takes over (`.on` in `base.css`) and keeps the reader's place.

## Which page is made of what

| Address | Template | Its words come from |
|---|---|---|
| `/` Home | `home.html`, with the story from `app/templates/site/story.html` | The story from its built files. The list of apps from `app/site_apps.py` |
| `/setup` Set up | `setup.html` | `app/site_apps.py`: each app's steps, pictures, and the day they were last changed |
| `/hi` First day | `hi.html` | `FIRST_DAY` and `SAY_GROUPS` in `app/web.py`, laid out by `site.first_day` |
| `/faq` Questions | `faq.html` | `QUESTIONS` in `app/site.py` |
| `/privacy`, `/health-data`, `/terms` | The template of that name | `docs/contracts/consent-and-policy.md`, word for word. A test holds the two equal |
| `/sign-in`, `/consent`, messages | `sign_in.html`, `consent.html`, `message.html` | `docs/contracts/consent-and-policy.md`, for the wording of the choices |

| Shared part | Where |
|---|---|
| The frame: the bar, the foot, the search and share tags | `app/templates/site/base.html` |
| The copy button, a painting, an app's mark, the notice about new accounts | `app/templates/site/parts.html` |
| The look | `app/static/site/`: `base.css` for all, then `pages.css`, `app-pages.css`, or `home.css` on Home alone |
| Pictures | `app/static/site/img/`: the paintings, the pictures of each step, and `share.jpg` |

## Rules a change has to keep

- **The story on Home is a built pair.** `app/templates/site/story.html` holds the words, and `app/static/site/story.js` plays them. Neither is changed by hand. The files they are built from are not in this repo, so a change to the story goes through the owner.
- **The line a person sends first is said in 2 places,** `SETUP_SAY` in `app/web.py` and `SETUP_MESSAGE` in `app/agent_text.py`. Change both.
- **An app's steps live in `app/site_apps.py` alone.** `tried` says how far they were tried with Spotter. Change `LAST_CHANGED` with them.
- **Numbers on a page are read from the code** when it is drawn, never typed into a template.
- **Each page has to read with scripts off.**
- **One button.** Dark, with a thin edge. The line to copy sits in the same quiet box. Gold is only what is picked, and no button or link turns gold.
- A new public page goes into `PAGES` in `app/site.py` for the foot, into `routes` in `app/web.py`, and into `PUBLIC_PAGES` there for the sitemap. `robots.txt` closes every signed-in page by itself.

## Check a change

`tests/test_site.py`, `tests/test_pages_text.py`, `tests/test_hi_there.py`, `tests/test_policy_pages.py` and `tests/test_robots_and_sitemap.py`. Then `python tools/ui_capture.py app`, and look at its pictures.

## Parts of the old Home that no page uses

What is left of the old Home in `app/web.py`, `LANDING_LINES`, `LANDING_PREVIEW` and the list `ASSISTANTS`, is drawn on no page. Tests still hold `ASSISTANTS` equal to the README's table.

How the pages came to be: `BUILD_LOG.md`, "The new public pages".
