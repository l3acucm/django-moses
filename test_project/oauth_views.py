from django.urls import path
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from moses.authentication import JWTAuthentication, JWTTokenUserAuthentication
from moses.oauth.permissions import RequiresScope


class Base(APIView):
    authentication_classes = [JWTAuthentication]

    def get(self, request):
        return Response({'user': request.user.pk})

    post = get


class Scoped(Base):
    permission_classes = [IsAuthenticated, RequiresScope]
    required_scopes = {'get': ['games:read'], 'post': ['games:read', 'games:signup']}


class AnyToken(Base):
    permission_classes = [IsAuthenticated, RequiresScope]
    required_scopes = []


class NoScopeGate(Base):
    permission_classes = [IsAuthenticated]


class Stateless(Base):
    authentication_classes = [JWTTokenUserAuthentication]
    permission_classes = [IsAuthenticated, RequiresScope]
    required_scopes = []


class MissingKey(Base):
    permission_classes = [IsAuthenticated, RequiresScope]
    required_scopes = {'post': ['games:read']}


urlpatterns = [
    path('scoped/', Scoped.as_view()),
    path('any/', AnyToken.as_view()),
    path('ungated/', NoScopeGate.as_view()),
    path('missing/', MissingKey.as_view()),
    path('stateless/', Stateless.as_view()),
]
