import logging
import secrets
from urllib.parse import urlsplit

from django.contrib.auth import authenticate, login
from django.core.cache import cache
from django.db import transaction
from django.http import Http404, HttpResponseRedirect
from django.shortcuts import render
from django.urls import reverse
from django.utils.module_loading import import_string
from django.views import View

from moses.common.exceptions import CustomAPIException
from moses.conf import WITH_PASSWORD, WITHOUT_PASSWORD, login_methods, settings
from moses.models import CustomUser
from moses.oauth.conf import pick_language, text
from moses.oauth.views import SESSION_FLAG, secure
from moses.services import otp_login

logger = logging.getLogger('moses.oauth')
SESSION_NEXT = 'moses_oauth_next'
SESSION_SECONDS = 3600
BACKEND = 'moses.authentication.MFAModelBackend'
SESSION_STATE = 'moses_oauth_state'


class WebLoginError(Exception):
    """Raised by WebLoginProvider.callback: the login page is shown again with the text `key`."""

    def __init__(self, key='provider_failed'):
        super().__init__(key)
        self.key = key


def issue_state(request):
    """A fresh random state for a provider's start(), remembered in the session."""
    state = request.session[SESSION_STATE] = secrets.token_urlsafe(24)
    return state


def state_matches(request, state):
    """One try per issued state: it must equal the one in this session."""
    expected = request.session.pop(SESSION_STATE, '')
    return bool(expected) and bool(state) and secrets.compare_digest(expected.encode(), state.encode())


class WebLoginProvider:
    """An external way to sign in on the OAuth page (MBank ID, ...); list its dotted path in
    MOSES['OAUTH_LOGIN_PROVIDERS'].

    start(request) -> HttpResponse   sends the browser away; send issue_state(request) as the `state`
    callback(request) -> user | None  the user the provider vouches for, or None; raise WebLoginError(key)
                                      to show a text. moses has already checked `state` (state_matches).
    """
    key = ''

    def label(self, lang):
        return self.key

    def start(self, request):
        raise NotImplementedError

    def callback(self, request):
        raise NotImplementedError

    def foreign_callback(self, request):
        """Called instead of callback() when `state` is not the one in this session (the provider's
        redirect_uri is shared with flows that finish elsewhere, e.g. a mobile app). Return an
        HttpResponse (a relay to a fixed, configured URL only) or None for the usual 400."""
        return None


def external_providers():
    return {p.key: p for p in (import_string(path)() for path in settings.OAUTH_LOGIN_PROVIDERS
                               if path not in ('password', 'code'))}


def safe_next(value):
    """Only the authorize endpoint (with its query) is a legal place to go after login."""
    parts = urlsplit(value or '')
    if not parts.scheme and not parts.netloc and parts.path == reverse('oauth2_provider:authorize'):
        return value
    return None


def finish_login(request, user, next_url=None):
    user.backend = BACKEND
    login(request, user)
    request.session[SESSION_FLAG] = True
    request.session.set_expiry(SESSION_SECONDS)
    return HttpResponseRedirect(
        next_url or request.session.pop(SESSION_NEXT, None) or reverse('oauth2_provider:authorize'))


def live_user(phone):
    return CustomUser.objects.filter(
        site__domain=settings.OAUTH_SITE_DOMAIN, phone_number=phone, is_active=True,
        is_phone_number_confirmed=True)


class LoginView(View):
    """Phone + password, phone + code (no accounts are created here), external providers."""

    def ip_key(self, request):
        return f'moses:oauth_login_ip:{otp_login.client_ip(request)}'

    def methods(self):
        enabled = login_methods()
        shown = set(settings.OAUTH_LOGIN_PROVIDERS)
        return 'password' in shown and WITH_PASSWORD in enabled, 'code' in shown and WITHOUT_PASSWORD in enabled

    def render(self, request, notice='', error='', status=200):
        lang = pick_language(request)
        with_password, with_code = self.methods()
        t = lambda key, **fmt: text(key, lang, **fmt)
        next_url = safe_next(request.POST.get('next') or request.GET.get('next'))
        if next_url:
            request.session[SESSION_NEXT] = next_url
        response = render(request, 'moses/oauth/login.html', {
            'lang': lang, 'title': t('login_title'), 'next': next_url or '',
            'with_password': with_password, 'with_code': with_code,
            'providers': [(key, t('continue_with', provider=p.label(lang)))
                          for key, p in external_providers().items()],
            'labels': {k: t(k) for k in ('phone', 'password', 'code', 'totp', 'login', 'send_code', 'no_account')},
            'notice': notice, 'error': error,
        }, status=status)
        return secure(response)

    def get(self, request):
        return self.render(request)

    def post(self, request):
        lang = pick_language(request)
        limit = settings.OAUTH_LOGIN_IP_LIMIT
        if limit and cache.get(self.ip_key(request), 0) >= limit[0]:
            return self.render(request, error=text('rate_limited', lang), status=429)
        phone = (request.POST.get('phone') or '').strip()
        if 'send_code' in request.POST:
            self.send_code(request, phone)
            return self.render(request, notice=text('code_sent', lang))
        user = self.by_code(phone, request) if request.POST.get('code') else self.by_password(phone, request)
        if user is None:
            if limit:
                otp_login.count_hit(self.ip_key(request), limit[1])
            return self.render(request, error=text('login_failed', lang), status=400)
        return secure(finish_login(request, user, safe_next(request.POST.get('next'))))

    def by_password(self, phone, request):
        if not self.methods()[0] or not request.POST.get('password'):
            return None
        user = authenticate(request, username=phone, password=request.POST['password'],
                            otp=request.POST.get('otp'), domain=settings.OAUTH_SITE_DOMAIN,
                            ip=otp_login.client_ip(request))
        if user is None or (settings.REQUIRE_PHONE_NUMBER_CONFIRMATION_FOR_LOGIN
                            and not user.is_phone_number_confirmed):
            return None
        return user

    def by_code(self, phone, request):
        user = live_user(phone).first() if self.methods()[1] else None
        if user is None:
            return None
        try:
            result = otp_login.verify_login_code(user, request.POST['code'], otp=request.POST.get('otp'))
        except CustomAPIException:  # attempts limit, or the right code with a bad TOTP
            return None
        return user if result is not None else None

    def send_code(self, request, phone):
        """Never creates a user, and every refusal looks like a sent code."""
        if not self.methods()[1]:
            return
        try:
            otp_login.check_request_ip_limit(request)
            with transaction.atomic():
                user = live_user(phone).select_for_update().first()
                if user is not None:
                    otp_login.send_login_code(user)
        except CustomAPIException:
            pass
        except Exception:  # SMS gateway down etc.
            logger.exception('OAuth login code could not be sent')


def provider_or_404(key):
    provider = external_providers().get(key)
    if provider is None:
        raise Http404
    return provider


def provider_start(request, key):
    return secure(provider_or_404(key).start(request))


def provider_callback(request, key):
    provider = provider_or_404(key)
    lang = pick_language(request)
    error = 'login_failed'
    user = None
    if state_matches(request, request.GET.get('state')):
        try:
            user = provider.callback(request)
        except WebLoginError as e:
            error = e.key
    else:
        foreign = provider.foreign_callback(request)
        if foreign is not None:
            return secure(foreign)
    if user is None or not user.is_active:
        return LoginView().render(request, error=text(error, lang), status=400)
    return secure(finish_login(request, user))
