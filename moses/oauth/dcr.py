import json
import logging
import unicodedata
from urllib.parse import urlsplit

from django.http import JsonResponse
from oauth2_provider.views.dynamic_client_registration import DynamicClientRegistrationView

from moses.conf import settings
from moses.oauth.conf import _extra_schemes
from moses.services.otp_login import client_ip, count_hit

logger = logging.getLogger('moses.oauth')

LOOPBACK = {'localhost', '127.0.0.1', '::1'}
MAX_REDIRECT_URIS = 5


def _bad(error, description, status=400):
    return JsonResponse({'error': error, 'error_description': description}, status=status)


def check_metadata(data):
    """The narrowing of DCR: an (error, description) pair, or None when the request is fine."""
    grants = data.get('grant_types', ['authorization_code'])
    if not isinstance(grants, list) or not set(grants) <= {'authorization_code', 'refresh_token'}:
        return 'invalid_client_metadata', 'grant_types: only authorization_code and refresh_token'
    if data.get('response_types', ['code']) != ['code']:
        return 'invalid_client_metadata', 'response_types: only code'
    method = data.get('token_endpoint_auth_method', 'client_secret_basic')
    if method not in settings.OAUTH_DCR_AUTH_METHODS:
        return 'invalid_client_metadata', 'token_endpoint_auth_method is not supported'
    if 'jwks' in data or 'jwks_uri' in data:
        return 'invalid_client_metadata', 'jwks and jwks_uri are not supported'

    name = data.get('client_name')
    if not isinstance(name, str) or not 1 <= len(name) <= 100 or any(
            unicodedata.category(c).startswith('C') for c in name):
        return 'invalid_client_metadata', 'client_name: 1-100 characters, no control characters'
    squash = lambda v: ''.join(v.lower().split())
    if squash(name) in {squash(n) for n in settings.OAUTH_RESERVED_CLIENT_NAMES}:
        return 'invalid_client_metadata', 'client_name is reserved'

    uris = data.get('redirect_uris')
    if not isinstance(uris, list) or not 1 <= len(uris) <= MAX_REDIRECT_URIS or not all(
            isinstance(u, str) for u in uris):
        return 'invalid_redirect_uri', f'redirect_uris: 1 to {MAX_REDIRECT_URIS} strings'
    forbidden = {s.lower() for s in settings.OAUTH_FORBIDDEN_REDIRECT_SCHEMES}
    for uri in uris:
        parts = urlsplit(uri)
        if not parts.scheme or parts.scheme.lower() in forbidden:
            return 'invalid_redirect_uri', 'redirect_uris: this scheme is not allowed'
        if parts.scheme.lower() == 'http' and parts.hostname not in LOOPBACK:
            return 'invalid_redirect_uri', 'redirect_uris: http only for localhost'
    return None


class RegistrationView(DynamicClientRegistrationView):
    """RFC 7591 registration, open but narrowed: IP limit, safe grants, redirect and name rules."""

    def post(self, request, *args, **kwargs):
        limit = settings.OAUTH_DCR_IP_LIMIT
        ip = client_ip(request)
        if limit and count_hit(f'moses:oauth_dcr_ip:{ip}', limit[1]) > limit[0]:
            return _bad('too_many_requests', 'Too many registrations from this address', 429)
        try:
            data = json.loads(request.body)
        except ValueError:
            data = None
        if not isinstance(data, dict):  # let DOT answer with its own error
            return super().post(request, *args, **kwargs)
        problem = check_metadata(data)
        if problem:
            return _bad(*problem)
        schemes = tuple(urlsplit(u).scheme.lower() for u in data['redirect_uris'])
        marker = _extra_schemes.set(schemes)
        try:
            response = super().post(request, *args, **kwargs)
        finally:
            _extra_schemes.reset(marker)
        if response.status_code == 201:
            logger.info('oauth_client_registered', extra={
                'ip': ip, 'client_name': data['client_name'],
                'redirect_hosts': sorted({urlsplit(u).netloc or urlsplit(u).scheme for u in data['redirect_uris']})})
        return response
