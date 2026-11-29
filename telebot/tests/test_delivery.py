"""4.1: file delivery - original/zip/epub, >50 MB link, missing file, file_id cache, throttling."""
import io
import os
import stat
import zipfile

import pytest
from constance import config
from django.conf import settings as django_settings

from telebot import handlers, services
from telebot.rendering import FileRef
from telebot.tests.conftest import fb2_bytes, in_thread
from telebot.tests.fakes import FakeBot, callback_update, make_context

pytestmark = [pytest.mark.asyncio, pytest.mark.django_db(transaction=True)]

CONTENT = fb2_bytes("annotation")


@pytest.fixture
def library(tmp_path, amake):
    (tmp_path / "war.fb2").write_bytes(CONTENT)

    @in_thread
    def configure():
        config.SOPDS_ROOT_LIB = str(tmp_path)
        config.SOPDS_TITLE_AS_FILENAME = False

    async def make(**kw):
        await configure()
        return await amake("War", filename="war.fb2", path=".", **kw)

    return make


def document_bytes(sent):
    return sent["content"]


async def press(bot, book_id, variant, context=None):
    await handlers.deliver(callback_update(bot, FileRef(book_id, variant)), context or make_context(bot))


async def test_send_original_and_cache_file_id(library):
    book = await library()
    bot = FakeBot(file_id="FID-1")
    await press(bot, book.id, "orig")
    assert bot.named("answer_callback_query")
    (sent,) = bot.named("send_document")
    assert sent["filename"] == "war.fb2"
    assert await in_thread(services.cached_file_id)(book.id, "orig") == "FID-1"


async def test_send_zip(library):
    book = await library()
    bot = FakeBot()
    await press(bot, book.id, "zip")
    (sent,) = bot.named("send_document")
    assert sent["filename"] == "war.fb2.zip"
    with zipfile.ZipFile(io.BytesIO(document_bytes(sent))) as z:
        assert z.read("war.fb2") == CONTENT


@pytest.mark.parametrize("variant,target,filename", [
    ("epub", "epub3", "war.epub"),
    ("kepub", "kepub", "war.kepub.epub"),
    ("azw3", "azw3", "war.azw3"),
    ("mobi", "azw3", "war.azw3"),  # buttons sent before fb2cng
])
async def test_send_converted(library, tmp_path, variant, target, filename):
    converter = tmp_path / "fbc"
    # fbc stub: fbc convert --to T -o OUT IN -> "T:" + IN
    converter.write_text('#!/bin/sh\n[ "$1" = convert ] || exit 2\nprintf "%s:" "$3" > "$5"\ncat "$6" >> "$5"\n')
    converter.chmod(converter.stat().st_mode | stat.S_IEXEC)

    @in_thread
    def set_converter(value):
        django_settings.SOPDS_FB2_CONVERTER = value

    await set_converter(str(converter))
    try:
        book = await library()
        bot = FakeBot()
        await press(bot, book.id, variant)
        (sent,) = bot.named("send_document")
        assert sent["filename"] == filename
        assert document_bytes(sent) == target.encode() + b":" + CONTENT
    finally:
        await set_converter("")


async def test_repeated_download_uses_file_id_without_reading_disk(library, tmp_path):
    book = await library()
    bot = FakeBot(file_id="FID-2")
    await press(bot, book.id, "orig")
    os.remove(tmp_path / "war.fb2")
    await press(bot, book.id, "orig")
    first, second = bot.named("send_document")
    assert second["document"] == "FID-2"


async def test_too_large_file_gets_web_link(library, monkeypatch):
    monkeypatch.setattr(services, "TELEGRAM_UPLOAD_LIMIT", 10)
    book = await library()
    bot = FakeBot()
    await press(bot, book.id, "orig", make_context(bot, site_url="https://books.example"))
    assert not bot.named("send_document")
    assert any("https://books.example/opds/download/%d/0/" % book.id in t for t in bot.texts)


async def test_missing_file_reports_error(library, tmp_path):
    book = await library()
    os.remove(tmp_path / "war.fb2")
    bot = FakeBot()
    await press(bot, book.id, "orig")
    assert not bot.named("send_document")
    assert bot.named("answer_callback_query")
    assert any("not available" in t.lower() for t in bot.texts)


async def test_unknown_book(db):
    bot = FakeBot()
    await press(bot, 999999999, "orig")
    assert any("not found" in t.lower() for t in bot.texts)


async def test_unavailable_variant_rejected(library):
    book = await library()
    bot = FakeBot()
    await press(bot, book.id, "azw3")  # no converter configured
    assert not bot.named("send_document")
    assert bot.texts


async def test_throttling_per_chat(library):
    book = await library()
    bot = FakeBot()
    context = make_context(bot, files_per_min=2)
    for _ in range(3):
        await press(bot, book.id, "orig", context)
    assert len(bot.named("send_document")) == 2
    assert len(bot.named("answer_callback_query")) == 3
    assert any("later" in t.lower() for t in bot.texts)

