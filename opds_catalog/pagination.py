"""Page window over one or two concatenated listings, built on ``django.core.paginator``.

Replaces ``opds_paginator.Paginator`` for feeds and web views: exact page count, no
empty trailing page, and every item of the concatenation ``first + second`` (e.g.
sub-catalogs followed by books) appears on exactly one page.
"""
from django.core.paginator import Paginator

HALF_PAGES_LINK = 3


class PageWindow:
    def __init__(self, total, page_num=1, per_page=60, half_pages_link=HALF_PAGES_LINK):
        self.total = total
        self.half_pages_link = half_pages_link
        page = Paginator(range(total), per_page).get_page(page_num)
        self.number = page.number
        self.num_pages = page.paginator.num_pages
        self.has_previous = page.has_previous()
        self.has_next = page.has_next()
        self.start = (page.number - 1) * per_page if total else 0
        self.stop = min(self.start + per_page, total)

    @property
    def previous_page_number(self):
        return self.number - 1 if self.has_previous else 1

    @property
    def next_page_number(self):
        return self.number + 1 if self.has_next else self.num_pages

    @property
    def page_range(self):
        first = self.number - self.half_pages_link
        last = self.number + self.half_pages_link
        if first < 1:
            last = last - first + 1
            first = 1
        if last > self.num_pages:
            first = max(1, first - (last - self.num_pages))
            last = self.num_pages
        return list(range(first, last + 1))

    def split(self, first_count):
        """Slice bounds ``((a0, a1), (b0, b1))`` of this page within the first and second listing."""
        a0, a1 = min(self.start, first_count), min(self.stop, first_count)
        b0, b1 = max(self.start - first_count, 0), max(self.stop - first_count, 0)
        return (a0, a1), (b0, b1)

    def get_data_dict(self):
        return {
            "num_pages": self.num_pages,
            "has_previous": self.has_previous,
            "has_next": self.has_next,
            "previous_page_number": self.previous_page_number,
            "next_page_number": self.next_page_number,
            "number": self.number,
            "page_range": self.page_range,
        }
