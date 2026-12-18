import json
from urllib.parse import urlsplit

from django.test import override_settings

from test_project.app_for_tests.oauth_base import REDIRECT, RESOURCE, OAuthTestCase, on, pkce, query


class DcrTestCase(OAuthTestCase):
    def test_registers_a_public_client(self):
        response = self.register()
        self.assertEqual(response.status_code, 201)
        body = response.json()
        self.assertEqual(body['client_name'], 'Claude')
        self.assertEqual(body['redirect_uris'], [REDIRECT])
        self.assertEqual(body['token_endpoint_auth_method'], 'none')

    def test_ip_limit(self):
        with on(OAUTH_DCR_IP_LIMIT=(2, 60)):
            self.assertEqual([self.register().status_code for _ in range(3)], [201, 201, 429])

    def test_refuses_dangerous_settings(self):
        for bad in ({'grant_types': ['implicit']}, {'grant_types': ['client_credentials']},
                    {'grant_types': ['password']}, {'response_types': ['token']},
                    {'token_endpoint_auth_method': 'private_key_jwt'}, {'jwks_uri': 'https://x.example/jwks'},
                    {'jwks': {'keys': []}}):
            self.assertEqual(self.register(**bad).status_code, 400, bad)

    def test_redirect_uri_policy(self):
        good = ['https://claude.ai/api/mcp/auth_callback', 'http://localhost:6274/oauth/callback',
                'http://127.0.0.1:33418/cb', 'cursor://anysphere.cursor-retrieval/oauth/callback',
                'vscode://ms-vscode.mcp/cb', 'com.example.app:/oauth2redirect']
        for uri in good:
            self.assertEqual(self.register(redirect_uris=[uri]).status_code, 201, uri)
        for uri in ('javascript:alert(1)', 'data:text/html,hi', 'file:///etc/passwd', 'http://evil.example/cb',
                    'JavaScript://x/%0aalert(1)', 'noscheme', 'https://a.example/cb#frag'):
            response = self.register(redirect_uris=[uri])
            self.assertEqual(response.status_code, 400, uri)
        self.assertEqual(self.register(redirect_uris=[]).status_code, 400)
        self.assertEqual(self.register(redirect_uris=[f'https://a{i}.example/cb' for i in range(6)]).status_code, 400)

    def test_client_name_rules(self):
        for name in ('', 'x' * 101, 'bad\x00name', 'rtl‮override', 'new\nline', None, 5):
            self.assertEqual(self.register(client_name=name).status_code, 400, repr(name))
        with on(OAUTH_RESERVED_CLIENT_NAMES=['Cashflow Official']):
            self.assertEqual(self.register(client_name='  cashflow   OFFICIAL').status_code, 400)
            self.assertEqual(self.register(client_name='Claude').status_code, 201)

    def test_malformed_body_is_a_400(self):
        response = self.client.post('/oauth/register/', 'nope', content_type='application/json')
        self.assertEqual(response.status_code, 400)

    def test_registered_schemes_do_not_leak_into_the_next_request(self):
        from django.conf import settings
        self.assertEqual(self.register(redirect_uris=['cursor://x/cb']).status_code, 201)
        self.assertEqual(set(settings.OAUTH2_PROVIDER['ALLOWED_REDIRECT_URI_SCHEMES']), {'http', 'https'})


class AuthorizeTestCase(OAuthTestCase):
    def setUp(self):
        super().setUp()
        self.client_id = self.make_client()

    def test_anonymous_goes_to_the_login_page_and_back(self):
        response = self.client.get('/oauth/authorize/', self.authorize_params(self.client_id))
        self.assertEqual(response.status_code, 302)
        self.assertTrue(response['Location'].startswith('/oauth/login/?next=/oauth/authorize/%3F'))

    def test_full_flow(self):
        tokens = self.get_tokens(self.client_id)
        self.assertEqual(tokens['scope'], 'games:read games:signup')
        self.assertEqual(tokens['expires_in'], 300)
        self.assertEqual(tokens['token_type'], 'Bearer')
        self.assertNotIn('.', tokens['access_token'])
        response = self.client.get('/test-oauth/scoped/', **self.bearer(tokens['access_token']))
        self.assertEqual(response.status_code, 200)

    def test_state_and_iss_come_back(self):
        response = self.consent_post(self.client_id)
        q = query(response)
        self.assertEqual(q['state'], 'xyz')
        self.assertEqual(q['iss'], 'https://abc.xyz')

    def test_cancel_is_access_denied(self):
        response = self.consent_post(self.client_id, allow=False)
        self.assertEqual(query(response)['error'], 'access_denied')
        self.assertTrue(response['Location'].startswith(REDIRECT))

    def test_pkce_is_required_and_s256_only(self):
        self.client.force_login(self.user, backend='moses.authentication.MFAModelBackend')
        params = self.authorize_params(self.client_id)
        no_pkce = {k: v for k, v in params.items() if not k.startswith('code_challenge')}
        self.assertEqual(query(self.client.get('/oauth/authorize/', no_pkce))['error'], 'invalid_request')
        # plain is refused where DOT creates the code: when the user presses Allow
        response = self.consent_post(self.client_id, code_challenge_method='plain')
        self.assertEqual(query(response)['error'], 'invalid_request')
        self.assertNotIn('code', query(response))

    def test_wrong_verifier_is_invalid_grant(self):
        code = query(self.consent_post(self.client_id))['code']
        response = self.client.post('/oauth/token/', {
            'grant_type': 'authorization_code', 'code': code, 'redirect_uri': REDIRECT,
            'client_id': self.client_id, 'code_verifier': pkce()[0]})
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.json()['error'], 'invalid_grant')

    def test_scope_is_required(self):
        self.client.force_login(self.user, backend='moses.authentication.MFAModelBackend')
        params = self.authorize_params(self.client_id)
        del params['scope']
        self.assertEqual(query(self.client.get('/oauth/authorize/', params))['error'], 'invalid_scope')

    def test_unknown_scope_is_invalid_scope(self):
        self.client.force_login(self.user, backend='moses.authentication.MFAModelBackend')
        response = self.client.get('/oauth/authorize/', self.authorize_params(self.client_id, scope='games:read root'))
        self.assertEqual(query(response)['error'], 'invalid_scope')

    def test_resource_is_required_and_must_be_allowed(self):
        self.client.force_login(self.user, backend='moses.authentication.MFAModelBackend')
        params = self.authorize_params(self.client_id)
        del params['resource']
        self.assertEqual(query(self.client.get('/oauth/authorize/', params))['error'], 'invalid_target')
        foreign = self.authorize_params(self.client_id, resource='https://evil.example/')
        self.assertEqual(query(self.client.get('/oauth/authorize/', foreign))['error'], 'invalid_target')

    def test_resource_may_be_optional_by_setting(self):
        params = self.authorize_params(self.client_id)
        del params['resource']
        self.client.force_login(self.user, backend='moses.authentication.MFAModelBackend')
        with on(OAUTH_REQUIRE_RESOURCE=False):
            self.assertEqual(self.client.get('/oauth/authorize/', params).status_code, 200)

    def test_tampered_resource_on_post_is_refused(self):
        self.client.force_login(self.user, backend='moses.authentication.MFAModelBackend')
        params = self.authorize_params(self.client_id, resource='https://evil.example/')
        form = {k: params[k] for k in ('client_id', 'redirect_uri', 'response_type', 'state', 'scope',
                                       'code_challenge', 'code_challenge_method', 'resource')}
        response = self.client.post('/oauth/authorize/', {**form, 'allow': '1'})
        self.assertEqual(response.status_code, 200)  # form error, nothing issued

    def test_refresh_rotates_and_a_replayed_token_kills_the_family(self):
        tokens = self.get_tokens(self.client_id)
        refresh = lambda token: self.client.post('/oauth/token/', {
            'grant_type': 'refresh_token', 'refresh_token': token, 'client_id': self.client_id})
        first = refresh(tokens['refresh_token'])
        self.assertEqual(first.status_code, 200)
        second = first.json()
        self.assertNotEqual(second['refresh_token'], tokens['refresh_token'])
        self.assertEqual(second['scope'], 'games:read games:signup')
        self.assertEqual(refresh(tokens['refresh_token']).status_code, 400)  # replay
        self.assertEqual(refresh(second['refresh_token']).status_code, 400)  # the family is dead
        self.assertEqual(self.client.get('/test-oauth/scoped/', **self.bearer(second['access_token'])).status_code, 401)

    def test_revoke_token(self):
        tokens = self.get_tokens(self.client_id)
        response = self.client.post('/oauth/revoke_token/', {
            'token': tokens['access_token'], 'client_id': self.client_id})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(self.client.get('/test-oauth/scoped/', **self.bearer(tokens['access_token'])).status_code, 401)

    def test_tokens_are_stored_hashed(self):
        from oauth2_provider.models import AccessToken
        tokens = self.get_tokens(self.client_id)
        self.assertNotIn(tokens['access_token'], AccessToken.objects.values_list('token', flat=True))

    def test_access_token_never_has_a_dot(self):
        from oauthlib.common import generate_token
        self.assertFalse(any('.' in generate_token() for _ in range(10000)))
        from oauth2_provider.generators import generate_client_secret
        self.assertNotIn('.', generate_client_secret())
