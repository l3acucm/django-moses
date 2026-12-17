import base64
import hashlib
import secrets
from urllib.parse import parse_qs, urlsplit

from django.conf import settings
from django.contrib.sites.models import Site
from django.core.cache import cache
from django.test import TestCase, override_settings

from moses.models import CustomUser
from moses.oauth.conf import provider_settings

MOSES_ON = {**settings.MOSES, 'OAUTH_ENABLED': True, 'OAUTH_DCR_IP_LIMIT': None}
REDIRECT = 'https://client.example/cb'
RESOURCE = 'http://testserver/'


def on(**extra):
    return override_settings(MOSES={**MOSES_ON, **extra})


def pkce():
    verifier = secrets.token_urlsafe(48)
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b'=').decode()
    return verifier, challenge


def query(response):
    return {k: v[0] for k, v in parse_qs(urlsplit(response['Location']).query).items()}


class OAuthTestCase(TestCase):
    """OAuth on, a site, a confirmed user with a password, a registered client."""

    def setUp(self):
        cache.clear()
        self.moses = override_settings(MOSES=MOSES_ON)
        self.moses.enable()
        self.addCleanup(self.moses.disable)
        self.site = Site.objects.create(domain='abc.xyz')
        self.user = self.make_user('+996700000001')
        self.verifier, self.challenge = pkce()

    def make_user(self, phone, password='abcxyz123', **kw):
        user = CustomUser(site=self.site, phone_number=phone, is_phone_number_confirmed=True, **kw)
        user.set_password(password)
        user.save()
        return user

    def register(self, **data):
        import json
        body = {'client_name': 'Claude', 'redirect_uris': [REDIRECT], 'token_endpoint_auth_method': 'none',
                'grant_types': ['authorization_code', 'refresh_token'], **data}
        return self.client.post('/oauth/register/', json.dumps(body), content_type='application/json')

    def make_client(self, **data):
        response = self.register(**data)
        assert response.status_code == 201, response.content
        return response.json()['client_id']

    def authorize_params(self, client_id, **extra):
        return {'client_id': client_id, 'response_type': 'code', 'redirect_uri': REDIRECT, 'state': 'xyz',
                'scope': 'games:read games:signup', 'code_challenge': self.challenge,
                'code_challenge_method': 'S256', 'resource': RESOURCE, **extra}

    def consent_post(self, client_id, allow=True, granted=None, **extra):
        """Opens the consent page logged in and answers it."""
        self.client.force_login(self.user, backend='moses.authentication.MFAModelBackend')
        params = self.authorize_params(client_id, **extra)
        page = self.client.get('/oauth/authorize/', params)
        assert page.status_code == 200, page.content
        form = {k: params.get(k, '') for k in ('client_id', 'redirect_uri', 'response_type', 'state',
                                                'scope', 'code_challenge', 'code_challenge_method', 'resource')}
        if allow:
            form['allow'] = '1'
        if granted is not None:
            form['granted'] = granted
        return self.client.post('/oauth/authorize/', form)

    def get_tokens(self, client_id, granted=None, **extra):
        response = self.consent_post(client_id, granted=granted, **extra)
        assert response.status_code == 302, response.content
        code = query(response)['code']
        token = self.client.post('/oauth/token/', {
            'grant_type': 'authorization_code', 'code': code, 'redirect_uri': REDIRECT,
            'client_id': client_id, 'code_verifier': self.verifier, 'resource': RESOURCE})
        assert token.status_code == 200, token.content
        self.client.logout()
        return token.json()

    def bearer(self, token):
        return {'HTTP_AUTHORIZATION': f'Bearer {token}'}
