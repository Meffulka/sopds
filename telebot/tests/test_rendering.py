"""3.1: HTML escaping, the 4096-character limit, navigation and download buttons."""
from telebot import rendering
from telebot.rendering import MAX_MESSAGE, FileRef, PageRef
from telebot.services import BookCard, BookItem, SearchPage


def page(number=1, num_pages=1, items=None, query="ёлка"):
    items = items if items is not None else [BookItem(1, "Ёлка", "Иванов")]
    return SearchPage(query=query, number=number, num_pages=num_pages, count=len(items), items=items)


def card(**kw):
    data = dict(id=7, title="T", authors="A", annotation="", format="fb2", variants=["orig", "zip"])
    data.update(kw)
    return BookCard(**data)


def buttons(markup):
    return [b for row in markup.inline_keyboard for b in row]


def test_result_list_escapes_and_links():
    text, markup = rendering.render_page(page(items=[BookItem(5, "A < B & C", "X > Y")]))
    assert "<b>A &lt; B &amp; C</b>" in text
    assert "X &gt; Y" in text
    assert "/download5" in text
    assert markup is None  # single page: no navigation


def test_doubles_shown():
    text, _ = rendering.render_page(page(items=[BookItem(5, "T", "A", doubles=3)]))
    assert "3" in text


def test_navigation_middle_page():
    _, markup = rendering.render_page(page(number=2, num_pages=3))
    labels = [b.text for b in buttons(markup)]
    data = [b.callback_data for b in buttons(markup)]
    assert "2 / 3" in labels
    assert PageRef("ёлка", 1) in data and PageRef("ёлка", 3) in data


def test_navigation_first_page_has_no_previous():
    _, markup = rendering.render_page(page(number=1, num_pages=2))
    pages = [b.callback_data.page for b in buttons(markup)]
    assert min(pages) == 1 and max(pages) == 2
    assert all(isinstance(b.callback_data, PageRef) for b in buttons(markup))


def test_long_query_kept_in_callback_object():
    query = "Ж" * 60
    _, markup = rendering.render_page(page(number=1, num_pages=5, query=query))
    assert all(b.callback_data.query == query for b in buttons(markup))


def test_result_list_fits_message_limit():
    items = [BookItem(i, "Т" * 255, "А" * 255) for i in range(30)]
    text, _ = rendering.render_page(page(items=items))
    assert len(text) <= MAX_MESSAGE


def test_card_escapes_fields():
    text, _ = rendering.render_card(card(title="<script>", authors="A&B", annotation="x < y"))
    assert "&lt;script&gt;" in text and "A&amp;B" in text and "x &lt; y" in text
    assert "<script>" not in text


def test_card_truncates_long_annotation():
    text, _ = rendering.render_card(card(annotation="&" * 10000))
    assert len(text) <= MAX_MESSAGE
    assert text.endswith("…")
    body = text.rsplit("</b>", 1)[1]
    assert body.replace("&amp;", "").strip().rstrip("…") == ""  # no broken entity


def test_card_buttons_for_fb2_with_converters():
    variants = ["orig", "zip", "epub", "kepub", "azw3"]
    _, markup = rendering.render_card(card(variants=variants))
    assert [b.text for b in buttons(markup)] == ["FB2", "FB2.ZIP", "EPUB", "KEPUB", "AZW3"]
    assert [b.callback_data for b in buttons(markup)] == [FileRef(7, v) for v in variants]


def test_card_buttons_for_epub():
    _, markup = rendering.render_card(card(format="epub", variants=["orig"]))
    assert [b.text for b in buttons(markup)] == ["EPUB"]


def test_variant_file_names():
    assert rendering.variant_file_name("war.fb2", "orig") == "war.fb2"
    assert rendering.variant_file_name("war.fb2", "zip") == "war.fb2.zip"
    assert rendering.variant_file_name("war.fb2", "epub") == "war.epub"
    assert rendering.variant_file_name("war.fb2", "kepub") == "war.kepub.epub"
    assert rendering.variant_file_name("war.fb2", "azw3") == "war.azw3"
    assert rendering.variant_file_name("war.fb2", "mobi") == "war.azw3"
