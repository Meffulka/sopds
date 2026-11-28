"""Logging filters that keep secrets out of log output."""
import logging
import re

# Telegram Bot API URLs embed the token: https://api.telegram.org/bot<id>:<secret>/method
_BOT_TOKEN = re.compile(r"\d{5,}:[A-Za-z0-9_-]{30,}")


def redact(text):
    return _BOT_TOKEN.sub("<redacted-token>", text)


class RedactSecretsFilter(logging.Filter):
    """Replace Telegram bot tokens in the fully formatted message (args and exc text included)."""

    def filter(self, record):
        message = record.getMessage()
        if record.exc_info and not record.exc_text:
            record.exc_text = logging.Formatter().formatException(record.exc_info)
        clean = redact(message)
        if clean != message:
            record.msg, record.args = clean, None
        if record.exc_text:
            record.exc_text = redact(record.exc_text)
        return True
