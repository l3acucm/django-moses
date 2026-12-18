from django.apps import AppConfig


class MosesConfig(AppConfig):
    name = 'moses'

    def ready(self):
        from moses.oauth import checks, signals  # noqa: F401  (checks registers itself)
        signals.connect()
