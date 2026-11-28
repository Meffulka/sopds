"""2.3: Telegram file_id cache per (book, variant)."""
import pytest
from django.db import IntegrityError

from telebot import services
from telebot.models import TelegramFileCache


def test_unknown_variant_has_no_file_id(make_book):
    book = make_book("Книга")
    assert services.cached_file_id(book.id, "orig") is None


def test_remember_and_read_back(make_book):
    book = make_book("Книга")
    services.remember_file_id(book.id, "epub", "FILE-1")
    assert services.cached_file_id(book.id, "epub") == "FILE-1"
    assert services.cached_file_id(book.id, "orig") is None


def test_remember_overwrites(make_book):
    book = make_book("Книга")
    services.remember_file_id(book.id, "zip", "OLD")
    services.remember_file_id(book.id, "zip", "NEW")
    assert services.cached_file_id(book.id, "zip") == "NEW"
    assert TelegramFileCache.objects.filter(book_id=book.id).count() == 1


def test_forget(make_book):
    book = make_book("Книга")
    services.remember_file_id(book.id, "zip", "X")
    services.forget_file_id(book.id, "zip")
    assert services.cached_file_id(book.id, "zip") is None


def test_unique_per_book_and_variant(make_book):
    book = make_book("Книга")
    TelegramFileCache.objects.create(book=book, variant="orig", file_id="a")
    with pytest.raises(IntegrityError):
        TelegramFileCache.objects.create(book=book, variant="orig", file_id="b")


def test_deleted_with_book(make_book):
    book = make_book("Книга")
    services.remember_file_id(book.id, "orig", "X")
    book.delete()
    assert TelegramFileCache.objects.count() == 0


def test_no_missing_migrations(db):
    from io import StringIO

    from django.core.management import call_command

    call_command("makemigrations", "telebot", "--check", "--dry-run", stdout=StringIO())
