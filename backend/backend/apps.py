from django.apps import AppConfig
from django.conf import settings


class BackendConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "backend"

    def ready(self):
        if not settings.RUN_STARTUP_DATA_MIGRATIONS:
            return

        from .data_migrations import migrate_section_data_user_flag

        migrate_section_data_user_flag()
