"""Data migration 0002, renormalize command, trigram indexes (task 4)."""
from io import StringIO

import pytest
from django.core.management import call_command
from django.db import connection
from django.db.migrations.executor import MigrationExecutor

from opds_catalog.models import Author, Book, Catalog, Series

APP = "opds_catalog"


def migrate_to(target):
    executor = MigrationExecutor(connection)
    executor.loader.build_graph()
    executor.migrate([(APP, target)])
    executor.loader.build_graph()
    return executor.loader.project_state([(APP, target)]).apps


@pytest.mark.django_db(transaction=True)
def test_pre_existing_yo_rows_found_after_migration(client, no_auth):
    old = migrate_to("0001_initial")
    try:
        cat = old.get_model(APP, "Catalog").objects.create(cat_name="p", path="p")
        OldBook = old.get_model(APP, "Book")
        legacy = [("Ёлка", "ЁЛКА"), ("Ежик", "ЁЖИК"), ("Ель", "ЕЛЬ")]
        for i, (title, search) in enumerate(legacy):
            OldBook.objects.create(filename="%d.fb2" % i, path="p", catalog=cat, format="fb2",
                                   docdate="", lang="ru", title=title, search_title=search,
                                   annotation="", lang_code=1, avail=2)  # as scanned
        old.get_model(APP, "Author").objects.create(full_name="Королёв Сергей", search_full_name="КОРОЛЁВ СЕРГЕЙ")
        old.get_model(APP, "Series").objects.create(ser="Ёжик в тумане", search_ser="ЁЖИК В ТУМАНЕ")
    finally:
        migrate_to("0003_search_trgm_indexes")

    assert sorted(Book.objects.values_list("search_title", flat=True)) == ["ЕЖИК", "ЕЛКА", "ЕЛЬ"]
    assert Author.objects.get().search_full_name == "КОРОЛЕВ СЕРГЕЙ"
    assert Series.objects.get().search_ser == "ЕЖИК В ТУМАНЕ"
    assert "Ёлка" in client.get("/opds/search/books/m/елка/").content.decode()
    assert "Ёлка" in client.get("/web/search/books/", dict(searchtype="m", searchterms="елка")).content.decode()


@pytest.mark.django_db(transaction=True)
def test_migration_reverse_is_noop():
    migrate_to("0001_initial")
    migrate_to("0003_search_trgm_indexes")


@pytest.mark.django_db
def test_renormalize_command_recomputes_all_columns():
    cat = Catalog.objects.create(cat_name="p", path="p")
    for i in range(7):
        Book.objects.create(filename="%d" % i, path="p", catalog=cat, format="fb2", docdate="", lang="ru",
                            title="ёлка %d" % i, search_title="stale", annotation="")
    Author.objects.create(full_name="Королёв", search_full_name="Королёв")
    Series.objects.create(ser="ёжик", search_ser="")
    out = StringIO()
    call_command("sopds_util", "renormalize", "--batch-size", "3", stdout=out)
    assert set(Book.objects.values_list("search_title", flat=True)) == set("ЕЛКА %d" % i for i in range(7))
    assert Author.objects.get().search_full_name == "КОРОЛЕВ"
    assert Series.objects.get().search_ser == "ЕЖИК"
    assert "Book: updated 7" in out.getvalue()
    out = StringIO()
    call_command("sopds_util", "renormalize", stdout=out)  # idempotent
    assert out.getvalue().count("updated 0") == 3


@pytest.mark.django_db
@pytest.mark.parametrize("table, column, index", [
    ("opds_catalog_book", "search_title", "book_search_title_trgm"),
    ("opds_catalog_author", "search_full_name", "author_search_name_trgm"),
    ("opds_catalog_series", "search_ser", "series_search_ser_trgm"),
])
def test_contains_uses_trigram_index(table, column, index):
    model = dict(opds_catalog_book=Book, opds_catalog_author=Author, opds_catalog_series=Series)[table]
    qs = model.objects.filter(**dict([(column + "__contains", "ЛКА")]))
    with connection.cursor() as cur:
        cur.execute("SET LOCAL enable_seqscan = off")
        sql, params = qs.query.sql_with_params()
        cur.execute("EXPLAIN " + sql, params)
        plan = "\n".join(r[0] for r in cur.fetchall())
    assert index in plan, plan


def test_no_missing_migrations(db):
    out = StringIO()
    call_command("makemigrations", APP, "--check", "--dry-run", stdout=out)
