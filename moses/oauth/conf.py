import contextvars

from moses.oauth.defaults import DEFAULT_TEXTS, OAUTH_DEFAULTS

_extra_schemes = contextvars.ContextVar('moses_oauth_extra_schemes', default=())


class AnySchemes(list):
    """ALLOWED_REDIRECT_URI_SCHEMES for DOT: any scheme but the forbidden ones.

    DOT validates a registered URI against the *iterated* list, so the schemes of
    the URIs being registered are fed in through a contextvar for that request
    (see moses.oauth.dcr); redirecting only asks `scheme in list`.
    """

    def __init__(self, forbidden=()):
        super().__init__(('http', 'https'))
        self.forbidden = frozenset(f.lower() for f in forbidden)

    def __contains__(self, scheme):
        return str(scheme).lower() not in self.forbidden

    def __iter__(self):
        return iter([*super().__iter__(), *_extra_schemes.get()])


def provider_settings(moses=None):
    """A safe OAUTH2_PROVIDER dict built from the MOSES OAUTH_* keys.

    settings.py: OAUTH2_PROVIDER = provider_settings(MOSES)
    """
    m = {**OAUTH_DEFAULTS, **(moses or {})}
    bcp = ('IMPLICIT_GRANT', 'PASSWORD_GRANT', 'PKCE_METHOD', 'ACCESS_TOKEN_TRANSPORT',
           'AUTHZ_RESPONSE_ISS', 'TOKEN_STORAGE')
    return {
        'SCOPES_BACKEND_CLASS': 'moses.oauth.scopes.MosesScopes',
        'ACCESS_TOKEN_EXPIRE_SECONDS': m['OAUTH_ACCESS_TOKEN_TTL'],
        'REFRESH_TOKEN_EXPIRE_SECONDS': m['OAUTH_REFRESH_TOKEN_TTL'],
        'ROTATE_REFRESH_TOKEN': True,
        'REFRESH_TOKEN_REUSE_PROTECTION': True,
        'REFRESH_TOKEN_GRACE_PERIOD_SECONDS': 0,
        'PKCE_REQUIRED': True,
        **{f'COMPLIANT_BCP_RFC9700_{k}': True for k in bcp},
        'OAUTH2_GRANT_TYPES_SUPPORTED': ['authorization_code', 'refresh_token'],
        'OAUTH2_RESPONSE_TYPES_SUPPORTED': ['code'],
        'OAUTH2_TOKEN_ENDPOINT_AUTH_METHODS_SUPPORTED': list(m['OAUTH_DCR_AUTH_METHODS']),
        'ALLOWED_REDIRECT_URI_SCHEMES': AnySchemes(m['OAUTH_FORBIDDEN_REDIRECT_SCHEMES']),
        'ALLOW_LOCALHOST_LOOPBACK': True,
        'REQUEST_APPROVAL_PROMPT': 'force',
        'DCR_ENABLED': m['OAUTH_DCR_ENABLED'],
        'DCR_REGISTRATION_PERMISSION_CLASSES': ('oauth2_provider.dcr.AllowAllDCRPermission',),
        'CIMD_ENABLED': m['OAUTH_CIMD_ENABLED'],
        'OIDC_ISS_ENDPOINT': (m['OAUTH_ISSUER'] or m.get('URL_PREFIX') or '').rstrip('/'),
    }


def text(key, lang, **fmt):
    """A UI text by key and language: project OAUTH_TEXTS, then built-in, then English."""
    from moses.conf import settings
    for texts in (settings.OAUTH_TEXTS.get(lang, {}), DEFAULT_TEXTS.get(lang, {}),
                  settings.OAUTH_TEXTS.get('en', {}), DEFAULT_TEXTS['en']):
        if key in texts:
            fmt.setdefault('project', settings.OAUTH_PROJECT_NAME)
            return texts[key].format(**fmt)
    raise KeyError(key)


def pick_language(request, user=None, requested=None):
    """?lang / ui_locales, then the user's preferred_language, then Accept-Language, then default."""
    from django.utils.translation.trans_real import parse_accept_lang_header
    from moses.conf import settings
    known = set(DEFAULT_TEXTS) | set(settings.OAUTH_TEXTS)
    candidates = [requested or request.GET.get('lang') or (request.GET.get('ui_locales') or '').split(' ')[0]]
    if user is not None and user.is_authenticated:
        candidates.append(getattr(user, 'preferred_language', None))
    candidates += [lang.split('-')[0] for lang, _ in
                   parse_accept_lang_header(request.META.get('HTTP_ACCEPT_LANGUAGE', ''))]
    candidates.append(settings.DEFAULT_LANGUAGE)
    return next((c for c in candidates if c in known), 'en')


def describe(scope, lang=None):
    """The scope description in `lang`, else in the default language, else any."""
    from moses.conf import settings
    texts = settings.OAUTH_SCOPES[scope]
    if isinstance(texts, str):
        return texts
    return texts.get(lang) or texts.get(settings.DEFAULT_LANGUAGE) or next(iter(texts.values()), scope)
