"""Async Telegram handlers.

ORM/file work lives in the synchronous ``telebot.services`` and runs in a worker
thread through :func:`run_sync` (``close_old_connections`` before and after, so
long-polling never holds a stale DB connection).
"""
import functools
import logging
import re

from asgiref.sync import sync_to_async
from django.db import close_old_connections
from django.utils import translation
from django.utils.translation import gettext as _
from telegram import Update
from telegram.constants import ParseMode
from telegram.error import BadRequest
from telegram.ext import (Application, CallbackQueryHandler, CommandHandler, ContextTypes, InvalidCallbackData,
                          MessageHandler, filters)

from telebot import rendering, services
from telebot.rendering import PageRef

logger = logging.getLogger("sopds.telebot")

MIN_QUERY = 3
DOWNLOAD_RE = re.compile(r"^/download(\d+)(?:@\w+)?$")


def _db_call(fn, *args):
    close_old_connections()
    try:
        return fn(*args)
    finally:
        close_old_connections()


async def run_sync(fn, *args):
    """Run a blocking service call in a worker thread (not the event loop)."""
    return await sync_to_async(_db_call, thread_sensitive=False)(fn, *args)


def _options(context):
    return context.bot_data["options"]


def localized(handler):
    @functools.wraps(handler)
    async def wrapper(update, context):
        with translation.override(_options(context).language):
            return await handler(update, context)

    return wrapper


@localized
async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.effective_message.reply_text(
        _("Hello! To search for a book, send a part of its title or the author's name "
          "(at least %d characters). Open a book with the /download link to get the file.") % MIN_QUERY)


async def help_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await start(update, context)


@localized
async def unknown_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.effective_message.reply_text(_("Unknown command. Send /help for instructions."))


@localized
async def search(update: Update, context: ContextTypes.DEFAULT_TYPE):
    message = update.effective_message
    query = (message.text or "").strip()
    if len(query) < MIN_QUERY:
        await message.reply_text(_("Too short for search, please send at least %d characters.") % MIN_QUERY)
        return
    logger.info("search chat=%s", update.effective_chat.id)
    result = await run_sync(services.search_page, query, 1, _options(context).per_page)
    if not result.count:
        await message.reply_text(_("Nothing was found for your query, please try another one."))
        return
    text, markup = rendering.render_page(result)
    await message.reply_text(text, parse_mode=ParseMode.HTML, reply_markup=markup)


@localized
async def page(update: Update, context: ContextTypes.DEFAULT_TYPE):
    callback = update.callback_query
    ref: PageRef = callback.data
    await callback.answer()
    result = await run_sync(services.search_page, ref.query, ref.page, _options(context).per_page)
    if not result.count:
        await callback.message.reply_text(_("Nothing was found for your query, please try another one."))
        return
    text, markup = rendering.render_page(result)
    try:
        await callback.edit_message_text(text, parse_mode=ParseMode.HTML, reply_markup=markup)
    except BadRequest as exc:  # "message is not modified": the current page button
        if "not modified" not in str(exc).lower():
            raise


@localized
async def expired(update: Update, context: ContextTypes.DEFAULT_TYPE):
    callback = update.callback_query
    await callback.answer()
    await callback.message.reply_text(_("This search has expired, please repeat it."))


@localized
async def book_card(update: Update, context: ContextTypes.DEFAULT_TYPE):
    message = update.effective_message
    match = DOWNLOAD_RE.match(message.text or "")
    card = await run_sync(services.book_card, int(match.group(1))) if match else None
    if card is None:
        await message.reply_text(_("The book was not found, please repeat the search."))
        return
    text, markup = rendering.render_card(card)
    await message.reply_text(text, parse_mode=ParseMode.HTML, reply_markup=markup)


@localized
async def error_handler(update, context: ContextTypes.DEFAULT_TYPE):
    logger.error("Update handling failed", exc_info=context.error)
    if isinstance(update, Update) and update.effective_chat:
        try:
            await context.bot.send_message(chat_id=update.effective_chat.id,
                                           text=_("Something went wrong, please try again later."))
        except Exception:  # the error may be a network failure: just log
            logger.exception("Could not report the error to the chat")


def register(app: Application):
    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("help", help_command))
    app.add_handler(MessageHandler(filters.Regex(DOWNLOAD_RE), book_card))
    app.add_handler(MessageHandler(filters.COMMAND, unknown_command))
    app.add_handler(MessageHandler(filters.TEXT, search))
    app.add_handler(CallbackQueryHandler(page, pattern=PageRef))
    app.add_handler(CallbackQueryHandler(expired, pattern=InvalidCallbackData))
    app.add_error_handler(error_handler)
