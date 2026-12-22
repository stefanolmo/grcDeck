import uuid

from django.conf import settings
from django.db import models
from django.utils import timezone


def _user_fk():
    return models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )


class WorkflowOverride(models.Model):
    """Personalizzazione di una transizione. Esiste solo se qualcosa differisce dal codice (altrimenti si cancella)."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    entity = models.CharField(max_length=40)
    transition_key = models.CharField(max_length=160)  # «origini>destinazione»
    permission = models.CharField(max_length=10, blank=True)  # '' = come il codice
    note_required = models.BooleanField(null=True, blank=True)
    enabled = models.BooleanField(default=True)
    required_fields = models.JSONField(default=list, blank=True)
    segregation = models.CharField(max_length=12, blank=True)  # '' | creator | responsible
    approver_roles = models.JSONField(default=list, blank=True)
    approver_field = models.CharField(max_length=60, blank=True)
    effects = models.JSONField(default=list, blank=True)
    label = models.JSONField(default=dict, blank=True)  # {it, en}: pulsante
    version = models.PositiveIntegerField(default=1)
    updated_at = models.DateTimeField(default=timezone.now)
    updated_by = _user_fk()

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["entity", "transition_key"], name="workflow_override_unique"
            )
        ]

    def __str__(self):
        return f"{self.entity} {self.transition_key}"


class WorkflowStateLabel(models.Model):
    """Etichetta personalizzata (it/en) di uno stato: sovrascrive il testo di traduzione."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    entity = models.CharField(max_length=40)
    state = models.CharField(max_length=40)
    label = models.JSONField(default=dict)
    version = models.PositiveIntegerField(default=1)
    updated_at = models.DateTimeField(default=timezone.now)
    updated_by = _user_fk()

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["entity", "state"], name="workflow_label_unique")
        ]

    def __str__(self):
        return f"{self.entity} {self.state}"
