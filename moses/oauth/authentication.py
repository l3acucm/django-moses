from rest_framework import status
from rest_framework_simplejwt.exceptions import AuthenticationFailed, InvalidToken

from moses.conf import settings
from moses.oauth.conf import pick_language, text
from moses.oauth.errors import api_error
from moses.oauth.permissions import RequiresScope
from moses.services.otp_login import count_hit


def check_scope_gate(request):
    """Default-deny: a view without RequiresScope in its permissions is closed to OAuth tokens."""
    view = request.parser_context.get('view')
    if view is None or not any(isinstance(p, RequiresScope) for p in view.get_permissions()):
        raise api_error('oauth_scope_not_allowed', status.HTTP_403_FORBIDDEN)


def check_rate_limit(request, user, token):
    limit = settings.OAUTH_RATE_LIMIT
    if limit is None:
        return
    max_requests, window = limit
    if count_hit(f'moses:oauth_rl:{user.pk}:{token.application_id}', window) > max_requests:
        lang = pick_language(request, user, requested=getattr(user, 'preferred_language', None))
        # ponytail: Retry-After is the whole window, not the time left (the cache can't tell)
        raise api_error('oauth_rate_limited', status.HTTP_429_TOO_MANY_REQUESTS,
                        kwargs={'message': text('rate_limited', lang)}, wait=window)


def touch_last_used(user, token):
    """Stamps the connection's last use, at most once a minute per connection."""
    from django.core.cache import cache
    from django.utils import timezone
    from moses.models import OAuthConnection
    if cache.add(f'moses:oauth_used:{user.pk}:{token.application_id}', 1, 60):
        OAuthConnection.objects.update_or_create(
            user=user, application_id=token.application_id, defaults={'last_used_at': timezone.now()})


def authenticate_oauth(request):
    """(user, AccessToken) for a DOT bearer token; 401 for a bad one, 403 / 429 for the gates."""
    from oauth2_provider.contrib.rest_framework import OAuth2Authentication
    result = OAuth2Authentication().authenticate(request)
    if result is None:
        raise InvalidToken('Invalid or expired token')
    user, token = result
    if not user.is_active:
        raise AuthenticationFailed('User is inactive', code='user_inactive')
    check_scope_gate(request)
    check_rate_limit(request, user, token)
    touch_last_used(user, token)
    return user, token
