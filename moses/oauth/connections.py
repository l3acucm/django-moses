from datetime import timedelta
from urllib.parse import urlsplit

from django.db.models import Max, Min
from django.utils import timezone
from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from moses.authentication import JWTAuthentication
from moses.conf import settings
from moses.models import OAuthConnection
from moses.oauth.conf import pick_language
from moses.oauth.revoke import revoke_tokens
from moses.oauth.conf import describe


def live_application_ids(user):
    """Applications with a live refresh token or a live access token of the user."""
    from oauth2_provider.models import get_access_token_model, get_refresh_token_model
    now = timezone.now()
    idle = timedelta(seconds=settings.OAUTH_REFRESH_TOKEN_TTL)
    refresh = get_refresh_token_model().objects.filter(
        user=user, revoked__isnull=True, access_token__expires__gt=now - idle)
    access = get_access_token_model().objects.filter(user=user, expires__gt=now)
    return {*refresh.values_list('application_id', flat=True), *access.values_list('application_id', flat=True)}


def connection_row(user, application, lang):
    from oauth2_provider.models import get_access_token_model, get_refresh_token_model
    tokens = get_access_token_model().objects.filter(user=user, application=application).order_by('-created')
    last = tokens.first()
    refresh = get_refresh_token_model().objects.filter(user=user, application=application)
    live = refresh.filter(revoked__isnull=True).order_by('-created').first()
    first = refresh.filter(token_family=live.token_family).aggregate(first=Min('created'))['first'] \
        if live and live.token_family else None
    first_uri = application.redirect_uris.split()[0] if application.redirect_uris else ''
    parts = urlsplit(first_uri)
    expires = None
    if live and live.access_token_id:
        expires = live.access_token.expires + timedelta(seconds=settings.OAUTH_REFRESH_TOKEN_TTL)
    elif last:
        expires = last.expires
    return {
        'id': application.pk,
        'name': application.name,
        'redirect_host': parts.netloc or parts.scheme,
        'scopes': [{'code': s, 'description': describe(s, lang)}
                   for s in (last.scope.split() if last else []) if s in settings.OAUTH_SCOPES],
        'connected_at': first or (last.created if last else None),
        'last_token_issued_at': tokens.aggregate(last=Max('created'))['last'],
        'last_used_at': OAuthConnection.objects.filter(user=user, application_id=application.pk)
                        .values_list('last_used_at', flat=True).first(),
        'expires_at': expires,
    }


class ConnectionsView(APIView):
    """The user's connected OAuth apps. App JWT only: no RequiresScope, so a token can't reach it."""
    authentication_classes = [JWTAuthentication]
    permission_classes = [IsAuthenticated]

    def get(self, request):
        from oauth2_provider.models import get_application_model
        lang = pick_language(request, request.user)
        apps = get_application_model().objects.filter(pk__in=live_application_ids(request.user))
        return Response([connection_row(request.user, a, lang) for a in apps.order_by('name', 'pk')])


class ConnectionDetailView(APIView):
    authentication_classes = [JWTAuthentication]
    permission_classes = [IsAuthenticated]

    def delete(self, request, application_id):
        from oauth2_provider.models import get_application_model
        application = get_application_model().objects.filter(pk=application_id).first()
        if application is None or application.pk not in live_application_ids(request.user):
            return Response(status=status.HTTP_404_NOT_FOUND)
        revoke_tokens(request.user, application)
        return Response(status=status.HTTP_204_NO_CONTENT)
