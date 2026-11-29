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
    django_settings.SOPDS_FB2_CONVERTER = "/bin/fbc"
    try:
        book = make_book("Ёлка", authors=("Б", "А"), annotation="Про <ёлку> & зиму")
        card = services.book_card(book.id)
        assert card.title == "Ёлка"
        assert card.authors == "А, Б"
        assert card.annotation == "Про <ёлку> & зиму"
        assert card.variants == ["orig", "zip", "epub", "kepub", "azw3"]
    finally:
        django_settings.SOPDS_FB2_CONVERTER = ""
    assert services.book_card(book.id).variants == ["orig", "zip"]


@pytest.mark.parametrize("fmt", ["epub", "mobi"])
def test_book_card_no_zip_for_epub_mobi(make_book, fmt):
    django_settings.SOPDS_FB2_CONVERTER = "/bin/fbc"
    try:
        book = make_book("Книга", fmt=fmt)
        assert services.book_card(book.id).variants == ["orig"]
    finally:
        django_settings.SOPDS_FB2_CONVERTER = ""


def test_normalize_variant():
    assert services.normalize_variant("mobi") == "azw3"
    assert services.normalize_variant("epub") == "epub"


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


def test_doubles_merge_duplicate_author_rows_and_name_variants(make_book):
    """Prod data has the same author stored as several rows ("Name" / "Name ") and with/without
    patronymic; the old bot grouped such books, the new one must too."""
    from opds_catalog.models import Author, bauthor

    config.SOPDS_DOUBLES_HIDE = True
    a1 = make_book("Грехи империи", authors=("Макклеллан Брайан",))
    a2 = make_book("Грехи империи", authors=(), filename="b.fb2")
    dup = Author.objects.create(full_name="Макклеллан Брайан ", search_full_name="МАККЛЕЛЛАН БРАЙАН ")
    bauthor.objects.create(book=a2, author=dup)
    p1 = make_book("Девид Макклелланд", authors=("Красова Ольга", "Петрова Юлия Игоревна"))
    p2 = make_book("Девид Макклелланд", authors=("Петрова Юлия", "Красова Ольга"), filename="c.fb2")
    other = make_book("Грехи империи", authors=("Другой Автор",), filename="d.fb2")

    page = services.search_page("макклелл", 1, per_page=10)
    by_title = {}
    for item in page.items:
        by_title.setdefault(item.title, []).append(item)
    assert [i.doubles for i in by_title["Девид Макклелланд"]] == [2]
    assert by_title["Девид Макклелланд"][0].id in (p1.id, p2.id)
    sins = services.search_page("грехи", 1, per_page=10)
    assert sorted(i.doubles for i in sins.items) == [1, 2]
    merged = [i for i in sins.items if i.doubles == 2][0]
    assert merged.id in (a1.id, a2.id)
    assert other.id in [i.id for i in sins.items]


def _search_queries(captured):
    return [q["sql"] for q in captured if "GROUP BY" in q["sql"] or "LIKE" in q["sql"]]


def test_search_rows_cached_between_pages(make_book):
    """Paging through one query must not re-run the grouped search (only the page's authors)."""
    from django.db import connection
    from django.test.utils import CaptureQueriesContext

    config.SOPDS_DOUBLES_HIDE = True
    for i in range(25):
        make_book("Кэш %02d" % i, authors=("Автор %02d" % i,), filename="k%02d.fb2" % i)
    first = services.search_page("кэш", 1, per_page=10)
    with CaptureQueriesContext(connection) as q:  # only constance + page authors, no search
        second = services.search_page("кэш", 2, per_page=10)
    assert _search_queries(q.captured_queries) == []
    assert first.count == second.count == 25 and second.num_pages == 3
    assert not set(i.id for i in first.items) & set(i.id for i in second.items)
    # "Ё" and case map to the same normalized key
    with CaptureQueriesContext(connection) as q:
        services.search_page("КЭШ", 3, per_page=10)
    assert _search_queries(q.captured_queries) == []


def test_search_cache_key_includes_doubles_mode(make_book):
    make_book("Дубль", authors=("Автор",))
    make_book("Дубль", authors=("Автор",), filename="d2.fb2")
    config.SOPDS_DOUBLES_HIDE = True
    assert services.search_page("дубль", 1, per_page=10).count == 1
    config.SOPDS_DOUBLES_HIDE = False
    assert services.search_page("дубль", 1, per_page=10).count == 2
