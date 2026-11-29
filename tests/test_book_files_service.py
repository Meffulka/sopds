"""2.1 / 2.3 Tests for opds_catalog.services.book_files."""
import io
import os
import stat
import zipfile

import pytest
from constance import config
from django.conf import settings as django_settings

from opds_catalog import opdsdb
from opds_catalog.models import Book
from opds_catalog.services import book_files
from opds_catalog.sopdscan import opdsScanner

from .conftest import make_inpx_library

FBC_PARSE = """#!/bin/sh
# fbc stub: fbc [-c CFG] convert --to T -o OUT IN
if [ "$1" = "-c" ]; then shift 2; fi
[ "$1" = "convert" ] && [ "$2" = "--to" ] && [ "$4" = "-o" ] || exit 2
to="$3"; out="$5"; in="$6"
"""
FAKE_CONVERTER = FBC_PARSE + """printf '%s:' "$to" > "$out"
cat "$in" >> "$out"
"""
SLOW_CONVERTER = """#!/bin/sh
sleep 30
"""
FAILING_CONVERTER = """#!/bin/sh
echo boom >&2
exit 3
"""
CONCURRENT_CONVERTER = FBC_PARSE + """sleep 0.3
printf '%s:' "$to" > "$out"
cat "$in" >> "$out"
"""


def _read(path):
    with open(path, "rb") as f:
        return f.read()


def _script(tmp_path, name, body):
    path = tmp_path / name
    path.write_text(body)
    path.chmod(path.stat().st_mode | stat.S_IEXEC)
    return str(path)


@pytest.fixture
def temp_dir(tmp_path):
    d = tmp_path / "sopds-tmp"
    old = django_settings.SOPDS_TEMP_DIR
    django_settings.SOPDS_TEMP_DIR = str(d)
    yield d
    django_settings.SOPDS_TEMP_DIR = old


@pytest.fixture
def converter(tmp_path, temp_dir):
    def _set(body, timeout=120):
        django_settings.SOPDS_FB2_CONVERTER = _script(tmp_path, "conv", body)
        config.SOPDS_CONVERT_TIMEOUT = timeout
    yield _set
    django_settings.SOPDS_FB2_CONVERTER = ""
    config.SOPDS_CONVERT_TIMEOUT = 120


def _leftovers(temp_dir):
    if not temp_dir.exists():
        return []
    return list(temp_dir.rglob("*"))


# --- resolve / stream ----------------------------------------------------------

def test_resolve_plain(scanned_library, data_dir):
    book = Book.objects.get(filename="262001.fb2")
    loc = book_files.resolve(book)
    assert loc.archive is None
    assert loc.path == os.path.join(data_dir, "262001.fb2")
    assert loc.size == os.path.getsize(loc.path)


def test_resolve_zip(scanned_library, data_dir):
    book = Book.objects.get(filename="539273.fb2")
    assert book.cat_type == opdsdb.CAT_ZIP
    loc = book_files.resolve(book)
    assert loc.archive == os.path.join(data_dir, "books.zip")
    assert loc.member == "539273.fb2"
    with zipfile.ZipFile(loc.archive) as z:
        assert loc.size == z.getinfo("539273.fb2").file_size


def test_resolve_and_stream_inpx(db, no_auth, tmp_path, data_dir):
    fb2 = _read(os.path.join(data_dir, "262001.fb2"))
    make_inpx_library(str(tmp_path), fb2)
    config.SOPDS_ROOT_LIB = str(tmp_path)
    config.SOPDS_INPX_ENABLE = True
    opdsScanner().scan_all()
    book = Book.objects.get(filename="1001.fb2")
    assert book.cat_type == opdsdb.CAT_INP
    loc = book_files.resolve(book)
    assert loc.archive == os.path.join(str(tmp_path), "lib.zip")
    with book_files.open_stream(book) as f:
        assert f.read() == fb2


@pytest.mark.parametrize("filename", ["262001.fb2", "539273.fb2"])
def test_open_stream_bytes(scanned_library, data_dir, filename):
    book = Book.objects.get(filename=filename)
    with book_files.open_stream(book) as f:
        data = f.read()
    if book.cat_type == opdsdb.CAT_NORMAL:
        assert data == _read(os.path.join(data_dir, filename))
    else:
        with zipfile.ZipFile(os.path.join(data_dir, "books.zip")) as z:
            assert data == z.read(filename)


def test_zip_wrapper(scanned_library, data_dir):
    book = Book.objects.get(filename="262001.fb2")
    with book_files.zip_stream(book) as f:
        payload = f.read()
    assert payload == book_files.zip_bytes(book)
    with zipfile.ZipFile(io.BytesIO(payload)) as z:
        assert z.namelist() == [book_files.file_name(book)]
        assert z.read(book_files.file_name(book)) == _read(os.path.join(data_dir, "262001.fb2"))


def test_missing_plain_file(scanned_library):
    book = Book.objects.get(filename="262001.fb2")
    book.filename = "gone.fb2"
    with pytest.raises(book_files.BookFileNotFound):
        book_files.resolve(book)
    with pytest.raises(book_files.BookFileNotFound):
        book_files.open_stream(book)


def test_missing_archive_and_member(scanned_library):
    book = Book.objects.get(filename="539273.fb2")
    book.filename = "nope.fb2"
    with pytest.raises(book_files.BookFileNotFound):
        book_files.resolve(book)
    book.path = "missing.zip"
    with pytest.raises(book_files.BookFileNotFound):
        book_files.open_stream(book)


def test_file_name_modes(scanned_library):
    book = Book.objects.get(filename="262001.fb2")
    old = config.SOPDS_TITLE_AS_FILENAME
    try:
        config.SOPDS_TITLE_AS_FILENAME = False
        assert book_files.file_name(book) == "262001.fb2"
        config.SOPDS_TITLE_AS_FILENAME = True
        book.title = "Привет/мир"
        name = book_files.file_name(book)
        assert name == "Privet_mir.fb2"
        assert name.isascii()
    finally:
        config.SOPDS_TITLE_AS_FILENAME = old


