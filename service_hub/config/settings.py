import os
from pathlib import Path

import dj_database_url
from django.core.exceptions import ImproperlyConfigured

from dotenv import load_dotenv
from datetime import timedelta

from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit


BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR / ".env")

def env_bool(name, default=False):
    value = os.getenv(name)
    if value is None:
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}

def env_list(name, default=""):
    value = os.getenv(name, default)
    return [item.strip() for item in value.split(",") if item.strip()]



# Quick-start development settings - unsuitable for production
# See https://docs.djangoproject.com/en/6.1/howto/deployment/checklist/
DEBUG = env_bool("DEBUG", True)


SECRET_KEY = os.getenv("SECRET_KEY")
if not SECRET_KEY:
    if DEBUG:
        # Local development convenience only. Never used when DEBUG is off.
        SECRET_KEY = "insecure-development-key-change-me"
    else:
        raise ImproperlyConfigured(
            "SECRET_KEY must be set in the environment when DEBUG is off."
        )

# Extra origins/hosts can be added from the environment (comma separated)
# without editing this file, e.g. CORS_EXTRA_ORIGINS=https://app.example.com
CORS_ALLOWED_ORIGINS = [
    "http://localhost:5173",
    "http://127.0.0.1:5173",
] + env_list("CORS_EXTRA_ORIGINS")

# django-cors-headers does not allow custom request headers by default, so a
# browser on another origin could not send the guest checkout token.
from corsheaders.defaults import default_headers  # noqa: E402

CORS_ALLOW_HEADERS = (*default_headers, "x-guest-checkout-token")

ALLOWED_HOSTS = [
    'localhost',
    '127.0.0.1',
    '0.0.0.0',
    'trade-hacked-gaffe.ngrok-free.dev',
    '.ngrok-free.dev',
] + env_list("ALLOWED_HOSTS_EXTRA")

CSRF_TRUSTED_ORIGINS = env_list("CSRF_TRUSTED_ORIGINS")


# Application definition


SYSTEM_APPS = [
    'django.contrib.admin',
    'django.contrib.auth',
    'django.contrib.contenttypes',
    'django.contrib.sessions',
    'django.contrib.messages',
    'django.contrib.staticfiles',
]

MY_INSTALLED_APPS = [
    'apps.bookings',
    'apps.businesses',
    'apps.service_catalog',
    'apps.availability',
    'apps.payments',
    'apps.notifications', #.apps.notificationConfig
    'apps.events', #.apps.EventConfig
    'apps.checkout',
    'apps.customers',
    'apps.receipts',
    'rest_framework',
    'apps.authentication',
    "rest_framework_simplejwt.token_blacklist",
    "corsheaders",

]

INSTALLED_APPS = SYSTEM_APPS + MY_INSTALLED_APPS

MIDDLEWARE = [
    # CorsMiddleware must run before any middleware that can generate
    # responses (such as CommonMiddleware), or CORS headers go missing.
    'corsheaders.middleware.CorsMiddleware',
    'django.middleware.security.SecurityMiddleware',
    'django.contrib.sessions.middleware.SessionMiddleware',
    'django.middleware.common.CommonMiddleware',
    'django.middleware.csrf.CsrfViewMiddleware',
    'django.contrib.auth.middleware.AuthenticationMiddleware',
    'django.contrib.messages.middleware.MessageMiddleware',
    'django.middleware.clickjacking.XFrameOptionsMiddleware',
]

ROOT_URLCONF = 'config.urls'

TEMPLATES = [
    {
        'BACKEND': 'django.template.backends.django.DjangoTemplates',
        'DIRS': [],
        'APP_DIRS': True,
        'OPTIONS': {
            'context_processors': [
                'django.template.context_processors.request',
                'django.contrib.auth.context_processors.auth',
                'django.contrib.messages.context_processors.messages',
            ],
        },
    },
]

WSGI_APPLICATION = 'config.wsgi.application'


# Database
# https://docs.djangoproject.com/en/6.1/ref/settings/#databases
'''
print("DEBUG DATABASE_URL =", repr(os.getenv("DATABASE_URL")))
print("DEBUG POSTGRES_DB =", repr(os.getenv("POSTGRES_DB")))
print("DEBUG has load_dotenv been called?")
'''

database_url = os.getenv("DATABASE_URL")
if database_url:
    DATABASES = {
        "default": dj_database_url.parse(database_url, conn_max_age=600, conn_health_checks=True)
    }
elif os.getenv("POSTGRES_DB"):
    DATABASES = {
        "default": {
            "ENGINE": "django.db.backends.postgresql",
            "NAME": os.getenv("POSTGRES_DB"),
            "USER": os.getenv("POSTGRES_USER", "postgres"),
            "PASSWORD": os.getenv("POSTGRES_PASSWORD", ""),
            "HOST": os.getenv("POSTGRES_HOST", "localhost"),
            "PORT": os.getenv("POSTGRES_PORT", "5432"),
        }
    }
else:
    raise ImproperlyConfigured(
        "No database configured. Set DATABASE_URL, or POSTGRES_DB (plus "
        "POSTGRES_USER, POSTGRES_PASSWORD, POSTGRES_HOST, POSTGRES_PORT)."
    )

# MPESA Credentials
MPESA_ENVIRONMENT = os.getenv("MPESA_ENVIRONMENT", "sandbox")
MPESA_CONSUMER_KEY = os.getenv("MPESA_CONSUMER_KEY", "")
MPESA_CONSUMER_SECRET = os.getenv("MPESA_CONSUMER_SECRET", "")
MPESA_SHORTCODE = os.getenv("MPESA_SHORTCODE", "")
MPESA_C2B_SHORTCODE = os.getenv("MPESA_C2B_SHORTCODE", "").strip()
MPESA_PASSKEY = os.getenv("MPESA_PASSKEY", "")
MPESA_CALLBACK_URL = os.getenv("MPESA_CALLBACK_URL", "")

MPESA_BASE_URLS = {
    "sandbox": "https://sandbox.safaricom.co.ke",
    "production": "https://api.safaricom.co.ke",
}

if MPESA_ENVIRONMENT not in MPESA_BASE_URLS:
    raise ImproperlyConfigured(
        f"MPESA_ENVIRONMENT must be one of {sorted(MPESA_BASE_URLS)}, "
        f"got {MPESA_ENVIRONMENT!r}."
    )

MPESA_BASE_URL = MPESA_BASE_URLS[MPESA_ENVIRONMENT]

#M-Pesa callback authentication
MPESA_CALLBACK_TOKEN = os.getenv("MPESA_CALLBACK_TOKEN", "").strip()

# Keep the URL clean in .env. Append the secret token Here.
MPESA_CALLBACK_URL = os.getenv("MPESA_CALLBACK_URL", "").strip()

if MPESA_CALLBACK_URL:
    if not MPESA_CALLBACK_TOKEN:
        raise ImproperlyConfigured(
            "MPESA_CALLBACK_TOKEN must be configured when MPESA_CALLBACK_URL is set."
        )
    callback_parts = urlsplit(MPESA_CALLBACK_URL)

    #Preserve other query parameters while replacing any existing token.
    callback_query = [
        (key, value)
        for key, value in parse_qsl(callback_parts.query)
        if key != "token"
    ]
    callback_query.append(("token", MPESA_CALLBACK_TOKEN))

    MPESA_CALLBACK_URL = urlunsplit(
        (
            callback_parts.scheme,
            callback_parts.netloc,
            callback_parts.path,
            urlencode(callback_query),
            callback_parts.fragment
        )
    )
MPESA_C2B_RESPONSE_TYPE = os.getenv(
    "MPESA_C2B_RESPONSE_TYPE",
    "Cancelled"
)

# Password validation
# https://docs.djangoproject.com/en/6.1/ref/settings/#auth-password-validators

AUTH_PASSWORD_VALIDATORS = [
    {
        'NAME': 'django.contrib.auth.password_validation.UserAttributeSimilarityValidator',
    },
    {
        'NAME': 'django.contrib.auth.password_validation.MinimumLengthValidator',
    },
    {
        'NAME': 'django.contrib.auth.password_validation.CommonPasswordValidator',
    },
    {
        'NAME': 'django.contrib.auth.password_validation.NumericPasswordValidator',
    },
]


# Internationalization
# https://docs.djangoproject.com/en/6.1/topics/i18n/

LANGUAGE_CODE = 'en-us'

# Working hours are entered and compared as business-local wall-clock times,
# so this must be the business timezone, not UTC. Datetimes are still stored
# in UTC (USE_TZ = True).
TIME_ZONE = os.getenv("TIME_ZONE", "Africa/Nairobi")

USE_I18N = True

USE_TZ = True


# Static files (CSS, JavaScript, Images)
# https://docs.djangoproject.com/en/6.1/howto/static-files/

STATIC_URL = 'static/'


# Email
# https://docs.djangoproject.com/en/6.1/topics/email/#topic-email-configuration

# Celery Configuration

CELERY_BROKER_URL = os.getenv("CELERY_BROKER_URL", "redis://redis:6379/0")
CELERY_RESULT_BACKEND = os.getenv("CELERY_RESULT_BACKEND", "redis://redis:6379/1")
CELERY_ACCEPT_CONTENT = ["json"]
CELERY_TASK_SERIALIZER = "json"
CELERY_RESULT_SERIALIZER = "json"
CELERY_TIMEZONE = TIME_ZONE
CELERY_ENABLE_UTC = True

CELERY_BEAT_SCHEDULE = {
    "process-outbox-every-10-seconds": {
        "task": "apps.events.process_outbox",
        "schedule": 10.0,
    },
    # Releases slots held by checkouts that were never paid.
    "expire-stale-checkouts": {
        "task": "apps.checkout.expire_stale_checkouts",
        "schedule": 60.0,
    },
    "process-pending-emails": {
        "task": "notifications.process_pending_emails",
        "schedule": timedelta(seconds=30),
        "kwargs": {"limit": 100},
    },
}

# Celery Task Reliability
CELERY_TASK_SOFT_TIME_LIMIT = 240
CELERY_TASK_TIME_LIMIT = 300

CELERY_WORKER_PREFETCH_MULTIPLIER = 1
CELERY_TASK_ACKS_LATE = True
CELERY_TASK_REJECT_ON_WORKER_LOST = True

# Email Providers

EMAIL_PROVIDER_CLASS = (
    "apps.notifications.email.providers.smtp.SMTPProvider"
)
# SMTP settings
EMAIL_BACKEND = os.getenv("EMAIL_BACKEND", "django.core.mail.backends.smtp.EmailBackend")
EMAIL_HOST = os.getenv("EMAIL_HOST", "")
EMAIL_PORT = int(os.getenv("EMAIL_PORT", "587"))
EMAIL_HOST_USER = os.getenv("EMAIL_HOST_USER", "")
EMAIL_HOST_PASSWORD = os.getenv("EMAIL_HOST_PASSWORD", "")
# EMAIL_USE_TLS used to be hard-coded to True, ignoring the .env value, which
# breaks providers that use implicit SSL on port 465.
EMAIL_USE_SSL = env_bool("EMAIL_USE_SSL", False)
EMAIL_USE_TLS = env_bool("EMAIL_USE_TLS", not EMAIL_USE_SSL)
DEFAULT_FROM_EMAIL = os.getenv("DEFAULT_FROM_EMAIL", "")
EMAIL_TIMEOUT = 30

# Validate SMTP settings, but only when SMTP is actually the backend, so
# development with the console backend (and migrations/tests) still starts.
if EMAIL_BACKEND == "django.core.mail.backends.smtp.EmailBackend":
    email_settings = {
        'EMAIL_HOST': EMAIL_HOST,
        'EMAIL_PORT': EMAIL_PORT,
        'EMAIL_HOST_USER': EMAIL_HOST_USER,
        'EMAIL_HOST_PASSWORD': EMAIL_HOST_PASSWORD,
        'DEFAULT_FROM_EMAIL': DEFAULT_FROM_EMAIL,
    }

    for setting_name, setting_value in email_settings.items():
        if not setting_value:
            raise ImproperlyConfigured(
                f"Email setting '{setting_name}' is not configured. "
                f"Please set it in your .env file, or set EMAIL_BACKEND to "
                f"django.core.mail.backends.console.EmailBackend for local "
                f"development."
            )

SIMPLE_JWT = {
    "ACCESS_TOKEN_LIFETIME": timedelta(minutes=15),
    "REFRESH_TOKEN_LIFETIME": timedelta(days=7),
    "ROTATE_REFRESH_TOKENS": True,
    "BLACKLIST_AFTER_ROTATION": True
}

REST_FRAMEWORK = {
    'DEFAULT_AUTHENTICATION_CLASSES': (
        'rest_framework_simplejwt.authentication.JWTAuthentication',
    ),
    # Deny by default: DRF's own default is AllowAny, so any view that forgot
    # permission_classes would have been public. Public views opt in.
    'DEFAULT_PERMISSION_CLASSES': (
        'rest_framework.permissions.IsAuthenticated',
    ),
    # Only views that set throttle_scope are throttled (ScopedRateThrottle).
    'DEFAULT_THROTTLE_RATES': {
        'guest_checkout': os.getenv("THROTTLE_GUEST_CHECKOUT", "60/hour"),
        'checkout_pay': os.getenv("THROTTLE_CHECKOUT_PAY", "120/hour"),
        'auth_otp': os.getenv("THROTTLE_AUTH_OTP", "60/hour"),
        'auth_login': os.getenv("THROTTLE_AUTH_LOGIN", "30/minute"),
    },
}