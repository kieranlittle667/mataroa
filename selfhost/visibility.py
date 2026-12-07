"""Shared public visibility rules for the single-blog instance."""

from django.conf import settings
from django.db import connection
from django.utils import timezone

from main.models import Post

PRIVATE_STATUSES = ("hidden", "archived")


def public_posts(owner):
    return (
        Post.objects.filter(
            owner=owner,
            published_at__isnull=False,
            published_at__lte=timezone.now().date(),
        )
        .exclude(management_state__status__in=PRIVATE_STATUSES)
        .select_related("owner")
    )


def post_status(post):
    state = getattr(post, "management_state", None)
    if state and state.status in PRIVATE_STATUSES:
        return state.status
    if post.published_at is None:
        return "draft"
    if post.published_at > timezone.now().date():
        return "scheduled"
    return "published"


def newsletter_lock_id():
    return int.from_bytes(settings.CANONICAL_HOST.encode()[:7].ljust(7, b"0"), "big")


def lock_newsletter():
    # Bulk changes wait for any in-flight sender, using its existing instance lock.
    if connection.vendor == "postgresql":
        with connection.cursor() as cursor:
            cursor.execute("SELECT pg_advisory_xact_lock(%s)", [newsletter_lock_id()])
