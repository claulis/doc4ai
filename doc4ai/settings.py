import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent

DEBUG = os.environ.get('DJANGO_DEBUG', 'False') == 'True'

# Set by desktop/launcher.py only — never true for the web deployment. The
# desktop build serves over plain http://127.0.0.1 (loopback, no TLS by
# design), so cookies can't be marked Secure there the way the public
# Render deployment requires, or the CSRF/session cookies would silently
# stop being sent and every upload would fail.
DESKTOP_MODE = os.environ.get('DOC4AI_DESKTOP') == '1'

_secret = os.environ.get('DJANGO_SECRET_KEY')
if not _secret:
    if DEBUG:
        _secret = 'django-insecure-dev-only-key-not-for-production'
    else:
        raise RuntimeError('DJANGO_SECRET_KEY environment variable must be set in production')
SECRET_KEY = _secret

ALLOWED_HOSTS = os.environ.get('DJANGO_ALLOWED_HOSTS', 'localhost,127.0.0.1').split(',')

CSRF_TRUSTED_ORIGINS = os.environ.get(
    'DJANGO_CSRF_TRUSTED_ORIGINS', 'http://localhost,http://127.0.0.1'
).split(',')

SECURE_PROXY_SSL_HEADER = ('HTTP_X_FORWARDED_PROTO', 'https')
SECURE_SSL_REDIRECT = os.environ.get('DJANGO_SECURE_SSL_REDIRECT', 'False') == 'True'
SECURE_HSTS_SECONDS = int(os.environ.get('DJANGO_HSTS_SECONDS', '0'))
SECURE_HSTS_INCLUDE_SUBDOMAINS = True
SECURE_HSTS_PRELOAD = True
SESSION_COOKIE_SECURE = not DEBUG and not DESKTOP_MODE
CSRF_COOKIE_SECURE = not DEBUG and not DESKTOP_MODE

INSTALLED_APPS = [
    'whitenoise.runserver_nostatic',
    'django.contrib.staticfiles',
    'converter',
]

if DEBUG:
    INSTALLED_APPS += ['django_browser_reload']

MIDDLEWARE = [
    'django.middleware.security.SecurityMiddleware',
    'django.middleware.locale.LocaleMiddleware',
    'whitenoise.middleware.WhiteNoiseMiddleware',
    'django.middleware.common.CommonMiddleware',
    'django.middleware.csrf.CsrfViewMiddleware',
    'django.middleware.clickjacking.XFrameOptionsMiddleware',
    'doc4ai.middleware.SecurityHeadersMiddleware',
]

if DEBUG:
    MIDDLEWARE += ['django_browser_reload.middleware.BrowserReloadMiddleware']

ROOT_URLCONF = 'doc4ai.urls'

TEMPLATES = [
    {
        'BACKEND': 'django.template.backends.django.DjangoTemplates',
        'DIRS': [],
        'APP_DIRS': True,
        'OPTIONS': {
            'context_processors': [
                'django.template.context_processors.request',
            ],
        },
    },
]

WSGI_APPLICATION = 'doc4ai.wsgi.application'

LANGUAGE_CODE = 'en'
LANGUAGES = [
    ('en', 'English'),
    ('pt-br', 'Português'),
    ('it', 'Italiano'),
    ('de', 'Deutsch'),
    ('fr', 'Français'),
    ('es', 'Español'),
    ('zh-hans', '中文'),
    ('hi', 'हिन्दी'),
]
LOCALE_PATHS = [BASE_DIR / 'locale']
TIME_ZONE = 'America/Sao_Paulo'
USE_I18N = True
USE_TZ = True

STATIC_URL = 'static/'
STATIC_ROOT = BASE_DIR / 'staticfiles'
STORAGES = {
    'default': {'BACKEND': 'django.core.files.storage.FileSystemStorage'},
    'staticfiles': {'BACKEND': 'whitenoise.storage.CompressedManifestStaticFilesStorage'},
}

MEDIA_URL = 'media/'
MEDIA_ROOT = BASE_DIR / 'media'
if DESKTOP_MODE:
    # The desktop build is installed per-user under Programs\doc4ai, which
    # is the app's code folder — temp uploads belong in the user's data
    # folder instead, the conventional (and always writable) place for them.
    MEDIA_ROOT = Path(os.environ.get('LOCALAPPDATA') or Path.home()) / 'doc4ai' / 'media'

DEFAULT_AUTO_FIELD = 'django.db.models.BigAutoField'

# Upload memory limits stay at Django's 2.5 MB default (bigger files go to
# disk): requests run in parallel threads. The 50 MB cap is in converter.views.

RATELIMIT_IP_META_KEY = 'converter.views.client_ip'
