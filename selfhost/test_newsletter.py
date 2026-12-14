import re
from datetime import UTC, datetime, timedelta
from smtplib import SMTPRecipientsRefused
from unittest.mock import patch

from django.core import mail, signing
from django.core.cache import caches
from django.core.exceptions import ImproperlyConfigured
from django.core.management import get_commands
from django.db import IntegrityError
from django.test import Client, TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from main.models import Notification, NotificationRecord, Post, User
from selfhost.mail_backend import EmailBackend
from selfhost.models import NewsletterConsent
from selfhost.newsletter import (
    SALT,
    email_hash,
    post_message,
    prune,
    publication_today,
    send_due,
)

HOST = {"HTTP_HOST": "blogtest.kieranl.me", "HTTP_X_FORWARDED_PROTO": "https"}
CACHE = {
    "default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"},
    "newsletter": {
        "BACKEND": "django.core.cache.backends.locmem.LocMemCache",
        "LOCATION": "newsletter-tests",
    },
}


@override_settings(
    SELFHOST_MAIL_ENABLED=True,
    SELFHOST_NEWSLETTER_BACKEND="django.core.mail.backends.locmem.EmailBackend",
    SELFHOST_REPLY_TO="paige@blogtest.kieranl.me",
    SELFHOST_PRIVACY_CONTROLLER_NAME="Test Operator",
    CACHES=CACHE,
)
class NewsletterTests(TestCase):
    def setUp(self):
        caches["newsletter"].clear()
        self.owner = User.objects.create_user(
            username="paige",
            password="unchanged-password",
            email="private-owner@example.invalid",
            blog_title="Test Blog",
            custom_domain="blogtest.kieranl.me",
            notifications_on=True,
        )
        self.client = Client(**HOST)
        self.today = timezone.now().date()

    def signup(self, email="reader@example.com"):
        return self.client.post("/newsletter/", {"email": email, "consent": "on"})

    def confirmed(self, email="reader@example.com"):
        n = Notification.objects.create(
            blog_user=self.owner, email=email, is_active=True
        )
        return NewsletterConsent.objects.create(
            owner=self.owner,
            notification=n,
            email_hash=email_hash(email),
            confirmed_at=timezone.now(),
            consent_text="Exact reviewed consent wording",
            privacy_version="test-v1",
        )

    def test_unchecked_explicit_consent_required(self):
        r = self.client.get("/newsletter/")
        self.assertContains(r, "Test Operator")
        self.assertContains(r, "/privacy/")
        self.assertNotIn('name="consent" checked', r.content.decode())
        self.client.post("/newsletter/", {"email": "reader@example.com"})
        self.assertFalse(Notification.objects.exists())

    def test_signup_confirms_only_after_valid_post_and_records_wording(self):
        self.assertEqual(self.signup().status_code, 200)
        n = Notification.objects.get()
        self.assertFalse(n.is_active)
        c = NewsletterConsent.objects.get()
        self.assertIn("Test Operator", c.consent_text)
        self.assertIn("Test Blog", c.consent_text)
        self.assertIsNone(c.confirmed_at)
        message = mail.outbox[0]
        self.assertIn("\n\n", message.body)
        self.assertEqual(message.reply_to, ["paige@blogtest.kieranl.me"])
        self.assertNotIn(self.owner.email, message.message().as_string())
        url = re.search(
            r"https://[^\s]+/newsletter/confirm/[^\s]+", message.body
        ).group(0)
        self.assertEqual(self.client.get(url).status_code, 200)
        n.refresh_from_db()
        self.assertFalse(n.is_active)
        self.assertEqual(self.client.post(url).status_code, 200)
        n.refresh_from_db()
        c.refresh_from_db()
        self.assertTrue(n.is_active)
        self.assertIsNotNone(c.confirmed_at)

    def test_confirmation_is_owner_scoped_and_expires(self):
        self.signup()
        c = NewsletterConsent.objects.get()
        token = signing.dumps(
            {"key": str(c.unsubscribe_key), "owner": self.owner.pk + 1}, salt=SALT
        )
        self.assertEqual(
            self.client.post(reverse("notification_confirm", args=[token])).status_code,
            404,
        )
        with patch(
            "django.core.signing.time.time",
            return_value=timezone.now().timestamp() + 49 * 3600,
        ):
            token_url = re.search(
                r"https://[^\s]+/newsletter/confirm/[^\s]+", mail.outbox[0].body
            ).group(0)
            self.assertEqual(self.client.post(token_url).status_code, 404)

    def test_signup_rate_limit_and_failure_do_not_activate(self):
        self.signup()
        self.signup()
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(Notification.objects.filter(is_active=True).count(), 0)

    def test_signup_limit_is_per_reader_connection_not_shared_proxy(self):
        for number in range(30):
            self.client.post(
                "/newsletter/",
                {"email": f"reader{number}@example.com", "consent": "on"},
                HTTP_X_REAL_IP="198.51.100.50",
            )
        blocked = self.client.post(
            "/newsletter/",
            {"email": "reader-blocked@example.com", "consent": "on"},
            HTTP_X_REAL_IP="198.51.100.50",
        )
        self.assertEqual(blocked.status_code, 429)
        other = self.client.post(
            "/newsletter/",
            {"email": "reader-blocked@example.com", "consent": "on"},
            HTTP_X_REAL_IP="198.51.100.51",
        )
        self.assertEqual(other.status_code, 200)
        self.assertEqual(len(mail.outbox), 31)
        self.assertEqual(mail.outbox[-1].to, ["reader-blocked@example.com"])

    def test_failed_confirmation_does_not_keep_pending_address(self):
        with patch(
            "selfhost.newsletter.newsletter_connection",
            side_effect=OSError("unavailable"),
        ):
            self.assertEqual(self.signup().status_code, 503)
        self.assertFalse(Notification.objects.exists())
        self.assertFalse(NewsletterConsent.objects.exists())

    def test_get_unsubscribe_is_safe_and_post_is_one_click_without_csrf(self):
        c = self.confirmed()
        url = reverse("notification_unsubscribe_key", args=[c.unsubscribe_key])
        self.client.get(url)
        self.assertTrue(Notification.objects.get().is_active)
        client = Client(enforce_csrf_checks=True, **HOST)
        self.assertEqual(
            client.post(url, {"List-Unsubscribe": "One-Click"}).status_code, 200
        )
        c.refresh_from_db()
        self.assertIsNotNone(c.withdrawn_at)
        self.assertIsNone(c.notification_id)
        self.assertFalse(Notification.objects.exists())
        self.assertNotIn(
            "reader@example.com", str(list(NewsletterConsent.objects.values()))
        )
        self.assertEqual(client.post(url).status_code, 200)

    def test_email_form_also_records_withdrawal_and_removes_address(self):
        c = self.confirmed()
        self.assertEqual(
            self.client.post(
                "/newsletter/unsubscribe/", {"email": "reader@example.com"}
            ).status_code,
            200,
        )
        c.refresh_from_db()
        self.assertIsNotNone(c.withdrawn_at)
        self.assertIsNone(c.notification_id)

    def test_unsubscribe_does_not_affect_other_owner(self):
        other = User.objects.create_user(username="other")
        n = Notification.objects.create(blog_user=other, email="other@example.com")
        c = NewsletterConsent.objects.create(
            owner=other,
            notification=n,
            email_hash=email_hash(n.email),
            consent_text="Other",
            privacy_version="other",
        )
        self.assertEqual(
            self.client.post(
                reverse("notification_unsubscribe_key", args=[c.unsubscribe_key])
            ).status_code,
            404,
        )
        self.assertTrue(Notification.objects.filter(pk=n.pk).exists())

    def test_sender_includes_public_reply_and_valid_unsubscribe_headers(self):
        c = self.confirmed()
        p = Post.objects.create(
            owner=self.owner,
            title="New post",
            slug="new-post",
            body="[Read](/about/)\n\n![Image](/images/example.jpeg)",
            published_at=self.today - timedelta(days=1),
        )
        m = post_message(p, c)
        self.assertEqual(m.from_email, "Test Blog <paige@blogtest.kieranl.me>")
        self.assertEqual(m.reply_to, ["paige@blogtest.kieranl.me"])
        self.assertTrue(m.extra_headers["List-Unsubscribe"].startswith("<https://"))
        self.assertEqual(
            m.extra_headers["List-Unsubscribe-Post"], "List-Unsubscribe=One-Click"
        )
        self.assertIn(
            "https://blogtest.kieranl.me/images/example.jpeg", m.alternatives[0].content
        )
        self.assertNotIn(self.owner.email, m.message().as_string())
        self.assertIn("https://blogtest.kieranl.me/privacy/", m.alternatives[0].content)

    def test_only_confirmed_readers_and_new_due_posts_receive_mail_once(self):
        c = self.confirmed()
        Notification.objects.create(
            blog_user=self.owner, email="legacy-no-proof@example.com"
        )
        pending = Notification.objects.create(
            blog_user=self.owner, email="pending@example.com", is_active=False
        )
        NewsletterConsent.objects.create(
            owner=self.owner,
            notification=pending,
            email_hash=email_hash(pending.email),
            consent_text="Pending",
            privacy_version="test",
        )
        Post.objects.create(
            owner=self.owner,
            title="Imported",
            slug="imported",
            body="old",
            published_at=self.today - timedelta(days=5),
            broadcasted_at=timezone.now(),
        )
        Post.objects.create(
            owner=self.owner, title="Draft", slug="draft", published_at=None
        )
        Post.objects.create(
            owner=self.owner,
            title="Future",
            slug="future",
            published_at=self.today + timedelta(days=1),
        )
        due = Post.objects.create(
            owner=self.owner,
            title="Due",
            slug="due",
            body="new",
            published_at=self.today - timedelta(days=3),
        )
        self.assertEqual(send_due(True)["sent"], 0)
        self.assertEqual(len(mail.outbox), 0)
        self.assertEqual(send_due(False)["sent"], 1)
        self.assertEqual(mail.outbox[0].to, [c.notification.email])
        self.assertEqual(send_due(False)["sent"], 0)
        due.refresh_from_db()
        self.assertIsNotNone(due.broadcasted_at)

    def test_failure_retries_unsent_post_next_day_and_deduplicates_success(self):
        self.confirmed()
        due = Post.objects.create(
            owner=self.owner,
            title="Due",
            slug="due",
            body="new",
            published_at=self.today - timedelta(days=3),
        )
        with (
            patch(
                "selfhost.newsletter.newsletter_connection",
                side_effect=OSError("temporary"),
            ),
            self.assertRaises(OSError),
        ):
            send_due(False)
        self.assertFalse(NotificationRecord.objects.exists())
        due.refresh_from_db()
        self.assertIsNone(due.broadcasted_at)
        self.assertEqual(send_due(False)["sent"], 1)

    @override_settings(SELFHOST_MAIL_ENABLED=False)
    def test_disabled_delivery_never_connects(self):
        self.confirmed()
        Post.objects.create(
            owner=self.owner,
            title="Due",
            slug="due",
            published_at=self.today - timedelta(days=1),
        )
        with patch("selfhost.newsletter.newsletter_connection") as connection:
            self.assertTrue(send_due(False)["disabled"])
            connection.assert_not_called()
        self.assertEqual(self.client.get("/newsletter/").status_code, 302)

    def test_pending_and_withdrawn_retention_is_enforced(self):
        n = Notification.objects.create(
            blog_user=self.owner, email="expired@example.com", is_active=False
        )
        NewsletterConsent.objects.create(
            owner=self.owner,
            notification=n,
            email_hash=email_hash(n.email),
            requested_at=timezone.now() - timedelta(hours=49),
            consent_text="Pending",
            privacy_version="test",
        )
        old = NewsletterConsent.objects.create(
            owner=self.owner,
            email_hash=email_hash("withdrawn@example.com"),
            confirmed_at=timezone.now() - timedelta(days=400),
            withdrawn_at=timezone.now() - timedelta(days=366),
            consent_text="Old",
            privacy_version="test",
        )
        prune()
        self.assertFalse(Notification.objects.exists())
        self.assertFalse(NewsletterConsent.objects.filter(pk=old.pk).exists())

    def test_command_uses_guarded_selfhost_sender(self):
        self.assertEqual(get_commands()["processnotifications"], "selfhost")

    def test_duplicate_signup_race_does_not_leave_orphans_or_send(self):
        with patch(
            "selfhost.newsletter.NewsletterConsent.objects.create",
            side_effect=IntegrityError,
        ):
            self.assertEqual(self.signup().status_code, 200)
        self.assertFalse(Notification.objects.exists())
        self.assertFalse(NewsletterConsent.objects.exists())
        self.assertEqual(len(mail.outbox), 0)

    def test_completed_delivery_records_expire_but_retry_evidence_survives(self):
        consent = self.confirmed()
        done = Post.objects.create(
            owner=self.owner,
            title="Done",
            slug="done",
            published_at=self.today - timedelta(days=100),
            broadcasted_at=timezone.now(),
        )
        pending = Post.objects.create(
            owner=self.owner,
            title="Pending",
            slug="retry-pending",
            published_at=self.today - timedelta(days=100),
        )
        stale = timezone.now() - timedelta(days=91)
        NotificationRecord.objects.create(
            post=done, notification=consent.notification, sent_at=stale
        )
        keep = NotificationRecord.objects.create(
            post=pending, notification=consent.notification, sent_at=stale
        )
        prune()
        self.assertEqual(
            list(NotificationRecord.objects.values_list("pk", flat=True)), [keep.pk]
        )

    @override_settings(SELFHOST_MAIL_ENABLED=False)
    def test_paused_delivery_still_cleans_pending_requests(self):
        n = Notification.objects.create(
            blog_user=self.owner, email="expired@example.com", is_active=False
        )
        NewsletterConsent.objects.create(
            owner=self.owner,
            notification=n,
            email_hash=email_hash(n.email),
            requested_at=timezone.now() - timedelta(hours=49),
            consent_text="Pending",
            privacy_version="test",
        )
        self.assertTrue(send_due(False)["disabled"])
        self.assertFalse(Notification.objects.exists())
        self.assertFalse(NewsletterConsent.objects.exists())

    def test_real_backend_rejects_private_sender_before_smtp(self):
        message = mail.EmailMessage(
            "Test", "Body", self.owner.email, ["reader@example.com"]
        )
        with patch("django.core.mail.backends.smtp.EmailBackend.send_messages") as smtp:
            with self.assertRaises(ImproperlyConfigured):
                EmailBackend().send_messages([message])
            smtp.assert_not_called()

    def test_real_backend_forces_public_reply_address(self):
        message = mail.EmailMessage(
            "Test",
            "Body",
            "paige@blogtest.kieranl.me",
            ["reader@example.com"],
            reply_to=[self.owner.email],
        )
        with patch(
            "django.core.mail.backends.smtp.EmailBackend.send_messages", return_value=1
        ) as smtp:
            self.assertEqual(EmailBackend().send_messages([message]), 1)
        smtp.assert_called_once()
        self.assertEqual(message.reply_to, ["paige@blogtest.kieranl.me"])

    def test_confirmation_post_requires_csrf(self):
        self.signup()
        url = re.search(
            r"https://[^\s]+/newsletter/confirm/[^\s]+", mail.outbox[0].body
        ).group(0)
        client = Client(enforce_csrf_checks=True, **HOST)
        self.assertEqual(client.post(url).status_code, 403)
        self.assertFalse(Notification.objects.get().is_active)

    def test_rejected_recipient_does_not_block_other_readers_or_repeat_success(self):
        self.confirmed("a-rejected@example.com")
        self.confirmed("b-reader@example.com")
        due = Post.objects.create(
            owner=self.owner,
            title="Due",
            slug="rejected-recipient",
            body="new",
            published_at=self.today - timedelta(days=1),
        )

        class Provider:
            rejected_attempts = 0

            def send_messages(self, messages):
                if messages[0].to == ["a-rejected@example.com"]:
                    self.rejected_attempts += 1
                    raise SMTPRecipientsRefused(
                        {"a-rejected@example.com": (550, b"Suppressed")}
                    )
                return mail.get_connection(
                    "django.core.mail.backends.locmem.EmailBackend"
                ).send_messages(messages)

        provider = Provider()
        with patch("selfhost.newsletter.newsletter_connection", return_value=provider):
            first = send_due(False)
            self.assertEqual(first["sent"], 1)
            self.assertEqual(first["failed"], 1)
            self.assertEqual(send_due(False)["sent"], 0)
            self.assertEqual(provider.rejected_attempts, 1)
        self.assertEqual(len(mail.outbox), 1)
        due.refresh_from_db()
        self.assertIsNone(due.broadcasted_at)

    def test_old_unsent_posts_are_not_mailed_as_a_backlog(self):
        self.confirmed()
        old = Post.objects.create(
            owner=self.owner,
            title="Written while notifications were off",
            slug="old-unsent",
            body="old",
            published_at=publication_today() - timedelta(days=30),
        )
        Post.objects.create(
            owner=self.owner,
            title="Recent",
            slug="recent",
            body="new",
            published_at=publication_today() - timedelta(days=7),
        )
        self.assertEqual(send_due(False)["sent"], 1)
        self.assertEqual([m.subject for m in mail.outbox], ["Recent"])
        old.refresh_from_db()
        self.assertIsNone(old.broadcasted_at)

    def test_publish_sends_on_next_run_and_edit_does_not_resend(self):
        self.confirmed()
        post = Post.objects.create(
            owner=self.owner,
            title="Publish now",
            slug="publish-now",
            body="New post",
            published_at=None,
        )
        self.assertEqual(send_due(False)["sent"], 0)
        post.published_at = publication_today()
        post.save(update_fields=["published_at"])
        self.assertEqual(send_due(False)["sent"], 1)
        post.body = "An edit after sending"
        post.save(update_fields=["body"])
        self.assertEqual(send_due(False)["sent"], 0)
        self.assertEqual(len(mail.outbox), 1)

    def test_scheduled_post_waits_for_its_publication_date(self):
        self.confirmed()
        tomorrow = publication_today() + timedelta(days=1)
        Post.objects.create(
            owner=self.owner,
            title="Scheduled",
            slug="scheduled-new",
            body="Scheduled post",
            published_at=tomorrow,
        )
        self.assertEqual(send_due(False)["sent"], 0)
        with patch("selfhost.newsletter.publication_today", return_value=tomorrow):
            self.assertEqual(send_due(False)["sent"], 1)
        self.assertEqual(send_due(False)["sent"], 0)

    @override_settings(TIME_ZONE="Europe/London", USE_TZ=True)
    def test_publication_date_uses_uk_day_across_summer_midnight(self):
        self.confirmed()
        instant = datetime(2026, 6, 20, 23, 30, tzinfo=UTC)
        Post.objects.create(
            owner=self.owner,
            title="UK date",
            slug="uk-midnight",
            body="Published after midnight UK time",
            published_at=datetime(2026, 6, 21).date(),
        )
        with patch("selfhost.newsletter.timezone.now", return_value=instant):
            self.assertEqual(send_due(False)["sent"], 1)

    def test_small_batches_resume_without_repeating_successful_recipients(self):
        for address in ["a@example.com", "b@example.com", "c@example.com"]:
            self.confirmed(address)
        post = Post.objects.create(
            owner=self.owner,
            title="Batched",
            slug="batched-new",
            body="One post",
            published_at=publication_today(),
        )
        self.assertEqual(send_due(False, limit=1)["sent"], 1)
        post.refresh_from_db()
        self.assertIsNone(post.broadcasted_at)
        self.assertEqual(send_due(False, limit=1)["sent"], 1)
        self.assertEqual(send_due(False, limit=1)["sent"], 1)
        self.assertEqual(send_due(False, limit=1)["sent"], 0)
        self.assertEqual(
            {m.to[0] for m in mail.outbox},
            {"a@example.com", "b@example.com", "c@example.com"},
        )
        self.assertEqual(len(mail.outbox), 3)
        post.refresh_from_db()
        self.assertIsNotNone(post.broadcasted_at)
