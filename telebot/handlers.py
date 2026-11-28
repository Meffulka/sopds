"""Async Telegram handlers. DB work goes through ``run_sync`` (worker thread)."""
import logging

from django.utils import translation
from django.utils.translation import gettext as _
from telegram import Update
from telegram.ext import Application, CommandHandler, ContextTypes

logger = logging.getLogger("sopds.telebot")


def _options(context):
    return context.bot_data["options"]


async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    with translation.override(_options(context).language):
        await update.effective_message.reply_text(
            _("Hello! To search for a book, send a part of its title or the author's name "
              "(at least 3 characters)."))


async def help_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await start(update, context)


async def error_handler(update, context: ContextTypes.DEFAULT_TYPE):
    logger.error("Update handling failed", exc_info=context.error)


def register(app: Application):
    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("help", help_command))
    app.add_error_handler(error_handler)
