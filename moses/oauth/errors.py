from rest_framework import status

from moses.common.exceptions import CustomAPIException, KwargsError


def api_error(code, status_code, kwargs=None, auth_header=None, wait=None):
    exc = CustomAPIException({'': [KwargsError(code=code, kwargs=kwargs)]}, status_code=status_code)
    # DRF's exception_handler turns these two attributes into response headers.
    exc.auth_header = auth_header
    exc.wait = wait
    return exc


def challenge(request, **params):
    """A Bearer challenge with the RFC 9728 resource_metadata link."""
    from oauth2_provider.www_authenticate import build_bearer_challenge
    return build_bearer_challenge(request, oauth2_error=params or None, realm='api')


def insufficient_scope(request, scopes):
    header = challenge(request, error='insufficient_scope', scope=' '.join(scopes))
    return api_error('oauth_insufficient_scope', status.HTTP_403_FORBIDDEN,
                     kwargs={'scope': ' '.join(scopes)}, auth_header=header)
