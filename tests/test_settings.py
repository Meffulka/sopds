"""3.1: settings come from env with safe defaults (each case in a fresh interpreter)."""
import json
import os
import subprocess
import sys

import pytest
from django.conf import settings
from django.urls import reverse

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

PROBE = """
import json, logging, sys, django
from django.conf import settings as s
django.setup()
root = logging.getLogger()
print(json.dumps({
    "DEBUG": s.DEBUG, "TIME_ZONE": s.TIME_ZONE, "ALLOWED_HOSTS": s.ALLOWED_HOSTS,
    "CSRF_TRUSTED_ORIGINS": s.CSRF_TRUSTED_ORIGINS, "SECRET_KEY": s.SECRET_KEY,
    "DB": {k: s.DATABASES["default"][k] for k in ("ENGINE", "HOST", "PORT", "NAME", "USER", "PASSWORD")},
    "STATIC_ROOT": str(s.STATIC_ROOT),
    "CONSTANCE": {k: s.CONSTANCE_CONFIG[k][0] for k in ("SOPDS_ROOT_LIB", "SOPDS_TEMP_DIR", "SOPDS_TELEBOT_API_TOKEN")},
    "MIDDLEWARE": s.MIDDLEWARE,
    "has_cache_backend": hasattr(s, "CACHE_BACKEND"),
    "root_streams": [getattr(h, "stream", None) is sys.stdout for h in root.handlers],
}))
"""

KEYS = ("SECRET_KEY", "DEBUG", "TIME_ZONE", "ALLOWED_HOSTS", "CSRF_TRUSTED_ORIGINS",
        "DB_HOST", "DB_PORT", "DB_NAME", "DB_USER", "DB_PASS", "STATIC_ROOT",
        "SOPDS_ROOT_LIB", "SOPDS_TEMP_DIR", "TELEGRAM_BOT_TOKEN")


def run_python(code, **env):
    base = {k: v for k, v in os.environ.items() if k not in KEYS}
    base["DJANGO_SETTINGS_MODULE"] = "sopds.settings"
    base.update(env)
    return subprocess.run([sys.executable, "-c", code], cwd=REPO, env=base,
                          capture_output=True, text=True, timeout=120)


def probe(**env):
    result = run_python(PROBE, **env)
    assert result.returncode == 0, result.stderr
    return json.loads(result.stdout.strip().splitlines()[-1])


def test_missing_secret_key_refuses_to_start():
    result = run_python("import django; django.setup()")
    assert result.returncode != 0
    assert "SECRET_KEY" in result.stderr


def test_defaults_with_only_secret_key():
    cfg = probe(SECRET_KEY="k1")
    assert cfg["SECRET_KEY"] == "k1"
    assert cfg["DEBUG"] is False
    assert cfg["TIME_ZONE"] == "UTC"
    assert cfg["DB"]["ENGINE"] == "django.db.backends.postgresql"
    assert cfg["DB"]["PORT"] == 5432
    assert cfg["DB"]["HOST"] == "localhost"
    assert cfg["CSRF_TRUSTED_ORIGINS"] == []
    assert cfg["STATIC_ROOT"].startswith(REPO)
    assert not cfg["has_cache_backend"]
    assert "django.middleware.cache.UpdateCacheMiddleware" not in cfg["MIDDLEWARE"]
    assert "whitenoise.middleware.WhiteNoiseMiddleware" in cfg["MIDDLEWARE"]
    assert cfg["root_streams"] and all(cfg["root_streams"])


def test_values_from_env():
    cfg = probe(SECRET_KEY="k2", DEBUG="true", TIME_ZONE="Europe/Moscow",
                ALLOWED_HOSTS="books.example,localhost", CSRF_TRUSTED_ORIGINS="https://books.example",
                DB_HOST="db", DB_PORT="6543", DB_NAME="n", DB_USER="u", DB_PASS="p")
    assert cfg["DEBUG"] is True
    assert cfg["TIME_ZONE"] == "Europe/Moscow"
    assert cfg["ALLOWED_HOSTS"] == ["books.example", "localhost"]
    assert cfg["CSRF_TRUSTED_ORIGINS"] == ["https://books.example"]
    assert cfg["DB"] == {"ENGINE": "django.db.backends.postgresql", "HOST": "db", "PORT": 6543,
                         "NAME": "n", "USER": "u", "PASSWORD": "p"}


def test_collectstatic_without_database(tmp_path):
    result = run_python(
        "import django; from django.core.management import call_command; django.setup(); "
        "call_command('collectstatic', '--noinput', verbosity=0)",
        SECRET_KEY="k3", DB_HOST="127.0.0.1", DB_PORT="1", STATIC_ROOT=str(tmp_path),
    )
    assert result.returncode == 0, result.stderr
    assert (tmp_path / "images" / "favicon.ico").is_file()


def test_debug_disabled_in_tests():
    assert settings.DEBUG is False


@pytest.mark.django_db
def test_server_error_page_has_no_traceback(client, monkeypatch):
    client.raise_request_exception = False
    from constance import config
    config.SOPDS_AUTH = False

    def boom(*args, **kwargs):
        raise RuntimeError("boom")

    # A missing book is a 404 now (book-files-service); force an unhandled error instead.
    monkeypatch.setattr("opds_catalog.dl.get_object_or_404", boom)
    response = client.get(reverse("opds:download", kwargs={"book_id": 999999, "zip_flag": 0}))
    assert response.status_code == 500
    body = response.content.decode()
    assert "Traceback" not in body
    assert "SECRET_KEY" not in body


@pytest.mark.django_db
def test_static_served_without_debug(client):
    response = client.get("/static/images/favicon.ico")
    assert response.status_code == 200


def test_runtime_setting_defaults_from_env(tmp_path):
    cfg = probe(SECRET_KEY="k4", SOPDS_ROOT_LIB="/books", SOPDS_TEMP_DIR=str(tmp_path),
                TELEGRAM_BOT_TOKEN="1:t")
    assert cfg["CONSTANCE"] == {"SOPDS_ROOT_LIB": "/books", "SOPDS_TEMP_DIR": str(tmp_path),
                                "SOPDS_TELEBOT_API_TOKEN": "1:t"}


def test_temp_dir_default_is_outside_repo():
    cfg = probe(SECRET_KEY="k5", TMPDIR="/tmp")
    assert cfg["CONSTANCE"]["SOPDS_TEMP_DIR"] == "/tmp/sopds"
