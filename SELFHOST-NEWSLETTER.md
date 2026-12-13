# Email subscriptions

Email delivery is off by default. This fork uses a separate newsletter backend;
password reset, export and other application emails still use the dummy backend.
Enable subscriptions only after reviewing the public privacy notice, sender,
provider settings and recipients. Historical imports must have mail disabled.

## Configuration

Set these privately in the instance environment:

- `SELFHOST_MAIL_ENABLED=true`
- `SELFHOST_PRIVACY_CONTROLLER_NAME`: the reviewed public operator name
- `SELFHOST_REPLY_TO`: a monitored address at the instance's `DOMAIN`
- `EMAIL_HOST_USER` and `EMAIL_HOST_PASSWORD`: dedicated SMTP2GO credentials

The SMTP endpoint is `mail-eu2.smtp2go.com:587` with STARTTLS. Turn off open and
click tracking, auditing and email archiving for the dedicated SMTP user. Restrict
its permitted sender to the blog address. Keep credentials out of Git and logs.
Changing the environment requires recreating the web container with the existing
Compose project, database volume and media mounts preserved.

## Subscribing and delivery

`/newsletter/` requires an unchecked consent checkbox and email confirmation.
Confirmation expires after 48 hours. Opening the link doesn't activate delivery;
the reader must choose Confirm subscription. Unsubscribe links need no login and
support mail clients' one-click POST requests. Ordinary GET requests show a
confirmation page, so link scanners don't change subscriptions.

The reader-facing sender and reply address use the public blog domain. The
operator's account email isn't used in notification headers. A private forwarding
address must stay in the mail provider settings, outside this repository. When
replying manually, use the public blog sender through SMTP; replying from a
personal Outlook sender can reveal that address.

Preview work without sending:

    python manage.py processnotifications

For an approved scheduled run:

    python manage.py processnotifications --no-dryrun --limit 100

Run the background sender once a minute. Published posts dated within the last
seven days in Europe/London and without a completed broadcast are due. Older
posts are never mailed, so turning delivery or author notifications back on
after a break doesn't send a backlog. Drafts stay private;
future-dated posts become due on their publication date. Saving a post does not
wait for SMTP delivery, and editing a completed broadcast does not resend it.
Imported posts already marked as broadcast aren't resent. New readers need recorded confirmation; legacy subscriber
rows without consent proof aren't mailed. Successful deliveries are skipped on
retry. A recipient rejection doesn't stop other readers. Its next attempt is delayed
by an hour while the shared retry cache is available, and needs operator review.
A crash after SMTP acceptance can still cause a duplicate; SMTP delivery isn't
an exactly-once operation.

## Retention and requests

A real scheduled run also removes expired pending requests, even while newsletter
delivery is paused. Remove unconfirmed requests after 48 hours, withdrawal evidence
after 365 days, and completed-post delivery records after 90 days. The regular
background run sets the cleanup frequency. Withdrawal evidence contains a keyed email hash,
consent wording and dates, rather than the clear-text subscription address.

Review SMTP2GO bounces, complaints and suppressions. Remove failed subscriptions
through the blog's unsubscribe route when appropriate; don't remove a provider's
complaint suppression merely to force delivery. Provider suppression records can
outlast ordinary delivery activity.

For a verified privacy request, scope database queries to the blog author and the
requester's address or its `selfhost.newsletter.email_hash()` value. Review
`main.Notification`, `selfhost.NewsletterConsent`, `main.NotificationRecord` and
any relevant comments or correspondence. Keep exports private and review their
recipient and contents before sending. Don't erase unrelated posts or comments.

Restore backups with mail disabled. Reconcile unsubscribes and other deletion
requests against the current records before resuming delivery. A restored backup
mustn't silently reactivate withdrawn subscriptions. Keep the exact backup
retention policy in the instance's privacy notice.

## Checks

`python run_tests.py` includes subscription and migration tests. The fork workflow
runs these against PostgreSQL and builds the image without publishing it. The
existing regression checks cover editing, drafts, dates, images, authentication
and the blocked upstream account and billing routes.
