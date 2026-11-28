"""3.3: /healthz (liveness) and /readyz (readiness)."""
import pytest
from constance import config
from django.db import OperationalError
from django.db.backends.base.base import BaseDatabaseWrapper


@pytest.fixture
def db_down(monkeypatch):
    def boom(self, *args, **kwargs):
        raise OperationalError("database is down")

    monkeypatch.setattr(BaseDatabaseWrapper, "ensure_connection", boom)


@pytest.mark.django_db
def test_healthz_ok_without_queries(client, django_assert_num_queries):
    with django_assert_num_queries(0):
        response = client.get("/healthz")
    assert response.status_code == 200


@pytest.mark.django_db
def test_healthz_with_auth_enabled_and_no_credentials(client):
    config.SOPDS_AUTH = True
    response = client.get("/healthz")
    assert response.status_code == 200
    assert "sessionid" not in response.cookies


def test_healthz_when_database_unavailable(client, db_down):
    assert client.get("/healthz").status_code == 200


@pytest.mark.django_db
def test_readyz_ok_when_database_reachable(client):
    config.SOPDS_AUTH = True
    response = client.get("/readyz")
    assert response.status_code == 200
    assert "sessionid" not in response.cookies


def test_readyz_503_when_database_unavailable(client, db_down):
    assert client.get("/readyz").status_code == 503


@pytest.mark.django_db
def test_probes_accept_pod_ip_host_with_restricted_allowed_hosts(client, settings):
    settings.ALLOWED_HOSTS = ["books.example"]
    assert client.get("/healthz", HTTP_HOST="10.42.0.7:8001").status_code == 200
    assert client.get("/readyz", HTTP_HOST="10.42.0.7:8001").status_code == 200
    assert client.get("/web/", HTTP_HOST="10.42.0.7:8001").status_code == 400
