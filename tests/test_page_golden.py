"""Golden-output tests: OPDS feeds and web pages must render identically (after
normalising volatile parts) across the refactor-optimize-core change.

Regenerate (only when an output change is intended):
    SOPDS_UPDATE_GOLDEN=1 uv run pytest tests/test_page_golden.py
"""
import os
import re

import pytest
from constance import config

from opds_catalog.models import Author, Book, Catalog, Counter, Series
from opds_catalog.sopdscan import opdsScanner

from .catalog_factory import make_books, make_catalog

GOLDEN_DIR = os.path.join(os.path.dirname(__file__), "golden")

_VOLATILE = [
    (re.compile(r"<updated>[^<]*</updated>"), "<updated/>"),
    (re.compile(r"csrfmiddlewaretoken\" value=\"[^\"]*\""), "csrfmiddlewaretoken\" value=\"X\""),
    (re.compile(r'<footer class="site-footer">.*', re.S), "<footer/>"),  # random book + scan date
]


def _normalise(body):
    for rx, repl in _VOLATILE:
        body = rx.sub(repl, body)
    return body


def _check(name, body):
    path = os.path.join(GOLDEN_DIR, name)
    body = _normalise(body)
    if os.environ.get("SOPDS_UPDATE_GOLDEN"):
        with open(path, "w", encoding="utf-8") as f:
            f.write(body)
        return
    with open(path, encoding="utf-8") as f:
        assert body == f.read(), name


@pytest.fixture
def golden_library(data_dir):
    config.SOPDS_AUTH = False
    config.SOPDS_ROOT_LIB = data_dir
    config.SOPDS_DOUBLES_HIDE = True
    opdsScanner().scan_all()
    root = make_catalog("synthetic", parent=Catalog.objects.get(parent=None))
    make_books(70, catalog=root, prefix="Golden", doubles_every=7)
    Counter.objects.update_known_counters()
    yield
    config.SOPDS_AUTH = True


@pytest.mark.django_db(transaction=True, reset_sequences=True)
def test_golden_pages(client, golden_library):
    synth = Book.objects.filter(title__startswith="Golden").first().catalog_id
    author = Author.objects.get(full_name="Author A0000").id
    real_book = Book.objects.get(filename="539273.fb2")
    real_author = real_book.authors.first().id
    ser = Series.objects.get(ser="Saga").id
    pages = {
        "opds_main.xml": "/opds/",
        "opds_catalogs.xml": "/opds/catalogs/",
        "opds_cat_synth_p1.xml": "/opds/catalogs/%d/" % synth,
        "opds_cat_synth_p2.xml": "/opds/catalogs/%d/2/" % synth,
        "opds_books_m_p1.xml": "/opds/search/books/m/Golden/",
        "opds_books_m_p2.xml": "/opds/search/books/m/Golden/2/",
        "opds_books_m_real.xml": "/opds/search/books/m/а/",
        "opds_books_a.xml": "/opds/search/books/a/%d/" % author,
        "opds_books_a_real.xml": "/opds/search/books/a/%d/" % real_author,
        "opds_books_s.xml": "/opds/search/books/s/%d/" % ser,
        "opds_books_d.xml": "/opds/search/books/d/%d/" % real_book.id,
        "opds_authors_p1.xml": "/opds/search/authors/m/Author/",
        "opds_authors_p2.xml": "/opds/search/authors/m/Author/2/",
        "opds_series.xml": "/opds/search/series/m/a/",
        "opds_genres.xml": "/opds/genres/",
        "web_books_m_p1.html": "/web/search/books/?searchtype=m&searchterms=Golden",
        "web_books_m_p2.html": "/web/search/books/?searchtype=m&searchterms=Golden&page=2",
        "web_books_real.html": "/web/search/books/?searchtype=m&searchterms=а",
        "web_books_s.html": "/web/search/books/?searchtype=s&searchterms=%d" % ser,
        "web_authors_p1.html": "/web/search/authors/?searchtype=m&searchterms=Author",
        "web_authors_p2.html": "/web/search/authors/?searchtype=m&searchterms=Author&page=2",
        "web_series.html": "/web/search/series/?searchtype=m&searchterms=a",
        "web_catalog_root.html": "/web/catalog/",
        "web_catalog_synth_p1.html": "/web/catalog/?cat=%d" % synth,
        "web_catalog_synth_p2.html": "/web/catalog/?cat=%d&page=2" % synth,
        "web_genres.html": "/web/genre/",
    }
    for name, url in pages.items():
        response = client.get(url)
        assert response.status_code == 200, url
        _check(name, response.content.decode())
