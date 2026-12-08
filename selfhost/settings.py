from mataroa.settings import *
import os
# Each independent instance supplies its canonical hostname through DOMAIN.
from django.core.validators import validate_domain_name
SELFHOST_DOMAIN = os.getenv('DOMAIN', 'blogtest.kieranl.me').strip().lower()
validate_domain_name(SELFHOST_DOMAIN)
SELFHOST_BLOG_USERNAME = os.getenv('SELFHOST_BLOG_USERNAME', 'paige')
CANONICAL_HOST = SELFHOST_DOMAIN
ALLOWED_HOSTS = [SELFHOST_DOMAIN]
CSRF_TRUSTED_ORIGINS = ['https://' + SELFHOST_DOMAIN]
SECURE_PROXY_SSL_HEADER = ('HTTP_X_FORWARDED_PROTO', 'https')
SECURE_SSL_REDIRECT = True
SESSION_COOKIE_DOMAIN = None
SESSION_COOKIE_NAME = 'mataroa_sessionid'
CSRF_COOKIE_NAME = 'mataroa_csrftoken'
SESSION_COOKIE_SECURE = True
SESSION_COOKIE_HTTPONLY = True
SESSION_COOKIE_AGE = 1209600  # Two weeks for new sessions.
CSRF_COOKIE_SECURE = True
TIME_ZONE = 'Europe/London'
MEDIA_ROOT = BASE_DIR / 'media'
ROOT_URLCONF = 'selfhost.urls'
MIDDLEWARE = [x if x != 'main.middleware.host_middleware' else 'selfhost.middleware.single_blog' for x in MIDDLEWARE]
MIDDLEWARE.insert(0, 'selfhost.middleware.no_cache')
# No SMTP delivery until sender authorization and configuration are approved.
EMAIL_BACKEND = 'django.core.mail.backends.dummy.EmailBackend'
ADMINS = []
LOGGING['loggers']['django']['handlers'] = ['django.server']
STATICFILES_STORAGE = 'django.contrib.staticfiles.storage.StaticFilesStorage'
STORAGES['staticfiles']['BACKEND'] = 'django.contrib.staticfiles.storage.StaticFilesStorage'
PASSWORD_RESET_TIMEOUT = 86400
# Start with one week on this hostname only; no preload or subdomain policy.
SECURE_HSTS_SECONDS = 604800
SECURE_HSTS_INCLUDE_SUBDOMAINS = False
SECURE_HSTS_PRELOAD = False

INSTALLED_APPS = [*INSTALLED_APPS, "categories.apps.CategoriesConfig"]

INSTALLED_APPS = [*INSTALLED_APPS, "posttags.apps.PostTagsConfig"]

SELFHOST_REDIRECTS_FILE = os.getenv("SELFHOST_REDIRECTS_FILE", "")
MIDDLEWARE.insert(1, "selfhost.middleware.wordpress_redirects")

# Newsletter delivery is opt-in per independent instance. Other mail remains disabled.
from django.core.exceptions import ImproperlyConfigured
from django.core.validators import validate_email
SELFHOST_MAIL_ENABLED = os.getenv("SELFHOST_MAIL_ENABLED", "false").lower() == "true"
SELFHOST_NEWSLETTER_BACKEND = "selfhost.mail_backend.EmailBackend"
SELFHOST_REPLY_TO = os.getenv("SELFHOST_REPLY_TO", "paige@" + CANONICAL_HOST)
validate_email(SELFHOST_REPLY_TO)
if SELFHOST_REPLY_TO.rsplit("@", 1)[-1].lower() != CANONICAL_HOST:
    raise ImproperlyConfigured("Reply-To must use the public blog domain")
SELFHOST_PRIVACY_VERSION = "2026-12-newsletter-v1"
EMAIL_HOST = "mail-eu2.smtp2go.com"
EMAIL_HOST_BROADCASTS = EMAIL_HOST
EMAIL_PORT = 587
EMAIL_USE_TLS = True
EMAIL_TIMEOUT = 30
EMAIL_HOST_USER = os.getenv("EMAIL_HOST_USER", "")
EMAIL_HOST_PASSWORD = os.getenv("EMAIL_HOST_PASSWORD", "")
if SELFHOST_MAIL_ENABLED and not (EMAIL_HOST_USER and EMAIL_HOST_PASSWORD):
    raise ImproperlyConfigured("Newsletter delivery requires dedicated SMTP credentials")
INSTALLED_APPS = ["selfhost.apps.SelfhostConfig", *INSTALLED_APPS]
from django.conf.global_settings import CACHES as DJANGO_DEFAULT_CACHES
CACHES = globals().get("CACHES", DJANGO_DEFAULT_CACHES).copy()
CACHES["newsletter"] = {"BACKEND": "django.core.cache.backends.filebased.FileBasedCache", "LOCATION": str(BASE_DIR / "private-cache" / "newsletter"), "TIMEOUT": 3600, "OPTIONS": {"MAX_ENTRIES": 10000}}

SELFHOST_PRIVACY_CONTROLLER_NAME = os.getenv("SELFHOST_PRIVACY_CONTROLLER_NAME", "")
if SELFHOST_MAIL_ENABLED and not SELFHOST_PRIVACY_CONTROLLER_NAME:
    raise ImproperlyConfigured("Review and configure the public privacy controller name before activation")
