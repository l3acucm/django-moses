from urllib.parse import quote

import pyotp
from moses.models import CustomUser
from moses.oauth.login import WebLoginError, WebLoginProvider, issue_state
from test_project.app_for_tests import utils
from test_project.app_for_tests.oauth_base import OAuthTestCase, on, query

BOTH = ['WITH_PASSWORD', 'WITHOUT_PASSWORD']
PHONE = '+996700000001'


class Page(OAuthTestCase):
    def setUp(self):
        super().setUp()
        self.client_id = self.make_client()

    def consent(self, **extra):
        self.client.force_login(self.user, backend='moses.authentication.MFAModelBackend')
        return self.client.get('/oauth/authorize/', self.authorize_params(self.client_id, **extra))


class ConsentPageTestCase(Page):
    def test_owner_texts_in_russian(self):
        html = self.consent(lang='ru').content.decode()
        self.assertIn('Приложение «Claude» просит доступ к вашему аккаунту Cashflow', html)
        self.assertIn('Непроверенное приложение. Адрес возврата: client.example. '
                      'Разрешайте только если вы сами его подключали.', html)
        self.assertIn('>Разрешить<', html)
        self.assertIn('>Отмена<', html)
        self.assertIn('Смотреть игры', html)
        self.assertIn('Записываться на игры', html)

    def test_english_and_kyrgyz(self):
        self.assertIn('is asking for access to your Cashflow account', self.consent(lang='en').content.decode())
        kg = self.consent(lang='kg').content.decode()
        self.assertIn('Текшерилбеген колдонмо', kg)
        self.assertIn('Оюндарды көрүү', kg)

    def test_scope_without_a_translation_falls_back(self):
        self.assertIn('Delete games', self.consent(lang='ru', scope='games:delete').content.decode())

    def test_client_name_is_escaped(self):
        client_id = self.make_client(client_name='<script>alert(1)</script>')
        self.client.force_login(self.user, backend='moses.authentication.MFAModelBackend')
        html = self.client.get('/oauth/authorize/', self.authorize_params(client_id)).content.decode()
        self.assertNotIn('<script>alert(1)</script>', html)
        self.assertIn('&lt;script&gt;alert(1)&lt;/script&gt;', html)

    def test_loopback_and_custom_scheme_are_labelled(self):
        for uri, shown in (('http://localhost:6274/cb', 'localhost (приложение на вашем компьютере)'),
                           ('cursor://anysphere.cursor-retrieval/cb', 'anysphere.cursor-retrieval')):
            client_id = self.make_client(redirect_uris=[uri])
            self.client.force_login(self.user, backend='moses.authentication.MFAModelBackend')
            params = {**self.authorize_params(client_id), 'redirect_uri': uri}
            self.assertIn(shown, self.client.get('/oauth/authorize/', {**params, 'lang': 'ru'}).content.decode())

    def test_headers_against_clickjacking(self):
        for response in (self.consent(), self.client.get('/oauth/login/')):
            self.assertEqual(response['X-Frame-Options'], 'DENY')
            self.assertEqual(response['Content-Security-Policy'], "frame-ancestors 'none'")
            self.assertEqual(response['Referrer-Policy'], 'same-origin')  # no-referrer would send Origin: null

    def test_all_or_nothing_by_default(self):
        html = self.consent().content.decode()
        self.assertNotIn('name="granted"', html)

    def test_ticked_boxes_are_ignored_when_the_setting_is_off(self):
        tokens = self.get_tokens(self.client_id, granted=['games:read'])
        self.assertEqual(tokens['scope'], 'games:read games:signup')

    def test_consent_is_asked_every_time(self):
        self.get_tokens(self.client_id)
        self.assertEqual(self.consent().status_code, 200)


class PerScopeTestCase(Page):
    def setUp(self):
        super().setUp()
        self.per_scope = on(OAUTH_CONSENT_PER_SCOPE=True)
        self.per_scope.enable()
        self.addCleanup(self.per_scope.disable)

    def test_a_ticked_box_per_scope(self):
        html = self.consent().content.decode()
        self.assertEqual(html.count('name="granted"'), 2)
        self.assertEqual(html.count(' checked>'), 2)

    def test_token_holds_only_ticked_scopes(self):
        tokens = self.get_tokens(self.client_id, granted=['games:read'])
        self.assertEqual(tokens['scope'], 'games:read')
        self.assertEqual(self.client.get('/test-oauth/scoped/', **self.bearer(tokens['access_token'])).status_code, 200)
        self.assertEqual(self.client.post('/test-oauth/scoped/', **self.bearer(tokens['access_token'])).status_code, 403)

    def test_nothing_ticked_is_refused(self):
        response = self.consent_post(self.client_id, granted=[])
        self.assertEqual(response.status_code, 200)
        self.assertIn('Select at least one permission.', response.content.decode())
        self.assertIn('name="granted"', response.content.decode())  # the form is shown again

    def test_cancel_works_with_nothing_ticked(self):
        self.assertEqual(query(self.consent_post(self.client_id, allow=False, granted=[]))['error'], 'access_denied')

    def test_a_scope_that_was_not_requested_cannot_be_ticked(self):
        tokens = self.get_tokens(self.client_id, granted=['games:read', 'games:delete'])
        self.assertEqual(tokens['scope'], 'games:read')


class SessionTestCase(Page):
    def test_a_session_made_by_the_page_ends_with_the_decision(self):
        self.client.post('/oauth/login/', {'phone': PHONE, 'password': 'abcxyz123'})
        self.assertIn('_auth_user_id', self.client.session)
        self.consent_post_logged_in()
        self.assertNotIn('_auth_user_id', self.client.session)

    def test_an_admin_session_stays(self):
        self.consent_post_logged_in(login=True)
        self.assertIn('_auth_user_id', self.client.session)

    def consent_post_logged_in(self, login=False):
        if login:
            self.client.force_login(self.user, backend='moses.authentication.MFAModelBackend')
        params = self.authorize_params(self.client_id)
        form = {k: params[k] for k in ('client_id', 'redirect_uri', 'response_type', 'state', 'scope',
                                       'code_challenge', 'code_challenge_method', 'resource')}
        response = self.client.post('/oauth/authorize/', {**form, 'allow': '1'})
        self.assertEqual(response.status_code, 302)

    def test_the_page_session_is_short(self):
        self.client.post('/oauth/login/', {'phone': PHONE, 'password': 'abcxyz123'})
        self.assertEqual(self.client.session.get_expiry_age(), 3600)


class PasswordLoginTestCase(Page):
    def next_url(self):
        from urllib.parse import urlencode
        return '/oauth/authorize/?' + urlencode(self.authorize_params(self.client_id))

    def test_login_leads_back_to_the_consent_screen(self):
        self.client.get('/oauth/login/', {'next': self.next_url()})
        response = self.client.post('/oauth/login/', {'phone': PHONE, 'password': 'abcxyz123'})
        self.assertEqual(response.status_code, 302)
        self.assertEqual(response['Location'], self.next_url())
        self.assertEqual(self.client.get(response['Location']).status_code, 200)

    def test_next_in_the_form_works_too(self):
        response = self.client.post('/oauth/login/', {'phone': PHONE, 'password': 'abcxyz123', 'next': self.next_url()})
        self.assertEqual(response['Location'], self.next_url())

    def test_next_is_never_an_open_redirect(self):
        for evil in ('https://evil.example/', '//evil.example/x', '/admin/', 'javascript:alert(1)',
                     '/oauth/authorize/../../admin/'):
            self.client.get('/oauth/login/', {'next': evil})
            response = self.client.post('/oauth/login/', {'phone': PHONE, 'password': 'abcxyz123', 'next': evil})
            self.assertEqual(response['Location'], '/oauth/authorize/', evil)
            self.client.logout()

    def test_wrong_password_and_unknown_number_look_alike(self):
        a = self.client.post('/oauth/login/', {'phone': PHONE, 'password': 'nope'})
        b = self.client.post('/oauth/login/', {'phone': '+996700009999', 'password': 'nope'})
        self.assertEqual((a.status_code, b.status_code), (400, 400))
        self.assertIn('Wrong number or code.', a.content.decode())
        self.assertIn('Wrong number or code.', b.content.decode())
        self.assertNotIn('_auth_user_id', self.client.session)

    def test_ip_brute_force_limit(self):
        with on(OAUTH_LOGIN_IP_LIMIT=(3, 600)):
            codes = [self.client.post('/oauth/login/', {'phone': PHONE, 'password': 'x'}).status_code for _ in range(4)]
            self.assertEqual(codes, [400, 400, 400, 429])
            # even the right password waits
            self.assertEqual(self.client.post('/oauth/login/', {'phone': PHONE, 'password': 'abcxyz123'}).status_code, 429)

    def test_unconfirmed_phone_cannot_log_in(self):
        CustomUser.objects.filter(pk=self.user.pk).update(is_phone_number_confirmed=False)
        self.assertEqual(self.client.post('/oauth/login/', {'phone': PHONE, 'password': 'abcxyz123'}).status_code, 400)

    def test_inactive_user_cannot_log_in(self):
        CustomUser.objects.filter(pk=self.user.pk).update(is_active=False)
        self.assertEqual(self.client.post('/oauth/login/', {'phone': PHONE, 'password': 'abcxyz123'}).status_code, 400)

    def test_superuser_needs_totp(self):
        key = utils.get_random_mfa_key()
        self.make_user('+996700000002', is_staff=True, is_superuser=True, mfa_secret_key=key)
        post = lambda **kw: self.client.post('/oauth/login/', {'phone': '+996700000002', 'password': 'abcxyz123', **kw})
        self.assertEqual(post().status_code, 400)
        self.assertEqual(post(otp='123456').status_code, 400)
        self.assertEqual(post(otp=pyotp.TOTP(key).now()).status_code, 302)

    def test_password_form_is_hidden_without_the_method(self):
        with on(LOGIN_METHODS=['WITHOUT_PASSWORD']):
            self.assertNotIn('name="password"', self.client.get('/oauth/login/').content.decode())
            self.assertEqual(self.client.post('/oauth/login/', {'phone': PHONE, 'password': 'abcxyz123'}).status_code, 400)


class CodeLoginTestCase(Page):
    def setUp(self):
        super().setUp()
        utils.SENT_SMS = {}
        self.both = on(LOGIN_METHODS=BOTH)
        self.both.enable()
        self.addCleanup(self.both.disable)

    def pin(self, user=None):
        user = user or self.user
        user.refresh_from_db()
        return user.phone_number_confirmation_pin

    def send(self, phone=PHONE):
        return self.client.post('/oauth/login/', {'phone': phone, 'send_code': '1'})

    def test_the_code_form_is_shown(self):
        self.assertIn('name="code"', self.client.get('/oauth/login/').content.decode())

    def test_sends_a_code_and_logs_in_with_it(self):
        response = self.send()
        self.assertEqual(response.status_code, 200)
        self.assertIn('If an account with this number exists, a code was sent.', response.content.decode())
        self.assertIn(PHONE, utils.SENT_SMS)
        response = self.client.post('/oauth/login/', {'phone': PHONE, 'code': str(self.pin())})
        self.assertEqual(response.status_code, 302)
        self.assertIn('_auth_user_id', self.client.session)

    def test_wrong_code(self):
        self.send()
        wrong = '000001' if self.pin() != 1 else '000002'
        self.assertEqual(self.client.post('/oauth/login/', {'phone': PHONE, 'code': wrong}).status_code, 400)

    def test_no_account_is_created_and_the_answer_is_the_same(self):
        known = self.send()
        count = CustomUser.objects.count()
        unknown = self.send('+996700009999')
        self.assertEqual(CustomUser.objects.count(), count)
        self.assertEqual(utils.SENT_SMS.keys() & {'+996700009999'}, set())
        self.assertEqual((unknown.status_code, unknown.content.decode().count('a code was sent')),
                         (known.status_code, known.content.decode().count('a code was sent')))

    def test_a_code_cannot_register_an_unconfirmed_number(self):
        ghost = CustomUser.objects.create(site=self.site, phone_number='+996700000003', phone_number_confirmation_pin=111111)
        self.send('+996700000003')
        self.assertNotIn('+996700000003', utils.SENT_SMS)
        self.assertEqual(self.client.post('/oauth/login/', {'phone': '+996700000003', 'code': '111111'}).status_code, 400)
        ghost.refresh_from_db()
        self.assertFalse(ghost.is_phone_number_confirmed)

    def test_superuser_needs_totp_with_the_code(self):
        key = utils.get_random_mfa_key()
        boss = self.make_user('+996700000002', is_staff=True, is_superuser=True, mfa_secret_key=key)
        self.send('+996700000002')
        pin = str(self.pin(boss))
        self.assertEqual(self.client.post('/oauth/login/', {'phone': '+996700000002', 'code': pin}).status_code, 400)
        self.assertEqual(self.client.post('/oauth/login/', {
            'phone': '+996700000002', 'code': pin, 'otp': pyotp.TOTP(key).now()}).status_code, 302)

    def test_code_attempts_are_limited(self):
        self.send()
        for _ in range(4):
            self.client.post('/oauth/login/', {'phone': PHONE, 'code': '999999'})
        self.assertEqual(self.client.post('/oauth/login/', {'phone': PHONE, 'code': str(self.pin())}).status_code, 400)

    def test_code_requests_per_ip_are_limited(self):
        with on(LOGIN_METHODS=BOTH, PHONE_OTP_REQUEST_IP_LIMIT=(1, 600)):
            self.send()
            utils.SENT_SMS = {}
            self.send()
            self.assertEqual(utils.SENT_SMS, {})


class FakeProvider(WebLoginProvider):
    key = 'fake'

    def label(self, lang):
        return 'Fake ID'

    def start(self, request):
        from django.http import HttpResponseRedirect
        return HttpResponseRedirect('/oauth/login/fake/callback/?who=%s&state=%s' % (
            quote(request.GET.get('who', PHONE)), issue_state(request)))

    def callback(self, request):
        if request.GET.get('who') == 'boom':
            raise WebLoginError('provider_no_account')
        return CustomUser.objects.filter(phone_number=request.GET.get('who')).first()

    def foreign_callback(self, request):
        if request.GET.get('relay'):
            from django.http import HttpResponseRedirect
            return HttpResponseRedirect('https://app.example/cb?' + request.META['QUERY_STRING'])
        return None


class ExternalProviderTestCase(Page):
    def setUp(self):
        super().setUp()
        self.providers = on(OAUTH_LOGIN_PROVIDERS=['password', 'test_project.app_for_tests.oauth_pages.FakeProvider'])
        self.providers.enable()
        self.addCleanup(self.providers.disable)

    def test_button_and_round_trip(self):
        html = self.client.get('/oauth/login/').content.decode()
        self.assertIn('Sign in with Fake ID', html)
        self.assertIn('/oauth/login/fake/', html)
        start = self.client.get('/oauth/login/fake/')
        self.assertEqual(start.status_code, 302)
        done = self.client.get(start['Location'])
        self.assertEqual(done.status_code, 302)
        self.assertIn('_auth_user_id', self.client.session)

    def test_the_callback_without_a_user_does_not_log_in(self):
        start = self.client.get('/oauth/login/fake/?who=nobody')
        response = self.client.get(start['Location'])
        self.assertEqual(response.status_code, 400)
        self.assertNotIn('_auth_user_id', self.client.session)

    def test_state_is_single_use(self):
        start = self.client.get('/oauth/login/fake/')
        self.assertIn('state=', start['Location'])
        self.assertEqual(self.client.get(start['Location']).status_code, 302)
        self.assertEqual(self.client.get(start['Location']).status_code, 400)  # replay

    def test_a_bad_state_is_refused_before_the_provider_runs(self):
        start = self.client.get('/oauth/login/fake/')
        state = start['Location'].split('state=')[1]
        for bad in ('', f'x{state}', state[:-1], 'forged'):
            self.client.get('/oauth/login/fake/')  # a fresh state in the session each time
            response = self.client.get(f'/oauth/login/fake/callback/?who={PHONE}&state={bad}')
            self.assertEqual(response.status_code, 400, bad)
            self.assertNotIn('_auth_user_id', self.client.session)
        self.assertEqual(self.client.get(f'/oauth/login/fake/callback/?who={PHONE}').status_code, 400)  # no session state

    def test_the_provider_can_show_its_own_error(self):
        start = self.client.get('/oauth/login/fake/?who=boom')
        response = self.client.get(start['Location'])
        self.assertEqual(response.status_code, 400)
        self.assertContains(response, 'This number is not registered', status_code=400)

    def test_unknown_provider_is_404(self):
        self.assertEqual(self.client.get('/oauth/login/other/').status_code, 404)

    def test_a_foreign_state_goes_to_the_provider_hook(self):
        response = self.client.get('/oauth/login/fake/callback/?relay=1&state=other')
        self.assertEqual(response.status_code, 302)
        self.assertEqual(response['Location'], 'https://app.example/cb?relay=1&state=other')
        self.assertNotIn('_auth_user_id', self.client.session)

    def test_a_matching_state_never_reaches_the_hook(self):
        start = self.client.get('/oauth/login/fake/')
        response = self.client.get(start['Location'] + '&relay=1')
        self.assertEqual(response['Location'], '/oauth/authorize/')

    def test_a_foreign_state_without_a_hook_answer_is_400(self):
        self.assertEqual(self.client.get('/oauth/login/fake/callback/?state=other').status_code, 400)
