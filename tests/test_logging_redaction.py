"""Bot tokens must never reach log output (httpx logs Telegram URLs that embed the token)."""
import io
import logging

from django.conf import settings

from sopds.logging_filters import RedactSecretsFilter

TOKEN = "1234567890:AAGEKJ_fakefakefakefakefakefakefake"


def _logger(name):
    stream = io.StringIO()
    handler = logging.StreamHandler(stream)
    handler.addFilter(RedactSecretsFilter())
    log = logging.getLogger(name)
    log.handlers[:] = [handler]
    log.setLevel(logging.DEBUG)
    log.propagate = False
    log.disabled = False
    return stream, log


def test_token_in_args_is_redacted():
    stream, log = _logger("test.redact.args")
    log.warning('HTTP Request: POST %s "200"', f"https://api.telegram.org/bot{TOKEN}/getUpdates")
    out = stream.getvalue()
    assert TOKEN not in out
    assert "bot<redacted-token>/getUpdates" in out


def test_token_in_exception_is_redacted():
    stream, log = _logger("test.redact.exc")
    try:
        raise RuntimeError(f"failed https://api.telegram.org/bot{TOKEN}/sendDocument")
    except RuntimeError:
        log.exception("delivery failed")
    out = stream.getvalue()
    assert "delivery failed" in out
    assert TOKEN not in out


def test_httpx_info_is_silenced():
    assert settings.LOGGING["loggers"]["httpx"]["level"] == "WARNING"
    assert "redact_secrets" in settings.LOGGING["handlers"]["console"]["filters"]
