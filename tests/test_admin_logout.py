"""2.5: Django 5 admin logout is POST-only; the overridden admin/base.html must use a form."""
import pytest
from django.contrib.auth.models import User


@pytest.fixture
def admin_client_logged(client, db):
    User.objects.create_superuser("root", "root@example.com", "pw-123456")
    client.login(username="root", password="pw-123456")
    return client


def test_admin_page_renders_logout_form(admin_client_logged):
    body = admin_client_logged.get("/admin/").content.decode()
    assert 'id="logout-form"' in body
    assert 'method="post"' in body


def test_admin_logout_via_post(admin_client_logged):
    response = admin_client_logged.post("/admin/logout/")
    assert response.status_code == 200
    assert "_auth_user_id" not in admin_client_logged.session


def test_constance_admin_page(admin_client_logged):
    assert admin_client_logged.get("/admin/constance/config/").status_code == 200
