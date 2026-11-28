"""3.1: sopds/env.py helpers."""
import pytest
from django.core.exceptions import ImproperlyConfigured

from sopds.env import env_bool, env_int, env_list, env_str


def test_env_str_default_and_value(monkeypatch):
    monkeypatch.delenv("X_STR", raising=False)
    assert env_str("X_STR", "dflt") == "dflt"
    monkeypatch.setenv("X_STR", "val")
    assert env_str("X_STR", "dflt") == "val"


def test_env_str_required_missing_names_variable(monkeypatch):
    monkeypatch.delenv("X_REQ", raising=False)
    with pytest.raises(ImproperlyConfigured, match="X_REQ"):
        env_str("X_REQ")


def test_env_str_required_empty_is_missing(monkeypatch):
    monkeypatch.setenv("X_REQ", "")
    with pytest.raises(ImproperlyConfigured, match="X_REQ"):
        env_str("X_REQ")


@pytest.mark.parametrize("raw,expected", [
    ("1", True), ("true", True), ("TRUE", True), ("yes", True), ("on", True),
    ("0", False), ("false", False), ("no", False), ("off", False), ("", False),
])
def test_env_bool(monkeypatch, raw, expected):
    monkeypatch.setenv("X_BOOL", raw)
    assert env_bool("X_BOOL", not expected) is expected


def test_env_bool_default(monkeypatch):
    monkeypatch.delenv("X_BOOL", raising=False)
    assert env_bool("X_BOOL") is False
    assert env_bool("X_BOOL", True) is True


def test_env_bool_invalid(monkeypatch):
    monkeypatch.setenv("X_BOOL", "maybe")
    with pytest.raises(ImproperlyConfigured, match="X_BOOL"):
        env_bool("X_BOOL")


def test_env_list(monkeypatch):
    monkeypatch.setenv("X_LIST", " a.example, b.example ,,")
    assert env_list("X_LIST") == ["a.example", "b.example"]
    monkeypatch.delenv("X_LIST")
    assert env_list("X_LIST", ["*"]) == ["*"]
    assert env_list("X_LIST") == []


def test_env_int(monkeypatch):
    monkeypatch.delenv("X_INT", raising=False)
    assert env_int("X_INT", 5432) == 5432
    monkeypatch.setenv("X_INT", "6543")
    assert env_int("X_INT", 5432) == 6543
    monkeypatch.setenv("X_INT", "abc")
    with pytest.raises(ImproperlyConfigured, match="X_INT"):
        env_int("X_INT", 1)
