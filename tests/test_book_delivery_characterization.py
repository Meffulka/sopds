"""1.1 Characterization of Download / ConvertFB2 / ViewHtml before the book_files refactor."""
import io
import os
import stat
import zipfile

import pytest
from constance import config
from django.conf import settings as django_settings
from django.urls import reverse

from opds_catalog import utils
from opds_catalog.models import Book
from opds_catalog.sopdscan import opdsScanner

from .conftest import make_inpx_library

FBC_PARSE = """#!/bin/sh
# fbc stub: fbc [-c CFG] convert --to T -o OUT IN
if [ "$1" = "-c" ]; then shift 2; fi
[ "$1" = "convert" ] && [ "$2" = "--to" ] && [ "$4" = "-o" ] || exit 2
to="$3"; out="$5"; in="$6"
"""
# fake fb2 converter: out = "<target>:" + src bytes
FAKE_CONVERTER = FBC_PARSE + """printf '%s:' "$to" > "$out"
cat "$in" >> "$out"
"""


def _book(filename):
    return Book.objects.get(filename=filename)


def _expected_name(book):
    if config.SOPDS_TITLE_AS_FILENAME:
        return utils.to_ascii(utils.translit(book.title + "." + book.format))
    return utils.to_ascii(utils.translit(book.filename))


def _body(response):
    return b"".join(response.streaming_content) if response.streaming else response.content


def _read(path):
    with open(path, "rb") as f:
        return f.read()


@pytest.fixture
def fake_converter(tmp_path):
    path = tmp_path / "fb2conv"
    path.write_text(FAKE_CONVERTER)
    path.chmod(path.stat().st_mode | stat.S_IEXEC)
    django_settings.SOPDS_FB2_CONVERTER = str(path)
    yield path
    django_settings.SOPDS_FB2_CONVERTER = ""


@pytest.fixture(params=[True, False], ids=["title_name", "file_name"])
def title_as_filename(request):
    old = config.SOPDS_TITLE_AS_FILENAME
    config.SOPDS_TITLE_AS_FILENAME = request.param
    yield request.param
    config.SOPDS_TITLE_AS_FILENAME = old


def test_download_plain_headers(client, scanned_library, data_dir, title_as_filename):
    book = _book("262001.fb2")
    r = client.get(reverse("opds:download", kwargs={"book_id": book.id, "zip_flag": 0}))
    assert r.status_code == 200
    name = _expected_name(book)
    assert r["Content-Disposition"] == 'attachment; filename="%s"' % name
    assert r["Content-Type"] == 'application/fb2+xml; name="%s"' % name
    data = _read(os.path.join(data_dir, "262001.fb2"))
    assert r["Content-Length"] == str(len(data))
    assert _body(r) == data


def test_download_zip_variant(client, scanned_library, data_dir, title_as_filename):
    book = _book("539273.fb2")
    r = client.get(reverse("opds:download", kwargs={"book_id": book.id, "zip_flag": 1}))
    assert r.status_code == 200
    name = _expected_name(book)
    assert r["Content-Disposition"] == 'attachment; filename="%s.zip"' % name
    assert r["Content-Type"].startswith("application/fb2+zip")
    body = _body(r)
    assert r["Content-Length"] == str(len(body))
    with zipfile.ZipFile(io.BytesIO(body)) as z:
        assert z.namelist() == [name]
        with zipfile.ZipFile(os.path.join(data_dir, "books.zip")) as src:
            assert z.read(name) == src.read("539273.fb2")


def test_download_non_fb2_mime(client, scanned_library):
    book = _book("mirer.epub")
    r = client.get(reverse("opds:download", kwargs={"book_id": book.id, "zip_flag": 0}))
    assert r.status_code == 200
    assert r["Content-Type"].startswith("application/epub+zip")
    z = client.get(reverse("opds:download", kwargs={"book_id": book.id, "zip_flag": 1}))
    assert z["Content-Type"].startswith("application/zip")


def test_download_from_inpx(client, db, no_auth, tmp_path, data_dir):
    fb2 = _read(os.path.join(data_dir, "262001.fb2"))
    make_inpx_library(str(tmp_path), fb2)
    config.SOPDS_ROOT_LIB = str(tmp_path)
    config.SOPDS_INPX_ENABLE = True
    opdsScanner().scan_all()
    book = _book("1001.fb2")
    r = client.get(reverse("opds:download", kwargs={"book_id": book.id, "zip_flag": 0}))
    assert r.status_code == 200
    assert _body(r) == fb2


def test_convert_epub(client, scanned_library, data_dir, fake_converter):
    book = _book("539273.fb2")
    r = client.get(reverse("opds:convert", kwargs={"book_id": book.id, "convert_type": "epub"}))
    assert r.status_code == 200
    name = os.path.splitext(_expected_name(book))[0] + ".epub"
    assert r["Content-Disposition"] == 'attachment; filename="%s"' % name
    assert r["Content-Type"].startswith("application/epub+zip")
    with zipfile.ZipFile(os.path.join(data_dir, "books.zip")) as src:
        assert _body(r) == b"epub3:" + src.read("539273.fb2")


@pytest.mark.parametrize("convert_type,target,ext,mime", [
    ("kepub", "kepub", ".kepub.epub", "application/kepub+zip"),
    ("azw3", "azw3", ".azw3", "application/x-mobi8-ebook"),
    ("mobi", "azw3", ".azw3", "application/x-mobi8-ebook"),  # legacy URL serves azw3
])
def test_convert_formats(client, scanned_library, data_dir, fake_converter, convert_type, target, ext, mime):
    book = _book("539273.fb2")
    r = client.get(reverse("opds:convert", kwargs={"book_id": book.id, "convert_type": convert_type}))
    assert r.status_code == 200
    name = os.path.splitext(_expected_name(book))[0] + ext
    assert r["Content-Disposition"] == 'attachment; filename="%s"' % name
    assert r["Content-Type"] == '%s; name="%s"' % (mime, name)
    with zipfile.ZipFile(os.path.join(data_dir, "books.zip")) as src:
        assert _body(r) == target.encode() + b":" + src.read("539273.fb2")


def test_convert_non_fb2_is_404(client, scanned_library, fake_converter):
    book = _book("mirer.epub")
    r = client.get(reverse("opds:convert", kwargs={"book_id": book.id, "convert_type": "epub"}))
    assert r.status_code == 404


def test_view_html_non_fb2_is_404(client, scanned_library):
    book = _book("mirer.epub")
    r = client.get(reverse("opds:view_html", kwargs={"book_id": book.id}))
    assert r.status_code == 404
