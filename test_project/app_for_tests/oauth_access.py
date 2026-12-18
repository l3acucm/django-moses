from datetime import timedelta

from django.core.management import call_command
from django.utils import timezone
from oauth2_provider.models import AccessToken, Application, Grant, RefreshToken
from rest_framework import status
from rest_framework_simplejwt.tokens import RefreshToken as Jwt

from moses.models import CustomUser, OAuthConnection
from moses.oauth import is_oauth_request
from moses.oauth.scopes import require_scopes
from moses.services.anonymize import anonymize_user
from test_project.app_for_tests.oauth_base import OAuthTestCase, on

SCOPED = '/test-oauth/scoped/'


class AccessTestCase(OAuthTestCase):
    def setUp(self):
        super().setUp()
        self.client_id = self.make_client()
        self.tokens = self.get_tokens(self.client_id)
        self.access = self.tokens['access_token']

    def jwt(self, user=None):
        return self.bearer(str(Jwt.for_user(user or self.user).access_token))

    def error_code(self, response):
        return response.json()['errors'][''][0]['error_code']

    def narrow(self, scope):
        AccessToken.objects.update(scope=scope)


class AuthenticatorTestCase(AccessTestCase):
    def test_jwt_and_oauth_work_side_by_side(self):
        self.assertEqual(self.client.get(SCOPED, **self.jwt()).status_code, 200)
        self.assertEqual(self.client.post(SCOPED, **self.jwt()).status_code, 200)  # a JWT has every scope
        response = self.client.get(SCOPED, **self.bearer(self.access))
        self.assertEqual((response.status_code, response.json()['data']['user']), (200, str(self.user.pk)))

    def test_is_oauth_request(self):
        from rest_framework.test import APIRequestFactory
        from rest_framework.request import Request
        plain = Request(APIRequestFactory().get('/'))
        self.assertFalse(is_oauth_request(plain))
        plain.auth = AccessToken.objects.get(user=self.user)
        self.assertTrue(is_oauth_request(plain))
        with on(OAUTH_ENABLED=False):
            self.assertFalse(is_oauth_request(plain))

    def test_missing_unknown_and_expired_tokens_are_401_with_resource_metadata(self):
        AccessToken.objects.filter(token_checksum__isnull=False).update(expires=timezone.now() - timedelta(seconds=1))
        for headers in ({}, self.bearer('nosuchtoken'), self.bearer(self.access)):
            response = self.client.get(SCOPED, **headers)
            self.assertEqual(response.status_code, 401, headers)
            self.assertIn('resource_metadata="http://testserver/.well-known/oauth-protected-resource"',
                          response['WWW-Authenticate'])
        self.assertIn('error="invalid_token"', self.client.get(SCOPED, **self.bearer('nosuchtoken'))['WWW-Authenticate'])

    def test_a_bad_jwt_is_still_a_401(self):
        self.assertEqual(self.client.get(SCOPED, **self.bearer('a.b.c')).status_code, 401)

    def test_inactive_user(self):
        CustomUser.objects.filter(pk=self.user.pk).update(is_active=False)
        self.assertEqual(self.client.get(SCOPED, **self.bearer(self.access)).status_code, 401)

    def test_token_for_another_resource_is_refused(self):
        AccessToken.objects.update(resource=['http://testserver/mcp/'])
        self.assertEqual(self.client.get(SCOPED, **self.bearer(self.access)).status_code, 401)

    def test_stateless_authentication_refuses_oauth_tokens(self):
        self.assertEqual(self.client.get('/test-oauth/stateless/', **self.bearer(self.access)).status_code, 401)
        self.assertEqual(self.client.get('/test-oauth/stateless/', **self.jwt()).status_code, 200)

    def test_disabled_oauth_leaves_the_old_behaviour(self):
        with on(OAUTH_ENABLED=False):
            response = self.client.get(SCOPED, **self.bearer(self.access))
            self.assertEqual(response.status_code, 401)
            self.assertNotIn('resource_metadata', response['WWW-Authenticate'])
            self.assertEqual(self.client.get(SCOPED, **self.jwt()).status_code, 200)


class ScopeTestCase(AccessTestCase):
    def test_all_listed_scopes_are_needed(self):
        self.narrow('games:read')
        self.assertEqual(self.client.get(SCOPED, **self.bearer(self.access)).status_code, 200)
        response = self.client.post(SCOPED, **self.bearer(self.access))
        self.assertEqual(response.status_code, 403)
        self.assertEqual(self.error_code(response), 'oauth_insufficient_scope')
        header = response['WWW-Authenticate']
        self.assertIn('error="insufficient_scope"', header)
        self.assertIn('scope="games:read games:signup"', header)
        self.assertIn('resource_metadata=', header)

    def test_a_view_without_the_permission_is_closed_to_tokens(self):
        response = self.client.get('/test-oauth/ungated/', **self.bearer(self.access))
        self.assertEqual((response.status_code, self.error_code(response)), (403, 'oauth_scope_not_allowed'))
        self.assertEqual(self.client.get('/test-oauth/ungated/', **self.jwt()).status_code, 200)

    def test_empty_list_means_any_valid_token(self):
        self.assertEqual(self.client.get('/test-oauth/any/', **self.bearer(self.access)).status_code, 200)

    def test_a_missing_key_is_a_refusal(self):
        response = self.client.get('/test-oauth/missing/', **self.bearer(self.access))
        self.assertEqual((response.status_code, self.error_code(response)), (403, 'oauth_scope_not_allowed'))
        self.assertEqual(self.client.post('/test-oauth/missing/', **self.bearer(self.access)).status_code, 200)

    def test_require_scopes_for_code_outside_permissions(self):
        from rest_framework.request import Request
        from rest_framework.test import APIRequestFactory
        request = Request(APIRequestFactory().get('/'))
        require_scopes(request, ['anything'])  # not OAuth: passes
        request.auth = AccessToken.objects.get(user=self.user)
        require_scopes(request, ['games:read'])
        with self.assertRaises(Exception) as caught:
            require_scopes(request, ['games:delete'])
        self.assertEqual(caught.exception.status_code, 403)

    def test_moses_own_viewset_is_closed_to_tokens(self):
        """UserViewSet swaps permission_classes per action; get_permissions() must work mid-authentication."""
        from rest_framework.test import APIRequestFactory
        from moses.authentication import JWTAuthentication
        from moses.views.user import UserViewSet
        factory = APIRequestFactory()
        for method, action in (('get', 'me'), ('delete', 'me'), ('post', 'set_password'), ('get', 'list'),
                               ('post', 'create'), ('post', 'otp_request'), ('get', 'mfa_status')):
            view = UserViewSet.as_view({method: action}, authentication_classes=[JWTAuthentication])
            response = view(getattr(factory, method)('/users/', HTTP_AUTHORIZATION=f'Bearer {self.access}'))
            self.assertEqual(response.status_code, 403, (method, action))

    def test_every_jwt_view_in_the_project_is_closed_to_tokens(self):
        """The default-deny sweep: a view that authenticates with moses JWT and has no RequiresScope refuses tokens."""
        from django.urls import URLPattern, URLResolver, get_resolver, resolve
        from moses.authentication import JWTAuthentication

        def walk(patterns, prefix=''):
            for p in patterns:
                if isinstance(p, URLResolver):
                    yield from walk(p.url_patterns, prefix + str(p.pattern))
                elif isinstance(p, URLPattern):
                    yield prefix + str(p.pattern)

        open_paths = {'/test-oauth/scoped/', '/test-oauth/any/', '/test-oauth/missing/', '/test-oauth/stateless/'}
        checked = 0
        for route in walk(get_resolver().url_patterns):
            path = '/' + route
            if any(ch in route for ch in '<(^$') or path in open_paths or route.startswith(('.well-known', 'admin')):
                continue
            cls = getattr(resolve(path).func, 'view_class', None) or getattr(resolve(path).func, 'cls', None)
            if cls is None or not any(issubclass(a, JWTAuthentication) for a in getattr(cls, 'authentication_classes', [])):
                continue
            checked += 1
            response = self.client.get(path, **self.bearer(self.access))
            self.assertIn(response.status_code, (403, 405), path)
        self.assertGreaterEqual(checked, 2)  # /test-oauth/ungated/ and /oauth/connections/


class RateLimitTestCase(AccessTestCase):
    def test_the_21st_request_is_429(self):
        headers = self.bearer(self.access)
        codes = [self.client.get(SCOPED, **headers).status_code for _ in range(21)]
        self.assertEqual(codes, [200] * 20 + [429])
        response = self.client.get(SCOPED, **headers)
        self.assertIn('Retry-After', response)
        self.assertEqual(self.error_code(response), 'oauth_rate_limited')
        self.assertEqual(response.json()['errors'][''][0]['kwargs']['message'], 'Too many requests. Wait a minute and try again.')

    def test_message_follows_the_users_language(self):
        CustomUser.objects.filter(pk=self.user.pk).update(preferred_language='ru')
        with on(OAUTH_RATE_LIMIT=(1, 60)):
            self.client.get(SCOPED, **self.bearer(self.access))
            response = self.client.get(SCOPED, **self.bearer(self.access))
        self.assertEqual(response.json()['errors'][''][0]['kwargs']['message'],
                         'Слишком много запросов. Подождите минуту и попробуйте снова.')

    def test_jwt_is_not_limited(self):
        with on(OAUTH_RATE_LIMIT=(1, 60)):
            self.assertEqual({self.client.get(SCOPED, **self.jwt()).status_code for _ in range(5)}, {200})

    def test_the_limit_is_per_user_and_application_not_per_token(self):
        with on(OAUTH_RATE_LIMIT=(2, 60)):
            self.client.get(SCOPED, **self.bearer(self.access))
            self.client.get(SCOPED, **self.bearer(self.access))
            refreshed = self.client.post('/oauth/token/', {
                'grant_type': 'refresh_token', 'refresh_token': self.tokens['refresh_token'],
                'client_id': self.client_id}).json()
            self.assertEqual(self.client.get(SCOPED, **self.bearer(refreshed['access_token'])).status_code, 429)
            other = self.make_client(client_name='Other')
            other_tokens = self.get_tokens(other)
            self.assertEqual(self.client.get(SCOPED, **self.bearer(other_tokens['access_token'])).status_code, 200)

    def test_no_limit_when_none(self):
        with on(OAUTH_RATE_LIMIT=None):
            self.assertEqual({self.client.get(SCOPED, **self.bearer(self.access)).status_code for _ in range(25)}, {200})


class RevocationTestCase(AccessTestCase):
    def assertDead(self):
        self.assertEqual(self.client.get(SCOPED, **self.bearer(self.access)).status_code, 401)
        refresh = self.client.post('/oauth/token/', {
            'grant_type': 'refresh_token', 'refresh_token': self.tokens['refresh_token'], 'client_id': self.client_id})
        self.assertEqual(refresh.status_code, 400)

    def test_password_change(self):
        self.user.set_password('another-password')
        self.user.save()
        self.assertDead()

    def test_an_unrelated_save_keeps_tokens(self):
        self.user.first_name = 'Ann'
        self.user.save()
        self.user.save(update_fields=['first_name'])
        self.assertEqual(self.client.get(SCOPED, **self.bearer(self.access)).status_code, 200)

    def test_loading_a_fresh_copy_and_saving_keeps_tokens(self):
        user = CustomUser.objects.get(pk=self.user.pk)
        user.last_name = 'X'
        user.save()
        self.assertEqual(self.client.get(SCOPED, **self.bearer(self.access)).status_code, 200)

    def test_password_wiped_by_the_first_proof_of_a_number(self):
        from moses.services import otp_login
        CustomUser.objects.filter(pk=self.user.pk).update(
            is_phone_number_confirmed=False, phone_number_confirmation_pin=123456)
        otp_login.verify_login_code(CustomUser.objects.get(pk=self.user.pk), '123456')
        self.assertDead()

    def test_hasher_upgrade_also_revokes(self):
        from django.contrib.auth.hashers import make_password
        CustomUser.objects.filter(pk=self.user.pk).update(password=make_password('abcxyz123', hasher='pbkdf2_sha1'))
        user = CustomUser.objects.get(pk=self.user.pk)
        self.assertTrue(user.check_password('abcxyz123'))  # re-hashes with the preferred hasher and saves
        self.assertDead()

    def test_queryset_update_is_not_seen(self):
        CustomUser.objects.filter(pk=self.user.pk).update(password='!')
        self.assertEqual(self.client.get(SCOPED, **self.bearer(self.access)).status_code, 200)

    def test_anonymization(self):
        anonymize_user(self.user)
        self.assertDead()
        self.assertFalse(AccessToken.objects.filter(user=self.user).exists())
        self.assertFalse(RefreshToken.objects.filter(user=self.user, revoked__isnull=True).exists())

    def test_deactivation(self):
        self.user.is_active = False
        self.user.save()
        self.assertFalse(AccessToken.objects.filter(user=self.user).exists())

    def test_unused_grants_go_too(self):
        self.consent_post(self.client_id)  # a code nobody exchanged
        self.assertTrue(Grant.objects.filter(user=self.user).exists())
        self.user.set_password('x')
        self.user.save()
        self.assertFalse(Grant.objects.filter(user=self.user).exists())

    def test_nothing_happens_while_oauth_is_off(self):
        with on(OAUTH_ENABLED=False):
            self.user.set_password('x')
            self.user.save()
        self.assertTrue(AccessToken.objects.filter(user=self.user).exists())


class ConnectionsTestCase(AccessTestCase):
    URL = '/oauth/connections/'

    def test_list(self):
        response = self.client.get(self.URL, **self.jwt())
        self.assertEqual(response.status_code, 200)
        [row] = response.json()['data']
        app = Application.objects.get(client_id=self.client_id)
        self.assertEqual(row['id'], app.pk)
        self.assertEqual(row['name'], 'Claude')
        self.assertEqual(row['redirect_host'], 'client.example')
        self.assertEqual(row['scopes'], [{'code': 'games:read', 'description': 'View games'},
                                         {'code': 'games:signup', 'description': 'Sign up for games'}])
        self.assertEqual(set(row), {'id', 'name', 'redirect_host', 'scopes', 'connected_at',
                                    'last_token_issued_at', 'last_used_at', 'expires_at'})
        self.assertIsNone(row['last_used_at'])  # connected, never used
        self.assertNotIn('logo_uri', row)
        self.assertGreater(row['expires_at'], row['last_token_issued_at'])

    def test_descriptions_in_the_users_language(self):
        CustomUser.objects.filter(pk=self.user.pk).update(preferred_language='ru')
        user = CustomUser.objects.get(pk=self.user.pk)
        with on(LANGUAGE_CHOICES=(('en', 'English'), ('ru', 'Russian'))):
            [row] = self.client.get(self.URL, **self.jwt(user)).json()['data']
        self.assertEqual(row['scopes'][0]['description'], 'Смотреть игры')

    def test_each_user_sees_only_their_own(self):
        other = self.make_user('+996700000009')
        self.assertEqual(self.client.get(self.URL, **self.jwt(other)).json()['data'], [])
        self.assertEqual(self.client.delete(f'{self.URL}{Application.objects.get().pk}/', **self.jwt(other)).status_code, 404)
        self.assertEqual(self.client.get(SCOPED, **self.bearer(self.access)).status_code, 200)

    def test_disconnect_revokes_only_that_application(self):
        other_id = self.make_client(client_name='Other')
        other_tokens = self.get_tokens(other_id)
        app = Application.objects.get(client_id=self.client_id)
        response = self.client.delete(f'{self.URL}{app.pk}/', **self.jwt())
        self.assertEqual(response.status_code, 204)
        self.assertEqual(self.client.get(SCOPED, **self.bearer(self.access)).status_code, 401)
        self.assertEqual(self.client.get(SCOPED, **self.bearer(other_tokens['access_token'])).status_code, 200)
        self.assertEqual([r['name'] for r in self.client.get(self.URL, **self.jwt()).json()['data']], ['Other'])
        self.assertTrue(Application.objects.filter(pk=app.pk).exists())  # the client itself stays
        self.assertEqual(self.client.delete(f'{self.URL}{app.pk}/', **self.jwt()).status_code, 404)

    def test_anonymous_is_401(self):
        self.assertEqual(self.client.get(self.URL).status_code, 401)

    def test_an_oauth_token_cannot_reach_it(self):
        response = self.client.get(self.URL, **self.bearer(self.access))
        self.assertEqual((response.status_code, self.error_code(response)), (403, 'oauth_scope_not_allowed'))
        app = Application.objects.get()
        self.assertEqual(self.client.delete(f'{self.URL}{app.pk}/', **self.bearer(self.access)).status_code, 403)

    def used_at(self):
        [row] = self.client.get(self.URL, **self.jwt()).json()['data']
        return row['last_used_at']

    def test_last_used_at_is_set_by_an_oauth_request_and_throttled_to_a_minute(self):
        from django.core.cache import cache
        self.client.get(SCOPED, **self.bearer(self.access))
        first = self.used_at()
        self.assertIsNotNone(first)
        past = timezone.now() - timedelta(hours=1)
        OAuthConnection.objects.update(last_used_at=past)
        self.client.get(SCOPED, **self.bearer(self.access))  # inside the minute: no write
        self.assertEqual(OAuthConnection.objects.get().last_used_at, past)
        cache.clear()  # the minute is over
        self.client.get(SCOPED, **self.bearer(self.access))
        self.assertGreater(OAuthConnection.objects.get().last_used_at, past)
        self.assertEqual(OAuthConnection.objects.count(), 1)

    def test_an_app_jwt_and_a_refused_request_do_not_count_as_use(self):
        self.client.get(SCOPED, **self.jwt())
        self.client.get('/test-oauth/ungated/', **self.bearer(self.access))  # 403 by default-deny
        self.assertFalse(OAuthConnection.objects.exists())

    def test_disconnect_forgets_the_last_use(self):
        self.client.get(SCOPED, **self.bearer(self.access))
        self.client.delete(f'{self.URL}{Application.objects.get().pk}/', **self.jwt())
        self.assertFalse(OAuthConnection.objects.exists())

    def test_a_disconnected_app_can_connect_again(self):
        app = Application.objects.get()
        self.client.delete(f'{self.URL}{app.pk}/', **self.jwt())
        self.get_tokens(self.client_id)
        self.assertEqual(len(self.client.get(self.URL, **self.jwt()).json()['data']), 1)


class CleanupCommandTestCase(OAuthTestCase):
    def test_deletes_old_unused_dcr_clients_only(self):
        unused = self.make_client(client_name='Unused')
        used = self.make_client(client_name='Used')
        young = self.make_client(client_name='Young')
        self.get_tokens(used)
        Application.objects.exclude(client_id=young).update(created=timezone.now() - timedelta(days=8))
        call_command('clear_unused_oauth_clients')
        self.assertEqual(set(Application.objects.values_list('name', flat=True)), {'Used', 'Young'})
