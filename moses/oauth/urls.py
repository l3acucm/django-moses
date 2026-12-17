"""All OAuth server routes; mount once at the domain root: path('', include('moses.oauth.urls')).

One module with the DOT namespace, because DOT's metadata and challenges reverse
'oauth2_provider:<name>'. Every view answers 404 while MOSES['OAUTH_ENABLED'] is off.
"""
from django.urls import path
from oauth2_provider import views as dot
from oauth2_provider.urls import metadata_urlpatterns

from moses.oauth import login
from moses.oauth.gate import enabled_only
from moses.oauth.dcr import RegistrationView
from moses.oauth.views import ConsentView

app_name = 'oauth2_provider'


def route(route_, view, name):
    return path(route_, enabled_only(view), name=name)


urlpatterns = [route(p.pattern._route, p.callback, p.name) for p in metadata_urlpatterns] + [
    route('oauth/authorize/', ConsentView.as_view(), 'authorize'),
    route('oauth/token/', dot.TokenView.as_view(), 'token'),
    route('oauth/revoke_token/', dot.RevokeTokenView.as_view(), 'revoke-token'),
    route('oauth/register/', RegistrationView.as_view(), 'dcr-register'),
    route('oauth/register/<str:client_id>/', dot.DynamicClientRegistrationManagementView.as_view(),
          'dcr-register-management'),
    route('oauth/login/', login.LoginView.as_view(), 'login'),
    route('oauth/login/<slug:key>/', login.provider_start, 'login-provider'),
    route('oauth/login/<slug:key>/callback/', login.provider_callback, 'login-callback'),
]
