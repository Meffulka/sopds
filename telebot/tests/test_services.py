"""2.1/2.2: bot search and book card services (sync, real DB)."""
import pytest
from constance import config
from django.conf import settings as django_settings

from opds_catalog import opdsdb
from telebot import services
from telebot.tests.conftest import fb2_bytes
from tests.conftest import make_inpx_library


@pytest.fixture(autouse=True)
def _doubles_shown(db):
    config.SOPDS_DOUBLES_HIDE = False
    yield
    config.SOPDS_DOUBLES_HIDE = True


def ids(page):
    return [item.id for item in page.items]


def test_yo_insensitive_title_search(make_book):
    book = make_book("Ёлка")
    page = services.search_page("елка", 1, per_page=10)
    assert page.count == 1
    assert ids(page) == [book.id]
    assert page.items[0].title == "Ёлка"


def test_title_or_author_without_duplicate_rows(make_book):
    by_title = make_book("Пушкинские места", authors=("Иванов", "Петров"))
    by_author = make_book("Сказки", authors=("Пушкин Александр",))
    both = make_book("Пушкин и Пушкин", authors=("Пушкин Александр", "Пушкина Анна"))
    make_book("Другое", authors=("Сидоров",))
    page = services.search_page("пушкин", 1, per_page=10)
    assert sorted(ids(page)) == sorted([by_title.id, by_author.id, both.id])
    assert page.count == 3


def test_page_authors_aggregated(make_book):
    make_book("Книга", authors=("Петров", "Иванов"))
    (item,) = services.search_page("книга", 1, per_page=10).items
    assert item.authors == "Иванов, Петров"


@pytest.mark.parametrize("total,pages,sizes", [(25, 3, [10, 10, 5]), (20, 2, [10, 10])])
def test_pagination_is_disjoint_and_complete(make_book, total, pages, sizes):
    books = [make_book("Том %02d" % i, docdate="2000") for i in range(total)]
    seen = []
    for n in range(1, pages + 1):
        page = services.search_page("том", n, per_page=10)
        assert page.num_pages == pages
        assert page.number == n
        assert len(page.items) == sizes[n - 1]
        seen += ids(page)
    assert len(seen) == len(set(seen)) == total
    assert sorted(seen) == sorted(b.id for b in books)


def test_page_out_of_range_is_clamped_not_empty(make_book):
    for i in range(12):
        make_book("Том %02d" % i)
    page = services.search_page("том", 99, per_page=10)
    assert page.number == 2 and len(page.items) == 2
    assert services.search_page("том", 0, per_page=10).number == 1


def test_nothing_found(make_book):
    make_book("Ёлка")
    page = services.search_page("неттакого", 1, per_page=10)
    assert page.count == 0 and page.items == []


def test_doubles_grouped_by_title_and_authors(make_book):
    config.SOPDS_DOUBLES_HIDE = True
    a1 = make_book("Война и мир", authors=("Толстой",), docdate="2001")
    a2 = make_book("Война и мир", authors=("Толстой",), docdate="2005", filename="other.fb2")
    other = make_book("Война и мир", authors=("Другой",))
    page = services.search_page("война", 1, per_page=10)
    assert page.count == 2
    by_id = dict((i.id, i) for i in page.items)
    assert other.id in by_id and by_id[other.id].doubles == 1
    grouped = [i for i in page.items if i.id != other.id][0]
    assert grouped.id in (a1.id, a2.id)
    assert grouped.doubles == 2


def test_book_card_unknown_id(db):
    assert services.book_card(999999999) is None


def test_book_card_fields_and_variants(make_book):
    django_settings.SOPDS_FB2TOEPUB = "/bin/epub"
    django_settings.SOPDS_FB2TOMOBI = "/bin/mobi"
    try:
        book = make_book("Ёлка", authors=("Б", "А"), annotation="Про <ёлку> & зиму")
        card = services.book_card(book.id)
        assert card.title == "Ёлка"
        assert card.authors == "А, Б"
        assert card.annotation == "Про <ёлку> & зиму"
        assert card.variants == ["orig", "zip", "epub", "mobi"]
    finally:
        django_settings.SOPDS_FB2TOEPUB = django_settings.SOPDS_FB2TOMOBI = ""
    assert services.book_card(book.id).variants == ["orig", "zip"]


@pytest.mark.parametrize("fmt", ["epub", "mobi"])
def test_book_card_no_zip_for_epub_mobi(make_book, fmt):
    django_settings.SOPDS_FB2TOEPUB = "/bin/epub"
    try:
        book = make_book("Книга", fmt=fmt)
        assert services.book_card(book.id).variants == ["orig"]
    finally:
        django_settings.SOPDS_FB2TOEPUB = ""


def test_inpx_book_card_reads_real_annotation(make_book, tmp_path):
    make_inpx_library(str(tmp_path), fb2_bytes("Настоящая аннотация"))
    config.SOPDS_ROOT_LIB = str(tmp_path)
    book = make_book("Война и мир", annotation="NotYet", filename="1001.fb2",
                     path="lib.inpx/lib.inp/lib.zip", cat_type=opdsdb.CAT_INP)
    card = services.book_card(book.id)
    assert "Настоящая аннотация" in card.annotation
    book.refresh_from_db()
    assert "Настоящая аннотация" in book.annotation  # stored, next card does not read the file


def test_inpx_placeholder_hidden_when_file_missing(make_book, tmp_path):
    config.SOPDS_ROOT_LIB = str(tmp_path)
    book = make_book("Война и мир", annotation="NotYet", filename="1001.fb2",
                     path="lib.inpx/lib.inp/lib.zip", cat_type=opdsdb.CAT_INP)
    assert services.book_card(book.id).annotation == ""
