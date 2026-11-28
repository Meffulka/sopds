"""е/ё- and case-insensitive search in OPDS and web (fix-search-yo-normalization, task 2)."""
import pytest
from django.core.cache import cache

from opds_catalog import opdsdb
from opds_catalog.models import Catalog


def add_book(cat, title, author, ser=None, name=None):
    book = opdsdb.addbook(name or title + ".fb2", "p", cat, ".fb2", title, "", "", "ru")
    opdsdb.addbauthor(book, opdsdb.addauthor(author))
    if ser:
        opdsdb.addbseries(book, opdsdb.addseries(ser), 1)
    return book


@pytest.fixture
def yo_catalog(db, no_auth):
    cache.clear()
    cat = Catalog.objects.create(cat_name="p", path="p")
    books = dict(
        yolka=add_book(cat, "Ёлка", "Королёв Сергей", "Ёжик в тумане"),
        elka=add_book(cat, "Елка", "Иванов Иван"),
        el=add_book(cat, "Ель", "Петров Пётр"),
        other=add_book(cat, "Другая книга", "Сидоров Сидор"),
    )
    yield books
    cache.clear()


def body(response):
    assert response.status_code == 200
    return response.content.decode()


def both(stype, term, kind="books"):
    return (("/opds/search/%s/%s/%s/" % (kind, stype, term), None),
            ("/web/search/%s/" % kind, dict(searchtype=stype, searchterms=term)))


@pytest.mark.parametrize("stype, term, expected, absent", [
    ("m", "елка", ["Ёлка", "Елка"], ["Ель"]),
    ("m", "ЁЛКА", ["Ёлка", "Елка"], ["Ель"]),
    ("m", "лк", ["Ёлка", "Елка"], ["Ель"]),
    ("b", "ёл", ["Ёлка", "Елка"], ["Другая"]),
    ("b", "Е", ["Ёлка", "Елка", "Ель"], ["Другая"]),
    ("e", "ёлка", ["Ёлка", "Елка"], ["Ель"]),
    ("e", "Елка", ["Ёлка", "Елка"], ["Ель"]),
])
def test_book_search(client, yo_catalog, stype, term, expected, absent):
    for url, params in both(stype, term):
        text = body(client.get(url, params))
        for title in expected:
            assert title in text, (url, title)
        for title in absent:
            assert title not in text, (url, title)


@pytest.mark.parametrize("stype, term", [("m", "королев"), ("b", "КОРОЛЁВ"),
                                         ("e", "королев сергей"), ("m", "оролё")])
def test_author_search(client, yo_catalog, stype, term):
    for url, params in both(stype, term, "authors"):
        assert "Королёв Сергей" in body(client.get(url, params)), url


@pytest.mark.parametrize("stype, term", [("m", "ежик"), ("b", "ЕЖ"), ("b", "ёж"),
                                         ("e", "ежик в тумане")])
def test_series_search(client, yo_catalog, stype, term):
    for url, params in both(stype, term, "series"):
        assert "Ёжик в тумане" in body(client.get(url, params)), url


def test_doubles_match_normalized_title(client, yo_catalog):
    """Mode d: same normalized title + shared author, identical in OPDS and web."""
    cat = Catalog.objects.get()
    original = yo_catalog["yolka"]
    add_book(cat, "елка", "Королёв Сергей", name="double.fb2")  # differs in case and е/ё
    for url, params in both("d", original.id):
        text = body(client.get(url, params))
        assert "елка" in text, url             # the double
        assert "Иванов" not in text, url       # same title, other author
        assert "Ель" not in text, url
