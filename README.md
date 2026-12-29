# Spotter: a free fitness MCP server for Claude and ChatGPT

A free fitness log you keep by talking to Claude, ChatGPT or another AI.

Tell your AI what you trained, ate or weighed. It saves it in Spotter. Ask how you're doing, and Spotter works out the answer from your own log.

**[Add Spotter to your AI](https://spottermcp.com/setup)** | [Website](https://spottermcp.com) | Address: `https://spottermcp.com/mcp`

<img src="docs/images/log-and-card.png" width="460" alt="A message in a chat, and the card Spotter draws under it: breakfast, 426 kcal, and what is left of the day.">

## Things you can say

- "Hey Spotter, what can you do for me?"
- "I did squats and bench press today."
- "Had eggs on toast and a coffee for breakfast."
- "Here's a photo of my lunch."
- "Went for a run this morning. Felt good."
- "Am I getting stronger?"
- "I want to lose some weight before summer."
- "Undo that."

## Why use it

- **One message for your whole day.** There are no forms.
- **Food from a photo.** Your AI estimates the calories, and Spotter saves them. The photo stays with your AI app.
- **Any exercise.** If it is not on our list, Spotter saves it under the name you use.
- **One log for all your AIs.** Use two together, or switch, and your log stays the same.
- **It remembers.** Your log stays outside the chat. A new chat can read last month's workouts.
- **Real numbers.** Spotter works out your totals, bests and progress in code, from your own entries.

[Why use Spotter](https://spottermcp.com/why) | [Your first day](https://spottermcp.com/hi) | [Questions](https://spottermcp.com/faq) | [Everything it can do](https://spottermcp.com/what-it-can-do)

## Set up

1. In your AI app, add a custom connector (some say plugin or MCP server) with this address: `https://spottermcp.com/mcp`
2. Sign in with Google.
3. Start a new chat and say: "Set up Spotter with me, and use it for my diet and exercise in all our chats."

[Steps for each app, and help if something fails](https://spottermcp.com/setup)

Your AI app has to let you add plugins or connectors. Some need a paid plan for that.

## Questions

**What does it cost?** Spotter is free, and there are no ads.

**How accurate are the calories from a photo?** It's a rough number. Say what the food is and how much there was, and it gets better. [More on accuracy](https://spottermcp.com/food-photos)

**What if I change AI?** Add Spotter to the new one and sign in with the same Google account. Your whole log is there.

**Can I bring my old data?** Yes, from Hevy, MyFitnessPal, Cronometer and Strava. It also reads CSV and JSON files.

**What about my watch, barcodes or reminders?** Your AI can help with those. [Watches, labels and reminders](https://spottermcp.com/why)

**Who can see my log?** You, your AI and the company behind it. The person who runs Spotter and the companies that host it can reach it too. It is never sold. [Privacy](https://spottermcp.com/privacy)

## For developers

Spotter is a remote MCP server over streamable HTTP, with OAuth sign-in. It is written in Python, with Starlette, SQLAlchemy and Postgres.

| To know | Read |
|---|---|
| How it is laid out | `docs/architecture.md` |
| How to build, test and release it | `docs/building.md` |
| What each part does | `docs/logging.md`, `docs/goals.md`, `docs/exercises.md`, `docs/card.md` |
| What an AI reads about Spotter | `docs/can-and-cant-switched.md` |
| How it is tested with real AIs | `docs/evals.md` |
| How each part was built | `BUILD_LOG.md`, `docs/contracts/` |

## Contact

Use Contact at the foot of [the site](https://spottermcp.com). For a problem with the code, open an issue.

## Licence

MIT, see `LICENSE`. The cardio values come from the 2024 Adult Compendium of Physical Activities and keep its own terms, see `NOTICE`.

<sub>Not related to ThoughtSpot's Spotter.</sub>
