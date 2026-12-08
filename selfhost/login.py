"""Throttle failed sign-ins without challenging public readers."""

import math
from contextlib import suppress
from datetime import timedelta
from ipaddress import ip_address

from django.contrib.auth.views import LoginView
from django.db import transaction
from django.shortcuts import render
from django.utils import timezone
from django.utils.crypto import salted_hmac
from django.utils.decorators import method_decorator
from django.views.decorators.cache import never_cache
from django.views.decorators.csrf import csrf_protect
from django.views.decorators.debug import sensitive_post_parameters

from selfhost.cloudflare_ips import CLOUDFLARE_NETWORKS
from selfhost.models import LoginAttempt

LIMIT = 5
WINDOW = timedelta(minutes=10)


def client_key(request):
    # The web container has no public port. Its NPM proxy overwrites X-Real-IP,
    # so arbitrary X-Forwarded-For and CF-Connecting-IP headers cannot bypass this.
    try:
        source = ip_address(
            request.META.get(
                "HTTP_X_REAL_IP", request.META.get("REMOTE_ADDR", "127.0.0.1")
            )
        )
    except ValueError:
        source = ip_address(request.META.get("REMOTE_ADDR", "127.0.0.1"))
    if any(source in network for network in CLOUDFLARE_NETWORKS):
        with suppress(ValueError):
            source = ip_address(request.META.get("HTTP_CF_CONNECTING_IP", ""))
    return salted_hmac(
        "selfhost.login.connection.v1", str(source), algorithm="sha256"
    ).hexdigest()


def record_failure(key):
    now = timezone.now()
    with transaction.atomic():
        row, _ = LoginAttempt.objects.get_or_create(key=key)
        row = LoginAttempt.objects.select_for_update().get(pk=row.pk)
        if now - row.window_started >= WINDOW:
            row.failures = 0
            row.window_started = now
        row.failures += 1
        row.save(update_fields=["failures", "window_started"])
    LoginAttempt.objects.filter(window_started__lt=now - timedelta(days=1)).delete()


class ProtectedLogin(LoginView):
    @method_decorator(sensitive_post_parameters())
    @method_decorator(csrf_protect)
    @method_decorator(never_cache)
    def dispatch(self, request, *args, **kwargs):
        if request.method == "POST":
            row = LoginAttempt.objects.filter(pk=client_key(request)).first()
            if row and row.failures >= LIMIT:
                remaining = (
                    row.window_started + WINDOW - timezone.now()
                ).total_seconds()
                if remaining > 0:
                    response = render(
                        request,
                        self.template_name,
                        {
                            "form": self.get_form_class()(request=request),
                            "login_throttled": True,
                        },
                        status=429,
                    )
                    response["Retry-After"] = str(max(1, math.ceil(remaining)))
                    return response
        return super().dispatch(request, *args, **kwargs)

    def form_invalid(self, form):
        record_failure(client_key(self.request))
        return super().form_invalid(form)

    def form_valid(self, form):
        LoginAttempt.objects.filter(pk=client_key(self.request)).delete()
        return super().form_valid(form)
