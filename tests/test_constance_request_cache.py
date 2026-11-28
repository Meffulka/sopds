"""5.1: constance values are memoised per request (one query), never across requests."""
import pytest
from constance import config
from django.db import connection
from django.test.utils import CaptureQueriesContext

from sopds.constance_cache import request_scope


def _constance_queries(ctx):
    return [q for q in ctx.captured_queries if "constance_constance" in q["sql"]]


@pytest.fixture
def filled(db):
    config.SOPDS_MAXITEMS = 60
    config.SOPDS_AUTH = False
    config.SOPDS_DOUBLES_HIDE = True


def test_many_reads_in_scope_cost_one_query(filled):
    with request_scope(), CaptureQueriesContext(connection) as ctx:
        for _ in range(10):
            assert config.SOPDS_MAXITEMS == 60
            assert config.SOPDS_AUTH is False
            assert config.SOPDS_DOUBLES_HIDE is True
    assert len(_constance_queries(ctx)) == 1


def test_write_in_scope_is_visible(filled):
    with request_scope():
        assert config.SOPDS_MAXITEMS == 60
        config.SOPDS_MAXITEMS = 10
        assert config.SOPDS_MAXITEMS == 10


def test_no_memoisation_outside_request(filled):
    with CaptureQueriesContext(connection) as ctx:
        config.SOPDS_MAXITEMS
        config.SOPDS_MAXITEMS
    assert len(_constance_queries(ctx)) == 2


def test_change_visible_on_next_request(client, filled):
    with request_scope():
        assert config.SOPDS_MAXITEMS == 60
    config.SOPDS_MAXITEMS = 5
    with request_scope():
        assert config.SOPDS_MAXITEMS == 5


def test_page_reads_constance_once(client, filled):
    with CaptureQueriesContext(connection) as ctx:
        assert client.get("/web/search/series/", {"searchtype": "m", "searchterms": "x"}).status_code == 200
    assert len(_constance_queries(ctx)) == 1
