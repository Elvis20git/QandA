from django.apps import AppConfig

class QaConfig(AppConfig):
    name = 'qa'
    def ready(self):
        from . import signals  # noqa
