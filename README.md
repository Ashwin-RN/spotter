# Spotter

A personal fitness record you keep by talking to your AI assistant.

You say what you lifted, ate or weighed. Your assistant logs it through Spotter over MCP, the standard way AI apps connect to other services. Spotter stores it and does the arithmetic in code: bests, trends, calorie estimates, the pace a goal needs. The assistant is told to quote Spotter's numbers.

**Status: live. Each stage, and each item built since, is recorded in `BUILD_LOG.md`.**

Live: https://spottermcp.com. The price is [on Home](https://spottermcp.com/#price). What is kept, and who gets it: [Privacy](https://spottermcp.com/privacy) and [Health data](https://spottermcp.com/health-data).

## Why use it

- **Log by talking.** Say it in a sentence. No forms.
- **Numbers worked out in code.** Bests, trends and goal pace come from your own log. Every food number is tagged with who supplied it: you, a saved food, the USDA table, or the assistant's estimate.
- **Your record, not the assistant's.** It lives in Spotter under your sign-in, so the same data is there from any assistant you connect. Use more than one, or switch, with nothing to export or import.
- **You set the limit.** The assistant can read, log and delete. One switch on Settings turns deleting off. By default the assistant shows you the entry and a link, and you press Delete on that page. On Settings you can choose to say yes in the chat instead. A private note, an event, such as a race, or something the assistant logged in the last hour is deleted at once when you say so. Anything deleted can be restored.
- **See it and take it with you.** A web app on the same account (Today, Progress with a page per lift, Goals, Foods, Routines, Settings, Your exercises, Climbs, Private notes, Import, Privacy, Health data, Terms). From Settings you can export your log as a zip, mostly CSV files, or delete the account. Your private notes go in the zip when you tick their box.

## Set up

1. **Add Spotter in your assistant** as a remote MCP server. Some call it a custom connector. The address is `https://spottermcp.com/mcp`. The steps for each app are under Your assistant below.
2. **Sign in through the assistant.** There is no key to paste: the assistant opens Spotter's sign-in page, and you sign in with Google. Your account is made the first time you sign in on Spotter's own page and agree to the Terms. Your time zone is saved when you first open a Spotter page, or your assistant sets it.
3. **Paste the starter prompt** below into a new chat.

If your AI forgets to use Spotter, the end of https://spottermcp.com/setup has a rule to paste into its own instructions.

The number of new accounts each day is capped. The home page, https://spottermcp.com, says whether Spotter is taking new accounts.

You can also sign in on the web at https://spottermcp.com, with the same Google account, to see your pages.

While nothing is logged yet, your assistant hands you one link, `/hi`: a short page on what to say, what Spotter keeps and how to bring your history over from another app.

The app must support remote MCP over streamable HTTP with OAuth sign-in.

## Your assistant

| Assistant | How to add Spotter | Status |
|---|---|---|
| [Claude apps](https://support.claude.com/en/articles/11175166-getting-started-with-custom-connectors-using-remote-mcp) | On the web: in a chat, press "+", then Plugins, then "Add or manage plugins". Press "New", then "Add custom connector". Paste the address, then "Continue", and follow the form to "Add". In a chat, press "+", then Plugins, then Connectors, and switch Spotter on. | Tried on the web. Desktop: from its docs. The phone apps use it once it is added on the web or desktop. Free plans get one custom connector. On Team and Enterprise an owner adds it. |
| [Claude Code](https://code.claude.com/docs/en/mcp) | Run its command under Commands, then type `/mcp`, pick spotter and sign in. | Tried with Spotter. |
| [ChatGPT](https://help.openai.com/en/articles/12584461-connecting-custom-mcp-servers-in-chatgpt) | On the web: Plugins, then "Add", then "Add custom MCP server". Enter a name and the address, leave Authentication on OAuth, tick the box, then "Create as a plugin". Install it, then type @ in a chat and pick it. | From its docs. Added on the web only. Full access needs Business, Enterprise or Edu. |
| [Gemini app](https://support.google.com/gemini/answer/17209137) | On gemini.google.com: Settings, then "Connected Apps". Under "Custom apps", add a custom app, enter the address, then "Next" and follow the steps. | From its docs. Added on the web only, then it works in the phone app too. US only, 18 or over, personal account, English, History on. |
| [Grok](https://docs.x.ai/grok/connectors) | At grok.com/connectors: "New Connector", then "Custom". Enter the address and sign in. | From its docs. |
| [Mistral](https://docs.mistral.ai/vibe/work/web/connectors/mcp-connectors) | In Work: Connectors, then "+ Add Connector", then the "Custom MCP Connector" tab. Enter a name with no spaces, such as spotter, and the address, then "Connect". Sign in and approve. | Tried with Spotter. On Free, Pro and Student plans the account owner adds it. |
| [Perplexity](https://www.perplexity.ai/help-center/en/articles/13915507-adding-custom-remote-connectors) | Plugins in the sidebar, then "Add custom", then "Add MCP connector", then "Remote". Enter a name and the address. Under Advanced, set Authentication to OAuth and Transport to Streamable HTTP. Tick the box, then "Add", then press the card to sign in. | From its docs. In an organization, an admin must let members add connectors. |
| [GitHub Copilot in VS Code](https://code.visualstudio.com/docs/agent-customization/mcp-servers) | Run "MCP: Add Server", choose HTTP, and enter the address. Or add the JSON under Commands. | From its docs. |
| [Cursor](https://cursor.com/docs/mcp) | Add the JSON under Commands to `~/.cursor/mcp.json`, then sign in. | From its docs. |

"From its docs" means the steps follow that app's own docs and have not been tried with Spotter yet.

What cannot add Spotter today: the consumer Microsoft Copilot app, as no Microsoft page we found says it can. ChatGPT's phone app, as Spotter can be added on the web only. And the ChatGPT plans that ChatGPT's own page does not name, except Plus, where we saw the same form.

Any other MCP client that supports remote servers with OAuth sign-in: add Spotter there the same way, by its address. A client that only speaks stdio can go through the [mcp-remote](https://github.com/geelen/mcp-remote) bridge, by its README: `npx mcp-remote` followed by the address.

## Commands

For the tools set up by a command or a file. Claude Code has been tried with Spotter. The others follow each tool's own docs.

[Claude Code](https://code.claude.com/docs/en/mcp), run once, then type `/mcp` and sign in:

```
claude mcp add --transport http --scope user spotter https://spottermcp.com/mcp
```

[Codex CLI](https://learn.chatgpt.com/docs/extend/mcp?surface=cli), in `~/.codex/config.toml`:

```
[mcp_servers.spotter]
url = "https://spottermcp.com/mcp"
```

Then sign in with `codex mcp login spotter`.

[Antigravity CLI](https://antigravity.google/docs/mcp/), run once, then type `/mcp`, pick spotter, marked Auth Needed, and choose Authenticate. Sign in in the browser, then paste the code it gives you into the terminal. It is added for all your projects:

```
agy mcp add --type http spotter https://spottermcp.com/mcp
```

[Cursor](https://cursor.com/docs/mcp), in `~/.cursor/mcp.json`:

```
{
  "mcpServers": {
    "spotter": {
      "url": "https://spottermcp.com/mcp"
    }
  }
}
```

[VS Code](https://code.visualstudio.com/docs/agents/reference/mcp-configuration), in `.vscode/mcp.json` or your user `mcp.json`:

```
{
  "servers": {
    "spotter": {
      "type": "http",
      "url": "https://spottermcp.com/mcp"
    }
  }
}
```

[Zed](https://zed.dev/docs/ai/mcp), in its settings file. With no Authorization header, Zed asks you to sign in:

```
{
  "context_servers": {
    "spotter": {
      "url": "https://spottermcp.com/mcp"
    }
  }
}
```

## Starter prompt

Paste this into a new chat once Spotter is added. `whoami` is the function that tells your assistant whose account it is and what to set up:

```
Hi Spotter, help me set up.
Call whoami first and do what it says.
Ask me its questions together. I can skip any of them.
Use Spotter's numbers, not your own. If a number is an estimate, say so.
```

## What to say

| You say | What happens |
|---|---|
| "Back squat, 3 sets of 5 at 80 kg" | The session is logged, with any new bests |
| "Lunch: two rotis and dal" | The assistant asks how much dal, then logs the whole meal at once, each number tagged with who supplied it |
| "Lunch was a chicken wrap: 520 kcal, 32 g protein, 48 g carbs, 18 g fat" | Protein, carbs and fat are kept beside the calories, each marked as yours or the assistant's estimate, and each day shows them against the daily goals you set |
| "Save my usual lunch: 2 rotis and a bowl of dal" | The meal is kept as one saved food. "Had my usual lunch" then logs it |
| "Weighed 79.4 this morning" | You can log several weigh-ins a day. Your weight is always the latest one, as the scale said it, and a line on Progress goes through them. If a weigh-in differs by more than 3% from your average over the last 7 days, Spotter asks about it first |
| "30 minutes on the treadmill" | A calorie estimate from your body weight, kept beside the machine's number when you give one |
| "How am I doing?" | What you work towards comes first, and where each goal stands. Then your latest weigh-in and how your weight has moved, calories a day, lift sessions and cardio minutes against your targets, and your maintenance calories once enough is logged |
| "Am I on track?" | For each open goal with a date, you hear how far ahead you are, that you are on the line, or what is left and by when. A goal with no date says how far you have come and what is left. Once you have logged enough, you also get a range of dates when you might reach it |
| "I want to walk 10,000 steps a day" | It is kept as an amount for each day, as calories, protein, sleep and water can be. A wish with no number, such as "get abs", is kept as a note in your words while your notes are on |
| "Save my push day: bench 3 sets of 8 at 60, dips 3 by 10" | The routine is kept by name. "Log my push day" then logs its sets |
| "Save my legs day: 10 minutes on the rower, squats 4 by 5, a 60 second plank 3 times" | Holds, carries and cardio go in a routine too, in the order done. Each item shows last time's numbers with their date |
| "I'm starting an 8 week program: push day on Mondays, pull day on Wednesdays, legs day on Fridays" | The program is kept: a saved routine for each training day, in blocks of weeks. "What's my workout today?" then names this week's number and today's routine, or the next one on a rest day |
| "Bring my weigh-ins over from my old app", with its export | First a preview, which writes no entries: what would go in, what is already there, what was refused. After your yes, only what the preview showed can be written |
| "Today is a rest day" or "that is everything I ate" | Spotter keeps that for the day. A day with nothing logged is then known to be rest, not a workout nobody logged, and averages know which days have all their food |
| "Bench 100 for 5, 5 and 4. The last set had 1 left" | Each set keeps the details you gave: reps left, a warm-up, one side, the rest before it, paused or close grip. Warm-ups are left out of every count of sets |
| "80 for 8, then dropped to 60 for 6" | It is one set with two parts, and counts as one. Both parts count in the volume |
| "Undo that", right after a log | That log is taken back in the chat, with no page to open |
| "Ran 8 km in the blue Pegasus", and later "Which shoes have I run the furthest in?" | The run keeps which shoes you wore. When you ask, you get the km in each pair, the most first |
| "I had the flu from Monday to Thursday" | The illness is kept with its dates. When you ask, Spotter gives the days before, during and after it, and never says why they differ |
| "Grip test today: 52 kg" | A test or a score of your own is kept under the name you give it, with its history |
| "Keep my body weight between 78 and 81 kg" | It becomes a goal to stay inside a range, next to your goals to reach something. Spotter says whether you are inside it |
| "Put a note on today's session: bench felt heavy" | The note is kept with the entry, in your words. Any entry can carry one |
| "3 sets of 10 on the shuttle press at my gym" | An exercise that is new to Spotter is kept under your words in the same go, with its own history and bests. If the name may be a misspelling, you are asked which one you mean |
| "Tell Spotter's maker the progress chart is confusing" | The note is kept for the person who runs Spotter. No reply comes back through Spotter |

In a chat app that can draw it, a small card under the reply shows what was logged, or the graph behind an answer. The words say the same without it.

Some things are done on the site, or can be:

- **Import a file.** The Import page reads a CSV, text, JSON or zip export from another app in your browser, and sends only the rows it matched. You see the preview, then say yes. A long history is written in parts, so you can leave the page. An import can be undone for 90 days; an entry you have changed since stays.
- **Climbs.** Tell the assistant the grade and whether you finished it, and how many tries it took if you counted, or add one from Settings. The assistant can read, change and delete one, and say how your climbing is going.
- **Private notes.** What you tell the assistant about yourself: what you work towards, what to keep in mind, your usual week. The boxes you tick when you join turn them on. In Settings you can stop Spotter keeping them or the assistant reading them, and erase them all.

Spotter never receives a photo. The assistant reads a photo of a meal and sends its foods as words and numbers, as estimates with their portions.

## Under the hood

- The MCP functions listed in `docs/can-and-cant-switched.md`, two resources to read, and the pages of the 2 cards a chat app can draw, over streamable HTTP.
- Python 3.12, Starlette, SQLAlchemy, Alembic, the `mcp` library and Postgres. Sign-in goes through an outside provider (WorkOS AuthKit) for the web and the assistant, so both reach one account.
- Every write locks the person's row first and passes the same checks whether it came from the assistant or a form. Each person has a limit on writes to their record. That limit never blocks changes to permissions or sharing, or deletion of the account.
- Every write is safe to send twice. A call may carry its own key. The same call with the same key again writes nothing: it gets the first answer back, or is told it was already done. Every form that writes carries a hidden key, so a double click saves once. Answers are kept for a day.
- Spotter keeps the values from before each edit: the newest 10 for each entry, for 90 days. The assistant can undo the last edit, and so can a button on most pages. An edit form older than the entry's last change is refused.
- Feedback goes through the assistant. A note is sent only when the person asks, or says yes to an offer. Each person has a limit, and the same note is saved only once. The owner alone reads the notes, each with the names of the functions that account called around then, never what was logged. A note is in the person's export and goes with the account.
- Safety limits: a sized connection pool, a time limit on every query, lock wait and idle transaction, a read limit and a page limit per person (300 each in 10 minutes), a 1 MiB cap on a request (8 MiB of rows on the Import page), and an export limit of one at a time and 5 an hour per person. The database checks its own rules too: a sign and a ceiling on every number a person's row holds, and the closed value lists. A database that is too busy answers that it is busy, not with a crash.
- A call log with a trace: one row per function call, with a request id that is also on the log lines and the response, the names of the fields sent, the kind of entry, the AI app's name and no other value, whether it wrote, and where a failed call stopped. Rows are deleted after 90 days.
- The tests run by hand before each push: the tests of the files touched, then the whole suite once. A push of docs alone runs the tests that read them.
- Evals: Claude, Codex or a Gemini host against a local copy with a throwaway person; the server records every call it received, and the eval judges that, not the model's own account of what it did. The cases are in `evals/cases.json` and `evals/switched_cases.json`, 3 runs each. The runner pins each model and its reasoning effort. Each run's result is recorded in `BUILD_LOG.md`, and how the evals run is in `docs/evals.md`.

## Read more

| File | What it is |
|---|---|
| `docs/can-and-cant-switched.md` | What Spotter records, what its numbers mean, and what it cannot know. Served to the assistant as an MCP resource |
| `docs/architecture.md` | How Spotter is laid out, and where each thing is. Start here to change the code |
| `docs/logging.md`, `docs/goals.md`, `docs/exercises.md`, `docs/card.md` | How one part works today, a page each: a log, goals, exercise names, the 2 cards |
| `docs/website.md`, `docs/pages.md` | The public pages, and the pages behind sign-in |
| `docs/rebirth.md` | The new stores: what is on them |
| `library/CONTEXT.md` | The rules an answer, a picture and a goal go by, and which page holds which |
| `docs/evals.md` | How the evals run and what they do not prove |
| `docs/records/domain-move.md` | The steps that moved the site to spottermcp.com, and the checks after |
| `BUILD_LOG.md` | How each stage was built, reviewed and checked live |
| `docs/contracts/` | Each stage's and each item's contract: what it had to do, fixed before its builders started |
| `tools/probe.py` | Checks a running server from outside, without a token |
| `tools/mcp_call.py` | Calls one function on a running server the way an assistant would, with a token read from the environment |
| `tools/load.py` | A load test, run only against a local database |

Tests: Python 3.12, `pip install -r requirements.txt -r requirements-dev.txt`, then `python -m pytest tests -q`.

## Contact

To reach the person who runs Spotter, use Contact at the foot of the live site. Problems with the code can go on the issues page.

## Licence

MIT for the code: see `LICENSE`. The cardio MET values, codes and activity descriptions come from the 2024 Adult Compendium of Physical Activities and keep its own terms: see `NOTICE`.
