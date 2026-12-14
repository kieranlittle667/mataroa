"""Confirmed subscriptions, immediate withdrawal and consent-limited delivery."""

import re
from datetime import timedelta
from email.utils import formataddr
from smtplib import SMTPRecipientsRefused
from urllib.parse import urljoin

from django import forms
from django.conf import settings
from django.core import mail, signing
from django.core.cache import caches
from django.db import IntegrityError, connection, transaction
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.template.loader import render_to_string
from django.urls import reverse
from django.utils import timezone
from django.utils.crypto import salted_hmac
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_http_methods

from main.models import Notification, NotificationRecord, Post, User
from main.text_processing import md_to_html
from selfhost.login import client_key
from selfhost.models import LoginAttempt, NewsletterConsent
from selfhost.visibility import PRIVATE_STATUSES, newsletter_lock_id

SALT = "selfhost.newsletter.confirm.v1"
# Posts dated further back than this are never mailed, so turning delivery or
# author notifications back on doesn't send a backlog of old posts.
CATCH_UP_DAYS = 7
CONSENT_TEXT = "I want email notifications of new posts from {title}, operated by {controller}. I can unsubscribe at any time."


class SubscribeForm(forms.Form):
    email = forms.EmailField(label="Email address", max_length=254)
    consent = forms.BooleanField(
        label="I want email notifications of new posts from this blog. I can unsubscribe at any time."
    )
    website = forms.CharField(required=False, widget=forms.HiddenInput)


def email_hash(email):
    return salted_hmac(
        "newsletter.email", email.strip().casefold(), algorithm="sha256"
    ).hexdigest()


def public_url(path):
    return "https://" + settings.CANONICAL_HOST + path


def newsletter_connection():
    if not settings.SELFHOST_MAIL_ENABLED:
        raise RuntimeError("Newsletter delivery is disabled")
    return mail.get_connection(settings.SELFHOST_NEWSLETTER_BACKEND)


def envelope(owner, subject, text, html=None, recipient=None, consent=None):
    message = mail.EmailMultiAlternatives(
        subject=subject,
        body=text,
        from_email=formataddr(
            (
                owner.blog_title or owner.username,
                owner.username + "@" + settings.CANONICAL_HOST,
            )
        ),
        to=[recipient],
        reply_to=[settings.SELFHOST_REPLY_TO],
    )
    if html:
        message.attach_alternative(html, "text/html")
    if consent:
        unsubscribe = public_url(
            reverse("notification_unsubscribe_key", args=[consent.unsubscribe_key])
        )
        message.extra_headers.update(
            {
                "List-Unsubscribe": "<" + unsubscribe + ">",
                "List-Unsubscribe-Post": "List-Unsubscribe=One-Click",
            }
        )
    return message


def confirmation_message(consent):
    owner = consent.owner
    token = signing.dumps(
        {"key": str(consent.unsubscribe_key), "owner": owner.pk}, salt=SALT
    )
    link = public_url(reverse("notification_confirm", args=[token]))
    title = owner.blog_title or owner.username
    text = (
        f"Confirm your email subscription to {title}.\n\n"
        f"Open this link, then choose Confirm subscription:\n{link}\n\n"
        "This link expires after 48 hours. You will not receive new-post emails until you confirm.\n\n"
        "If you did not request this, ignore this email. Pending requests are removed by the regular cleanup after expiry.\n\n"
        f"Privacy: {public_url('/privacy/')}\n"
    )
    return envelope(
        owner,
        "Confirm your subscription to " + title,
        text,
        recipient=consent.notification.email,
    )


def render_notice(request, heading, text, status=200):
    return render(
        request,
        "selfhost/newsletter_action.html",
        {"blog_user": request.blog_user, "heading": heading, "text": text},
        status=status,
    )


@require_http_methods(["GET", "POST"])
def subscribe(request):
    owner = request.blog_user
    if not owner.notifications_on or not settings.SELFHOST_MAIL_ENABLED:
        return redirect("index")
    form = SubscribeForm(request.POST if request.method == "POST" else None)
    wording = CONSENT_TEXT.format(
        title=owner.blog_title or owner.username,
        controller=settings.SELFHOST_PRIVACY_CONTROLLER_NAME,
    )
    form.fields["consent"].label = wording
    if request.method == "POST" and form.is_valid():
        # Opaque cache keys, no raw email/IP retained in the rate-limit store.
        digest = email_hash(form.cleaned_data["email"])
        cache = caches["newsletter"]
        key = "confirmation:" + digest
        # REMOTE_ADDR is the reverse proxy, so key on the reader's connection
        # the same way sign-in throttling does.
        ipkey = "ip:" + client_key(request)
        if form.cleaned_data["website"] or not cache.add(key, 1, 600):
            return render_notice(
                request,
                "Check your inbox",
                "If this address needs confirmation, we have sent a confirmation link.",
            )
        attempts = cache.get(ipkey, 0)
        if attempts >= 30:
            # No confirmation was sent, so allow this address to retry elsewhere.
            cache.delete(key)
            return render_notice(
                request,
                "Please try later",
                "Too many requests. Please try again in an hour.",
                429,
            )
        cache.set(ipkey, attempts + 1, 3600)
        address = form.cleaned_data["email"].strip()
        try:
            with transaction.atomic():
                # Serialise signups for this small, single-author instance.
                # Different app workers must not create duplicate pending requests.
                User.objects.select_for_update().get(pk=owner.pk)
                existing = Notification.objects.filter(
                    blog_user=owner, email__iexact=address
                ).first()
                if existing and existing.is_active:
                    return render_notice(
                        request,
                        "Check your inbox",
                        "If this address needs confirmation, we have sent a confirmation link.",
                    )
                if existing:
                    NewsletterConsent.objects.filter(
                        notification=existing, confirmed_at__isnull=True
                    ).delete()
                    existing.delete()
                notification = Notification.objects.create(
                    blog_user=owner, email=address, is_active=False
                )
                consent = NewsletterConsent.objects.create(
                    owner=owner,
                    notification=notification,
                    email_hash=digest,
                    consent_text=wording,
                    privacy_version=settings.SELFHOST_PRIVACY_VERSION,
                )
        except IntegrityError:
            return render_notice(
                request,
                "Check your inbox",
                "If this address needs confirmation, we have sent a confirmation link.",
            )
        try:
            if (
                newsletter_connection().send_messages([confirmation_message(consent)])
                != 1
            ):
                raise RuntimeError("Confirmation was not accepted")
        except Exception:
            notification.delete()
            consent.delete()
            cache.delete(key)
            return render_notice(
                request,
                "Email unavailable",
                "We could not send the confirmation. Please try again later.",
                503,
            )
        return render_notice(
            request,
            "Check your inbox",
            "Open the confirmation email to finish subscribing. No new-post emails will be sent before you confirm.",
        )
    return render(
        request,
        "selfhost/newsletter_subscribe.html",
        {"blog_user": owner, "form": form},
    )


@require_http_methods(["GET", "POST"])
def confirm(request, token):
    try:
        payload = signing.loads(token, salt=SALT, max_age=48 * 3600)
        consent = get_object_or_404(
            NewsletterConsent,
            unsubscribe_key=payload["key"],
            owner=request.blog_user,
            owner_id=payload["owner"],
            withdrawn_at__isnull=True,
        )
    except (signing.BadSignature, KeyError, ValueError):
        raise Http404 from None
    if not consent.notification_id:
        raise Http404
    if request.method == "POST":
        with transaction.atomic():
            consent = NewsletterConsent.objects.select_for_update().get(pk=consent.pk)
            if consent.withdrawn_at or not consent.notification_id:
                raise Http404
            if not consent.confirmed_at:
                consent.confirmed_at = timezone.now()
                consent.save(update_fields=["confirmed_at"])
            Notification.objects.filter(pk=consent.notification_id).update(
                is_active=True
            )
        return render_notice(
            request,
            "Subscription confirmed",
            "You will receive email notifications of new posts. You can unsubscribe at any time.",
        )
    return render(
        request,
        "selfhost/newsletter_action.html",
        {
            "blog_user": request.blog_user,
            "heading": "Confirm subscription",
            "text": "Choose Confirm subscription to receive new-post emails.",
            "button": "Confirm subscription",
        },
    )


@csrf_exempt
@require_http_methods(["GET", "POST"])
def unsubscribe(request, unsubscribe_key):
    # GET is a confirmation page; mail-client one-click POST is token-authorised.
    consent = get_object_or_404(
        NewsletterConsent, unsubscribe_key=unsubscribe_key, owner=request.blog_user
    )
    if request.method == "POST":
        with transaction.atomic():
            consent = NewsletterConsent.objects.select_for_update().get(pk=consent.pk)
            if consent.notification_id:
                consent.notification.delete()  # Removes the clear-text address from the active database.
                consent.notification = None
            if not consent.withdrawn_at:
                consent.withdrawn_at = timezone.now()
                consent.save(update_fields=["withdrawn_at", "notification"])
        return render_notice(
            request, "Unsubscribed", "You will not receive further new-post emails."
        )
    return render(
        request,
        "selfhost/newsletter_action.html",
        {
            "blog_user": request.blog_user,
            "heading": "Unsubscribe",
            "text": "Choose Unsubscribe to stop new-post emails. No login is required.",
            "button": "Unsubscribe",
        },
    )


def post_message(post, consent):
    unsubscribe_url = public_url(
        reverse("notification_unsubscribe_key", args=[consent.unsubscribe_key])
    )
    post_url = public_url(post.url_path)
    text = f"{post.owner.blog_title} has published:\n\n{post.title}\n\n{post_url}\n\n{post.body}\n\nUnsubscribe: {unsubscribe_url}\nPrivacy: {public_url('/privacy/')}\n"
    body = md_to_html(post.body)
    body = re.sub(
        r'(?P<attr>href|src)="(?P<url>[^"<>]+)"',
        lambda m: m["attr"] + '="' + urljoin(public_url("/"), m["url"]) + '"',
        body,
    )
    html = render_to_string(
        "selfhost/newsletter_email.html",
        {
            "blog_title": post.owner.blog_title,
            "post_title": post.title,
            "post_body_html": body,
            "post_url": post_url,
            "unsubscribe_url": unsubscribe_url,
            "published_date": post.published_at.isoformat(),
            "privacy_url": public_url("/privacy/"),
            "contact_address": settings.SELFHOST_REPLY_TO,
        },
    )
    return envelope(
        post.owner, post.title, text, html, consent.notification.email, consent
    )


def prune():
    now = timezone.now()
    LoginAttempt.objects.filter(window_started__lt=now - timedelta(days=1)).delete()
    pending = NewsletterConsent.objects.filter(
        confirmed_at__isnull=True, requested_at__lt=now - timedelta(hours=48)
    )
    for record in pending:
        if record.notification_id:
            record.notification.delete()
        record.delete()
    NewsletterConsent.objects.filter(
        withdrawn_at__lt=now - timedelta(days=365)
    ).delete()
    NotificationRecord.objects.filter(
        post__broadcasted_at__isnull=False, sent_at__lt=now - timedelta(days=90)
    ).delete()


def publication_today():
    current = timezone.now()
    # Upstream uses naive local datetimes; also support timezone-aware settings.
    return (
        timezone.localtime(current).date()
        if timezone.is_aware(current)
        else current.date()
    )


def send_due(dryrun=True, limit=100):
    if not dryrun:
        prune()
    if not settings.SELFHOST_MAIL_ENABLED:
        return {"sent": 0, "disabled": True}
    # One sender per instance, including concurrent manual runs. No schema change to posts.
    lock = newsletter_lock_id()
    if connection.vendor == "postgresql":
        with connection.cursor() as cursor:
            cursor.execute("SELECT pg_try_advisory_lock(%s)", [lock])
            if not cursor.fetchone()[0]:
                return {"sent": 0, "busy": True}
    sent = 0
    failed = 0
    try:
        today = publication_today()
        posts = (
            Post.objects.filter(
                owner__notifications_on=True,
                broadcasted_at__isnull=True,
                published_at__lte=today,
                published_at__gte=today - timedelta(days=CATCH_UP_DAYS),
            )
            .exclude(management_state__status__in=PRIVATE_STATUSES)
            .exclude(management_state__suppress_newsletter=True)
            .select_related("owner")
            .order_by("published_at", "pk")
        )
        for post in posts:
            complete = True
            subscribers = NewsletterConsent.objects.filter(
                owner=post.owner,
                confirmed_at__isnull=False,
                withdrawn_at__isnull=True,
                notification__is_active=True,
            ).select_related("notification")
            for consent in subscribers:
                if NotificationRecord.objects.filter(
                    post=post, notification=consent.notification, sent_at__isnull=False
                ).exists():
                    continue
                if dryrun:
                    continue
                if sent >= limit:
                    return {"sent": sent, "failed": failed, "limit_reached": True}
                retry_key = f"delivery-retry:{post.pk}:{consent.unsubscribe_key}"
                if caches["newsletter"].get(retry_key):
                    complete = False
                    continue
                # Recheck withdrawal immediately before sending.
                if not Notification.objects.filter(
                    pk=consent.notification_id, is_active=True
                ).exists():
                    continue
                record, _ = NotificationRecord.objects.get_or_create(
                    post=post,
                    notification=consent.notification,
                    defaults={"sent_at": None},
                )
                try:
                    if (
                        newsletter_connection().send_messages(
                            [post_message(post, consent)]
                        )
                        != 1
                    ):
                        raise RuntimeError("SMTP did not accept message")
                    record.sent_at = timezone.now()
                    record.save(update_fields=["sent_at"])
                    sent += 1
                except SMTPRecipientsRefused:
                    record.delete()
                    complete = False
                    failed += 1
                    # A rejected address must not block readers or be retried each minute.
                    caches["newsletter"].set(retry_key, True, 3600)
                    continue
                except Exception:
                    record.delete()
                    complete = False
                    raise
            if not dryrun and complete:
                Post.objects.filter(pk=post.pk).update(broadcasted_at=timezone.now())
        return {"sent": sent, "failed": failed, "dryrun": dryrun}
    finally:
        if connection.vendor == "postgresql":
            with connection.cursor() as cursor:
                cursor.execute("SELECT pg_advisory_unlock(%s)", [lock])


@require_http_methods(["GET", "POST"])
def unsubscribe_by_email(request):
    class UnsubscribeForm(forms.Form):
        email = forms.EmailField(label="Email address", max_length=254)

    form = UnsubscribeForm(request.POST if request.method == "POST" else None)
    if request.method == "POST" and form.is_valid():
        with transaction.atomic():
            notifications = Notification.objects.filter(
                blog_user=request.blog_user,
                email__iexact=form.cleaned_data["email"].strip(),
            )
            NewsletterConsent.objects.filter(
                notification__in=notifications, withdrawn_at__isnull=True
            ).update(withdrawn_at=timezone.now())
            notifications.delete()
        return render_notice(
            request,
            "Unsubscribed",
            "If this address was subscribed, it will not receive further new-post emails.",
        )
    return render(
        request,
        "selfhost/newsletter_unsubscribe.html",
        {"blog_user": request.blog_user, "form": form},
    )
