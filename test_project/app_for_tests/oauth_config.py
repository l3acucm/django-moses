from types import SimpleNamespace
from unittest import mock

from django.core.exceptions import ImproperlyConfigured
from django.test import SimpleTestCase, TestCase, override_settings

from moses.conf import Settings, default_settings
from moses.oauth.conf import AnySchemes, pick_language, provider_settings, text
from moses.oauth.scopes import MosesScopes
from test_project.app_for_tests.oauth_base import MOSES_ON, OAuthTestCase, on


class DisabledTestCase(TestCase):
    def test_every_route_is_404(self):
        for url in ('/.well-known/oauth-authorization-server', '/.well-known/oauth-protected-resource',
                    '/oauth/authorize/', '/oauth/login/', '/oauth/register/', '/oauth/connections/',
                    '/oauth/token/', '/oauth/revoke_token/'):
            self.assertEqual(self.client.get(url).status_code, 404, url)

    def test_register_is_404_too(self):
        self.assertEqual(self.client.post('/oauth/register/', '{}', content_type='application/json').status_code, 404)


class SettingsValidationTestCase(SimpleTestCase):
    def build(self, **extra):
        with mock.patch('moses.conf.django_settings', SimpleNamespace(MOSES={**MOSES_ON, **extra})):
            return Settings(default_settings)

    def test_good_config(self):
        self.assertTrue(self.build().OAUTH_ENABLED)

    def test_bad_configs_raise(self):
        for bad in ({'OAUTH_SCOPES': {}}, {'OAUTH_ALLOWED_RESOURCES': []}, {'OAUTH_DEFAULT_SCOPES': ['nope']},
                    {'OAUTH_RATE_LIMIT': (1,)}, {'OAUTH_DCR_AUTH_METHODS': ('private_key_jwt',)},
                    {'OAUTH_LOGIN_PROVIDERS': ()}):
            with self.assertRaises(ImproperlyConfigured, msg=bad):
                self.build(**bad)

    def test_unset_values_follow_the_project(self):
        s = self.build(OAUTH_PROJECT_NAME=None, OAUTH_SITE_DOMAIN=None, OAUTH_ISSUER=None, URL_PREFIX='https://x.io/')
        self.assertEqual((s.OAUTH_PROJECT_NAME, s.OAUTH_SITE_DOMAIN, s.OAUTH_ISSUER), ('abc.xyz', 'abc.xyz', 'https://x.io'))

    def test_disabled_config_is_not_validated(self):
        self.assertFalse(self.build(OAUTH_ENABLED=False, OAUTH_SCOPES={}).OAUTH_ENABLED)


class ProviderSettingsTestCase(SimpleTestCase):
    def test_secure_values(self):
        p = provider_settings({'OAUTH_ISSUER': 'https://api.example/'})
        self.assertTrue(p['PKCE_REQUIRED'] and p['COMPLIANT_BCP_RFC9700_TOKEN_STORAGE'])
        self.assertEqual(p['OIDC_ISS_ENDPOINT'], 'https://api.example')
        self.assertEqual((p['ACCESS_TOKEN_EXPIRE_SECONDS'], p['REFRESH_TOKEN_EXPIRE_SECONDS']), (300, 7776000))
        self.assertEqual(p['OAUTH2_GRANT_TYPES_SUPPORTED'], ['authorization_code', 'refresh_token'])
        self.assertTrue(p['ROTATE_REFRESH_TOKEN'] and p['REFRESH_TOKEN_REUSE_PROTECTION'])

    def test_any_scheme_but_the_forbidden(self):
        schemes = provider_settings()['ALLOWED_REDIRECT_URI_SCHEMES']
        self.assertIsInstance(schemes, AnySchemes)
        self.assertIn('cursor', schemes)
        self.assertIn('vscode', schemes)
        for scheme in ('javascript', 'DATA', 'file'):
            self.assertNotIn(scheme, schemes)
        self.assertEqual(set(schemes), {'http', 'https'})


class TextsTestCase(TestCase):
    def test_owner_wording_in_russian(self):
        self.assertEqual(text('consent_title', 'ru', name='Claude'),
                         'Приложение «Claude» просит доступ к вашему аккаунту Cashflow')
        self.assertEqual(text('allow', 'ru'), 'Разрешить')
        self.assertEqual(text('deny', 'ru'), 'Отмена')
        self.assertEqual(text('unverified_warning', 'ru', domain='claude.ai'),
                         'Непроверенное приложение. Адрес возврата: claude.ai. Разрешайте только если вы сами его подключали.')
        self.assertEqual(text('rate_limited', 'ru'), 'Слишком много запросов. Подождите минуту и попробуйте снова.')

    def test_every_language_has_every_key(self):
        from moses.oauth.defaults import DEFAULT_TEXTS
        for lang in ('en', 'kg'):
            self.assertEqual(set(DEFAULT_TEXTS[lang]), set(DEFAULT_TEXTS['ru']), lang)

    def test_project_overrides_one_key_and_keeps_the_rest(self):
        with on(OAUTH_TEXTS={'ru': {'allow': 'Да'}}, OAUTH_PROJECT_NAME='Cashflow'):
            self.assertEqual(text('allow', 'ru'), 'Да')
            self.assertEqual(text('deny', 'ru'), 'Отмена')
            self.assertIn('Cashflow', text('consent_title', 'ru', name='X'))

    def test_unknown_language_falls_back_to_english(self):
        self.assertEqual(text('allow', 'de'), 'Allow')

    def test_language_order(self):
        request = SimpleNamespace(GET={'lang': 'kg'}, META={'HTTP_ACCEPT_LANGUAGE': 'ru'})
        self.assertEqual(pick_language(request), 'kg')
        request = SimpleNamespace(GET={}, META={'HTTP_ACCEPT_LANGUAGE': 'ru-RU,en;q=0.5'})
        self.assertEqual(pick_language(request), 'ru')
        request = SimpleNamespace(GET={}, META={})
        self.assertEqual(pick_language(request), 'en')


class ScopesBackendTestCase(OAuthTestCase):
    def test_registry_comes_from_the_config(self):
        backend = MosesScopes()
        self.assertEqual(set(backend.get_available_scopes()), {'games:read', 'games:signup', 'games:delete'})
        self.assertEqual(backend.get_default_scopes(), [])
        self.assertEqual(backend.get_all_scopes()['games:read'], 'View games')


class MetadataTestCase(OAuthTestCase):
    def test_authorization_server(self):
        data = self.client.get('/.well-known/oauth-authorization-server').json()
        self.assertEqual(data['issuer'], 'https://abc.xyz')
        self.assertEqual(data['code_challenge_methods_supported'], ['S256'])
        self.assertEqual(data['response_types_supported'], ['code'])
        self.assertEqual(data['grant_types_supported'], ['authorization_code', 'refresh_token'])
        self.assertEqual(data['scopes_supported'], ['games:delete', 'games:read', 'games:signup'])
        self.assertEqual(data['token_endpoint'], 'https://abc.xyz/oauth/token/')
        self.assertEqual(data['authorization_endpoint'], 'https://abc.xyz/oauth/authorize/')
        self.assertEqual(data['registration_endpoint'], 'https://abc.xyz/oauth/register/')
        self.assertTrue(data['authorization_response_iss_parameter_supported'])
        self.assertNotIn('introspection_endpoint', data)
        self.assertFalse(data['client_id_metadata_document_supported'])

    def test_protected_resource_in_both_forms(self):
        root = self.client.get('/.well-known/oauth-protected-resource').json()
        self.assertEqual(root['authorization_servers'], ['https://abc.xyz'])
        path = self.client.get('/.well-known/oauth-protected-resource/mcp/').json()
        self.assertEqual(path['resource'], 'http://testserver/mcp')
        self.assertEqual(path['scopes_supported'], ['games:delete', 'games:read', 'games:signup'])


class SystemChecksTestCase(OAuthTestCase):
    def run_checks(self):
        from moses.oauth.checks import check_oauth
        return {e.id for e in check_oauth(None)}

    def test_clean_config_has_no_errors(self):
        self.assertEqual(self.run_checks(), set())

    def test_nothing_is_checked_while_off(self):
        with on(OAUTH_ENABLED=False):
            self.assertEqual(self.run_checks(), set())

    def test_unsafe_provider_settings(self):
        from django.conf import settings
        with override_settings(OAUTH2_PROVIDER={**settings.OAUTH2_PROVIDER, 'PKCE_REQUIRED': False,
                                                'REQUEST_APPROVAL_PROMPT': 'auto'}):
            self.assertIn('moses.E020', self.run_checks())
        with override_settings(OAUTH2_PROVIDER={**settings.OAUTH2_PROVIDER,
                                                'SCOPES_BACKEND_CLASS': 'oauth2_provider.scopes.SettingsScopes'}):
            self.assertIn('moses.E021', self.run_checks())

    def test_a_typo_in_required_scopes(self):
        from test_project import oauth_views
        oauth_views.Scoped.required_scopes = {'get': ['games:raed']}
        try:
            self.assertIn('moses.E030', self.run_checks())
        finally:
            oauth_views.Scoped.required_scopes = {'get': ['games:read'], 'post': ['games:read', 'games:signup']}
