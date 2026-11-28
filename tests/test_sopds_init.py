"""3.6: `sopds_init` prepares a database idempotently and never destroys data."""
import pytest
from constance import config
from constance.models import Constance
from django.contrib.auth import authenticate
from django.contrib.auth.models import User
from django.core.management import call_command

from opds_catalog import opdsdb
from opds_catalog.models import Author, Book, Genre, Series, bookshelf

pytestmark = pytest.mark.django_db


@pytest.fixture
def su_env(monkeypatch):
    monkeypatch.setenv("SOPDS_SU_NAME", "admin")
    monkeypatch.setenv("SOPDS_SU_EMAIL", "admin@example.com")
    monkeypatch.setenv("SOPDS_SU_PASS", "s3cret-pass")
    monkeypatch.setenv("SOPDS_ROOT_LIB", "/library/")
    monkeypatch.setenv("SOPDS_LANGUAGE", "ru-RU")
    monkeypatch.setenv("SOPDS_INPX_ENABLE", "true")


def test_fresh_database(su_env):
    Constance.objects.all().delete()
    Genre.objects.all().delete()
    call_command("sopds_init", verbosity=0)

    assert Genre.objects.count() > 100
    user = authenticate(username="admin", password="s3cret-pass")
    assert user is not None and user.is_superuser
    assert config.SOPDS_ROOT_LIB == "/library/"
    assert config.SOPDS_LANGUAGE == "ru-RU"
    assert config.SOPDS_INPX_ENABLE is True
    assert config.SOPDS_FB2TOEPUB == "convert/fb2c/fb2epub"
    assert config.SOPDS_FB2TOMOBI == "convert/fb2c/fb2mobi"


def _snapshot():
    return {
        "books": list(Book.objects.order_by("id").values()),
        "authors": list(Author.objects.order_by("id").values()),
        "series": list(Series.objects.order_by("id").values()),
        "genres": list(Genre.objects.order_by("id").values_list("id", "genre")),
        "shelf": list(bookshelf.objects.order_by("id").values()),
        "users": list(User.objects.order_by("id").values("id", "username", "password")),
        "settings": dict(Constance.objects.values_list("key", "value")),
    }


def test_repeated_run_keeps_data(su_env):
    call_command("sopds_init", verbosity=0)
    opdsdb.addcattree("lib", opdsdb.CAT_NORMAL)
    book = opdsdb.addbook("a.fb2", "lib", opdsdb.findcat("lib"), "fb2", "Книга", "", "", "ru", 1, 0)
    opdsdb.addbauthor(book, opdsdb.addauthor("Автор Тест"))
    opdsdb.addbseries(book, opdsdb.addseries("Серия"), 1)
    reader = User.objects.create_user("reader", password="pw")
    bookshelf.objects.create(user=reader, book=book)
    config.SOPDS_ROOT_LIB = "/changed/"
    config.SOPDS_FB2TOEPUB = "/usr/local/bin/my-fb2epub"
    User.objects.filter(username="admin").update(email="new@example.com")
    before = _snapshot()

    call_command("sopds_init", verbosity=0)

    assert _snapshot() == before
    assert config.SOPDS_ROOT_LIB == "/changed/"
    assert User.objects.get(username="admin").email == "new@example.com"


def test_without_superuser_env_creates_no_user(monkeypatch):
    for var in ("SOPDS_SU_NAME", "SOPDS_SU_EMAIL", "SOPDS_SU_PASS"):
        monkeypatch.delenv(var, raising=False)
    call_command("sopds_init", verbosity=0)
    assert not User.objects.exists()


def test_existing_genres_not_reloaded(su_env):
    Genre.objects.all().delete()
    Genre.objects.create(genre="custom", section="s", subsection="ss")
    call_command("sopds_init", verbosity=0)
    assert list(Genre.objects.values_list("genre", flat=True)) == ["custom"]


def test_skips_system_checks_so_empty_database_can_bootstrap():
    """URL checks import opds_catalog.dl which reads constance (DB) at import time."""
    from opds_catalog.management.commands.sopds_init import Command

    assert Command.requires_system_checks == []
