"""Offline doubles for PTB: a recording Bot and Update builders (no network)."""
from types import SimpleNamespace

from telegram import Update

from telebot.app import BotOptions
from telebot.throttle import Throttle

CHAT_ID = 4242
USER = dict(id=4242, is_bot=False, first_name="Reader", username="reader")
CHAT = dict(id=CHAT_ID, type="private")


class FakeBot:
    """Records every awaited Bot method call as (name, kwargs)."""

    def __init__(self, file_id="FILE-ID"):
        self.calls = []
        self.file_id = file_id
        self.defaults = None
        self.username = "sopds_test_bot"

    def __getattr__(self, name):
        if name.startswith("_"):
            raise AttributeError(name)

        async def method(*args, **kwargs):
            self.calls.append((name, kwargs))
            if name == "send_document":
                doc = kwargs["document"]
                kwargs["content"] = doc.read() if hasattr(doc, "read") else doc
                return SimpleNamespace(document=SimpleNamespace(file_id=self.file_id))
            return True

        return method

    def named(self, name):
        return [kw for n, kw in self.calls if n == name]

    @property
    def texts(self):
        return [kw["text"] for n, kw in self.calls if n in ("send_message", "edit_message_text")]


def message_update(bot, text, update_id=1):
    data = dict(update_id=update_id, message=dict(message_id=10, date=0, chat=CHAT, text=text, **dict(
        [("from", USER)])))
    if text.startswith("/"):
        data["message"]["entities"] = [dict(type="bot_command", offset=0, length=len(text.split()[0]))]
    return Update.de_json(data, bot)


def callback_update(bot, payload, update_id=2):
    data = dict(update_id=update_id, callback_query=dict(
        id="cb1", chat_instance="ci", data="x",
        message=dict(message_id=11, date=0, chat=CHAT, text="old"), **dict([("from", USER)])))
    update = Update.de_json(data, bot)
    update.callback_query._unfreeze()
    update.callback_query.data = payload
    update.callback_query._freeze()
    return update


def make_context(bot, per_page=10, files_per_min=10, site_url="https://books.example", error=None):
    options = BotOptions(language="en-US", per_page=per_page, files_per_min=files_per_min, site_url=site_url)
    return SimpleNamespace(bot=bot, error=error,
                           bot_data=dict(options=options, throttle=Throttle(files_per_min)))
