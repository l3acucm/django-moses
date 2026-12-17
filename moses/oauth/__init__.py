def is_oauth_request(request) -> bool:
    """True when the request was authenticated by an OAuth access token (not an app JWT)."""
    from moses.conf import settings
    if not settings.OAUTH_ENABLED:
        return False
    from oauth2_provider.models import get_access_token_model
    return isinstance(getattr(request, 'auth', None), get_access_token_model())
