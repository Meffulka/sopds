"""Async Telegram handlers.

ORM/file work lives in the synchronous ``telebot.services`` and runs in a worker
thread through :func:`run_sync` (``close_old_connections`` before and after, so
long-polling never holds a stale DB connection).
"""
import asyncio
import functools
import logging
import re
from concurrent.futures import ThreadPoolExecutor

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
from telebot.rendering import FileRef, PageRef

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


# File preparation (archive reads, fb2 conversion) is slow; it gets its own small pool so that
# with CONCURRENT_UPDATES > 1 long conversions cannot occupy every default-executor thread
# and starve searches.
HEAVY_EXECUTOR = ThreadPoolExecutor(max_workers=2, thread_name_prefix="telebot-files")


async def run_heavy(fn, *args):
    """Like :func:`run_sync`, but on the dedicated conversion/upload pool."""
    loop = asyncio.get_running_loop()
    return await loop.run_in_executor(HEAVY_EXECUTOR, functools.partial(_db_call, fn, *args))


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


async def _send_document(context, chat_id, document, filename=None):
    return await context.bot.send_document(chat_id=chat_id, document=document, filename=filename)


@localized
async def deliver(update: Update, context: ContextTypes.DEFAULT_TYPE):
    from opds_catalog.services import book_files

    callback = update.callback_query
    ref: FileRef = callback.data
    variant = services.normalize_variant(ref.variant)
    chat_id = update.effective_chat.id
    await callback.answer()
    if not context.bot_data["throttle"].allow(chat_id):
        await callback.message.reply_text(_("Too many files requested, please try again later."))
        return
    logger.info("file chat=%s book=%s variant=%s", chat_id, ref.book_id, variant)

    file_id = await run_sync(services.cached_file_id, ref.book_id, variant)
    if file_id:
        try:
            await _send_document(context, chat_id, file_id)
            return
        except BadRequest:  # file_id no longer valid (e.g. another bot token): upload again
            await run_sync(services.forget_file_id, ref.book_id, variant)

    try:
        delivery = await run_heavy(services.prepare_file, ref.book_id, variant, _options(context).site_url)
    except services.BookNotFound:
        await callback.message.reply_text(_("The book was not found, please repeat the search."))
        return
    except book_files.BookFileNotFound:
        logger.warning("book %s: file missing", ref.book_id)
        await callback.message.reply_text(_("The book file is not available in the library."))
        return
    except (services.VariantUnavailable, book_files.ConversionError, ValueError) as exc:
        logger.warning("book %s variant %s failed: %s", ref.book_id, variant, exc)
        await callback.message.reply_text(_("This format is not available for the book, try another one."))
        return

    if delivery.too_large:
        text = _("The file is too large for Telegram.")
        if delivery.url:
            text += " " + _("Download it from the site: %s") % delivery.url
        await callback.message.reply_text(text)
        return

    try:
        sent = await _send_document(context, chat_id, delivery.stream, delivery.filename)
    finally:
        delivery.stream.close()
    document = getattr(sent, "document", None)
    if document is not None:
        await run_sync(services.remember_file_id, ref.book_id, variant, document.file_id)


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
    app.add_handler(CallbackQueryHandler(deliver, pattern=FileRef))
    app.add_handler(CallbackQueryHandler(expired, pattern=InvalidCallbackData))
    app.add_error_handler(error_handler)
