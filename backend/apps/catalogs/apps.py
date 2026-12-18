from django.apps import AppConfig


class CatalogsConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "apps.catalogs"
    label = "catalogs"

    def ready(self):
        from django.db.models.signals import post_migrate

        from .seed import seed_catalogs

        post_migrate.connect(seed_catalogs, sender=self, dispatch_uid="grc_catalog_seed")
