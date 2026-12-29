# The public pages, as they work today

Written 29 December 2026, from the code. Change this page in the same commit as a public page.

The public pages are what anybody can read without signing in, with sign-in, the consent choices a new person makes and every message in the same frame. They have a look of their own: black, two typefaces, painted pictures. The 4 pages behind the tabs share the black and one of the typefaces, Bebas Neue, from a style sheet of their own. The rest behind sign-in keep the older look: see `docs/pages.md`.

## The bar and the first load

- **One menu, on every page a visitor meets** (`MENU` in `app/site.py`, `site.menu` in `parts.html`): Your day, Switch AI, Progress and Price, which are parts of Home, then Why Spotter, What it can do, First day and Questions, then a link to sign in, and Add Spotter. Food photos is in the foot, which lists all 7 pages, and other pages link to it. On Home, somebody signed in has a link to Today in its place. From 1160 px the names stand in the bar. Under that a Menu button opens them, with no script.
- **A name of a part of Home cuts to it.** The address keeps the part (`/#progress`), so Back, a reload and a link from another page land there.
- **The one button that stops the motion** is in the corner of the story. It is not drawn for a person whose device asks for less motion.
- **Home opens as plain words** over a small still of its first painting, so it is read and scrolled before `story.js` is here, and with scripts off. The story then takes over (`.on` in `base.css`) and keeps the reader's place.

## Which page is made of what

| Address | Template | Its words come from |
|---|---|---|
| `/` Home | `home.html`, with the story from `app/templates/site/story.html` | The story from its built files. The rest from the template |
| `/setup` Set up | `setup.html` | `app/site_apps.py`: each app's steps, pictures and guide. The rest from the template |
| `/hi` First day, `/faq` Questions, `/why` Why Spotter, `/what-it-can-do` What it can do, `/food-photos` Food photos | `hi.html`, `faq.html`, `why.html`, `what_it_can_do.html`, `food_photos.html` | The template itself |
| `/privacy`, `/health-data`, `/terms` | The template of that name | `docs/contracts/consent-and-policy.md`, word for word. A test holds the two equal |
| `/sign-in`, `/consent`, messages | `sign_in.html`, `consent.html`, `message.html` | `docs/contracts/consent-and-policy.md`, for the wording of the choices |

| Shared part | Where |
|---|---|
| The frame: the bar, the foot, the search and share tags | `app/templates/site/base.html` |
| The copy button, a part of a page, the things to say, a painting, an app's mark, the notice about new accounts | `app/templates/site/parts.html` |
| The look | `app/static/site/`: `base.css` for all, then `pages.css`, `app-pages.css`, or `home.css` on Home alone |
| Pictures | `app/static/site/img/`: the paintings, the pictures of each step, and `share.jpg` |

## Rules a change has to keep

- **The story on Home is a built pair.** `app/templates/site/story.html` holds the words, and `app/static/site/story.js` plays them. Neither is changed by hand. The files they are built from are not in this repo, so a change to the story goes through the owner.
- **The line a person sends first is said in 2 places,** `SETUP_SAY` in `app/web.py` and `SETUP_MESSAGE` in `app/agent_text.py`. Change both.
- **The owner approved these words one by one.** A new sentence, or a changed one, needs his yes first.
- **An app's steps live in `app/site_apps.py` alone.** `LAST_CHECKED` is the day they were last read against each app's own guide, and Set up says it at its foot. Move it each time that is done.
- **Each app has an address on Set up,** its key: `/setup#claude`. `/setup#forgets` is the rule to paste into an AI that forgets Spotter, and Private notes links there.
- **Questions and problems stand open.** No public page folds its words away.
- **No page links to a signed-in page, and each is the same for everybody.** So "Settings" in a sentence is the plain word: somebody signed in has it in the bar.
- **Spotter's own numbers on a page are read from the code** when it is drawn (`PAGE_NUMBERS` in `app/web.py`), never typed into a template.
- **Each page has to read with scripts off.**
- **One button.** Dark, with a thin edge. The line to copy sits in the same quiet box. Gold is only what is picked, and no button or link turns gold.
- A new public page goes into `PAGES` in `app/site.py` for the foot, into `routes` in `app/web.py`, and into `PUBLIC_PAGES` there for the sitemap. `robots.txt` closes every signed-in page by itself.

## Check a change

`tests/test_site.py`, `tests/test_pages_text.py`, `tests/test_hi_there.py`, `tests/test_policy_pages.py` and `tests/test_robots_and_sitemap.py`. Then `python tools/ui_capture.py app`, and look at its pictures.

## Lists no page uses

`ASSISTANTS` and `ASSISTANT_NOTES` in `app/web.py` are drawn on no page. They were the README's table of apps, which Set up took the place of on 29 December 2026. `RULE_PLACES` there says where the paste rule goes in each app. No page draws it since the same day.

How the pages came to be: `BUILD_LOG.md`, "The new public pages".
