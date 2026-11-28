import logging
import os

from constance import config
from django.core.management.base import BaseCommand, CommandError
from telegram import Update

from telebot.app import BotOptions, build_application

logger = logging.getLogger("sopds.telebot")


def resolve_token():
    """``TELEGRAM_BOT_TOKEN`` env wins over the constance ``SOPDS_TELEBOT_API_TOKEN``."""
    return (os.environ.get("TELEGRAM_BOT_TOKEN") or config.SOPDS_TELEBOT_API_TOKEN or "").strip()


def read_options():
    return BotOptions(
        language=config.SOPDS_LANGUAGE,
        per_page=int(config.SOPDS_TELEBOT_MAXITEMS),
        files_per_min=int(config.SOPDS_TELEBOT_FILES_PER_MIN),
        site_url=(config.SOPDS_TELEBOT_SITE_URL or "").rstrip("/"),
    )


class Command(BaseCommand):
    help = "SimpleOPDS Telegram bot (long polling, runs in the foreground)."
    leave_locale_alone = True

    def add_arguments(self, parser):
        parser.add_argument("command", choices=["start"], help="start (runs in foreground)")
        parser.add_argument("--verbose", action="store_true", default=False,
                            help="Log telebot details at DEBUG level.")

    def handle(self, *args, **options):
        if options["verbose"]:
            logger.setLevel(logging.DEBUG)
        token = resolve_token()
        if not token:
            logger.error("Telegram bot token is not set")
            raise CommandError("Telegram bot token is not set: export TELEGRAM_BOT_TOKEN "
                               "or set SOPDS_TELEBOT_API_TOKEN", returncode=1)
        app = build_application(token, read_options())
        logger.info("Starting Telegram bot (long polling)")
        app.run_polling(drop_pending_updates=True,
                        allowed_updates=[Update.MESSAGE, Update.CALLBACK_QUERY])
