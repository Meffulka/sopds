"""5.2: temp and converter paths live in settings/env, not in constance."""
import importlib
import os

import pytest
from constance.codecs import dumps
from constance.models import Constance
from django.apps import apps
from django.conf import settings as django_settings
from django.core.cache import cache

from opds_catalog.models import Book
from opds_catalog.services import book_files

MOVED = ("SOPDS_FB2TOEPUB", "SOPDS_FB2TOMOBI", "SOPDS_TEMP_DIR")
ENV_PATHS = ("SOPDS_FB2_CONVERTER", "SOPDS_FB2_CONVERTER_CONFIG", "SOPDS_TEMP_DIR")


def test_keys_not_in_constance():
    for key in MOVED + ENV_PATHS:
        assert key not in django_settings.CONSTANCE_CONFIG
    for key in ENV_PATHS:
        assert hasattr(django_settings, key)
    assert all(key not in keys for keys in django_settings.CONSTANCE_CONFIG_FIELDSETS.values() for key in MOVED)


@pytest.mark.django_db
def test_data_migration_removes_stored_keys(capsys):
    for key in MOVED + ("SOPDS_ROOT_LIB",):
        Constance.objects.update_or_create(key=key, defaults={"value": dumps("/x/" + key)})
    migration = importlib.import_module("opds_catalog.migrations.0004_paths_to_settings")
    migration.drop_keys(apps, None)
    assert set(Constance.objects.filter(key__in=MOVED + ("SOPDS_ROOT_LIB",)).values_list("key", flat=True)) \
        == {"SOPDS_ROOT_LIB"}
    assert "SOPDS_FB2TOEPUB='/x/SOPDS_FB2TOEPUB'" in capsys.readouterr().out


def test_relative_converter_resolves_against_app_root(settings):
    settings.SOPDS_FB2_CONVERTER = "convert/fbc/fbc"
    settings.SOPDS_FB2_CONVERTER_CONFIG = "convert/fbc/fbc.yaml"
    assert book_files.converter_path() == os.path.join(settings.BASE_DIR, "convert/fbc/fbc")
    assert book_files.converter_config() == os.path.join(settings.BASE_DIR, "convert/fbc/fbc.yaml")
    settings.SOPDS_FB2_CONVERTER = "/usr/bin/fbc"
    assert book_files.converter_path() == "/usr/bin/fbc"
    assert all(book_files.converter_available(f) for f in ("epub", "kepub", "azw3", "mobi"))
    assert not book_files.converter_available("pdf")
    settings.SOPDS_FB2_CONVERTER = ""
    assert book_files.converter_path() == ""
    assert not book_files.converter_available("epub")


def test_feed_convert_links_follow_settings(client, scanned_library, settings):
    book = Book.objects.get(filename="262001.fb2")
    url = "/opds/search/books/m/%s/" % book.title[:5]
    settings.SOPDS_FB2_CONVERTER = ""
    assert "/convert/%d/" % book.id not in client.get(url).content.decode()
    settings.SOPDS_FB2_CONVERTER = "convert/x"
    body = client.get(url).content.decode()
    for fmt in ("epub", "kepub", "azw3"):
        assert "/convert/%d/%s/" % (book.id, fmt) in body
    assert "/convert/%d/mobi/" % book.id not in body


def test_work_dir_uses_settings(settings, tmp_path):
    settings.SOPDS_TEMP_DIR = str(tmp_path / "t")
    with book_files._work_dir() as work:
        assert work.startswith(str(tmp_path / "t"))


def test_web_convert_buttons_follow_settings(client, scanned_library, settings):
    book = Book.objects.get(filename="262001.fb2")
    url = "/web/search/books/?searchtype=i&searchterms=%d" % book.id
    settings.SOPDS_FB2_CONVERTER = ""
    assert "/convert/%d/" % book.id not in client.get(url).content.decode()
    settings.SOPDS_FB2_CONVERTER = "convert/x"
    cache.clear()  # page fragments are cached per catalog version, not per settings
    body = client.get(url).content.decode()
    for fmt in ("epub", "kepub", "azw3"):
        assert 'href="/opds/convert/%d/%s/"' % (book.id, fmt) in body
    assert "/convert/%d/mobi/" % book.id not in body


def test_feed_convert_link_mime_types(client, scanned_library, settings):
    book = Book.objects.get(filename="262001.fb2")
    settings.SOPDS_FB2_CONVERTER = "convert/x"
    body = client.get("/opds/search/books/m/%s/" % book.title[:5]).content.decode()
    for fmt, mime in (("epub", "application/epub+zip"), ("kepub", "application/kepub+zip"),
                      ("azw3", "application/x-mobi8-ebook")):
        assert 'href="/opds/convert/%d/%s/" rel="http://opds-spec.org/acquisition/open-access" type="%s"' \
            % (book.id, fmt, mime) in body
