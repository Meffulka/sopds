"""Trigram GIN indexes for substring ('contains') search on the search columns.

``CREATE EXTENSION IF NOT EXISTS pg_trgm`` (trusted extension: the DB owner is
enough; on CNPG it is also declared on the Database). Reverse keeps the
extension, since it may be managed outside Django. Indexes are built
CONCURRENTLY, hence ``atomic = False``.
"""
from django.contrib.postgres.indexes import GinIndex
from django.contrib.postgres.operations import AddIndexConcurrently
from django.db import migrations


class Migration(migrations.Migration):
    atomic = False

    dependencies = [
        ("opds_catalog", "0002_normalize_search_yo"),
    ]

    operations = [
        migrations.RunSQL("CREATE EXTENSION IF NOT EXISTS pg_trgm", migrations.RunSQL.noop),
        AddIndexConcurrently(
            model_name="book",
            index=GinIndex(fields=["search_title"], name="book_search_title_trgm", opclasses=["gin_trgm_ops"]),
        ),
        AddIndexConcurrently(
            model_name="author",
            index=GinIndex(fields=["search_full_name"], name="author_search_name_trgm", opclasses=["gin_trgm_ops"]),
        ),
        AddIndexConcurrently(
            model_name="series",
            index=GinIndex(fields=["search_ser"], name="series_search_ser_trgm", opclasses=["gin_trgm_ops"]),
        ),
    ]
