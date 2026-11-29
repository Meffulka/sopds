"""catalog-browsing: Bounded queries per page / no side effects on read."""
import pytest
from constance import config
from django.contrib.auth.models import User
from django.db import connection
from django.test import RequestFactory
from django.test.utils import CaptureQueriesContext

from opds_catalog.models import Book, Counter, bookshelf
from sopds.constance_cache import request_scope
from sopds_web_backend.views import sopds_processor

from .catalog_factory import make_books

BOOK_PAGE_BUDGET = 15
CONTEXT_BUDGET = 6  # +1: catalog_version() on a cold cache (memoized 30 s)


@pytest.fixture
def library(db):
    config.SOPDS_AUTH = False
    config.SOPDS_DOUBLES_HIDE = True
    config.SOPDS_MAXITEMS = 60
    cat, books = make_books(130, doubles_every=9)
    Counter.objects.update_known_counters()
    yield cat, books
    config.SOPDS_AUTH = True


def _assert_budget(client, url, budget, params=None):
    with CaptureQueriesContext(connection) as ctx:
        response = client.get(url, params or {})
    assert response.status_code == 200
    n = len(ctx.captured_queries)
    assert n <= budget, "%s: %d queries (budget %d)" % (url, n, budget)
    writes = [q["sql"] for q in ctx.captured_queries
              if q["sql"].lstrip().upper().startswith(("INSERT", "UPDATE", "DELETE"))]
    assert not writes, writes
    return n


def test_opds_catalog_page(client, library):
    cat, _ = library
    _assert_budget(client, "/opds/catalogs/%d/" % cat.id, BOOK_PAGE_BUDGET)


@pytest.mark.parametrize("page", [1, 2])
def test_opds_search_books_page(client, library, page):
    _assert_budget(client, "/opds/search/books/m/Book/%d/" % page, BOOK_PAGE_BUDGET)


def test_opds_search_books_doubles_shown(client, library):
    config.SOPDS_DOUBLES_HIDE = False
    _assert_budget(client, "/opds/search/books/m/Book/", BOOK_PAGE_BUDGET)


def test_opds_authors_page(client, library):
    _assert_budget(client, "/opds/search/authors/m/Author/", BOOK_PAGE_BUDGET)


def test_opds_series_page(client, library):
    _assert_budget(client, "/opds/search/series/m/Saga/", BOOK_PAGE_BUDGET)


@pytest.mark.parametrize("page", [1, 2])
def test_web_search_books_page(client, library, page):
    _assert_budget(client, "/web/search/books/", BOOK_PAGE_BUDGET + CONTEXT_BUDGET,
                   {"searchtype": "m", "searchterms": "Book", "page": page})


def test_web_catalog_page(client, library):
    cat, _ = library
    _assert_budget(client, "/web/catalog/", BOOK_PAGE_BUDGET + CONTEXT_BUDGET, {"cat": cat.id})


def test_web_authors_page(client, library):
    _assert_budget(client, "/web/search/authors/", BOOK_PAGE_BUDGET + CONTEXT_BUDGET,
                   {"searchtype": "m", "searchterms": "Author"})


def test_web_series_page(client, library):
    _assert_budget(client, "/web/search/series/", BOOK_PAGE_BUDGET + CONTEXT_BUDGET,
                   {"searchtype": "m", "searchterms": "Saga"})


def test_context_processor_with_full_bookshelf(library):
    _, books = library
    config.SOPDS_AUTH = True
    user = User.objects.create_user("reader", password="x")
    for b in books[:20]:
        bookshelf.objects.create(user=user, book=b)
    request = RequestFactory().get("/web/")
    request.user = user
    Book.objects.update(annotation="NotYet")  # must not trigger archive reads / writes
    with request_scope(), CaptureQueriesContext(connection) as ctx:  # as under the middleware
        args = sopds_processor(request)
    sqls = [q["sql"] for q in ctx.captured_queries]
    assert len(sqls) <= CONTEXT_BUDGET, sqls
    assert not [s for s in sqls if s.lstrip().upper().startswith(("INSERT", "UPDATE", "DELETE"))]
    assert len(args["bookshelf"]) == 8
    assert args["bookshelf"][0]["title"]
    assert args["random_book"] is not None
    assert args["random_book"].annotation == ""


def test_random_book_covers_sparse_ids(library):
    Book.objects.filter(id__lt=Book.objects.order_by("-id")[0].id).delete()
    Counter.objects.update_known_counters()
    request = RequestFactory().get("/web/")
    request.user = User(username="anon")
    config.SOPDS_AUTH = False
    for _ in range(5):
        assert sopds_processor(request)["random_book"] is not None
