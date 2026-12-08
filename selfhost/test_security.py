from datetime import timedelta
from pathlib import Path
from unittest.mock import patch

from django.conf import settings
from django.contrib.auth import get_user_model
from django.db import connection
from django.db.migrations.executor import MigrationExecutor
from django.test import Client, RequestFactory, TestCase, TransactionTestCase
from django.urls import resolve
from django.utils import timezone

from main.models import Comment, Post
from main.text_processing import md_to_html
from selfhost.login import LIMIT, WINDOW, ProtectedLogin, client_key
from selfhost.models import LoginAttempt, NewsletterConsent, PostVisibility
from selfhost.newsletter import prune

HOST = {"HTTP_HOST": "blogtest.kieranl.me", "HTTP_X_FORWARDED_PROTO": "https"}


class SecurityTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.owner = get_user_model().objects.create_user(
            username="paige",
            password="correct-preview-password",
            blog_title="Protected blog",
        )

    def setUp(self):
        self.client = Client(**HOST, HTTP_X_REAL_IP="198.51.100.50")

    def fail(self, client=None, username="paige"):
        return (client or self.client).post(
            "/accounts/login/",
            {"username": username, "password": "incorrect"},
            secure=True,
        )

    def login(self, client=None):
        return (client or self.client).post(
            "/accounts/login/",
            {"username": "paige", "password": "correct-preview-password"},
            secure=True,
        )

    def test_public_reads_and_login_get_do_not_create_counters(self):
        for path in ["/", "/search/", "/rss/", "/accounts/login/"]:
            self.assertEqual(self.client.get(path, secure=True).status_code, 200)
        self.assertFalse(LoginAttempt.objects.exists())
        self.assertIs(resolve("/accounts/login/").func.view_class, ProtectedLogin)

    def test_five_failed_attempts_then_accessible_rate_limit(self):
        for _ in range(LIMIT):
            self.assertEqual(self.fail().status_code, 200)
        response = self.fail()
        self.assertEqual(response.status_code, 429)
        self.assertContains(response, 'role="alert"', status_code=429)
        self.assertContains(response, "Please wait up to 10 minutes", status_code=429)
        self.assertTrue(1 <= int(response["Retry-After"]) <= 600)
        self.assertEqual(LoginAttempt.objects.get().failures, LIMIT)

    def test_password_changes_and_new_usernames_do_not_bypass_connection_limit(self):
        for i in range(LIMIT):
            self.fail(username=f"nonexistent-{i}")
        self.assertEqual(self.login().status_code, 429)
        self.assertEqual(self.fail(username="another-name").status_code, 429)

    def test_correct_password_before_limit_clears_failures(self):
        self.fail()
        self.fail()
        response = self.login()
        self.assertEqual(response.status_code, 302)
        self.assertEqual(
            self.client.get("/dashboard/posts/", secure=True).status_code, 200
        )
        self.assertFalse(LoginAttempt.objects.exists())

    def test_lock_expires_without_extending_on_retries(self):
        for _ in range(LIMIT):
            self.fail()
        started = LoginAttempt.objects.get().window_started
        self.assertEqual(self.fail().status_code, 429)
        self.assertEqual(LoginAttempt.objects.get().window_started, started)
        with patch(
            "selfhost.login.timezone.now",
            return_value=started + WINDOW + timedelta(seconds=1),
        ):
            self.assertEqual(self.login().status_code, 302)
        self.assertFalse(LoginAttempt.objects.exists())

    def test_expired_failed_window_starts_a_new_counter(self):
        self.fail()
        LoginAttempt.objects.update(
            failures=LIMIT,
            window_started=timezone.now() - WINDOW - timedelta(seconds=1),
        )
        self.assertEqual(self.fail().status_code, 200)
        self.assertEqual(LoginAttempt.objects.get().failures, 1)

    def test_one_connection_does_not_lock_other_readers_or_another_connection(self):
        for _ in range(LIMIT):
            self.fail()
        for path in ["/", "/search/", "/rss/", "/accounts/login/"]:
            self.assertEqual(self.client.get(path, secure=True).status_code, 200)
        other = Client(**HOST, HTTP_X_REAL_IP="198.51.100.51")
        self.assertEqual(self.login(other).status_code, 302)
        self.assertEqual(self.fail().status_code, 429)
        self.client.force_login(self.owner)
        self.assertEqual(
            self.client.get("/dashboard/posts/", secure=True).status_code, 200
        )

    def test_counters_do_not_store_addresses_usernames_or_passwords(self):
        self.fail()
        row = LoginAttempt.objects.get()
        self.assertEqual(len(row.key), 64)
        text = str(list(LoginAttempt.objects.values()))
        for value in [
            "198.51.100.50",
            "paige",
            "incorrect",
            "correct-preview-password",
        ]:
            self.assertNotIn(value, text)

    def test_untrusted_forwarded_headers_do_not_change_direct_client_key(self):
        factory = RequestFactory()
        base = factory.post("/accounts/login/", HTTP_X_REAL_IP="198.51.100.50")
        forged = factory.post(
            "/accounts/login/",
            HTTP_X_REAL_IP="198.51.100.50",
            HTTP_CF_CONNECTING_IP="203.0.113.99",
            HTTP_X_FORWARDED_FOR="203.0.113.98",
        )
        self.assertEqual(client_key(base), client_key(forged))

    def test_cloudflare_connections_use_their_verified_client_header(self):
        factory = RequestFactory()
        via = factory.post(
            "/accounts/login/",
            HTTP_X_REAL_IP="173.245.48.2",
            HTTP_CF_CONNECTING_IP="198.51.100.50",
        )
        direct = factory.post("/accounts/login/", HTTP_X_REAL_IP="198.51.100.50")
        other = factory.post(
            "/accounts/login/",
            HTTP_X_REAL_IP="173.245.48.2",
            HTTP_CF_CONNECTING_IP="198.51.100.51",
        )
        self.assertEqual(client_key(via), client_key(direct))
        self.assertNotEqual(client_key(via), client_key(other))

    def test_ip_normalisation_and_invalid_forwarded_headers(self):
        factory = RequestFactory()
        one = factory.post("/", HTTP_X_REAL_IP="2001:db8::1")
        two = factory.post("/", HTTP_X_REAL_IP="2001:0db8:0:0:0:0:0:1")
        self.assertEqual(client_key(one), client_key(two))
        invalid = factory.post("/", HTTP_X_REAL_IP="not-an-ip", REMOTE_ADDR="127.0.0.2")
        fallback = factory.post("/", REMOTE_ADDR="127.0.0.2")
        self.assertEqual(client_key(invalid), client_key(fallback))

    def test_csrf_rejection_does_not_count_as_a_login_attempt(self):
        client = Client(enforce_csrf_checks=True, **HOST)
        self.assertEqual(self.fail(client).status_code, 403)
        self.assertFalse(LoginAttempt.objects.exists())

    def test_pruning_discards_old_counters_only(self):
        self.fail()
        key = LoginAttempt.objects.get().key
        LoginAttempt.objects.create(
            key="x" * 64, failures=5, window_started=timezone.now() - timedelta(days=2)
        )
        prune()
        self.assertEqual(
            list(LoginAttempt.objects.values_list("key", flat=True)), [key]
        )

    def test_https_only_hsts_does_not_cover_email_subdomains(self):
        response = self.client.get("/", secure=True)
        self.assertEqual(response["Strict-Transport-Security"], "max-age=604800")
        response = self.client.get("/", secure=False, HTTP_X_FORWARDED_PROTO="http")
        self.assertEqual(response.status_code, 301)
        self.assertNotIn("Strict-Transport-Security", response)
        self.assertFalse(settings.SECURE_HSTS_INCLUDE_SUBDOMAINS)
        self.assertFalse(settings.SECURE_HSTS_PRELOAD)

    def test_private_cache_and_cookie_defaults(self):
        cache = Path(settings.CACHES["newsletter"]["LOCATION"]).resolve()
        self.assertFalse(cache.is_relative_to(Path(settings.MEDIA_ROOT).resolve()))
        self.assertTrue(settings.SESSION_COOKIE_SECURE)
        self.assertTrue(settings.SESSION_COOKIE_HTTPONLY)
        self.assertTrue(settings.CSRF_COOKIE_SECURE)
        self.assertEqual(settings.SESSION_COOKIE_AGE, 1209600)

    def test_login_allows_browser_zoom(self):
        self.assertNotContains(
            self.client.get("/accounts/login/", secure=True), "user-scalable=no"
        )


class RendererSecurityTests(TestCase):
    def test_rich_text_and_image_descriptions_survive_the_security_patch(self):
        result = md_to_html(
            "## A heading\n\n**Useful text** and [a link](https://example.com/).\n\n![A dog beside a river](https://example.com/dog.jpg)"
        )
        self.assertIn("<h2", result)
        self.assertIn("<strong>Useful text</strong>", result)
        self.assertIn('href="https://example.com/"', result)
        self.assertIn('alt="A dog beside a river"', result)
        self.assertIn('src="https://example.com/dog.jpg"', result)

    def test_untrusted_scripts_event_handlers_and_javascript_links_are_not_executable(
        self,
    ):
        result = md_to_html(
            '<script>alert(1)</script><img src="https://example.com/a.jpg" onerror="alert(1)"><a href="javascript:alert(1)">Bad link</a>'
        )
        self.assertNotIn("<script", result)
        self.assertNotIn("onerror=", result)
        self.assertNotIn('href="javascript:', result)


class LoginMigrationTests(TransactionTestCase):
    def test_migration_preserves_content_visibility_consent_and_passwords(self):
        MigrationExecutor(connection).migrate([("selfhost", "0002_postvisibility")])
        try:
            owner = get_user_model().objects.create_user(
                username="paige", password="kept-password", notifications_on=True
            )
            post = Post.objects.create(
                owner=owner, title="Kept post", slug="kept", body="Kept text"
            )
            Comment.objects.create(post=post, body="Kept comment")
            PostVisibility.objects.create(post=post, status="hidden")
            NewsletterConsent.objects.create(
                owner=owner,
                email_hash="h" * 64,
                consent_text="Kept consent",
                privacy_version="kept",
            )
            before = {
                m._meta.label: list(m.objects.order_by("pk").values())
                for m in [Post, Comment, PostVisibility, NewsletterConsent]
            }
            password = owner.password
            for target in ["0003_loginattempt", "0002_postvisibility"]:
                MigrationExecutor(connection).migrate([("selfhost", target)])
                owner.refresh_from_db()
                self.assertEqual(owner.password, password)
                self.assertTrue(owner.notifications_on)
                self.assertEqual(
                    {
                        m._meta.label: list(m.objects.order_by("pk").values())
                        for m in [Post, Comment, PostVisibility, NewsletterConsent]
                    },
                    before,
                )
        finally:
            executor = MigrationExecutor(connection)
            executor.migrate(executor.loader.graph.leaf_nodes("selfhost"))
