from mataroa.settings import *
import os
ALLOWED_HOSTS = ['blogtest.kieranl.me']
CSRF_TRUSTED_ORIGINS = ['https://blogtest.kieranl.me']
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
