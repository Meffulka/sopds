"""5.2: temp and converter paths live in settings/env, not in constance."""
import importlib
import os

import pytest
from constance.codecs import dumps
from constance.models import Constance
from django.apps import apps
from django.conf import settings as django_settings

from opds_catalog.models import Book
from opds_catalog.services import book_files

MOVED = ("SOPDS_FB2TOEPUB", "SOPDS_FB2TOMOBI", "SOPDS_TEMP_DIR")


def test_keys_not_in_constance():
    for key in MOVED:
        assert key not in django_settings.CONSTANCE_CONFIG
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
    settings.SOPDS_FB2TOEPUB = "convert/fb2c/fb2epub"
    assert book_files.converter_path("epub") == os.path.join(settings.BASE_DIR, "convert/fb2c/fb2epub")
    settings.SOPDS_FB2TOEPUB = "/usr/bin/fb2epub"
    assert book_files.converter_path("epub") == "/usr/bin/fb2epub"
    settings.SOPDS_FB2TOMOBI = ""
    assert book_files.converter_path("mobi") == ""
    assert not book_files.converter_available("mobi")


def test_feed_convert_links_follow_settings(client, scanned_library, settings):
    book = Book.objects.get(filename="262001.fb2")
    url = "/opds/search/books/m/%s/" % book.title[:5]
    settings.SOPDS_FB2TOEPUB = ""
    assert "/convert/%d/epub/" % book.id not in client.get(url).content.decode()
    settings.SOPDS_FB2TOEPUB = "convert/x"
    assert "/convert/%d/epub/" % book.id in client.get(url).content.decode()


def test_work_dir_uses_settings(settings, tmp_path):
    settings.SOPDS_TEMP_DIR = str(tmp_path / "t")
    with book_files._work_dir() as work:
        assert work.startswith(str(tmp_path / "t"))
