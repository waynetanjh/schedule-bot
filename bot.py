"""Reminder Bot: tags this week's pair in the house group on Tuesday night and Wednesday evening,
and hands duty to the next pair on Thursday morning. Times are Pacific.

Settings come from the environment:
  TELEGRAM_BOT_TOKEN  from @BotFather
  CHAT_ID             the group the reminders go to
  ROSTER              JSON pairs in turn order, e.g. [[{"name": "Wayne", "id": 123}, ...], ...]
  ANCHOR_WEDNESDAY    the pickup Wednesday of the first pair's week, e.g. 2026-12-09
  STATE_PATH          where swaps and Done taps are saved (default /data/state.json)
"""

import html
import logging
import os
from datetime import date, datetime, time, timedelta

from telegram import BotCommand, InlineKeyboardButton, InlineKeyboardMarkup, Update
from telegram.constants import ParseMode
from telegram.ext import Application, CallbackQueryHandler, CommandHandler, ContextTypes

from rotation import TZ, HANDOFF, Person, Rotation, State, load_roster, parse_weeks, pickup_wednesday

logging.basicConfig(format="%(asctime)s %(levelname)s %(name)s: %(message)s", level=logging.INFO)
logging.getLogger("httpx").setLevel(logging.WARNING)
log = logging.getLogger("reminder-bot")

CHAT_ID = int(os.environ["CHAT_ID"])
rotation = Rotation(
    load_roster(os.environ["ROSTER"]),
    date.fromisoformat(os.environ["ANCHOR_WEDNESDAY"]),
    State(os.environ.get("STATE_PATH", "/data/state.json")),
)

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
    if rotation.done_by(week):
        return
    pair = rotation.pair(week)
    await send(context, f"🗑️ {mentions(pair)}, you're on trash this week. Pickup is <b>tomorrow night</b>.\nTap ✅ once the bins are out.", week)


async def wednesday_reminder(context: ContextTypes.DEFAULT_TYPE) -> None:
    week = pickup_wednesday(datetime.now(TZ))
    if rotation.done_by(week):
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
    tapper = member(pair, query.from_user.id)
    if tapper is None:
        await query.answer(f"Only {names(pair)} can mark this week done.", show_alert=True)
        return
    if not rotation.done_by(week):
        rotation.mark_done(week, tapper.name)
    await query.answer("Thanks! 🙌")
    await query.edit_message_text(
        f"✅ Trash is out. Thanks {html.escape(rotation.done_by(week))}!", parse_mode=ParseMode.HTML
    )


async def duty(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """This week's pair and the next few weeks, with any swaps applied."""
    week = pickup_wednesday(datetime.now(TZ))
    lines = [f"🗑️ <b>This week</b> (pickup Wed {week:%-m/%-d}): {html.escape(names(rotation.pair(week)))}"]
    if done := rotation.done_by(week):
        lines.append(f"Done ✅ by {html.escape(done)}")
    lines.append("\n<b>Up next</b> (round robin):")
    for k in range(1, len(rotation.roster) + 1):
        later = week + timedelta(weeks=k)
        lines.append(f"Wed {later:%-m/%-d} – {html.escape(names(rotation.pair(later)))}")
    await update.message.reply_text("\n".join(lines), parse_mode=ParseMode.HTML)


def member(pair: list[Person], user_id: int) -> Person | None:
    return next((p for p in pair if p.id == user_id), None)


SWAP_USAGE = "Usage: /swap 12/16 12/23\nSwaps whoever is on those two weeks. See /duty for dates."


def swap_problem(weeks: list[date], this_week: date) -> str | None:
    """Why these two weeks can't be swapped, or None if they can."""
    if len(weeks) != 2:
        return SWAP_USAGE
    a, b = weeks
    if a < this_week or b < this_week:
        return "Those weeks are in the past. Pick this week or later; /duty shows the dates."
    if rotation.pair_index(a) == rotation.pair_index(b):
        return f"{names(rotation.pair(a))} are on both of those weeks, so there's nothing to swap."
    if rotation.done_by(a) or rotation.done_by(b):
        return "One of those weeks is already done, so it can't be swapped."
    return None


async def swap(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """/swap <date> <date> swaps whoever is on those two weeks, and tags both pairs so everyone sees."""
    if update.effective_chat.id != CHAT_ID:
        await update.message.reply_text("Swaps only work in the house group.")
        return
    this_week = pickup_wednesday(datetime.now(TZ))
    try:
        weeks = parse_weeks(" ".join(context.args), this_week - timedelta(days=6))
    except ValueError as e:
        await update.message.reply_text(f"{e}\n\n{SWAP_USAGE}")
        return
    if problem := swap_problem(weeks, this_week):
        await update.message.reply_text(problem)
        return
    a, b = sorted(weeks)
    rotation.swap_weeks(a, b)
    await update.message.reply_text(
        f"🔄 {html.escape(update.effective_user.first_name)} swapped weeks:\n"
        f"• Wed {a:%-m/%-d}: {mentions(rotation.pair(a))}\n"
        f"• Wed {b:%-m/%-d}: {mentions(rotation.pair(b))}",
        parse_mode=ParseMode.HTML,
    )


async def whoami(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    u = update.effective_user
    await update.message.reply_text(f"{u.full_name}: {u.id}\nThis chat: {update.effective_chat.id}")


async def help_text(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    await update.message.reply_text(
        "👋 Hi, I'm Reminder Bot. I keep track of whose turn it is to take the trash out.\n\n"
        "<b>How it works</b>\n"
        "Roommates are split into pairs, and the pairs take turns one week each (round robin). "
        "I tag the pair on duty:\n"
        "🕗 Tuesday 8pm: heads-up, pickup is tomorrow night\n"
        "🕕 Wednesday 6pm: take it out tonight\n"
        "🔁 Thursday 9am: duty passes to the next pair\n"
        "All times are Pacific. Tap ✅ Done on a reminder once the bins are out and I'll stop nagging.\n\n"
        "<b>Swapping</b>\n"
        "Can't do your week? /swap 12/16 12/23 swaps whoever is on those two weeks. "
        "I'll tag both pairs so everyone knows.\n\n"
        "<b>Commands</b>\n"
        "/duty – who's on this week and the order after that\n"
        "/swap 12/16 12/23 – swap who is on those two weeks\n"
        "/whoami – your Telegram ID\n\n"
        '🛠️ Want to change how I work? <a href="https://github.com/waynetanjh/schedule-bot">Here\'s my code</a>. '
        "Pull requests welcome.",
        parse_mode=ParseMode.HTML,
        disable_web_page_preview=True,
    )


COMMANDS = [
    BotCommand("duty", "Who is on trash this week and the order after"),
    BotCommand("swap", "Swap two weeks, e.g. /swap 12/16 12/23"),
    BotCommand("whoami", "Your Telegram ID"),
    BotCommand("help", "How this works"),
]


async def set_commands(app: Application) -> None:
    """Keep Telegram's command menu in step with the handlers below."""
    await app.bot.set_my_commands(COMMANDS)


def main() -> None:
    app = Application.builder().token(os.environ["TELEGRAM_BOT_TOKEN"]).post_init(set_commands).build()
    app.add_handler(CommandHandler(["start", "help"], help_text))
    app.add_handler(CommandHandler("duty", duty))
    app.add_handler(CommandHandler("swap", swap))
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
