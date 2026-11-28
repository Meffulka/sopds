"""Converter and temp paths moved from constance (DB) to settings/env.

SOPDS_FB2TOEPUB, SOPDS_FB2TOMOBI and SOPDS_TEMP_DIR are now read from environment
variables of the same name (see sopds/settings.py). Stored values are removed; a
non-empty stored value is printed so the operator can move it to the environment.

Raw SQL on purpose: no dependency on the constance app's migration graph (its table
may be absent or still being converted from the vendored layout).
"""
from django.db import connection as default_connection
from django.db import migrations

MOVED_KEYS = ("SOPDS_FB2TOEPUB", "SOPDS_FB2TOMOBI", "SOPDS_TEMP_DIR")
TABLE = "constance_constance"


def drop_keys(apps, schema_editor):
    from constance.codecs import loads

    connection = schema_editor.connection if schema_editor is not None else default_connection
    if TABLE not in connection.introspection.table_names():
        return
    placeholders = ", ".join(["%s"] * len(MOVED_KEYS))
    with connection.cursor() as cursor:
        cursor.execute("SELECT key, value FROM %s WHERE key IN (%s)" % (TABLE, placeholders), MOVED_KEYS)
        for key, raw in cursor.fetchall():
            try:
                value = loads(raw)
            except Exception:
                value = raw
            if value:
                print("\n  %s=%r was stored in the database; set it as an environment variable." % (key, value))
        cursor.execute("DELETE FROM %s WHERE key IN (%s)" % (TABLE, placeholders), MOVED_KEYS)


class Migration(migrations.Migration):
    dependencies = [
        ("opds_catalog", "0003_search_trgm_indexes"),
    ]

    operations = [migrations.RunPython(drop_keys, migrations.RunPython.noop)]
