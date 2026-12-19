import uuid

from django.conf import settings
from django.db import models
from django.utils import timezone


class SmtpSettings(models.Model):
    """Configurazione SMTP (riga unica, pk=1), modificabile dall'admin. Password cifrata a riposo (crypto.py)."""

    class Security(models.TextChoices):
        NONE = "none", "None"
        STARTTLS = "starttls", "STARTTLS"
        SSL = "ssl", "SSL/TLS"

    enabled = models.BooleanField(default=False)
    host = models.CharField(max_length=255, blank=True)
    port = models.PositiveIntegerField(default=587)
    security = models.CharField(max_length=10, choices=Security.choices, default=Security.STARTTLS)
    username = models.CharField(max_length=255, blank=True)
    password_enc = models.TextField(blank=True)
    # False = accetta anche certificati non verificabili (CA interna, autofirmato): tipico dei connettori aziendali
    verify_certificate = models.BooleanField(default=True)
    from_email = models.CharField(max_length=254, blank=True)
    from_name = models.CharField(max_length=120, default="GRaCe")
    updated_at = models.DateTimeField(default=timezone.now)

    def __str__(self):
        return "SMTP settings"

    @classmethod
    def load(cls) -> "SmtpSettings":
        obj, _ = cls.objects.get_or_create(pk=1)
        return obj


class NotificationSettings(models.Model):
    """Impostazioni globali delle notifiche (riga unica): quando parte il riepilogo e i promemoria di default."""

    digest_weekday = models.PositiveSmallIntegerField(default=0)  # 0 = lunedì
    digest_hour = models.PositiveSmallIntegerField(default=8)
    default_reminder_days = models.PositiveSmallIntegerField(default=7)
    ack_reminder_days = models.PositiveSmallIntegerField(
        default=7
    )  # sollecito delle prese visione non confermate
    updated_at = models.DateTimeField(default=timezone.now)

    def __str__(self):
        return "Notification settings"

    @classmethod
    def load(cls) -> "NotificationSettings":
        obj, _ = cls.objects.get_or_create(pk=1)
        return obj


class Notification(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="notifications"
    )
    kind = models.CharField(max_length=60)
    title = models.JSONField(default=dict)  # {"it": "...", "en": "..."}
    body = models.JSONField(default=dict)
    link = models.CharField(
        max_length=300, blank=True
    )  # percorso interno, es. /inventory/hardware?open=<id>
    in_app = models.BooleanField(default=True)  # visibile nella campanella
    email_mode = models.CharField(max_length=10, default="none")  # none | immediate | digest
    emailed_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(default=timezone.now, db_index=True)
    read_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [models.Index(fields=["user", "read_at"])]

    def __str__(self):
        return f"{self.kind} → {self.user_id}"


class NotificationPreference(models.Model):
    """Preferenza di un utente per un tipo di evento (assente = predefinito del tipo)."""

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="notification_prefs"
    )
    kind = models.CharField(max_length=60)
    in_app = models.BooleanField(default=True)
    email = models.BooleanField(default=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["user", "kind"], name="notifpref_unique")]

    def __str__(self):
        return f"{self.user_id}:{self.kind}"


class UserDigest(models.Model):
    """Frequenza del riepilogo email di un utente."""

    class Frequency(models.TextChoices):
        NONE = "none", "None"
        DAILY = "daily", "Daily"
        WEEKLY = "weekly", "Weekly"

    user = models.OneToOneField(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="digest"
    )
    frequency = models.CharField(max_length=10, choices=Frequency.choices, default=Frequency.WEEKLY)
    last_sent_at = models.DateTimeField(null=True, blank=True)

    def __str__(self):
        return f"{self.user_id}:{self.frequency}"
