"""3.3: handlers driven offline (recording Bot, Update.de_json); DB via worker threads."""
import pytest
from telegram.ext import CallbackQueryHandler, CommandHandler, InvalidCallbackData, MessageHandler

from telebot import handlers
from telebot.app import BotOptions, build_application
from telebot.rendering import FileRef, PageRef
from telebot.tests.fakes import CHAT_ID, FakeBot, callback_update, make_context, message_update

pytestmark = [pytest.mark.asyncio, pytest.mark.django_db(transaction=True)]


def route(update):
    """Callback of the first registered handler that accepts ``update`` (PTB dispatch order)."""
    app = build_application("123:abc", BotOptions())
    for handler in app.handlers[0]:
        if handler.check_update(update):
            return handler.callback
    return None


async def test_routing():
    bot = FakeBot()
    assert route(message_update(bot, "/start")) is handlers.start
    assert route(message_update(bot, "/help")) is handlers.help_command
    assert route(message_update(bot, "/download12")) is handlers.book_card
    assert route(message_update(bot, "/foo")) is handlers.unknown_command
    assert route(message_update(bot, "ёлка")) is handlers.search
    assert route(callback_update(bot, PageRef("q", 2))) is handlers.page
    assert route(callback_update(bot, InvalidCallbackData())) is handlers.expired
    assert route(callback_update(bot, FileRef(1, "orig"))) is handlers.deliver


async def test_registered_handler_kinds():
    app = build_application("123:abc", BotOptions())
    kinds = [type(h) for h in app.handlers[0]]
    assert CommandHandler in kinds and MessageHandler in kinds and CallbackQueryHandler in kinds


@pytest.mark.parametrize("command", ["/start", "/help"])
async def test_start_and_help(command):
    bot = FakeBot()
    await getattr(handlers, "start" if command == "/start" else "help_command")(
        message_update(bot, command), make_context(bot))
    (text,) = bot.texts
    assert "search" in text.lower()


async def test_unknown_command_is_not_a_search(amake):
    await amake("foo bar")
    bot = FakeBot()
    await handlers.unknown_command(message_update(bot, "/foo"), make_context(bot))
    (text,) = bot.texts
    assert "/help" in text and "foo bar" not in text


async def test_short_query():
    bot = FakeBot()
    await handlers.search(message_update(bot, "ab"), make_context(bot))
    (text,) = bot.texts
    assert "short" in text.lower()


async def test_search_single_message_with_results(amake):
    book = await amake("Ёлка", authors=("Иванов",))
    bot = FakeBot()
    await handlers.search(message_update(bot, "елка"), make_context(bot))
    (sent,) = bot.named("send_message")
    assert sent["chat_id"] == CHAT_ID
    assert sent["parse_mode"] == "HTML"
    assert "Ёлка" in sent["text"] and "Иванов" in sent["text"] and "/download%d" % book.id in sent["text"]


async def test_search_nothing_found(amake):
    bot = FakeBot()
    await handlers.search(message_update(bot, "неттакого"), make_context(bot))
    (text,) = bot.texts
    assert "nothing" in text.lower() or "no results" in text.lower()


async def test_any_user_can_search(amake):
    await amake("Ёлка")
    bot = FakeBot()
    await handlers.search(message_update(bot, "ёлка"), make_context(bot))
    assert "Ёлка" in bot.texts[0]


async def test_pagination_next_page_edits_message(amake):
    for i in range(25):
        await amake("Том %02d" % i)
    bot = FakeBot()
    await handlers.search(message_update(bot, "том"), make_context(bot))
    first = bot.named("send_message")[0]
    assert "Том 00" in first["text"] and "Том 10" not in first["text"]
    labels = [b.text for row in first["reply_markup"].inline_keyboard for b in row]
    assert "1 / 3" in labels

    await handlers.page(callback_update(bot, PageRef("том", 2)), make_context(bot))
    assert bot.named("answer_callback_query")
    (edited,) = bot.named("edit_message_text")
    assert "Том 10" in edited["text"] and "Том 19" in edited["text"] and "Том 09" not in edited["text"]
    labels = [b.text for row in edited["reply_markup"].inline_keyboard for b in row]
    assert "2 / 3" in labels


async def test_long_cyrillic_query_pages(amake):
    title = "Ж" * 60
    for i in range(12):
        await amake(title + str(i))
    bot = FakeBot()
    await handlers.search(message_update(bot, title), make_context(bot))
    await handlers.page(callback_update(bot, PageRef(title, 2)), make_context(bot))
    (edited,) = bot.named("edit_message_text")
    assert "2 / 2" in [b.text for row in edited["reply_markup"].inline_keyboard for b in row]


async def test_current_page_button_only_acknowledged(amake):
    for i in range(12):
        await amake("Том %02d" % i)
    bot = FakeBot()
    await handlers.page(callback_update(bot, PageRef("том", 1)), make_context(bot))
    assert bot.named("answer_callback_query")
    assert len(bot.named("edit_message_text")) == 1


async def test_stale_button_after_restart():
    bot = FakeBot()
    await handlers.expired(callback_update(bot, InvalidCallbackData()), make_context(bot))
    assert bot.named("answer_callback_query")
    assert any("expired" in t.lower() for t in bot.texts)


async def test_book_card(amake):
    book = await amake("A < B", annotation="x & y")
    bot = FakeBot()
    await handlers.book_card(message_update(bot, "/download%d" % book.id), make_context(bot))
    (sent,) = bot.named("send_message")
    assert sent["parse_mode"] == "HTML"
    assert "A &lt; B" in sent["text"] and "x &amp; y" in sent["text"]
    assert [b.text for b in sent["reply_markup"].inline_keyboard[0]] == ["FB2", "FB2.ZIP"]


async def test_book_card_unknown_id(db):
    bot = FakeBot()
    await handlers.book_card(message_update(bot, "/download999999999"), make_context(bot))
    (text,) = bot.texts
    assert "not found" in text.lower()


async def test_error_handler_notifies_chat():
    bot = FakeBot()
    update = message_update(bot, "ёлка")
    await handlers.error_handler(update, make_context(bot, error=RuntimeError("boom")))
    (text,) = bot.texts
    assert "boom" not in text
