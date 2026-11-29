class Mimetype:
    OCTET_STREAM = 'application/octet-stream'
    XML = 'application/xml'
    ZIP = 'application/zip'

    EPUB = 'application/epub+zip'
    FB2 = 'application/fb2+xml'
    FB2_ZIP = 'application/fb2+zip'
    PDF = 'application/pdf'
    MSWORD = 'application/msword'
    MOBI = 'application/x-mobipocket-ebook'
    # KF8 (azw3): calibre's MIME type, recognised by KOReader / calibre-web OPDS clients.
    AZW3 = 'application/x-mobi8-ebook'
    # Kobo kepub (served as *.kepub.epub).
    KEPUB = 'application/kepub+zip'
    DJVU = 'image/vnd.djvu'
    TEXT = 'text/plain'
    RTF = 'text/rtf'
