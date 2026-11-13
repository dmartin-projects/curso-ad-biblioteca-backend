from django.apps import AppConfig


class CoreConfig(AppConfig):
    name = "core"

    def ready(self):
        from . import celery_signals, checks, lookups  # noqa: F401  ← registran signals, checks y lookups al arrancar
