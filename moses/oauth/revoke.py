from django.db import transaction


def revoke_tokens(user, application=None):
    """Revokes the user's OAuth tokens and unused grants (of one application, or of all)."""
    from oauth2_provider.models import get_access_token_model, get_grant_model, get_refresh_token_model
    scope = {'user': user}
    if application is not None:
        scope['application'] = application
    with transaction.atomic():
        for refresh in get_refresh_token_model().objects.filter(revoked__isnull=True, **scope):
            refresh.revoke()  # also deletes the paired access token
        get_access_token_model().objects.filter(**scope).delete()
        get_grant_model().objects.filter(**scope).delete()
        from moses.models import OAuthConnection
        used = OAuthConnection.objects.filter(user=user)
        (used.filter(application_id=application.pk) if application is not None else used).delete()
