"""Reminder Bot: tags this week's pair in the house group on Tuesday night and Wednesday evening,
and hands duty to the next pair on Thursday morning. Times are Pacific.

Settings come from the environment:
  TELEGRAM_BOT_TOKEN  from @BotFather
  CHAT_ID             the group the reminders go to
  ROSTER              JSON pairs in turn order, e.g. [[{"name": "Wayne", "id": 123}, ...], ...]
  ANCHOR_WEDNESDAY    the pickup Wednesday of the first pair's week, e.g. 2026-12-09
  STATE_PATH          where swaps, skips and Done taps are saved (default /data/state.json)
"""

import html
import logging
import os
from datetime import date, datetime, time, timedelta

from telegram import InlineKeyboardButton, InlineKeyboardMarkup, Update
from telegram.constants import ParseMode
from telegram.ext import Application, CallbackQueryHandler, CommandHandler, ContextTypes

from rotation import TZ, HANDOFF, Person, Rotation, State, load_roster, pickup_wednesday

logging.basicConfig(format="%(asctime)s %(levelname)s %(name)s: %(message)s", level=logging.INFO)
logging.getLogger("httpx").setLevel(logging.WARNING)
log = logging.getLogger("reminder-bot")

CHAT_ID = int(os.environ["CHAT_ID"])
rotation = Rotation(
    load_roster(os.environ["ROSTER"]),
    date.fromisoformat(os.environ["ANCHOR_WEDNESDAY"]),
    State(os.environ.get("STATE_PATH", "/data/state.json")),
)
ROSTER_IDS = {p.id for pair in rotation.roster for p in pair if p.id}

# python-telegram-bot numbers days from Sunday = 0.
TUESDAY, WEDNESDAY, THURSDAY = 2, 3, 4


def mention(p: Person) -> str:
    """A tag that notifies the person, or just their name if their Telegram ID isn't in the roster yet."""
    name = html.escape(p.name)
    return f'<a href="tg://user?id={p.id}">{name}</a>' if p.id else name


def mentions(pair: list[Person]) -> str:
    return " and ".join(mention(p) for p in pair)


def names(pair: list[Person]) -> str:
    return " and ".join(p.name for p in pair)


def done_button(week: date) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup([[InlineKeyboardButton("✅ Done", callback_data=f"done:{week.isoformat()}")]])


async def send(context: ContextTypes.DEFAULT_TYPE, text: str, week: date | None = None) -> None:
    await context.bot.send_message(
        CHAT_ID, text, parse_mode=ParseMode.HTML, reply_markup=done_button(week) if week else None
    )


async def tuesday_reminder(context: ContextTypes.DEFAULT_TYPE) -> None:
    week = pickup_wednesday(datetime.now(TZ))
    if rotation.is_skipped(week) or rotation.done_by(week):
        return
    pair = rotation.pair(week)
    await send(context, f"🗑️ {mentions(pair)}, you're on trash this week. Pickup is <b>tomorrow night</b>.\nTap ✅ once the bins are out.", week)


async def wednesday_reminder(context: ContextTypes.DEFAULT_TYPE) -> None:
    week = pickup_wednesday(datetime.now(TZ))
    if rotation.is_skipped(week) or rotation.done_by(week):
        return
    pair = rotation.pair(week)
    await send(context, f"⏰ {mentions(pair)}, trash goes out <b>tonight</b>! Pickup is tonight.\nTap ✅ once the bins are out.", week)


async def thursday_handoff(context: ContextTypes.DEFAULT_TYPE) -> None:
    week = pickup_wednesday(datetime.now(TZ))
    pair, nxt = rotation.pair(week), rotation.pair(week + timedelta(days=7))
    await send(context, f"🔁 Trash duty this week: {mentions(pair)}.\nNext week: {html.escape(names(nxt))}.")


async def on_done(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    week = date.fromisoformat(query.data.removeprefix("done:"))
    pair = rotation.pair(week)
    tapper = next((p for p in pair if p.id == query.from_user.id), None)
    if tapper is None:
        await query.answer(f"Only {names(pair)} can mark this week done.", show_alert=True)
        return
    if not rotation.done_by(week):
        rotation.mark_done(week, tapper.name)
    await query.answer("Thanks! 🙌")
    await query.edit_message_text(
        f"✅ Trash is out. Thanks {html.escape(rotation.done_by(week))}!", parse_mode=ParseMode.HTML
    )


async def oncall(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    week = pickup_wednesday(datetime.now(TZ))
    lines = [f"🗑️ This week (pickup Wed {week:%b %-d}): {names(rotation.pair(week))}"]
    if rotation.is_skipped(week):
        lines.append("   Reminders skipped this week.")
    elif done := rotation.done_by(week):
        lines.append(f"   Done ✅ by {done}")
    lines.append(f"Next week: {names(rotation.pair(week + timedelta(days=7)))}")
    await update.message.reply_text("\n".join(lines))


def from_roommate(update: Update) -> bool:
    return update.effective_user.id in ROSTER_IDS


async def swap(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not from_roommate(update):
        await update.message.reply_text("Only roommates on the roster can swap.")
        return
    week = pickup_wednesday(datetime.now(TZ))
    rotation.swap_with_next(week)
    await update.message.reply_text(
        f"🔄 Swapped. This week: {names(rotation.pair(week))}. "
        f"Next week: {names(rotation.pair(week + timedelta(days=7)))}."
    )


async def skip(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not from_roommate(update):
        await update.message.reply_text("Only roommates on the roster can skip a week.")
        return
    week = pickup_wednesday(datetime.now(TZ))
    rotation.skip(week)
    await update.message.reply_text(f"⏭️ No trash reminders for the week of Wed {week:%b %-d}. Duty still moves on Thursday.")


async def whoami(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    u = update.effective_user
    await update.message.reply_text(f"{u.full_name}: {u.id}\nThis chat: {update.effective_chat.id}")


async def help_text(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    week = pickup_wednesday(datetime.now(TZ))
    current = rotation.pair_index(week)
    order = "\n".join(
        f"{i + 1}. {names(pair)}{'  ← this week' if i == current else ''}"
        for i, pair in enumerate(rotation.roster)
    )
    await update.message.reply_text(
        "👋 Hi, I'm Reminder Bot. I keep track of whose turn it is to take the trash out.\n\n"
        "Each week one pair is on duty, in this order:\n"
        f"{order}\n\n"
        "🕗 Tuesday 8pm: heads-up, pickup is tomorrow night\n"
        "🕕 Wednesday 6pm: take it out tonight\n"
        "🔁 Thursday 9am: duty passes to the next pair\n"
        "(All times Pacific.) Tap ✅ Done on a reminder once the bins are out and I'll stop nagging.\n\n"
        "/oncall – who's on this week and next\n"
        "/swap – trade this week with next week's pair\n"
        "/skip – no reminders this week (e.g. holiday)\n"
        "/whoami – your Telegram ID"
    )


def main() -> None:
    app = Application.builder().token(os.environ["TELEGRAM_BOT_TOKEN"]).build()
    app.add_handler(CommandHandler(["start", "help"], help_text))
    app.add_handler(CommandHandler("oncall", oncall))
    app.add_handler(CommandHandler("swap", swap))
    app.add_handler(CommandHandler("skip", skip))
    app.add_handler(CommandHandler("whoami", whoami))
    app.add_handler(CallbackQueryHandler(on_done, pattern=r"^done:"))

    jobs = app.job_queue
    jobs.run_daily(tuesday_reminder, time(20, 0, tzinfo=TZ), days=(TUESDAY,))
    jobs.run_daily(wednesday_reminder, time(18, 0, tzinfo=TZ), days=(WEDNESDAY,))
    jobs.run_daily(thursday_handoff, HANDOFF.replace(tzinfo=TZ), days=(THURSDAY,))

    log.info("Reminder Bot started; roster %s", [names(p) for p in rotation.roster])
    app.run_polling(allowed_updates=Update.ALL_TYPES)


if __name__ == "__main__":
    main()
