"""OPDS Basic auth: verification cache, no session writes, malformed headers (uz1.1)
and conditional GET for OPDS feeds (uz1.5)."""
import base64
from datetime import timedelta
from unittest import mock

from constance import config
from django.contrib.auth.models import User
from django.contrib.sessions.models import Session
from django.test import TestCase
from django.utils import timezone

from opds_catalog import basic_auth
from opds_catalog.models import Counter, counter_allbooks


def basic(username, password):
    token = base64.b64encode(f"{username}:{password}".encode()).decode()
    return f"Basic {token}"


class BasicAuthTestCase(TestCase):
    fixtures = ['testdb.json']

    def setUp(self):
        config.SOPDS_AUTH = True
        basic_auth.clear_cache()
        self.user = User.objects.create_user("reader", password="s3cret")
        self.addCleanup(basic_auth.clear_cache)

    def get(self, path="/opds/", **headers):
        return self.client.get(path, **headers)

    def test_valid_credentials_ok_and_no_session_row(self):
        response = self.get(HTTP_AUTHORIZATION=basic("reader", "s3cret"))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(Session.objects.count(), 0)
        self.assertNotIn("sessionid", response.cookies)

    def test_cache_hit_skips_authenticate(self):
        header = basic("reader", "s3cret")
        with mock.patch("opds_catalog.basic_auth.auth.authenticate",
                        wraps=basic_auth.auth.authenticate) as spy:
            for _ in range(3):
                self.assertEqual(self.get(HTTP_AUTHORIZATION=header).status_code, 200)
        self.assertEqual(spy.call_count, 1)

    def test_wrong_password_rejected_and_not_cached(self):
        header = basic("reader", "wrong")
        with mock.patch("opds_catalog.basic_auth.auth.authenticate",
                        wraps=basic_auth.auth.authenticate) as spy:
            self.assertEqual(self.get(HTTP_AUTHORIZATION=header).status_code, 401)
            self.assertEqual(self.get(HTTP_AUTHORIZATION=header).status_code, 401)
        self.assertEqual(spy.call_count, 2)

    def test_password_change_invalidates_cache(self):
        header = basic("reader", "s3cret")
        self.assertEqual(self.get(HTTP_AUTHORIZATION=header).status_code, 200)
        self.user.set_password("new-pass")
        self.user.save()
        self.assertEqual(self.get(HTTP_AUTHORIZATION=header).status_code, 401)
        self.assertEqual(self.get(HTTP_AUTHORIZATION=basic("reader", "new-pass")).status_code, 200)

    def test_inactive_user_rejected_even_when_cached(self):
        header = basic("reader", "s3cret")
        self.assertEqual(self.get(HTTP_AUTHORIZATION=header).status_code, 200)
        User.objects.filter(pk=self.user.pk).update(is_active=False)
        self.assertEqual(self.get(HTTP_AUTHORIZATION=header).status_code, 401)

    def test_cache_entry_expires(self):
        header = basic("reader", "s3cret")
        with mock.patch("opds_catalog.basic_auth.auth.authenticate",
                        wraps=basic_auth.auth.authenticate) as spy:
            self.get(HTTP_AUTHORIZATION=header)
            with mock.patch("opds_catalog.basic_auth.time.monotonic",
                            return_value=basic_auth.time.monotonic() + basic_auth.CACHE_TTL + 1):
                self.assertEqual(self.get(HTTP_AUTHORIZATION=header).status_code, 200)
        self.assertEqual(spy.call_count, 2)

    def test_cache_is_bounded(self):
        with mock.patch.object(basic_auth, "CACHE_MAX_ENTRIES", 2):
            for i in range(4):
                User.objects.create_user(f"u{i}", password="p")
                self.get(HTTP_AUTHORIZATION=basic(f"u{i}", "p"))
            self.assertLessEqual(len(basic_auth._cache), 2)

    def test_malformed_headers_return_401(self):
        bad = [
            "Basic !!!not-base64!!!",
            "Basic " + base64.b64encode(b"\xff\xfe:\xff").decode(),  # not UTF-8
            "Basic " + base64.b64encode(b"no-colon-here").decode(),
            "Basic",
            "Bearer abc",
            "",
        ]
        for header in bad:
            with self.subTest(header=header):
                response = self.get(HTTP_AUTHORIZATION=header)
                self.assertEqual(response.status_code, 401)
                self.assertEqual(response["WWW-Authenticate"], 'Basic realm="OPDS"')

    def test_missing_header_401(self):
        response = self.get()
        self.assertEqual(response.status_code, 401)
        self.assertIn("WWW-Authenticate", response)

    def test_download_and_view_use_same_helper(self):
        for path in ("/opds/download/1/0/", "/opds/view_html/1/"):
            with self.subTest(path=path):
                self.assertEqual(self.get(path).status_code, 401)
                self.assertEqual(
                    self.get(path, HTTP_AUTHORIZATION="Basic %%%").status_code, 401)

    def test_web_session_login_still_works(self):
        self.client.force_login(self.user)
        self.assertEqual(self.get().status_code, 200)


class ConditionalFeedTestCase(TestCase):
    fixtures = ['testdb.json']

    def setUp(self):
        config.SOPDS_AUTH = True
        basic_auth.clear_cache()
        self.addCleanup(basic_auth.clear_cache)
        User.objects.create_user("alice", password="a")
        User.objects.create_user("bob", password="b")
        Counter.objects.update(counter_allbooks, 4)
        self.alice = basic("alice", "a")
        self.bob = basic("bob", "b")

    def test_etag_and_last_modified_present(self):
        response = self.client.get("/opds/", HTTP_AUTHORIZATION=self.alice)
        self.assertEqual(response.status_code, 200)
        self.assertIn("ETag", response)
        self.assertIn("Last-Modified", response)

    def test_304_on_if_none_match(self):
        etag = self.client.get("/opds/", HTTP_AUTHORIZATION=self.alice)["ETag"]
        response = self.client.get("/opds/", HTTP_AUTHORIZATION=self.alice, HTTP_IF_NONE_MATCH=etag)
        self.assertEqual(response.status_code, 304)

    def test_304_on_if_modified_since(self):
        last_modified = self.client.get("/opds/", HTTP_AUTHORIZATION=self.alice)["Last-Modified"]
        response = self.client.get("/opds/", HTTP_AUTHORIZATION=self.alice,
                                   HTTP_IF_MODIFIED_SINCE=last_modified)
        self.assertEqual(response.status_code, 304)

    def test_anonymous_gets_401_not_304(self):
        etag = self.client.get("/opds/", HTTP_AUTHORIZATION=self.alice)["ETag"]
        response = self.client.get("/opds/", HTTP_IF_NONE_MATCH=etag)
        self.assertEqual(response.status_code, 401)

    def test_different_user_different_etag(self):
        a = self.client.get("/opds/", HTTP_AUTHORIZATION=self.alice)["ETag"]
        b = self.client.get("/opds/", HTTP_AUTHORIZATION=self.bob)["ETag"]
        self.assertNotEqual(a, b)
        response = self.client.get("/opds/", HTTP_AUTHORIZATION=self.bob, HTTP_IF_NONE_MATCH=a)
        self.assertEqual(response.status_code, 200)

    def test_rescan_changes_etag(self):
        etag = self.client.get("/opds/", HTTP_AUTHORIZATION=self.alice)["ETag"]
        Counter.objects.filter(name=counter_allbooks).update(
            update_time=timezone.now() + timedelta(seconds=5))
        response = self.client.get("/opds/", HTTP_AUTHORIZATION=self.alice, HTTP_IF_NONE_MATCH=etag)
        self.assertEqual(response.status_code, 200)

    def test_bookshelf_change_changes_etag(self):
        from opds_catalog.models import Book, bookshelf
        etag = self.client.get("/opds/", HTTP_AUTHORIZATION=self.alice)["ETag"]
        bookshelf.objects.create(user=User.objects.get(username="alice"),
                                 book=Book.objects.first(),
                                 readtime=timezone.now() + timedelta(seconds=5))
        response = self.client.get("/opds/", HTTP_AUTHORIZATION=self.alice, HTTP_IF_NONE_MATCH=etag)
        self.assertEqual(response.status_code, 200)
