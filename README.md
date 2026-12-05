# schedule-bot

Reminder Bot ([@tinyfish_reminder_bot](https://t.me/tinyfish_reminder_bot)) for a house group chat on Telegram. One pair of roommates takes the trash out each week, and the bot tags them:

| When (Pacific) | What |
|---|---|
| Tuesday 8:00pm | Heads-up: pickup is tomorrow night. ✅ Done button. |
| Wednesday 6:00pm | Take it out tonight. Skipped if someone tapped Done. |
| Thursday 9:00am | Duty passes to the next pair. |

Commands: `/oncall`, `/swap` (the pair on duty asks another pair to trade weeks; that pair has to tap Accept), `/whoami`, `/help`. Only the pair on duty can tap Done or ask to swap.

## Settings

All from the environment; none are in this repo.

| Variable | |
|---|---|
| `TELEGRAM_BOT_TOKEN` | From @BotFather |
| `CHAT_ID` | The group the reminders go to |
| `ROSTER` | JSON pairs in turn order: `[[{"name": "A", "id": 123}, {"name": "B", "id": 456}], ...]` |
| `ANCHOR_WEDNESDAY` | Pickup Wednesday of the first pair's week, e.g. `2026-12-09` |
| `STATE_PATH` | Where swaps and Done taps are saved. Default `/data/state.json` |

## Run and test

```bash
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt pytest
.venv/bin/pytest
```

Pushing to `main` publishes `ghcr.io/waynetanjh/schedule-bot:sha-<commit>`. It is deployed from `apps/schedule-bot/` in k8s-infrastructure.
