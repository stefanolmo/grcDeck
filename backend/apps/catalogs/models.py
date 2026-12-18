import uuid

from django.conf import settings
from django.db import models
from django.utils import timezone


class CatalogItem(models.Model):
    """Voce di un catalogo di configurazione (scale, gruppi, fattori…). Lo schema dei campi
    specifici (``data``) è dichiarato in ``definitions.py``. Si disattiva, non si cancella."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    catalog = models.CharField(max_length=40, db_index=True)
    code = models.CharField(max_length=60)
    labels = models.JSONField(default=dict)  # {"it": "...", "en": "..."}
    description = models.TextField(blank=True)
    order = models.PositiveIntegerField(default=0)
    is_active = models.BooleanField(default=True)
    data = models.JSONField(default=dict, blank=True)
    version = models.PositiveIntegerField(default=1, editable=False)
    created_at = models.DateTimeField(default=timezone.now, editable=False)
    updated_at = models.DateTimeField(default=timezone.now, editable=False)
    updated_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )

    class Meta:
        ordering = ["catalog", "order", "code"]
        constraints = [
            models.UniqueConstraint(fields=["catalog", "code"], name="catalog_code_unique")
        ]

    def __str__(self):
        return f"{self.catalog}:{self.code}"

    def label(self, lang: str = "it") -> str:
        return (
            self.labels.get(lang)
            or self.labels.get("it")
            or next(iter(self.labels.values()), self.code)
        )
