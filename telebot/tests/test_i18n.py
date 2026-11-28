"""5.1: bot strings are translated to Russian (SOPDS_LANGUAGE=ru-RU)."""
import pytest

from telebot import handlers
from telebot.app import BotOptions
from telebot.tests.fakes import FakeBot, make_context, message_update


@pytest.mark.asyncio
async def test_start_in_russian():
    bot = FakeBot()
    context = make_context(bot)
    context.bot_data["options"] = BotOptions(language="ru-RU")
    await handlers.start(message_update(bot, "/start"), context)
    assert "Здравствуйте" in bot.texts[0]


@pytest.mark.asyncio
async def test_short_query_in_russian():
    bot = FakeBot()
    context = make_context(bot)
    context.bot_data["options"] = BotOptions(language="ru-RU")
    await handlers.search(message_update(bot, "ab"), context)
    assert "короткий" in bot.texts[0]
