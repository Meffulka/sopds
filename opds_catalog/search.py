"""Search-string normalization shared by the scanner, OPDS, web and bot.

Stored search columns (``search_title``, ``search_full_name``, ``search_ser``)
and every query string go through :func:`normalize_search`, so matching is
case-insensitive and treats "е"/"ё" as the same letter.
"""
import unicodedata


def normalize_search(s):
    """NFC -> upper case -> 'Ё' to 'Е'. Whitespace is kept as is (alphabet prefixes)."""
    return unicodedata.normalize("NFC", s or "").upper().replace("Ё", "Е")
