"""catalog-browsing: Correct pagination (OPDS and web)."""
import re

import pytest
from constance import config

from opds_catalog.models import Catalog
from opds_catalog.pagination import PageWindow

from .catalog_factory import make_books, make_catalog


@pytest.fixture
def opds_open(db):
    config.SOPDS_AUTH = False
    config.SOPDS_DOUBLES_HIDE = False
    config.SOPDS_MAXITEMS = 60
    yield
    config.SOPDS_AUTH = True
    config.SOPDS_DOUBLES_HIDE = True


# --- unit -------------------------------------------------------------------

@pytest.mark.parametrize("total,per_page,pages", [(0, 60, 1), (1, 60, 1), (60, 60, 1), (61, 60, 2),
                                                  (120, 60, 2), (121, 60, 3)])
def test_num_pages(total, per_page, pages):
    assert PageWindow(total, 1, per_page).num_pages == pages


def test_exact_multiple_has_two_full_pages():
    p1, p2 = PageWindow(120, 1, 60), PageWindow(120, 2, 60)
    assert (p1.start, p1.stop, p1.has_next) == (0, 60, True)
    assert (p2.start, p2.stop, p2.has_next) == (60, 120, False)


def test_out_of_range_page_clamps_to_last():
    p = PageWindow(70, 5, 60)
    assert (p.number, p.start, p.stop) == (2, 60, 70)


def test_split_mixed_lists_without_repeats():
    seen = []
    first, second = 30, 100
    for n in range(1, PageWindow(first + second, 1, 60).num_pages + 1):
        p = PageWindow(first + second, n, 60)
        (a0, a1), (b0, b1) = p.split(first)
        page = ["c%d" % i for i in range(a0, a1)] + ["b%d" % i for i in range(b0, b1)]
        assert len(page) <= 60
        seen += page
    assert seen == ["c%d" % i for i in range(first)] + ["b%d" % i for i in range(second)]


def test_page_range_window():
    assert PageWindow(1000, 1, 60, 3).page_range == [1, 2, 3, 4, 5, 6, 7]
    assert PageWindow(1000, 10, 60, 3).page_range == [7, 8, 9, 10, 11, 12, 13]
    assert PageWindow(1000, 17, 60, 3).page_range == [11, 12, 13, 14, 15, 16, 17]
    assert PageWindow(100, 1, 60, 3).page_range == [1, 2]


# --- OPDS / web -------------------------------------------------------------

def _opds_titles(body):
    return re.findall(r"<title>(Book \d{4}|Sub \d{3})</title>", body)


def test_opds_120_books_two_full_pages(client, opds_open):
    cat, _ = make_books(120)
    p1 = client.get("/opds/catalogs/%d/" % cat.id).content.decode()
    p2 = client.get("/opds/catalogs/%d/2/" % cat.id).content.decode()
    assert len(_opds_titles(p1)) == 60 and len(_opds_titles(p2)) == 60
    assert 'rel="next"' in p1 and 'rel="next"' not in p2
    assert sorted(_opds_titles(p1) + _opds_titles(p2)) == ["Book %04d" % i for i in range(120)]


def test_opds_search_120_books_two_pages(client, opds_open):
    make_books(120)
    p2 = client.get("/opds/search/books/m/Book/2/").content.decode()
    assert len(_opds_titles(p2)) == 60
    assert 'rel="next"' not in p2


def test_opds_mixed_catalogs_and_books_no_repeats(client, opds_open):
    cat = make_catalog("mixed")
    for i in range(30):
        make_catalog("Sub %03d" % i, parent=cat)
    make_books(100, catalog=cat)
    seen = []
    for page in (1, 2, 3):
        body = client.get("/opds/catalogs/%d/%d/" % (cat.id, page)).content.decode()
        titles = _opds_titles(body)
        assert len(titles) <= 60
        seen += titles
    assert sorted(seen) == sorted(["Sub %03d" % i for i in range(30)] + ["Book %04d" % i for i in range(100)])


def test_web_120_books_two_pages(client, opds_open):
    make_books(120)
    r = client.get("/web/search/books/", {"searchtype": "m", "searchterms": "Book", "page": 2})
    assert r.context["paginator"]["num_pages"] == 2
    assert r.context["paginator"]["has_next"] is False
    assert len(r.context["books"]) == 60


def test_web_mixed_catalogs_and_books_no_repeats(client, opds_open):
    cat = make_catalog("mixed")
    for i in range(30):
        make_catalog("Sub %03d" % i, parent=cat)
    make_books(100, catalog=cat)
    seen = []
    for page in (1, 2, 3):
        r = client.get("/web/catalog/", {"cat": cat.id, "page": page})
        assert r.context["paginator"]["num_pages"] == 3
        assert len(r.context["items"]) <= 60
        seen += [i["title"] for i in r.context["items"]]
    assert len(seen) == 130 and len(set(seen)) == 130
    assert Catalog.objects.filter(parent=cat).count() == 30
