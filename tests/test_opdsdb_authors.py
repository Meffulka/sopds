"""addauthor must not create a new row for the same name with stray whitespace."""
from opds_catalog import opdsdb
from opds_catalog.models import Author


def test_addauthor_strips_and_collapses_whitespace(db):
    a = opdsdb.addauthor("Макклеллан Брайан")
    b = opdsdb.addauthor(" Макклеллан  Брайан ")
    assert a.id == b.id
    assert Author.objects.filter(search_full_name="МАККЛЕЛЛАН БРАЙАН").count() == 1
