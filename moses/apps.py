from django.apps import AppConfig


class MosesConfig(AppConfig):
    name = 'moses'

    def ready(self):
        from moses.oauth import signals
        signals.connect()
