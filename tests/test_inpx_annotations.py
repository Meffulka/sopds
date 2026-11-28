"""3.1: INPX annotations are filled by the scanner / a command, never while rendering pages."""
import os
import zipfile
from io import StringIO

import pytest
from constance import config
from django.core.management import call_command
from django.db import connection
from django.test.utils import CaptureQueriesContext

from opds_catalog import annotations
from opds_catalog.models import Book, Counter
from opds_catalog.services import book_files
from opds_catalog.sopdscan import opdsScanner

from .conftest import make_inpx_library


@pytest.fixture
def inpx_library(db, tmp_path, data_dir):
    with zipfile.ZipFile(os.path.join(data_dir, "books.zip")) as z:
        fb2 = z.read("539273.fb2")
    make_inpx_library(str(tmp_path), fb2)
    config.SOPDS_ROOT_LIB = str(tmp_path)
    config.SOPDS_INPX_ENABLE = True
    config.SOPDS_AUTH = False
    yield tmp_path
    config.SOPDS_AUTH = True


def _expected_annotation(data_dir):
    with zipfile.ZipFile(os.path.join(data_dir, "books.zip")) as z, z.open("539273.fb2") as f:
        from book_tools.format import create_bookfile
        return annotations.clean_annotation(create_bookfile(f, "539273.fb2").description)


def _scan(settings, fill):
    settings.SOPDS_INPX_FILL_ANNOTATIONS = fill
    opdsScanner().scan_all()
    Counter.objects.update_known_counters()


def test_pages_do_not_open_archives(client, inpx_library, settings, monkeypatch):
    _scan(settings, False)
    assert Book.objects.get().annotation == annotations.ANNOTATION_NOT_YET

    def boom(*a, **kw):
        raise AssertionError("archive opened while rendering a page")
    monkeypatch.setattr(book_files, "open_stream", boom)
    monkeypatch.setattr(book_files, "resolve", boom)

    urls = [("/web/search/books/", {"searchtype": "m", "searchterms": "Война"}),
            ("/opds/search/books/m/Война/", {}), ("/web/", {})]
    with CaptureQueriesContext(connection) as ctx:
        for url, params in urls:
            response = client.get(url, params)
            assert response.status_code == 200, url
            assert "NotYet" not in response.content.decode()
    writes = [q["sql"] for q in ctx.captured_queries
              if q["sql"].lstrip().upper().startswith(("INSERT", "UPDATE", "DELETE"))
              and "django_session" not in q["sql"]]
    assert not writes
    assert Book.objects.get().annotation == annotations.ANNOTATION_NOT_YET


def test_fill_annotations_command(inpx_library, settings, data_dir):
    _scan(settings, False)
    out = StringIO()
    call_command("sopds_util", "fill_annotations", stdout=out)
    book = Book.objects.get()
    assert book.annotation == _expected_annotation(data_dir)
    assert book.annotation not in ("", annotations.ANNOTATION_NOT_YET)
    assert "filled: 1" in out.getvalue()


def test_scan_fills_annotations_when_enabled(inpx_library, settings, data_dir):
    _scan(settings, True)
    assert Book.objects.get().annotation == _expected_annotation(data_dir)


def test_missing_archive_marks_annotation_empty(inpx_library, settings):
    _scan(settings, False)
    os.remove(os.path.join(str(inpx_library), "lib.zip"))
    assert annotations.fill_annotations() == (0, 1)
    assert Book.objects.get().annotation == ""


def test_extract_annotation_closes_files(inpx_library, settings, monkeypatch):
    _scan(settings, False)
    opened = []
    real = book_files.open_stream

    def tracking(book):
        stream = real(book)
        opened.append(stream)
        return stream
    monkeypatch.setattr(book_files, "open_stream", tracking)
    annotations.extract_annotation(Book.objects.get())
    (stream,) = opened
    assert stream._fz.closed
