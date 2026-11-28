"""2.3: pip django-constance reads/writes keys and migrates the vendored `constance_config` table
(incl. 4.x pickle -> JSON conversion)."""
import base64
import pickle

import pytest
from constance import config
from django.core.management import call_command
from django.db import connection


@pytest.mark.django_db
def test_read_write_keys():
    assert config.SOPDS_ZIPCODEPAGE == "cp866"
    config.SOPDS_ROOT_LIB = "/library"
    assert config.SOPDS_ROOT_LIB == "/library"
    config.SOPDS_SCAN_START_DIRECTLY = True
    assert config.SOPDS_SCAN_START_DIRECTLY is True


@pytest.mark.django_db(transaction=True)
def test_migrates_values_from_vendored_table():
    # Roll the DB back to "vendored constance" state (package migrations are irreversible).
    with connection.cursor() as cursor:
        cursor.execute("DROP TABLE constance_constance")
        cursor.execute("DELETE FROM django_migrations WHERE app = 'constance'")
        cursor.execute("DROP TABLE IF EXISTS constance_config")
        cursor.execute(
            "CREATE TABLE constance_config (id serial PRIMARY KEY, key varchar(255) UNIQUE, value text)"
        )
        legacy = base64.b64encode(pickle.dumps("/old/books/", protocol=2)).decode()
        cursor.execute("INSERT INTO constance_config (key, value) VALUES (%s, %s)",
                       ["SOPDS_ROOT_LIB", legacy])
    try:
        call_command("migrate", "constance", verbosity=0)
        assert config.SOPDS_ROOT_LIB == "/old/books/"
        assert "constance_config" not in connection.introspection.table_names()
    finally:
        call_command("migrate", verbosity=0)
