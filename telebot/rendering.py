"""Message text (Telegram HTML) and inline keyboards. Pure functions, no DB."""
import html
from dataclasses import dataclass

from django.utils.translation import gettext as _
from telegram import InlineKeyboardButton, InlineKeyboardMarkup

MAX_MESSAGE = 4096
ELLIPSIS = "…"


@dataclass(frozen=True)
class PageRef:
    """Callback payload of a navigation button (kept in PTB's callback data cache)."""

    query: str
    page: int


@dataclass(frozen=True)
class FileRef:
    """Callback payload of a download button."""

    book_id: int
    variant: str


def esc(value):
    return html.escape(value or "", quote=False)


def _item_text(item):
    doubles = (_("(doubles: %s)") % item.doubles + " ") if item.doubles > 1 else ""
    return "<b>%s</b>\n%s\n%s/download%d\n\n" % (esc(item.title), esc(item.authors), doubles, item.id)


def _navigation(page):
    if page.num_pages <= 1:
        return None
    n, last, q = page.number, page.num_pages, page.query
    row = []
    if n > 1:
        row.append(InlineKeyboardButton("« 1", callback_data=PageRef(q, 1)))
        if n - 1 > 1:
            row.append(InlineKeyboardButton("‹ %d" % (n - 1), callback_data=PageRef(q, n - 1)))
    row.append(InlineKeyboardButton("%d / %d" % (n, last), callback_data=PageRef(q, n)))
    if n < last:
        if n + 1 < last:
            row.append(InlineKeyboardButton("%d ›" % (n + 1), callback_data=PageRef(q, n + 1)))
        row.append(InlineKeyboardButton("%d »" % last, callback_data=PageRef(q, last)))
    return InlineKeyboardMarkup([row])


def render_page(page):
    """One result page as a single message: header, items (within the limit), navigation."""
    text = _("Found %(count)s books, page %(page)s of %(pages)s:") % dict(
        count=page.count, page=page.number, pages=page.num_pages) + "\n"
    if not page.grouped:
        text += _("Too many matches: showing the first %(count)s without merging doubles, "
                  "please refine your query.") % dict(count=page.count) + "\n"
    elif page.truncated:
        text += _("Showing the first %(count)s results, please refine your query.") % dict(count=page.count) + "\n"
    text += "\n"
    for item in page.items:
        chunk = _item_text(item)
        if len(text) + len(chunk) > MAX_MESSAGE:
            break
        text += chunk
    return text.rstrip(), _navigation(page)


def _truncate_escaped(raw, budget):
    escaped = esc(raw)
    if len(escaped) <= budget:
        return escaped
    cut = escaped[:max(budget - len(ELLIPSIS), 0)]
    amp = cut.rfind("&")
    if amp != -1 and ";" not in cut[amp:]:
        cut = cut[:amp]  # never leave half of an HTML entity
    return cut + ELLIPSIS


VARIANT_LABELS = dict(epub="EPUB", kepub="KEPUB", azw3="AZW3")


def variant_label(fmt, variant):
    if variant == "orig":
        return fmt.upper()
    if variant == "zip":
        return fmt.upper() + ".ZIP"
    return VARIANT_LABELS[variant]


def variant_file_name(name, variant):
    if variant == "orig":
        return name
    if variant == "zip":
        return name + ".zip"
    from opds_catalog.services import book_files

    return book_files.output_filename(name, variant)


def render_card(card):
    """Book card: title, authors, annotation truncated so the message fits Telegram's limit."""
    head = "<b>%s</b>\n%s\n" % (esc(card.title), esc(card.authors))
    if card.annotation:
        head += "\n<b>%s</b>\n" % esc(_("Annotation:"))
        text = head + _truncate_escaped(card.annotation, MAX_MESSAGE - len(head))
    else:
        text = head
    row = [InlineKeyboardButton(variant_label(card.format, v), callback_data=FileRef(card.id, v))
           for v in card.variants]
    return text[:MAX_MESSAGE], InlineKeyboardMarkup([row])
