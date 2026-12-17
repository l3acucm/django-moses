"""OAuth server defaults. No Django imports: settings.py may import this."""

OAUTH_DEFAULTS = {
    "OAUTH_ENABLED": False,
    "OAUTH_ISSUER": None,  # URL_PREFIX
    "OAUTH_PROJECT_NAME": None,  # DOMAIN
    "OAUTH_SITE_DOMAIN": None,  # DOMAIN
    "OAUTH_SCOPES": {},  # {scope: {lang: description}}
    "OAUTH_DEFAULT_SCOPES": [],  # empty: a client without `scope` gets invalid_scope
    "OAUTH_ACCESS_TOKEN_TTL": 300,
    "OAUTH_REFRESH_TOKEN_TTL": 60 * 60 * 24 * 90,
    "OAUTH_RATE_LIMIT": (20, 60),  # (requests, window seconds) per (user, application)
    "OAUTH_ALLOWED_RESOURCES": [],
    "OAUTH_REQUIRE_RESOURCE": True,
    "OAUTH_DCR_ENABLED": True,
    "OAUTH_DCR_IP_LIMIT": (10, 3600),
    "OAUTH_DCR_AUTH_METHODS": ("none", "client_secret_basic", "client_secret_post"),
    "OAUTH_DCR_UNUSED_TTL_DAYS": 7,
    "OAUTH_FORBIDDEN_REDIRECT_SCHEMES": ("javascript", "data", "file", "vbscript"),
    "OAUTH_RESERVED_CLIENT_NAMES": (),
    "OAUTH_CIMD_ENABLED": False,
    "OAUTH_CONSENT_PER_SCOPE": False,
    "OAUTH_LOGIN_PROVIDERS": ("password", "code"),
    "OAUTH_LOGIN_IP_LIMIT": (10, 600),  # failed logins per IP
    "OAUTH_TEXTS": {},  # {lang: {key: text}} over the built-in ru/en/kg texts
}

LANGS = ("ru", "en", "kg")

# kg texts are a draft: a native speaker has to proofread them.
DEFAULT_TEXTS = {
    "ru": {
        "consent_title": "Приложение «{name}» просит доступ к вашему аккаунту {project}",
        "unverified_warning": "Непроверенное приложение. Адрес возврата: {domain}. "
                              "Разрешайте только если вы сами его подключали.",
        "allow": "Разрешить",
        "deny": "Отмена",
        "scopes_heading": "Приложение сможет:",
        "no_scopes": "Выберите хотя бы одно право.",
        "localhost_label": "localhost (приложение на вашем компьютере)",
        "rate_limited": "Слишком много запросов. Подождите минуту и попробуйте снова.",
        "login_title": "Вход в {project}",
        "phone": "Номер телефона",
        "password": "Пароль",
        "code": "Код из сообщения",
        "totp": "Одноразовый код из приложения-аутентификатора",
        "login": "Войти",
        "send_code": "Отправить код",
        "code_sent": "Если аккаунт с таким номером есть, код отправлен.",
        "login_failed": "Неверный номер или код.",
        "no_account": "Нет аккаунта? Зарегистрируйтесь в приложении.",
        "continue_with": "Войти через {provider}",
        "provider_no_account": "Этот номер не зарегистрирован. Сначала зарегистрируйтесь в приложении {project}.",
        "provider_failed": "Не удалось войти. Попробуйте ещё раз или войдите другим способом.",
    },
    "en": {
        "consent_title": 'The app "{name}" is asking for access to your {project} account',
        "unverified_warning": "Unverified app. Return address: {domain}. "
                              "Allow only if you connected it yourself.",
        "allow": "Allow",
        "deny": "Cancel",
        "scopes_heading": "The app will be able to:",
        "no_scopes": "Select at least one permission.",
        "localhost_label": "localhost (an app on your computer)",
        "rate_limited": "Too many requests. Wait a minute and try again.",
        "login_title": "Sign in to {project}",
        "phone": "Phone number",
        "password": "Password",
        "code": "Code from the message",
        "totp": "One-time code from your authenticator app",
        "login": "Sign in",
        "send_code": "Send code",
        "code_sent": "If an account with this number exists, a code was sent.",
        "login_failed": "Wrong number or code.",
        "no_account": "No account? Sign up in the app.",
        "continue_with": "Sign in with {provider}",
        "provider_no_account": "This number is not registered. Sign up in the {project} app first.",
        "provider_failed": "Sign-in failed. Try again or use another way to sign in.",
    },
    "kg": {
        "consent_title": "«{name}» колдонмосу сиздин {project} аккаунтуңузга кирүүнү суранууда",
        "unverified_warning": "Текшерилбеген колдонмо. Кайтаруу дареги: {domain}. "
                              "Аны өзүңүз кошсоңуз гана уруксат бериңиз.",
        "allow": "Уруксат берүү",
        "deny": "Жокко чыгаруу",
        "scopes_heading": "Колдонмо төмөнкүнү кыла алат:",
        "no_scopes": "Жок дегенде бир уруксатты тандаңыз.",
        "localhost_label": "localhost (сиздин компьютердеги колдонмо)",
        "rate_limited": "Өтө көп суроо. Бир мүнөт күтүп, кайра аракет кылыңыз.",
        "login_title": "{project} системасына кирүү",
        "phone": "Телефон номери",
        "password": "Сырсөз",
        "code": "Билдирүүдөгү код",
        "totp": "Аутентификатор колдонмосундагы бир жолку код",
        "login": "Кирүү",
        "send_code": "Код жиберүү",
        "code_sent": "Мындай номерлүү аккаунт бар болсо, код жиберилди.",
        "login_failed": "Номер же код туура эмес.",
        "no_account": "Аккаунт жокпу? Колдонмодон катталыңыз.",
        "continue_with": "{provider} аркылуу кирүү",
        "provider_no_account": "Бул номер катталган эмес. Адегенде {project} колдонмосунан катталыңыз.",
        "provider_failed": "Кирүү ишке ашкан жок. Кайра аракет кылыңыз же башка жол менен кириңиз.",
    },
}
