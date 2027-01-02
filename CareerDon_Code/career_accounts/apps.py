from django.apps import AppConfig


class CareerAccountsConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "career_accounts"
    verbose_name = "CareerDON Accounts"

    def ready(self):
        from . import checks  # noqa: F401
