"""Builds the python-telegram-bot ``Application`` for the SOPDS bot."""
from dataclasses import dataclass

from telegram.ext import Application, ApplicationBuilder

CONCURRENT_UPDATES = 8
CALLBACK_CACHE_SIZE = 1024


@dataclass(frozen=True)
class BotOptions:
    """Settings snapshot read once at start (constance lives in the DB, handlers are async)."""

    language: str = "ru-RU"
    per_page: int = 10
    files_per_min: int = 10
    site_url: str = ""


def build_application(token: str, options: BotOptions) -> Application:
    from telebot import handlers
    from telebot.throttle import Throttle

    app = (ApplicationBuilder()
           .token(token)
           .arbitrary_callback_data(CALLBACK_CACHE_SIZE)
           .concurrent_updates(CONCURRENT_UPDATES)
           .build())
    app.bot_data["options"] = options
    app.bot_data["throttle"] = Throttle(options.files_per_min)
    handlers.register(app)
    return app
