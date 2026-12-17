from oauth2_provider.scopes import BaseScopes

from moses.conf import settings
from moses.oauth.conf import describe
from moses.oauth.errors import insufficient_scope


class MosesScopes(BaseScopes):
    """DOT scopes backend reading the registry from MOSES['OAUTH_SCOPES']."""

    def get_all_scopes(self):
        return {s: describe(s) for s in settings.OAUTH_SCOPES}

    def get_available_scopes(self, application=None, request=None, *args, **kwargs):
        return list(settings.OAUTH_SCOPES)

    def get_default_scopes(self, application=None, request=None, *args, **kwargs):
        return list(settings.OAUTH_DEFAULT_SCOPES)


def require_scopes(request, scopes):
    """For code outside DRF permissions (MCP tools): an OAuth token needs ALL `scopes`.

    An app JWT has every scope, so it passes. Raises 403 `oauth_insufficient_scope`.
    """
    from moses.oauth import is_oauth_request
    if not is_oauth_request(request):
        return
    if not set(scopes) <= set(request.auth.scope.split()):
        raise insufficient_scope(request, scopes)
