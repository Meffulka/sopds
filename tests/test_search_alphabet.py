"""Alphabet navigation: Ё merged into Е, input treated as data (task 3)."""
import pytest

from opds_catalog.models import Author, Book, Catalog, Series
from opds_catalog.search import alphabet

from . import test_search_yo
from .test_search_yo import add_book

yo_catalog = test_search_yo.yo_catalog  # shared fixture

INJECTION = "' OR 1=1 --"


def entries(model, field, chars="", lang_code=0):
    return [(i.id, i.cnt) for i in alphabet(model, field, chars, lang_code)]


def test_yo_bucket_merged_into_ye(yo_catalog):
    assert entries(Book, "search_title", "", 1) == [("Д", 1), ("Е", 3)]
    assert entries(Author, "search_full_name", "", 1) == [("И", 1), ("К", 1), ("П", 1), ("С", 1)]
    assert entries(Series, "search_ser", "", 1) == [("Е", 1)]
    assert entries(Book, "search_title", "ё", 0) == [("ЕЛ", 3)]


def test_wildcards_are_literal(yo_catalog):
    cat = Catalog.objects.get()
    add_book(cat, "%Процент", "Автор А")
    add_book(cat, "_Подчерк", "Автор Б")
    assert entries(Book, "search_title", "%") == [("%П", 1)]
    assert entries(Book, "search_title", "_") == [("_П", 1)]


def test_injection_is_literal(yo_catalog):
    assert entries(Book, "search_title", INJECTION) == []


@pytest.mark.parametrize("kind", ["books", "authors", "series"])
def test_opds_alphabet(client, yo_catalog, kind):
    assert client.get("/opds/%s/1/" % kind).status_code == 200
    assert client.get("/opds/%s/0/%s/" % (kind, INJECTION)).status_code == 200
    assert client.get("/opds/%s/0/%%25/" % kind).status_code == 200
    assert client.get("/opds/%s/7/" % kind).status_code == 404


def test_opds_books_alphabet_has_no_yo_entry(client, yo_catalog):
    text = client.get("/opds/books/1/").content.decode()
    assert "<title>Е</title>" in text
    assert "<title>Ё</title>" not in text


@pytest.mark.parametrize("kind", ["book", "author", "series"])
def test_web_alphabet(client, yo_catalog, kind):
    url = "/web/%s/" % kind
    assert client.get(url, dict(lang="1")).status_code == 200
    assert client.get(url, dict(lang="0", chars=INJECTION)).status_code == 200
    assert client.get(url, dict(lang="0", chars="%")).status_code == 200
    assert client.get(url, dict(lang="7")).status_code == 404
    assert client.get(url, dict(lang="xx")).status_code == 404


def test_web_alphabet_normalizes_lowercase_input(client, yo_catalog):
    text = client.get("/web/book/", dict(lang="0", chars="ё")).content.decode()
    assert '<span class="name">ЕЛ</span>' in text
