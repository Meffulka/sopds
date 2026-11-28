"""1.4 Characterization tests: pin down current (fork) behaviour before upgrades."""
import io
import os
import zipfile

import pytest
from constance import config
from django.urls import reverse

from opds_catalog import opdsdb
from opds_catalog.models import Author, Book, Catalog, Genre, Series
from opds_catalog.sopdscan import opdsScanner

from .conftest import make_inpx_library


def _book(filename):
    return Book.objects.get(filename=filename)


# --- scanner -----------------------------------------------------------------

def test_scan_all_test_library(scanned_library):
    assert scanned_library.books_added == 6
    assert scanned_library.bad_books == 1
    assert scanned_library.arch_scanned == 1
    assert scanned_library.bad_archives == 1
    assert Book.objects.count() == 6
    assert Catalog.objects.count() == 2
    assert Author.objects.count() == 6
    assert Series.objects.count() == 1
    assert Genre.objects.count() == 5
    zipped = _book("539273.fb2")
    assert (zipped.path, zipped.cat_type) == ("books.zip", opdsdb.CAT_ZIP)
    assert zipped.title == "Драконьи Услуги"


def test_rescan_skips_known_books(scanned_library):
    scanner = opdsScanner()
    scanner.scan_all()
    assert scanner.books_added == 0
    assert scanner.arch_skipped == 1
    assert Book.objects.count() == 6


def test_scan_inpx(db, tmp_path, data_dir):
    with zipfile.ZipFile(os.path.join(data_dir, "books.zip")) as z:
        fb2 = z.read("539273.fb2")
    make_inpx_library(str(tmp_path), fb2)
    config.SOPDS_ROOT_LIB = str(tmp_path)
    config.SOPDS_INPX_ENABLE = True
    scanner = opdsScanner()
    scanner.scan_all()
    assert scanner.books_added == 1
    book = Book.objects.get()
    assert book.title == "Война и мир"
    assert book.cat_type == opdsdb.CAT_INP
    assert book.path == os.path.join("lib.inpx", "lib.inp", "lib.zip")
    assert book.lang == "Русский"
    assert book.authors.get().full_name == "Толстой Лев Николаевич"
    assert book.series.get().ser == "Эпопея"


# --- OPDS feeds --------------------------------------------------------------

@pytest.mark.parametrize("url", [
    "/opds/", "/opds/catalogs/", "/opds/books/", "/opds/books/0/", "/opds/authors/",
    "/opds/authors/0/", "/opds/series/", "/opds/series/0/", "/opds/genres/", "/opds/search/",
])
def test_opds_feeds_ok(client, scanned_library, url):
    response = client.get(url)
    assert response.status_code == 200


def test_opds_root_is_atom(client, scanned_library):
    response = client.get("/opds/")
    assert response["Content-Type"].startswith("application/atom+xml")
    assert "<feed" in response.content.decode()


@pytest.mark.parametrize("searchtype,term", [("m", "рак"), ("b", "Драк"), ("e", "Драконьи Услуги")])
def test_opds_search_books(client, scanned_library, searchtype, term):
    url = reverse("opds:searchbooks", kwargs={"searchtype": searchtype, "searchterms": term})
    body = client.get(url).content.decode()
    assert "Драконьи Услуги" in body
    assert "Куприянов Денис" in body


def test_opds_search_authors_and_series(client, scanned_library):
    body = client.get(reverse("opds:searchauthors",
                              kwargs={"searchtype": "m", "searchterms": "гинов"})).content.decode()
    assert "Логинов Святослав" in body
    ser = Series.objects.get()
    body = client.get(reverse("opds:searchseries",
                              kwargs={"searchtype": "b", "searchterms": ser.ser[:3]})).content.decode()
    assert ser.ser in body


def test_opds_genres(client, scanned_library):
    body = client.get("/opds/genres/").content.decode()
    assert opdsdb.unknown_genre_en in body or opdsdb.unknown_genre in body


def test_opds_requires_basic_auth_when_enabled(client, scanned_library):
    config.SOPDS_AUTH = True
    response = client.get("/opds/")
    assert response.status_code == 401
    assert response["WWW-Authenticate"] == 'Basic realm="OPDS"'


# --- web UI ------------------------------------------------------------------

def test_web_main(client, scanned_library):
    assert client.get("/").status_code in (301, 302)
    assert client.get("/web/").status_code == 200


def test_web_search_books(client, scanned_library):
    response = client.get("/web/search/books/", {"searchtype": "m", "searchterms": "Драк"})
    assert response.status_code == 200
    assert "Драконьи Услуги" in response.content.decode()


def test_web_redirects_to_login_when_auth(client, scanned_library):
    config.SOPDS_AUTH = True
    response = client.get("/web/search/books/", {"searchtype": "m", "searchterms": "Драк"})
    assert response.status_code == 302
    assert "/web/login/" in response["Location"]


# --- downloads ---------------------------------------------------------------

def test_download_plain_file(client, scanned_library, data_dir):
    book = _book("262001.fb2")
    response = client.get(reverse("opds:download", kwargs={"book_id": book.id, "zip_flag": 0}))
    assert response.status_code == 200
    with open(os.path.join(data_dir, "262001.fb2"), "rb") as f:
        assert response.getvalue() == f.read()
    assert response["Content-Disposition"].startswith("attachment;")


def test_download_from_zip(client, scanned_library, data_dir):
    book = _book("539273.fb2")
    response = client.get(reverse("opds:download", kwargs={"book_id": book.id, "zip_flag": 0}))
    assert response.status_code == 200
    with zipfile.ZipFile(os.path.join(data_dir, "books.zip")) as z:
        assert response.getvalue() == z.read("539273.fb2")


def test_download_as_zip(client, scanned_library, data_dir):
    book = _book("262001.fb2")
    response = client.get(reverse("opds:download", kwargs={"book_id": book.id, "zip_flag": 1}))
    assert response.status_code == 200
    with zipfile.ZipFile(io.BytesIO(response.getvalue())) as z:
        (name,) = z.namelist()
        with open(os.path.join(data_dir, "262001.fb2"), "rb") as f:
            assert z.read(name) == f.read()


def test_cover_and_thumbnail(client, scanned_library):
    book = _book("262001.fb2")
    cover = client.get(reverse("opds:cover", kwargs={"book_id": book.id}))
    assert cover.status_code == 200
    assert cover["Content-Type"].startswith("image/")
    thumb = client.get(reverse("opds:thumb", kwargs={"book_id": book.id}))
    assert thumb.status_code == 200
