from datetime import timedelta

from django.core.management.base import BaseCommand
from django.utils import timezone

from moses.conf import settings


class Command(BaseCommand):
    help = "Deletes dynamically registered OAuth clients older than OAUTH_DCR_UNUSED_TTL_DAYS that nobody authorized."

    def handle(self, *args, **options):
        from oauth2_provider.models import (
            get_access_token_model, get_application_model, get_grant_model, get_refresh_token_model)
        Application = get_application_model()
        used = set()
        for model in (get_access_token_model(), get_refresh_token_model(), get_grant_model()):
            # a DCR client's own registration token has no user
            used |= set(model.objects.filter(user__isnull=False).values_list('application_id', flat=True))
        stale = Application.objects.filter(
            registration_source=Application.RegistrationSource.DCR,
            created__lt=timezone.now() - timedelta(days=settings.OAUTH_DCR_UNUSED_TTL_DAYS),
        ).exclude(pk__in=used)
        count, _ = stale.delete()
        self.stdout.write(f'Deleted {count} rows')
