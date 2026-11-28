"""normalize_search + scanner normalization (change fix-search-yo-normalization, task 1)."""
import io
import os
import zipfile

import pytest
from constance import config

from opds_catalog import opdsdb
from opds_catalog.models import Author, Book, Series
from opds_catalog.search import normalize_search
from opds_catalog.sopdscan import opdsScanner


@pytest.mark.parametrize("raw, expected", [
    ("ёлка", "ЕЛКА"),
    ("Ёлка", "ЕЛКА"),
    ("ЁЛКА", "ЕЛКА"),
    ("елка", "ЕЛКА"),
    ("Королёв Сергей", "КОРОЛЕВ СЕРГЕЙ"),
    ("ёлка", "ЕЛКА"),          # NFD: е + combining diaeresis
    ("ЁЛКА", "ЕЛКА"),
    ("Hello  World", "HELLO  WORLD"),  # spaces preserved
    ("", ""),
    (None, ""),
])
def test_normalize_search(raw, expected):
    assert normalize_search(raw) == expected


@pytest.mark.parametrize("raw", ["ёлка", "ёлка", "Королёв", "abc", ""])
def test_normalize_search_idempotent(raw):
    once = normalize_search(raw)
    assert normalize_search(once) == once


# --- scanner -----------------------------------------------------------------

FB2 = """<?xml version="1.0" encoding="UTF-8"?>
<FictionBook xmlns="http://www.gribuser.ru/xml/fictionbook/2.0" xmlns:l="http://www.w3.org/1999/xlink">
<description><title-info><genre>prose_classic</genre>
<author><first-name>Сергей</first-name><last-name>Королёв</last-name></author>
<book-title>Ёлка</book-title><lang>ru</lang>
<sequence name="Ёжик в тумане" number="1"/>
</title-info></description><body><section><p>Текст</p></section></body></FictionBook>
""".encode("utf-8")


def assert_normalized():
    book = Book.objects.get()
    assert book.title == "Ёлка"
    assert book.search_title == "ЕЛКА"
    author = book.authors.get()
    assert "Королёв" in author.full_name
    assert "Ё" not in author.search_full_name and "КОРОЛЕВ" in author.search_full_name
    ser = book.series.get()
    assert ser.ser == "Ёжик в тумане"
    assert ser.search_ser == "ЕЖИК В ТУМАНЕ"


def scan(root):
    config.SOPDS_ROOT_LIB = str(root)
    scanner = opdsScanner()
    scanner.scan_all()
    return scanner


def test_opdsdb_add_functions_normalize(db):
    assert opdsdb.addauthor("Королёв Сергей").search_full_name == "КОРОЛЕВ СЕРГЕЙ"
    assert opdsdb.addseries("Ёжик").search_ser == "ЕЖИК"


def test_scan_plain_file_normalizes(db, tmp_path):
    (tmp_path / "yo.fb2").write_bytes(FB2)
    assert scan(tmp_path).books_added == 1
    assert_normalized()


def test_scan_zip_normalizes(db, tmp_path):
    with zipfile.ZipFile(tmp_path / "yo.zip", "w") as z:
        z.writestr("yo.fb2", FB2)
    scan(tmp_path)
    assert_normalized()


def test_scan_inpx_normalizes(db, tmp_path):
    with zipfile.ZipFile(tmp_path / "lib.zip", "w") as z:
        z.writestr("1001.fb2", FB2)
    fields = ["Королёв,Сергей,:", "prose_classic:", "Ёлка", "Ёжик в тумане", "1",
              "1001", str(len(FB2)), "1", "0", "fb2", "2001-01-01", "ru"]
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("lib.inp", "\x04".join(fields + [""]).encode("utf-8") + b"\r\n")
    (tmp_path / "lib.inpx").write_bytes(buf.getvalue())
    config.SOPDS_INPX_ENABLE = True
    scan(tmp_path)
    assert_normalized()
