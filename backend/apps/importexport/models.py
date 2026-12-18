import uuid

from django.conf import settings
from django.db import models
from django.utils import timezone


class ImportJob(models.Model):
    """Un'importazione: anteprima (esecuzione annullata) e poi conferma. Conserva le righe lette."""

    class Status(models.TextChoices):
        PREVIEWED = "previewed", "Previewed"
        DONE = "done", "Done"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    profile = models.CharField(max_length=80)
    mode = models.CharField(max_length=10, default="upsert")  # upsert | new_only
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.PREVIEWED)
    filename = models.CharField(max_length=255, blank=True)
    headers = models.JSONField(default=list)
    rows = models.JSONField(default=list)  # lista di dict {intestazione: valore}
    results = models.JSONField(default=list)  # per riga: {row, action, key, errors}
    summary = models.JSONField(default=dict)
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+"
    )
    created_at = models.DateTimeField(default=timezone.now)
    finished_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.profile} {self.status}"
