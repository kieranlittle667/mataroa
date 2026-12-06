from email.utils import parseaddr

from django.conf import settings
from django.core.exceptions import ImproperlyConfigured
from django.core.mail.backends.smtp import EmailBackend as SMTPBackend


class EmailBackend(SMTPBackend):
    """Newsletter-only SMTP with an explicit per-instance delivery switch."""

    def send_messages(self, email_messages):
        if not settings.SELFHOST_MAIL_ENABLED:
            raise ImproperlyConfigured("Newsletter delivery is disabled")
        for message in email_messages:
            sender = parseaddr(message.from_email)[1]
            if sender.rsplit("@", 1)[-1].lower() != settings.CANONICAL_HOST:
                raise ImproperlyConfigured(
                    "Newsletter sender must use the public blog domain"
                )
            message.reply_to = [settings.SELFHOST_REPLY_TO]
        return super().send_messages(email_messages)
