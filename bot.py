"""Reminder Bot: tags this week's pair in the house group on Tuesday night, the evening before the
Wednesday 8am pickup, and hands duty to the next pair on Thursday morning. Times are Pacific.

Settings come from the environment:
  TELEGRAM_BOT_TOKEN  from @BotFather
  CHAT_ID             the group the reminders go to
  ROSTER              JSON pairs in turn order, e.g. [[{"name": "Wayne", "id": 123}, ...], ...]
  ANCHOR_WEDNESDAY    the pickup Wednesday of the first pair's week, e.g. 2026-12-16
  STATE_PATH          where Done taps are saved (default /data/state.json)
"""

import html
import logging
import os
from datetime import date, datetime, time, timedelta

from telegram import BotCommand, InlineKeyboardButton, InlineKeyboardMarkup, Update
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

# python-telegram-bot numbers days from Sunday = 0.
TUESDAY, THURSDAY = 2, 4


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
    await send(context, f"🗑️ {mentions(pair)}, you're on trash this week. Pickup is <b>tomorrow at 8am</b>, so put the bins out tonight.\nTap ✅ once the bins are out.", week)


async def thursday_handoff(context: ContextTypes.DEFAULT_TYPE) -> None:
    week = pickup_wednesday(datetime.now(TZ))
    last, after = week - timedelta(weeks=1), week + timedelta(weeks=1)
    await send(
        context,
        f"🔁 Wednesday {last:%-m/%-d} is done. Next pickup is <b>Wed {week:%-m/%-d}</b>: {mentions(rotation.pair(week))}.\n"
        f"After that, Wed {after:%-m/%-d}: {html.escape(names(rotation.pair(after)))}.",
    )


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
    """The pair for the coming pickup and the ones after it."""
    week = pickup_wednesday(datetime.now(TZ))
    lines = [f"🗑️ <b>Pickup Wed {week:%-m/%-d}</b>: {html.escape(names(rotation.pair(week)))}"]
    if done := rotation.done_by(week):
        lines.append(f"Done ✅ by {html.escape(done)}")
    lines.append("\n<b>Up next</b> (round robin):")
    for k in range(1, len(rotation.roster) + 1):
        later = week + timedelta(weeks=k)
        lines.append(f"Wed {later:%-m/%-d} – {html.escape(names(rotation.pair(later)))}")
    await update.message.reply_text("\n".join(lines), parse_mode=ParseMode.HTML)


def member(pair: list[Person], user_id: int) -> Person | None:
    return next((p for p in pair if p.id == user_id), None)


async def whoami(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    u = update.effective_user
    await update.message.reply_text(f"{u.full_name}: {u.id}\nThis chat: {update.effective_chat.id}")


async def help_text(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    await update.message.reply_text(
        "👋 Hi, I'm Reminder Bot. I keep track of whose turn it is to take the trash out.\n\n"
        "<b>How it works</b>\n"
        "Roommates are split into pairs, and the pairs take turns one week each (round robin). "
        "I tag the pair on duty:\n"
        "🕗 Tuesday 8pm: put the bins out tonight, pickup is Wednesday 8am\n"
        "🔁 Thursday 9am: duty passes to the next pair, for the following Wednesday's pickup\n"
        "All times are Pacific. Tap ✅ Done on the reminder once the bins are out.\n\n"
        "<b>Commands</b>\n"
        "/duty – who has the coming pickup and the order after that\n"
        "/whoami – your Telegram ID\n\n"
        '🛠️ Want to change how I work? <a href="https://github.com/waynetanjh/schedule-bot">Here\'s my code</a>. '
        "Pull requests welcome.",
        parse_mode=ParseMode.HTML,
        disable_web_page_preview=True,
    )


COMMANDS = [
    BotCommand("duty", "Who has the coming trash pickup and the order after"),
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
    app.add_handler(CommandHandler("whoami", whoami))
    app.add_handler(CallbackQueryHandler(on_done, pattern=r"^done:"))

    jobs = app.job_queue
    jobs.run_daily(tuesday_reminder, time(20, 0, tzinfo=TZ), days=(TUESDAY,))
    jobs.run_daily(thursday_handoff, HANDOFF.replace(tzinfo=TZ), days=(THURSDAY,))

    log.info("Reminder Bot started; roster %s", [names(p) for p in rotation.roster])
    app.run_polling(allowed_updates=Update.ALL_TYPES)


if __name__ == "__main__":
    main()
