from rest_framework import status
from rest_framework.permissions import BasePermission

from moses.oauth import is_oauth_request
from moses.oauth.errors import api_error, insufficient_scope


class RequiresScope(BasePermission):
    """An OAuth token needs ALL scopes listed for the view/action; an app JWT always passes.

    required_scopes = ['games:read']                       # the whole view
    required_scopes = {'list': ['games:read'], 'create': [...]}   # by action (or by lowercase method)
    required_scopes = []                                   # any valid OAuth token

    A missing key means no access by OAuth token (default-deny).
    """

    def has_permission(self, request, view):
        if not is_oauth_request(request):
            return True
        required = getattr(view, 'required_scopes', None)
        if isinstance(required, dict):
            action = getattr(view, 'action', None)
            required = required[action] if action in required else required.get(request.method.lower())
        if required is None:
            raise api_error('oauth_scope_not_allowed', status.HTTP_403_FORBIDDEN)
        if not set(required) <= set(request.auth.scope.split()):
            raise insufficient_scope(request, required)
        return True
