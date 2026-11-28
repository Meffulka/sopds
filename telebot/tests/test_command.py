"""1.2: `manage.py sopds_telebot start` runs in the foreground; token from env wins; no token -> exit 1."""
import pytest
from constance import config
from django.core.management import call_command
from django.core.management.base import CommandError


@pytest.fixture
def fake_app(monkeypatch):
    from telebot.management.commands import sopds_telebot

    calls = []

    class FakeApp:
        def run_polling(self, **kwargs):
            calls.append(("run_polling", kwargs))

    def fake_build(token, options):
        calls.append(("build", token, options))
        return FakeApp()

    monkeypatch.setattr(sopds_telebot, "build_application", fake_build)
    return calls


@pytest.mark.django_db
def test_no_token_exits_with_error(monkeypatch, fake_app):
    monkeypatch.delenv("TELEGRAM_BOT_TOKEN", raising=False)
    config.SOPDS_TELEBOT_API_TOKEN = ""
    with pytest.raises(CommandError) as exc:
        call_command("sopds_telebot", "start")
    assert exc.value.returncode == 1
    assert "TELEGRAM_BOT_TOKEN" in str(exc.value)
    assert fake_app == []


@pytest.mark.django_db
def test_env_token_wins_over_constance(monkeypatch, fake_app):
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "999:env")
    config.SOPDS_TELEBOT_API_TOKEN = "123:db"
    call_command("sopds_telebot", "start")
    assert fake_app[0][1] == "999:env"


@pytest.mark.django_db
def test_constance_token_fallback_and_foreground_polling(monkeypatch, fake_app):
    monkeypatch.delenv("TELEGRAM_BOT_TOKEN", raising=False)
    config.SOPDS_TELEBOT_API_TOKEN = "123:db"
    config.SOPDS_TELEBOT_MAXITEMS = 7
    config.SOPDS_TELEBOT_FILES_PER_MIN = 4
    call_command("sopds_telebot", "start")
    (build, polling) = fake_app
    assert build[1] == "123:db"
    assert build[2].per_page == 7
    assert build[2].files_per_min == 4
    assert polling[0] == "run_polling"
    assert polling[1]["drop_pending_updates"] is True
    assert sorted(polling[1]["allowed_updates"]) == ["callback_query", "message"]


@pytest.mark.parametrize("action", ["stop", "restart"])
def test_daemon_actions_removed(action):
    with pytest.raises(CommandError):
        call_command("sopds_telebot", action)


def test_old_command_module_removed():
    with pytest.raises(ImportError):
        __import__("opds_catalog.management.commands.sopds_telebot")


def test_build_application_registers_handlers():
    from telegram.ext import CommandHandler

    from telebot.app import BotOptions, build_application

    app = build_application("123:abc", BotOptions(language="ru-RU", per_page=10, files_per_min=3))
    assert app.bot.callback_data_cache is not None  # arbitrary_callback_data on
    assert app.update_processor.max_concurrent_updates == 8
    kinds = [type(h) for h in app.handlers[0]]
    assert CommandHandler in kinds
    assert app.bot_data["options"].files_per_min == 3
    assert app.error_handlers
