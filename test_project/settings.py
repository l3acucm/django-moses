import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
SECRET_KEY = "fake-key"

DEBUG = True

DATABASES = {
    'default': {
        'ENGINE': 'django.db.backends.postgresql',
        'NAME': 'moses_test',
        'USER': 'postgres',
        'PASSWORD': 'abcxyz123',
        'HOST': 'localhost',
        'PORT': 5432
    }
}

EMAIL_BACKEND = 'django.core.mail.backends.console.EmailBackend'
MACOS = bool(int(os.environ.get('MACOS', 0)))
AUTH_USER_MODEL = 'moses.CustomUser'
DEFAULT_AUTO_FIELD = "django.db.models.AutoField"
ROOT_URLCONF = "test_project.urls"
AUTHENTICATION_BACKENDS = ("moses.authentication.MFAModelBackend",)
DOMAIN = 'lvh.me'
INSTALLED_APPS = [
    "django.contrib.contenttypes",
    "django.contrib.auth",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.sites",
    'django.contrib.staticfiles',

    "rest_framework",
    "moses",
    # After moses, so moses/templates/oauth2_provider/authorize.html wins.
    "oauth2_provider",
    # After moses, so moses/templates/admin/login.html wins.
    "django.contrib.admin",
]

MIDDLEWARE = [
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
]
STATIC_URL = "/static/"

TEMPLATES = [
    {
        'BACKEND': 'django.template.backends.django.DjangoTemplates',
        'DIRS': [''],
        'APP_DIRS': True,
        'OPTIONS': {
            'context_processors': [
                'django.template.context_processors.debug',
                'django.template.context_processors.request',
                'django.contrib.auth.context_processors.auth',
                'django.contrib.messages.context_processors.messages',
            ],
        },
    },
]
MOSES = {
    "PHONE_NUMBER_CONFIRMATION_ATTEMPTS_LIMIT": 4,
    "PASSWORD_RESET_SMS_SECONDS_PERIOD": 60,
    "PASSWORD_RESET_TIMEOUT_SECONDS": 300,
    "EMAIL_CONFIRMATION_ATTEMPTS_LIMIT": 3,
    'MINUTES_BETWEEN_CONFIRMATION_PIN_SMS': 0,
    "SEND_SMS_HANDLER": "test_project.app_for_tests.mocks.send_sms_handler",
    "PHONE_NUMBER_VALIDATOR": "test_project.app_for_tests.mocks.validate_phone_number",
    "DOMAIN": "abc.xyz",
    "URL_PREFIX": "https://abc.xyz",
    "IP_HEADER": "HTTP_CF_CONNECTING_IP" if DEBUG else None,
    "DEFAULT_LANGUAGE": "en",
    "LANGUAGE_CHOICES": (
        ('en', "English"),
    ),
    # OAuth server: off here, the tests switch it on with override_settings.
    "OAUTH_ENABLED": False,
    "OAUTH_PROJECT_NAME": "Cashflow",
    "OAUTH_SITE_DOMAIN": "abc.xyz",
    "OAUTH_SCOPES": {
        "games:read": {"ru": "Смотреть игры", "en": "View games", "kg": "Оюндарды көрүү"},
        "games:signup": {"ru": "Записываться на игры", "en": "Sign up for games"},
        "games:delete": {"en": "Delete games"},
    },
    "OAUTH_ALLOWED_RESOURCES": ["http://testserver/"],
}

DJOSER = {
    'DOMAIN': "abc.xyz",
    'SITE_NAME': 'SunPay',
    'PASSWORD_RESET_CONFIRM_URL': 'auth/resetPassword?uid={uid}&token={token}',
    'ACTIVATION_URL': '?action=activation&uid={uid}&token={token}',
    'SEND_ACTIVATION_EMAIL': False,
    'SERIALIZERS': {
        'user_create': 'moses.serializers.CustomUserCreateSerializer',
        'current_user': 'moses.serializers.PrivateCustomUserSerializer',
        'token_obtain': 'moses.serializers.TokenObtainSerializer',
        'password_reset': 'moses.serializers.ResetPasswordSerializer',
        'password_reset_confirm': 'moses.serializers.ConfirmResetPasswordSerializer'
    }
}
FIXTURE_DIRS = [
    'test_project/app_for_tests/fixtures'
]
REST_FRAMEWORK = {
    'DEFAULT_RENDERER_CLASSES': [
        'moses.common.renderers.CustomJSONRenderer',
    ],
    'EXCEPTION_HANDLER': 'moses.common.exception_handlers.custom_exception_handler',
}
if MACOS:
    GDAL_LIBRARY_PATH = '/opt/homebrew/opt/gdal/lib/libgdal.dylib'
    GEOS_LIBRARY_PATH = '/opt/homebrew/opt/geos/lib/libgeos_c.dylib'

from moses.oauth.conf import provider_settings  # noqa: E402

OAUTH2_PROVIDER = provider_settings(MOSES)
