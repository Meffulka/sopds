import pytest

from opds_catalog import opdsdb
from opds_catalog.models import Catalog

FB2_TEMPLATE = """<?xml version="1.0" encoding="utf-8"?>
<FictionBook xmlns="http://www.gribuser.ru/xml/fictionbook/2.0" xmlns:l="http://www.w3.org/1999/xlink">
<description><title-info><genre>prose</genre>
<author><first-name>Lev</first-name><last-name>Tolstoy</last-name></author>
<book-title>War and Peace</book-title>
<annotation><p>%s</p></annotation><lang>ru</lang></title-info>
<document-info><date>2001</date></document-info></description>
<body><section><p>text</p></section></body></FictionBook>
"""


def fb2_bytes(annotation="A real annotation"):
    return (FB2_TEMPLATE % annotation).encode("utf-8")


@pytest.fixture
def make_book(db):
    catalog = Catalog.objects.create(cat_name="lib", path="lib", cat_type=0)

    def make(title, authors=("Author",), fmt="fb2", annotation="", filename=None, path="lib",
             cat_type=opdsdb.CAT_NORMAL, docdate="2000"):
        book = opdsdb.addbook(filename or "%s.%s" % (title, fmt), path, catalog, fmt, title,
                              annotation, docdate, "ru", 10, cat_type)
        for name in authors:
            opdsdb.addbauthor(book, opdsdb.addauthor(name))
        return book

    return make
