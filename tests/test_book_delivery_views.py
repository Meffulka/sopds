"""3.1 Views on top of book_files: streaming, 404s, converter errors."""
import os
import stat

import pytest
from django.conf import settings as django_settings
from django.urls import reverse

from opds_catalog.models import Book


def _script(tmp_path, body):
    path = tmp_path / "conv"
    path.write_text(body)
    path.chmod(path.stat().st_mode | stat.S_IEXEC)
    return str(path)


@pytest.fixture
def temp_dir(tmp_path):
    old = django_settings.SOPDS_TEMP_DIR
    django_settings.SOPDS_TEMP_DIR = str(tmp_path / "sopds-tmp")
    yield tmp_path / "sopds-tmp"
    django_settings.SOPDS_TEMP_DIR = old


def test_download_is_streamed(client, scanned_library):
    book = Book.objects.get(filename="262001.fb2")
    r = client.get(reverse("opds:download", kwargs={"book_id": book.id, "zip_flag": 0}))
    assert r.status_code == 200
    assert r.streaming


@pytest.mark.parametrize("zip_flag", [0, 1])
def test_download_missing_file_404(client, scanned_library, zip_flag):
    book = Book.objects.get(filename="262001.fb2")
    Book.objects.filter(id=book.id).update(filename="deleted.fb2")
    r = client.get(reverse("opds:download", kwargs={"book_id": book.id, "zip_flag": zip_flag}))
    assert r.status_code == 404


def test_download_missing_archive_member_404(client, scanned_library):
    book = Book.objects.get(filename="539273.fb2")
    Book.objects.filter(id=book.id).update(filename="deleted.fb2")
    r = client.get(reverse("opds:download", kwargs={"book_id": book.id, "zip_flag": 0}))
    assert r.status_code == 404


def test_unknown_book_404(client, scanned_library):
    for name, kwargs in [("opds:download", {"zip_flag": 0}), ("opds:convert", {"convert_type": "epub"}),
                         ("opds:view_html", {})]:
        r = client.get(reverse(name, kwargs={"book_id": 999999, **kwargs}))
        assert r.status_code == 404, name


def test_convert_missing_file_404(client, scanned_library, tmp_path, temp_dir):
    django_settings.SOPDS_FB2_CONVERTER = _script(tmp_path, "#!/bin/sh\ncp \"$6\" \"$5\"\n")
    book = Book.objects.get(filename="262001.fb2")
    Book.objects.filter(id=book.id).update(filename="deleted.fb2")
    r = client.get(reverse("opds:convert", kwargs={"book_id": book.id, "convert_type": "epub"}))
    assert r.status_code == 404


def test_convert_unconfigured_404(client, scanned_library):
    django_settings.SOPDS_FB2_CONVERTER = ""
    book = Book.objects.get(filename="262001.fb2")
    r = client.get(reverse("opds:convert", kwargs={"book_id": book.id, "convert_type": "epub"}))
    assert r.status_code == 404


def test_convert_unknown_type_404(client, scanned_library):
    book = Book.objects.get(filename="262001.fb2")
    r = client.get(reverse("opds:convert", kwargs={"book_id": book.id, "convert_type": "pdf"}))
    assert r.status_code == 404


def test_convert_failure_is_error_and_clean(client, scanned_library, tmp_path, temp_dir):
    django_settings.SOPDS_FB2_CONVERTER = _script(tmp_path, "#!/bin/sh\nexit 1\n")
    book = Book.objects.get(filename="262001.fb2")
    r = client.get(reverse("opds:convert", kwargs={"book_id": book.id, "convert_type": "epub"}))
    assert r.status_code == 500
    assert not temp_dir.exists() or os.listdir(temp_dir) == []
    django_settings.SOPDS_FB2_CONVERTER = ""


def test_view_html_fb2(client, scanned_library, temp_dir):
    book = Book.objects.get(filename="262001.fb2")
    r = client.get(reverse("opds:view_html", kwargs={"book_id": book.id}))
    assert r.status_code == 200
    assert r["Content-Type"] == "text/html; charset=utf-8"
    body = r.content.decode("utf-8")
    assert "max-width: 900px" in body
    assert not temp_dir.exists() or os.listdir(temp_dir) == []


def test_view_html_missing_file_404(client, scanned_library, temp_dir):
    book = Book.objects.get(filename="262001.fb2")
    Book.objects.filter(id=book.id).update(filename="deleted.fb2")
    r = client.get(reverse("opds:view_html", kwargs={"book_id": book.id}))
    assert r.status_code == 404
