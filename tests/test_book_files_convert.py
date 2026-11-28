"""2.3 Tests for opds_catalog.services.book_files."""
import os
import stat
from concurrent.futures import ThreadPoolExecutor
from types import SimpleNamespace

import pytest
from constance import config
from django.conf import settings as django_settings

from opds_catalog.models import Book
from opds_catalog.services import book_files

FAKE_CONVERTER = """#!/bin/sh
printf 'EPUB:' > "$2"
cat "$1" >> "$2"
"""
# fb2conv contract: converts to <dirname($2)>/<stem($1)>.epub, then mv -f onto $2 (fails if same file)
FB2CONV_STYLE_CONVERTER = """#!/bin/sh
out="$(dirname "$2")/$(basename "$1" .fb2).epub"
printf 'EPUB:' > "$out"
cat "$1" >> "$out"
[ "$out" = "$2" ] && exit 1  # GNU mv refuses to move a file onto itself
mv -f "$out" "$2" || exit 1
"""
SLOW_CONVERTER = """#!/bin/sh
sleep 30
"""
FAILING_CONVERTER = """#!/bin/sh
echo boom >&2
exit 3
"""
CONCURRENT_CONVERTER = """#!/bin/sh
sleep 0.3
printf 'EPUB:' > "$2"
cat "$1" >> "$2"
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
        django_settings.SOPDS_FB2TOEPUB = _script(tmp_path, "conv", body)
        config.SOPDS_CONVERT_TIMEOUT = timeout
    yield _set
    django_settings.SOPDS_FB2TOEPUB = ""
    config.SOPDS_CONVERT_TIMEOUT = 120


def _leftovers(temp_dir):
    if not temp_dir.exists():
        return []
    return list(temp_dir.rglob("*"))


# --- convert -------------------------------------------------------------------

def test_convert_success(scanned_library, data_dir, converter, temp_dir):
    converter(FAKE_CONVERTER)
    book = Book.objects.get(filename="262001.fb2")
    with book_files.convert(book, "epub") as f:
        assert f.read() == b"EPUB:" + _read(os.path.join(data_dir, "262001.fb2"))
    assert _leftovers(temp_dir) == []


def test_convert_with_fb2conv_style_wrapper(scanned_library, data_dir, converter, temp_dir):
    converter(FB2CONV_STYLE_CONVERTER)
    book = Book.objects.get(filename="262001.fb2")
    with book_files.convert(book, "epub") as f:
        assert f.read() == b"EPUB:" + _read(os.path.join(data_dir, "262001.fb2"))
    assert _leftovers(temp_dir) == []


def test_convert_hostile_filename(scanned_library, data_dir, converter, temp_dir, tmp_path, monkeypatch):
    converter(FAKE_CONVERTER)
    monkeypatch.chdir(tmp_path)
    marker = tmp_path / "pwned"
    hostile = '$(touch pwned)`touch pwned`";touch pwned;".fb2'
    lib = tmp_path / "lib"
    lib.mkdir()
    (lib / hostile).write_bytes(_read(os.path.join(data_dir, "262001.fb2")))
    book = Book.objects.get(filename="262001.fb2")
    book.filename = hostile
    book.path = "."
    config.SOPDS_ROOT_LIB = str(lib)
    with book_files.convert(book, "epub") as f:
        assert f.read().startswith(b"EPUB:")
    assert not marker.exists()
    assert _leftovers(temp_dir) == []


def test_convert_timeout_kills_and_cleans(scanned_library, converter, temp_dir):
    converter(SLOW_CONVERTER, timeout=1)
    book = Book.objects.get(filename="262001.fb2")
    with pytest.raises(book_files.ConversionError):
        book_files.convert(book, "epub")
    assert _leftovers(temp_dir) == []


def test_convert_nonzero_exit(scanned_library, converter, temp_dir):
    converter(FAILING_CONVERTER)
    book = Book.objects.get(filename="262001.fb2")
    with pytest.raises(book_files.ConversionError):
        book_files.convert(book, "epub")
    assert _leftovers(temp_dir) == []


def test_convert_not_configured(scanned_library, temp_dir):
    django_settings.SOPDS_FB2TOEPUB = ""
    book = Book.objects.get(filename="262001.fb2")
    with pytest.raises(book_files.ConverterUnavailable):
        book_files.convert(book, "epub")


def test_convert_rejects_unknown_format_and_non_fb2(scanned_library, converter):
    converter(FAKE_CONVERTER)
    with pytest.raises(ValueError):
        book_files.convert(Book.objects.get(filename="262001.fb2"), "pdf; rm -rf /")
    with pytest.raises(ValueError):
        book_files.convert(Book.objects.get(filename="mirer.epub"), "epub")


def test_concurrent_conversions_isolated(scanned_library, data_dir, converter, temp_dir, monkeypatch):
    converter(CONCURRENT_CONVERTER)
    book = Book.objects.get(filename="262001.fb2")
    expected = b"EPUB:" + _read(os.path.join(data_dir, "262001.fb2"))
    # Worker threads must not touch the DB (constance) inside the test transaction.
    keys = ("SOPDS_ROOT_LIB", "SOPDS_CONVERT_TIMEOUT",
            "SOPDS_ZIPCODEPAGE", "SOPDS_TITLE_AS_FILENAME")
    snapshot = SimpleNamespace(**{k: getattr(config, k) for k in keys})
    monkeypatch.setattr(book_files, "config", snapshot)
    monkeypatch.setattr("opds_catalog.ziputil.config", snapshot)

    def run():
        with book_files.convert(book, "epub") as f:
            return f.read()

    with ThreadPoolExecutor(max_workers=4) as pool:
        results = list(pool.map(lambda _: run(), range(4)))
    assert results == [expected] * 4
    assert _leftovers(temp_dir) == []


def test_render_html(scanned_library, temp_dir):
    book = Book.objects.get(filename="262001.fb2")
    html = book_files.render_html(book)
    assert "<html" in html.lower()
    assert _leftovers(temp_dir) == []
