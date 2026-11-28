"""1.2: timestamps default to the moment of the write, not module import time."""
from datetime import timedelta

import pytest
from django.utils import timezone

from opds_catalog import opdsdb
from opds_catalog.models import Counter, counter_allbooks


def _assert_recent(value, before):
    assert value is not None
    assert timezone.is_aware(value)
    assert before - timedelta(seconds=1) <= value <= timezone.now() + timedelta(seconds=1)


@pytest.mark.django_db
def test_addbook_sets_registerdate_now():
    before = timezone.now()
    opdsdb.addcattree("root", opdsdb.CAT_NORMAL)
    book = opdsdb.addbook("b.fb2", "root", opdsdb.findcat("root"), "fb2", "T", "", "", "ru", 1, 0)
    book.refresh_from_db()
    _assert_recent(book.registerdate, before)


@pytest.mark.django_db
def test_update_known_counters_sets_update_time_now():
    before = timezone.now()
    Counter.objects.update_known_counters()
    _assert_recent(Counter.objects.get(name=counter_allbooks).update_time, before)
    assert Counter.objects.get_lastscan() >= before - timedelta(seconds=1)
