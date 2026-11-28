"""4.1: library-scanner failure isolation, logical deletion, queries per book."""
import logging
import os
import shutil
import zipfile

import pytest
from constance import config
from django.db import connection
from django.test.utils import CaptureQueriesContext

from opds_catalog import opdsdb
from opds_catalog.management.commands import sopds_scanner
from opds_catalog.models import Book, Counter
from opds_catalog.sopdscan import opdsScanner


@pytest.fixture
def library(db, tmp_path, data_dir):
    config.SOPDS_ROOT_LIB = str(tmp_path)
    config.SOPDS_ZIPSCAN = True
    config.SOPDS_INPX_ENABLE = False
    config.SOPDS_DELETE_LOGICAL = False
    config.SOPDS_AUTH = False
    yield tmp_path
    config.SOPDS_DELETE_LOGICAL = False
    config.SOPDS_DOUBLES_HIDE = True
    config.SOPDS_AUTH = True


def _fb2(data_dir):
    with open(os.path.join(data_dir, "262001.fb2"), "rb") as f:
        return f.read()


def _zip(path, members):
    with zipfile.ZipFile(path, "w") as z:
        for name, data in members.items():
            z.writestr(name, data)


@pytest.fixture
def command(monkeypatch):
    cmd = sopds_scanner.Command()
    monkeypatch.setattr(sopds_scanner, "close_old_connections", lambda: None)
    cmd.logger = logging.getLogger("test.scanner")
    return cmd


def test_failing_archive_does_not_discard_other_archives(library, data_dir, command, monkeypatch, caplog):
    fb2 = _fb2(data_dir)
    _zip(library / "a.zip", {"a1.fb2": fb2, "a2.fb2": fb2})
    _zip(library / "b.zip", {"b1.fb2": fb2, "b2.fb2": fb2})
    _zip(library / "c.zip", {"c1.fb2": fb2})
    shutil.copy(os.path.join(data_dir, "262001.fb2"), library / "plain.fb2")
    real_addbook = opdsdb.addbook

    def addbook(name, *args, **kwargs):
        if name == "b2.fb2":
            raise RuntimeError("database exploded")  # unexpected error, not BadZipFile
        return real_addbook(name, *args, **kwargs)
    monkeypatch.setattr(opdsdb, "addbook", addbook)

    with caplog.at_level(logging.WARNING):
        command.scan()

    names = set(Book.objects.values_list("filename", flat=True))
    assert names == {"a1.fb2", "a2.fb2", "c1.fb2", "plain.fb2"}  # b.zip rolled back as a unit
    assert "b.zip" in caplog.text


def test_corrupt_zip_between_valid_ones(library, data_dir, command, caplog):
    fb2 = _fb2(data_dir)
    _zip(library / "a.zip", {"a1.fb2": fb2})
    (library / "b.zip").write_bytes(b"PK\x03\x04 definitely not a zip")
    _zip(library / "c.zip", {"c1.fb2": fb2})
    with caplog.at_level(logging.WARNING):
        command.scan()
    assert set(Book.objects.values_list("filename", flat=True)) == {"a1.fb2", "c1.fb2"}
    assert "b.zip" in caplog.text


def test_failed_archive_is_rescanned_next_time(library, data_dir, monkeypatch):
    fb2 = _fb2(data_dir)
    _zip(library / "b.zip", {"b1.fb2": fb2, "b2.fb2": fb2})
    real_addbook = opdsdb.addbook

    def addbook(name, *args, **kwargs):
        if name == "b2.fb2":
            raise RuntimeError("boom")
        return real_addbook(name, *args, **kwargs)
    monkeypatch.setattr(opdsdb, "addbook", addbook)
    opdsScanner().scan_all()
    assert Book.objects.count() == 0
    monkeypatch.setattr(opdsdb, "addbook", real_addbook)
    scanner = opdsScanner()
    scanner.scan_all()
    assert scanner.books_added == 2


def test_logical_deletion_hides_book(client, library, data_dir):
    config.SOPDS_DOUBLES_HIDE = False  # both files are the same book
    shutil.copy(os.path.join(data_dir, "262001.fb2"), library / "keep.fb2")
    shutil.copy(os.path.join(data_dir, "262001.fb2"), library / "gone.fb2")
    opdsScanner().scan_all()
    config.SOPDS_DELETE_LOGICAL = True
    os.remove(library / "gone.fb2")
    scanner = opdsScanner()
    scanner.scan_all()
    assert scanner.books_deleted == 1
    gone = Book.objects.get(filename="gone.fb2")
    assert gone.avail == 0
    Counter.objects.update_known_counters()
    title = gone.title
    body = client.get("/opds/search/books/e/%s/" % title).content.decode()
    assert body.count("<entry") == 1
    r = client.get("/web/search/books/", {"searchtype": "e", "searchterms": title})
    assert [b["filename"] for b in r.context["books"]] == ["keep.fb2"]
    cat = gone.catalog_id
    body = client.get("/opds/catalogs/%d/" % cat).content.decode()
    assert "gone.fb2" not in body

    # the file comes back: the same record is restored
    shutil.copy(os.path.join(data_dir, "262001.fb2"), library / "gone.fb2")
    opdsScanner().scan_all()
    assert Book.objects.get(filename="gone.fb2").avail == 2
    assert Book.objects.filter(filename="gone.fb2").count() == 1


def test_physical_deletion_by_default(library, data_dir):
    shutil.copy(os.path.join(data_dir, "262001.fb2"), library / "gone.fb2")
    opdsScanner().scan_all()
    os.remove(library / "gone.fb2")
    opdsScanner().scan_all()
    assert not Book.objects.filter(filename="gone.fb2").exists()


def test_non_book_files_are_not_statted(library, data_dir, monkeypatch):
    (library / "notes.txt").write_text("x")
    shutil.copy(os.path.join(data_dir, "262001.fb2"), library / "book.fb2")
    statted = []
    real = os.path.getsize
    monkeypatch.setattr(os.path, "getsize", lambda p: statted.append(str(p)) or real(p))
    opdsScanner().scan_all()
    assert not [p for p in statted if p.endswith("notes.txt")]


BOOKS = 30
QUERIES_PER_NEW_BOOK = 6  # was ~10.5 before refactor-optimize-core
QUERIES_PER_KNOWN_BOOK = 1


def test_queries_per_book(library, data_dir):
    fb2 = _fb2(data_dir)
    _zip(library / "many.zip", {"b%03d.fb2" % i: fb2 for i in range(BOOKS)})
    for i in range(BOOKS):
        (library / ("p%03d.fb2" % i)).write_bytes(fb2)
    with CaptureQueriesContext(connection) as ctx:
        opdsScanner().scan_all()
    assert Book.objects.count() == 2 * BOOKS
    per_book = len(ctx.captured_queries) / (2 * BOOKS)
    assert per_book <= QUERIES_PER_NEW_BOOK, per_book

    # rescan of a changed directory with known books: no per-book round trips
    (library / "new.fb2").write_bytes(fb2)
    with CaptureQueriesContext(connection) as ctx:
        opdsScanner().scan_all()
    per_book = len(ctx.captured_queries) / (2 * BOOKS)
    assert per_book <= QUERIES_PER_KNOWN_BOOK, per_book
