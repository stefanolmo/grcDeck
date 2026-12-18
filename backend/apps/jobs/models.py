import uuid

from django.db import models
from django.utils import timezone


class Job(models.Model):
    """Coda di job su PostgreSQL (nessun broker esterno). Ogni job è idempotente e ritentabile."""

    class Status(models.TextChoices):
        QUEUED = "queued", "Queued"
        RUNNING = "running", "Running"
        DONE = "done", "Done"
        FAILED = "failed", "Failed"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    kind = models.CharField(max_length=80)
    payload = models.JSONField(default=dict, blank=True)
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.QUEUED)
    run_at = models.DateTimeField(default=timezone.now)
    attempts = models.PositiveIntegerField(default=0)
    max_attempts = models.PositiveIntegerField(default=5)
    last_error = models.TextField(blank=True)
    locked_at = models.DateTimeField(null=True, blank=True)
    locked_by = models.CharField(max_length=80, blank=True)
    created_at = models.DateTimeField(default=timezone.now)
    finished_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["run_at", "created_at"]
        indexes = [models.Index(fields=["status", "run_at"])]

    def __str__(self):
        return f"{self.kind} {self.status}"


class Schedule(models.Model):
    """Job periodici: ogni N secondi, ogni giorno a un'ora, o ogni settimana in un giorno e ora (fuso TIME_ZONE)."""

    key = models.CharField(max_length=80, primary_key=True)
    kind = models.CharField(max_length=80)
    payload = models.JSONField(default=dict, blank=True)
    every_seconds = models.PositiveIntegerField(null=True, blank=True)
    at_time = models.TimeField(null=True, blank=True)
    weekday = models.PositiveSmallIntegerField(null=True, blank=True)  # 0 = lunedì
    enabled = models.BooleanField(default=True)
    next_run_at = models.DateTimeField(default=timezone.now)
    last_run_at = models.DateTimeField(null=True, blank=True)

    def __str__(self):
        return self.key


class Heartbeat(models.Model):
    name = models.CharField(max_length=80, primary_key=True)
    beat_at = models.DateTimeField(default=timezone.now)

    def __str__(self):
        return self.name
