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

INSTALLED_APPS = [*INSTALLED_APPS, "categories.apps.CategoriesConfig"]

INSTALLED_APPS = [*INSTALLED_APPS, "posttags.apps.PostTagsConfig"]

SELFHOST_REDIRECTS_FILE = os.getenv("SELFHOST_REDIRECTS_FILE", "")
MIDDLEWARE.insert(1, "selfhost.middleware.wordpress_redirects")
