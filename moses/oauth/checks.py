from django.core.checks import Error, register
from django.urls import URLPattern, URLResolver, get_resolver

from moses.conf import settings


def _views(patterns):
    for p in patterns:
        if isinstance(p, URLResolver):
            yield from _views(p.url_patterns)
        elif isinstance(p, URLPattern):
            yield getattr(p.callback, 'view_class', None) or getattr(p.callback, 'cls', None)


@register()
def check_oauth(app_configs, **kwargs):
    """E020: OAUTH2_PROVIDER overrides that weaken the secure set; E030: a typo in required_scopes."""
    if not settings.OAUTH_ENABLED:
        return []
    from oauth2_provider.settings import oauth2_settings as dot
    errors = []
    unsafe = [name for name in ('PKCE_REQUIRED', 'COMPLIANT_BCP_RFC9700_IMPLICIT_GRANT',
                                'COMPLIANT_BCP_RFC9700_PASSWORD_GRANT', 'COMPLIANT_BCP_RFC9700_PKCE_METHOD',
                                'COMPLIANT_BCP_RFC9700_TOKEN_STORAGE') if not getattr(dot, name)]
    if dot.REQUEST_APPROVAL_PROMPT != 'force':
        unsafe.append('REQUEST_APPROVAL_PROMPT')
    if unsafe:
        errors.append(Error('OAUTH2_PROVIDER weakens: %s' % ', '.join(unsafe),
                            hint='Build it with moses.oauth.conf.provider_settings(MOSES).', id='moses.E020'))
    if dot.SCOPES_BACKEND_CLASS.__name__ != 'MosesScopes':
        errors.append(Error('OAUTH2_PROVIDER["SCOPES_BACKEND_CLASS"] must be moses.oauth.scopes.MosesScopes',
                            id='moses.E021'))
    known = set(settings.OAUTH_SCOPES)
    for view in _views(get_resolver().url_patterns):
        required = getattr(view, 'required_scopes', None)
        scopes = {s for v in required.values() for s in v} if isinstance(required, dict) else set(required or ())
        if scopes - known:
            errors.append(Error('%s.required_scopes names unknown scopes: %s' % (
                view.__name__, ', '.join(sorted(scopes - known))), id='moses.E030'))
    return errors
