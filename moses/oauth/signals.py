from django.db.models.signals import post_init, post_save

from moses.conf import settings
from moses.models import CustomUser
from moses.oauth.revoke import revoke_tokens


def remember_password(sender, instance, **kwargs):
    instance._moses_loaded_password = instance.__dict__.get('password')


def revoke_on_change(sender, instance, created, **kwargs):
    """A changed password hash (reset, set, unusable, admin) or a deactivation kills every OAuth token.

    ponytail: a Django hasher upgrade also changes the hash and revokes; QuerySet.update()
    sends no signal, so it doesn't.
    """
    if created or not settings.OAUTH_ENABLED:
        return
    if instance.password != getattr(instance, '_moses_loaded_password', instance.password) or not instance.is_active:
        revoke_tokens(instance)
    instance._moses_loaded_password = instance.password


def connect():
    post_init.connect(remember_password, sender=CustomUser, dispatch_uid='moses_oauth_remember_password')
    post_save.connect(revoke_on_change, sender=CustomUser, dispatch_uid='moses_oauth_revoke_on_change')
