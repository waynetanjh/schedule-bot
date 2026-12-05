# schedule-bot

**Reminder Bot** ([@tinyfish_reminder_bot](https://t.me/tinyfish_reminder_bot)) keeps track of whose turn it is to take the trash out in our house group chat on Telegram.

Feel free to make any changes: open a pull request, and once it's merged into `main` it deploys by itself (see [Deploying](#deploying)).

## How it works

Roommates are split into pairs, and the pairs take turns **round robin**, one week each: pair 1, pair 2, pair 3, then back to pair 1. The bot tags the pair on duty:

| When (Pacific time) | What the bot does |
|---|---|
| Tuesday 8:00pm | Heads-up: pickup is tomorrow night. Has a ✅ Done button. |
| Wednesday 6:00pm | Take it out tonight. Skipped if someone already tapped Done. |
| Thursday 9:00am | Duty passes to the next pair, and the bot says who. |

Only the pair on duty can tap Done.

## Commands

| Command | What it does |
|---|---|
| `/help` | How the bot works, plus a link to this repo |
| `/duty` | Who's on duty this week, and the next few weeks with dates (swaps included) |
| `/swap 12/16 12/23` | Trade those two weeks with the other pair, who has to accept (see below) |
| `/whoami` | Your Telegram user ID, for adding someone to the roster |

### Swapping weeks

`/swap 12/16 12/23` swaps whoever is on those two weeks. `/duty` lists the upcoming dates. Dates can also be written `Dec 16` or `2026-12-16`, and any day counts as the duty week it falls in.

Nobody can push their week onto someone else without that person agreeing:

1. The person asking must be in one of the two pairs.
2. The bot tags the other pair with **✅ Accept** and **❌ Decline** buttons. Nothing changes unless someone in that pair taps Accept. The pair that asked can tap Decline to cancel.

A request is refused for weeks in the past or weeks already marked done. Accept does nothing if the rotation changed since the request was sent.

## Code

| File | What's in it |
|---|---|
| `rotation.py` | Whose week it is, worked out from the date, plus swaps and Done taps saved to a JSON file |
| `bot.py` | The Telegram commands, buttons and the three weekly reminders |
| `test_rotation.py` | Tests for the rotation |

A duty week is named by its pickup Wednesday and runs from Thursday 9am to the next Thursday 9am. Pair `n` is on duty `n` weeks after `ANCHOR_WEDNESDAY`, counting round robin, unless a swap overrode that week.

The bot asks Telegram for new messages (long polling), so it needs no public URL. Only one copy can run per bot token: if you run it locally with the real token, the deployed copy stops getting messages until you stop yours.

## Settings

All come from environment variables; none are in this repo.

| Variable | |
|---|---|
| `TELEGRAM_BOT_TOKEN` | From @BotFather |
| `CHAT_ID` | The group the reminders go to |
| `ROSTER` | JSON pairs in turn order: `[[{"name": "A", "id": 123}, {"name": "B", "id": 456}], ...]`. IDs come from `/whoami` |
| `ANCHOR_WEDNESDAY` | Pickup Wednesday of pair 1's first week, e.g. `2026-12-09` |
| `STATE_PATH` | Where swaps and Done taps are saved. Default `/data/state.json` |

## Running the tests

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt pytest
.venv/bin/pytest
```

To try the bot yourself, make your own bot with @BotFather, add it to a test group, and run `python bot.py` with the settings above.

## Deploying

The bot runs on a Kubernetes cluster managed by ArgoCD. Every push to `main`, including a merged pull request, runs `.github/workflows/publish-image.yml`, which:

1. builds the image for amd64 and arm64 and pushes it to `ghcr.io/waynetanjh/schedule-bot:sha-<commit>`
2. points the cluster's config at that new tag, and ArgoCD rolls it out within a few minutes

The roster, chat ID and bot token live in the cluster's config, not here. To change who's in the rotation, ask Wayne.
