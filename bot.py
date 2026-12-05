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


async def oncall(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    week = pickup_wednesday(datetime.now(TZ))
    lines = [f"🗑️ This week (pickup Wed {week:%b %-d}): {names(rotation.pair(week))}"]
    if done := rotation.done_by(week):
        lines.append(f"   Done ✅ by {done}")
    lines.append(f"Next week: {names(rotation.pair(week + timedelta(days=7)))}")
    await update.message.reply_text("\n".join(lines))


def member(pair: list[Person], user_id: int) -> Person | None:
    return next((p for p in pair if p.id == user_id), None)


def swap_blocker(user_id: int, week: date) -> str | None:
    """Why this person can't ask to swap this week, or None if they can."""
    pair = rotation.pair(week)
    if not member(pair, user_id):
        return f"Only {names(pair)} can ask to swap this week, since it's their turn."
    if rotation.done_by(week):
        return "This week's trash is already done, so there's nothing to swap."
    return None


# Swap buttons carry everything they need, so a request still works after a restart:
#   swap:pick:<pair>                     the on-duty pair picks who to ask
#   swap:yes|no:<week1>:<pair1>:<week2>:<pair2>   the other pair answers
async def swap(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """/swap shows the other pairs as buttons; /swap <n> asks pair n straight away."""
    week = pickup_wednesday(datetime.now(TZ))
    if blocker := swap_blocker(update.effective_user.id, week):
        await update.message.reply_text(blocker)
        return
    current = rotation.pair_index(week)
    others = [i for i in range(len(rotation.roster)) if i != current]
    if context.args:
        arg = context.args[0]
        if not arg.isdigit() or int(arg) - 1 not in others:
            choices = ", ".join(str(i + 1) for i in others)
            await update.message.reply_text(f"Pick a pair number from /help: {choices}.")
            return
        text, markup = swap_request(update.effective_user.id, week, int(arg) - 1)
        await update.message.reply_text(text, parse_mode=ParseMode.HTML, reply_markup=markup)
        return
    buttons = [
        [InlineKeyboardButton(f"{i + 1}. {names(rotation.roster[i])} (their week: {rotation.next_week_of(i, week):%b %-d})",
                              callback_data=f"swap:pick:{i}")]
        for i in others
    ]
    await update.message.reply_text(
        f"🔄 Which pair do you want to trade the week of {week:%b %-d} with? They'll have to accept.",
        reply_markup=InlineKeyboardMarkup(buttons),
    )


def swap_request(requester_id: int, week: date, target: int) -> tuple[str, InlineKeyboardMarkup]:
    """The message asking pair `target` to take this week in exchange for their next week."""
    current = rotation.pair_index(week)
    their_week = rotation.next_week_of(target, week)
    requester = member(rotation.roster[current], requester_id)
    ours, theirs = rotation.roster[current], rotation.roster[target]
    key = f"{week.isoformat()}:{current}:{their_week.isoformat()}:{target}"
    text = (
        f"🔄 {html.escape(requester.name)} wants to trade weeks:\n"
        f"• Week of {week:%b %-d}: {html.escape(names(theirs))} take the trash instead of {html.escape(names(ours))}\n"
        f"• Week of {their_week:%b %-d}: {html.escape(names(ours))} take it instead\n\n"
        f"{mentions(theirs)}, do you accept?"
    )
    markup = InlineKeyboardMarkup([[
        InlineKeyboardButton("✅ Accept", callback_data=f"swap:yes:{key}"),
        InlineKeyboardButton("❌ Decline", callback_data=f"swap:no:{key}"),
    ]])
    return text, markup


async def on_swap_pick(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    week = pickup_wednesday(datetime.now(TZ))
    if blocker := swap_blocker(query.from_user.id, week):
        await query.answer(blocker, show_alert=True)
        return
    target = int(query.data.removeprefix("swap:pick:"))
    if target == rotation.pair_index(week):
        await query.answer("That's already this week's pair.", show_alert=True)
        return
    text, markup = swap_request(query.from_user.id, week, target)
    await query.answer()
    await query.edit_message_text(text, parse_mode=ParseMode.HTML, reply_markup=markup)


async def on_swap_answer(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    _, answer, w1, i1, w2, i2 = query.data.split(":")
    week1, week2, pair1, pair2 = date.fromisoformat(w1), date.fromisoformat(w2), int(i1), int(i2)
    asker, asked = rotation.roster[pair1], rotation.roster[pair2]
    user = query.from_user.id

    if answer == "no" and (who := member(asker, user) or member(asked, user)):
        verb = "cancelled" if member(asker, user) else "declined"
        await query.answer()
        await query.edit_message_text(f"❌ Swap {verb} by {html.escape(who.name)}.", parse_mode=ParseMode.HTML)
        return
    if not (who := member(asked, user)):
        await query.answer(f"Only {names(asked)} can answer this.", show_alert=True)
        return
    if rotation.pair_index(week1) != pair1 or rotation.pair_index(week2) != pair2 or rotation.done_by(week1):
        await query.answer()
        await query.edit_message_text("This swap is out of date: the rotation changed since it was asked. Try /swap again.")
        return
    rotation.swap_weeks(week1, week2)
    await query.answer("Swapped 👍")
    await query.edit_message_text(
        f"✅ {html.escape(who.name)} accepted the swap.\n"
        f"• Week of {week1:%b %-d}: {mentions(asked)}\n"
        f"• Week of {week2:%b %-d}: {html.escape(names(asker))}",
        parse_mode=ParseMode.HTML,
    )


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
        "/swap – ask another pair to trade weeks with you; they have to accept\n"
        "/whoami – your Telegram ID"
    )


COMMANDS = [
    BotCommand("oncall", "Who is on trash this week and next"),
    BotCommand("swap", "Ask another pair to trade weeks"),
    BotCommand("whoami", "Your Telegram ID"),
    BotCommand("help", "How this works"),
]


async def set_commands(app: Application) -> None:
    """Keep Telegram's command menu in step with the handlers below."""
    await app.bot.set_my_commands(COMMANDS)


def main() -> None:
    app = Application.builder().token(os.environ["TELEGRAM_BOT_TOKEN"]).post_init(set_commands).build()
    app.add_handler(CommandHandler(["start", "help"], help_text))
    app.add_handler(CommandHandler("oncall", oncall))
    app.add_handler(CommandHandler("swap", swap))
    app.add_handler(CommandHandler("whoami", whoami))
    app.add_handler(CallbackQueryHandler(on_done, pattern=r"^done:"))
    app.add_handler(CallbackQueryHandler(on_swap_pick, pattern=r"^swap:pick:"))
    app.add_handler(CallbackQueryHandler(on_swap_answer, pattern=r"^swap:(yes|no):"))

    jobs = app.job_queue
    jobs.run_daily(tuesday_reminder, time(20, 0, tzinfo=TZ), days=(TUESDAY,))
    jobs.run_daily(wednesday_reminder, time(18, 0, tzinfo=TZ), days=(WEDNESDAY,))
    jobs.run_daily(thursday_handoff, HANDOFF.replace(tzinfo=TZ), days=(THURSDAY,))

    log.info("Reminder Bot started; roster %s", [names(p) for p in rotation.roster])
    app.run_polling(allowed_updates=Update.ALL_TYPES)


if __name__ == "__main__":
    main()
