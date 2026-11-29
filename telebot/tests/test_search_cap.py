"""uz1.2: SQL-side id merge, hard result cap + truncated flag, capped cache, executor split, helper reuse."""
import pickle
import threading

import pytest
from constance import config
from django.core.cache import cache
from django.db import connection
from django.test.utils import CaptureQueriesContext

from opds_catalog import annotations
from telebot import handlers, rendering, services
from telebot.rendering import FileRef
from telebot.tests.fakes import FakeBot, callback_update, make_context, message_update


@pytest.fixture(params=[False, True], ids=["plain", "grouped"])
def hide(request, db):
    config.SOPDS_DOUBLES_HIDE = request.param
    yield request.param
    config.SOPDS_DOUBLES_HIDE = True


@pytest.fixture
def cap(monkeypatch):
    monkeypatch.setattr(services, "MAX_RESULTS", 5)


def test_over_cap_is_truncated(make_book, hide, cap):
    for i in range(8):
        make_book("Том %02d" % i, authors=("Автор %d" % i,))
    page = services.search_page("том", 1, per_page=3)
    assert page.truncated is True
    assert page.count == services.MAX_RESULTS == 5
    assert page.num_pages == 2


def test_exactly_cap_is_not_truncated(make_book, hide, cap):
    for i in range(5):
        make_book("Том %02d" % i, authors=("Автор %d" % i,))
    page = services.search_page("том", 1, per_page=10)
    assert page.truncated is False and page.count == 5


def test_cache_holds_only_capped_rows(make_book, hide, cap):
    for i in range(9):
        make_book("Том %02d" % i, authors=("Автор %d" % i,))
    services.search_page("том", 1, per_page=10)
    cached = [v for k, v in cache._cache.items() if "telebot:search:" in k]  # locmem stores pickles
    assert len(cached) == 1
    rows, truncated, _grouped = pickle.loads(cached[0])
    assert len(rows) == 5 and truncated is True
    again = services.search_page("том", 1, per_page=10)  # served from cache, same answer
    assert again.truncated is True and again.count == 5


def test_query_merges_ids_in_sql(make_book, hide):
    make_book("Пушкин", authors=("Другой",))
    make_book("Сказки", authors=("Пушкин Александр",))
    with CaptureQueriesContext(connection) as ctx:
        list(services._rows("пушкин"))
    sql = ctx.captured_queries[-1]["sql"]
    assert "UNION" in sql.upper(), sql
    assert sql.upper().count("SELECT") >= 3  # outer + one subselect per trigram lookup
    assert sum("opds_catalog_book" in q["sql"] for q in ctx.captured_queries) == 1  # ids never go via Python


def test_search_sql_size_does_not_grow_with_matches(make_book, hide):
    for i in range(60):
        make_book("Том %03d" % i)
    with CaptureQueriesContext(connection) as ctx:
        services.search_page("том", 1, per_page=10)
    assert max(len(q["sql"]) for q in ctx.captured_queries) < 4000  # a 60-id list alone would exceed it


def test_rows_limit_in_sql(make_book, hide, cap):
    for i in range(8):
        make_book("Том %02d" % i)
    with CaptureQueriesContext(connection) as ctx:
        services.search_page("том", 1, per_page=10)
    assert any("LIMIT 6" in q["sql"] for q in ctx.captured_queries)  # MAX_RESULTS + 1 detects truncation


def test_truncated_notice_rendered_ru_and_en():
    from django.utils import translation

    items = [services.BookItem(1, "T", "A")]
    page = services.SearchPage(query="q", number=1, num_pages=1, count=1000, items=items, truncated=True)
    with translation.override("en"):
        text, _ = rendering.render_page(page)
    assert "first 1000" in text and "refine" in text
    with translation.override("ru"):
        text, _ = rendering.render_page(page)
    assert "первые 1000" in text and "уточните" in text
    plain = services.SearchPage(query="q", number=1, num_pages=1, count=1, items=items)
    with translation.override("en"):
        assert "refine" not in rendering.render_page(plain)[0]


# --- executor split -------------------------------------------------------------------------------

@pytest.mark.asyncio
@pytest.mark.django_db(transaction=True)
async def test_conversion_runs_on_dedicated_pool_search_does_not(monkeypatch, amake):
    seen = {}
    real_search = services.search_page

    def spy_search(*a):
        seen["search"] = threading.current_thread().name
        return real_search(*a)

    def spy_prepare(*a):
        seen["prepare"] = threading.current_thread().name
        raise services.VariantUnavailable("x")

    monkeypatch.setattr(services, "search_page", spy_search)
    monkeypatch.setattr(services, "prepare_file", spy_prepare)
    await amake("Том")
    bot = FakeBot()
    await handlers.search(message_update(bot, "том"), make_context(bot))
    await handlers.deliver(callback_update(bot, FileRef(1, "epub")), make_context(bot))
    assert seen["prepare"].startswith("telebot-files")
    assert not seen["search"].startswith("telebot-files")


def test_heavy_pool_has_two_workers():
    assert handlers.HEAVY_EXECUTOR._max_workers == 2


@pytest.mark.asyncio
async def test_heavy_call_closes_old_connections(monkeypatch):
    calls = []
    monkeypatch.setattr(handlers, "close_old_connections", lambda: calls.append(1))
    assert await handlers.run_heavy(lambda x: x + 1, 1) == 2
    assert len(calls) == 2  # before and after, like run_sync


# --- annotation helper reuse -------------------------------------------------------------------------

def test_telebot_has_no_private_annotation_copies():
    assert not hasattr(services, "_clean_annotation")
    assert not hasattr(services, "INPX_PLACEHOLDER")
    assert not hasattr(services, "ANNOTATION_STRIP")


def test_clean_annotation_tolerates_bad_bytes():
    assert annotations.clean_annotation(b"\xff\xfe hello \n").endswith("hello")


def test_inpx_annotation_uses_shared_extractor(make_book, monkeypatch):
    from opds_catalog import opdsdb

    calls = []
    monkeypatch.setattr(annotations, "extract_annotation", lambda book: calls.append(book.id) or "Shared")
    book = make_book("X", annotation=annotations.ANNOTATION_NOT_YET, cat_type=opdsdb.CAT_INP)
    assert services.book_card(book.id).annotation == "Shared"
    assert calls == [book.id]


# --- fast path for broad queries ---------------------------------------------------------------------

@pytest.fixture
def fast(monkeypatch, db):
    config.SOPDS_DOUBLES_HIDE = True
    monkeypatch.setattr(services, "MAX_RESULTS", 3)
    monkeypatch.setattr(services, "GROUP_THRESHOLD", 4)
    yield
    config.SOPDS_DOUBLES_HIDE = True


def test_broad_query_skips_grouping(make_book, fast):
    for i in range(8):
        make_book("Том %02d" % i)
    with CaptureQueriesContext(connection) as ctx:
        page = services.search_page("том", 1, per_page=10)
    sql = " ".join(q["sql"] for q in ctx.captured_queries).upper()
    assert "GROUP BY" not in sql and "STRING_AGG" not in sql
    assert page.truncated is True and page.grouped is False
    assert page.count == 3
    assert [i.title for i in page.items] == sorted(i.title for i in page.items)  # ordered by title
    assert all(i.doubles == 1 for i in page.items)


def test_fast_path_probe_is_limited_union_all(make_book, fast):
    for i in range(8):
        make_book("Том %02d" % i)
    with CaptureQueriesContext(connection) as ctx:
        services.search_page("том", 1, per_page=10)
    probe = [q["sql"] for q in ctx.captured_queries if "UNION" in q["sql"]]
    assert len(probe) == 1 and "UNION ALL" in probe[0] and "LIMIT 5" in probe[0]


def test_narrow_query_still_grouped(make_book, fast):
    make_book("Том 1", authors=("Толстой",))
    make_book("Том 1", authors=("Толстой",), filename="b.fb2")
    page = services.search_page("том", 1, per_page=10)
    assert page.grouped is True and page.truncated is False
    assert page.count == 1 and page.items[0].doubles == 2


def test_fast_path_cached(make_book, fast):
    for i in range(8):
        make_book("Том %02d" % i)
    services.search_page("том", 1, per_page=10)
    with CaptureQueriesContext(connection) as ctx:
        again = services.search_page("том", 1, per_page=10)
    assert again.grouped is False and not any("UNION" in q["sql"] for q in ctx.captured_queries)


def test_ungrouped_notice_ru_en():
    from django.utils import translation

    items = [services.BookItem(1, "T", "A")]
    page = services.SearchPage(query="q", number=1, num_pages=1, count=1000, items=items,
                               truncated=True, grouped=False)
    with translation.override("en"):
        text, _ = rendering.render_page(page)
    assert "without merging doubles" in text and "refine" in text
    with translation.override("ru"):
        text, _ = rendering.render_page(page)
    assert "без объединения дублей" in text and "слишком много совпадений" in text.lower()
