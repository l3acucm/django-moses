from functools import wraps

from django.http import Http404

from moses.conf import settings


def enabled_only(view):
    """404 while MOSES['OAUTH_ENABLED'] is off."""
    @wraps(view)  # keeps csrf_exempt
    def inner(request, *args, **kwargs):
        if not settings.OAUTH_ENABLED:
            raise Http404
        return view(request, *args, **kwargs)
    return inner
