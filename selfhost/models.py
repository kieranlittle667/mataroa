import uuid

from django.conf import settings
from django.db import models
from django.utils import timezone


class NewsletterConsent(models.Model):
    owner = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    notification = models.OneToOneField(
        "main.Notification",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="newsletter_consent",
    )
    email_hash = models.CharField(max_length=64, db_index=True)
    unsubscribe_key = models.UUIDField(default=uuid.uuid4, unique=True)
    requested_at = models.DateTimeField(default=timezone.now)
    confirmed_at = models.DateTimeField(null=True, blank=True)
    withdrawn_at = models.DateTimeField(null=True, blank=True)
    consent_text = models.TextField()
    privacy_version = models.CharField(max_length=40)


class PostVisibility(models.Model):
    class Status(models.TextChoices):
        VISIBLE = "visible", "Visible"
        HIDDEN = "hidden", "Hidden"
        ARCHIVED = "archived", "Archived"

    post = models.OneToOneField(
        "main.Post", on_delete=models.CASCADE, related_name="management_state"
    )
    status = models.CharField(
        max_length=8, choices=Status.choices, default=Status.VISIBLE
    )
    suppress_newsletter = models.BooleanField(default=False)


class LoginAttempt(models.Model):
    key = models.CharField(max_length=64, primary_key=True)
    failures = models.PositiveIntegerField(default=0)
    window_started = models.DateTimeField(default=timezone.now, db_index=True)
