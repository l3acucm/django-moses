from urllib.parse import urlsplit

from django import forms
from django.contrib.auth import logout
from django.urls import reverse
from oauth2_provider.exceptions import OAuthToolkitError
from oauth2_provider.forms import AllowForm
from oauth2_provider.models import get_application_model
from oauth2_provider.views import AuthorizationView
from oauthlib.oauth2.rfc6749.errors import CustomOAuth2Error

from moses.conf import settings
from moses.oauth.conf import pick_language, text
from moses.oauth.conf import describe

SESSION_FLAG = 'moses_oauth_login'
LOOPBACK = {'localhost', '127.0.0.1', '::1'}


def secure(response):
    """Headers for pages with a button that must not be clickjacked or leak through Referer."""
    response['X-Frame-Options'] = 'DENY'
    response['Content-Security-Policy'] = "frame-ancestors 'none'"
    response['Referrer-Policy'] = 'same-origin'  # not no-referrer: that makes browsers send `Origin: null` and CSRF refuses the form
    response['Cache-Control'] = 'no-store'
    return response


class ConsentForm(AllowForm):
    """DOT's form; with OAUTH_CONSENT_PER_SCOPE only the ticked scopes are granted."""

    def __init__(self, *args, lang='en', **kwargs):
        super().__init__(*args, **kwargs)
        self.lang = lang

    def clean(self):
        data = super().clean()
        if not data.get('allow') or 'scope' not in data:
            return data
        requested = data['scope'].split()
        if not set(requested) <= set(settings.OAUTH_SCOPES):
            raise forms.ValidationError(text('no_scopes', self.lang))
        granted = requested
        if settings.OAUTH_CONSENT_PER_SCOPE:
            ticked = set(self.data.getlist('granted'))
            granted = [s for s in requested if s in ticked]
        if not granted:
            raise forms.ValidationError(text('no_scopes', self.lang))
        resources = (data.get('resource') or '').split()
        if settings.OAUTH_REQUIRE_RESOURCE and not resources or not set(resources) <= set(
                settings.OAUTH_ALLOWED_RESOURCES):
            raise forms.ValidationError('invalid_target')
        data['scope'] = ' '.join(granted)
        return data


def redirect_domain(redirect_uri, lang):
    parts = urlsplit(redirect_uri)
    if parts.hostname in LOOPBACK:
        return text('localhost_label', lang)
    return parts.netloc or f'{parts.scheme}:'


class ConsentView(AuthorizationView):
    """The consent screen: DOT's authorization view plus the moses rules."""
    form_class = ConsentForm
    login_url = None

    def get_login_url(self):
        return reverse('oauth2_provider:login')

    def dispatch(self, request, *args, **kwargs):
        return secure(super().dispatch(request, *args, **kwargs))

    def get_form_kwargs(self):
        kwargs = super().get_form_kwargs()
        kwargs['lang'] = pick_language(self.request, self.request.user)
        return kwargs

    def validate_authorization_request(self, request):
        scopes, credentials = super().validate_authorization_request(request)
        resources = request.GET.getlist('resource')
        error = None
        if not scopes:
            error = ('invalid_scope', 'The scope parameter is required')
        elif settings.OAUTH_REQUIRE_RESOURCE and not resources or not set(resources) <= set(
                settings.OAUTH_ALLOWED_RESOURCES):
            error = ('invalid_target', 'The resource is missing or not served by this server')
        if error:
            raise OAuthToolkitError(
                error=CustomOAuth2Error(error=error[0], description=error[1], state=credentials.get('state')),
                redirect_uri=credentials['redirect_uri'])
        return scopes, credentials

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        form = context['form']
        data = form.data if form.is_bound else form.initial
        application = get_application_model().objects.filter(client_id=data.get('client_id')).first()
        lang = form.lang
        name = application.name if application else ''
        context.update(
            lang=lang,
            title=text('consent_title', lang, name=name),
            warning=text('unverified_warning', lang, domain=redirect_domain(data.get('redirect_uri') or '', lang)),
            allow=text('allow', lang), deny=text('deny', lang),
            heading=text('scopes_heading', lang), no_scopes=text('no_scopes', lang),
            scope_items=[(s, describe(s, lang)) for s in (data.get('scope') or '').split()
                         if s in settings.OAUTH_SCOPES],
            per_scope=settings.OAUTH_CONSENT_PER_SCOPE,
        )
        return context

    def post(self, request, *args, **kwargs):
        from_login_page = request.session.get(SESSION_FLAG)
        response = super().post(request, *args, **kwargs)
        # The decision is made (a redirect back to the client): a session this page
        # created doesn't outlive it. Re-rendering the form with an error keeps it.
        if from_login_page and response.status_code == 302:
            logout(request)
        return response
