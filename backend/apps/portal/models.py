import uuid

from django.db import models
from django.utils import timezone


class PortalSettings(models.Model):
    """Impostazioni del portale fornitori (riga unica): URL pubblico, durata del link e del codice, testo informativo."""

    public_url = models.CharField(max_length=300, blank=True)  # vuoto = GRC_PUBLIC_URL
    link_extra_days = models.PositiveSmallIntegerField(
        default=7
    )  # scadenza link = scadenza istanza + N giorni
    otp_minutes = models.PositiveSmallIntegerField(default=10)
    session_minutes = models.PositiveSmallIntegerField(default=60)
    intro_it = models.TextField(blank=True)
    intro_en = models.TextField(blank=True)

    def __str__(self):
        return "portal settings"

    @classmethod
    def load(cls) -> "PortalSettings":
        obj, _ = cls.objects.get_or_create(pk=1)
        return obj


class PortalAccess(models.Model):
    """Link personale (token casuale, salvato solo come hash) legato a UNA istanza e a un contatto."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    instance = models.ForeignKey(
        "suppliers.AssessmentInstance", on_delete=models.CASCADE, related_name="portal_accesses"
    )
    contact_email = models.CharField(max_length=254)
    contact_name = models.CharField(max_length=200, blank=True)
    language = models.CharField(max_length=2, default="it")
    token_hash = models.CharField(max_length=64, unique=True)
    created_at = models.DateTimeField(default=timezone.now)
    expires_at = models.DateTimeField()
    revoked_at = models.DateTimeField(null=True, blank=True)
    revoked_reason = models.CharField(max_length=30, blank=True)
    otp_hash = models.CharField(max_length=64, blank=True)
    otp_expires_at = models.DateTimeField(null=True, blank=True)
    otp_attempts = models.PositiveSmallIntegerField(default=0)
    otp_sent_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.instance_id} → {self.contact_email}"


class PortalSession(models.Model):
    key_hash = models.CharField(max_length=64, unique=True)
    access = models.ForeignKey(PortalAccess, on_delete=models.CASCADE, related_name="sessions")
    created_at = models.DateTimeField(default=timezone.now)
    expires_at = models.DateTimeField()

    def __str__(self):
        return f"session {self.access_id}"


class PortalFile(models.Model):
    """File caricati dal fornitore in questo accesso: sono i soli che può citare nelle risposte e scaricare."""

    access = models.ForeignKey(PortalAccess, on_delete=models.CASCADE, related_name="files")
    file = models.ForeignKey("entities.FileEntry", on_delete=models.CASCADE, related_name="+")
    created_at = models.DateTimeField(default=timezone.now)

    def __str__(self):
        return f"{self.access_id}:{self.file_id}"


class PortalAccessLog(models.Model):
    """Registro degli accessi (IP, user-agent, esito del codice), visibile nella scheda dell'istanza."""

    access = models.ForeignKey(
        PortalAccess, null=True, on_delete=models.CASCADE, related_name="logs"
    )
    at = models.DateTimeField(default=timezone.now, db_index=True)
    ip = models.CharField(max_length=64, blank=True)
    user_agent = models.CharField(max_length=300, blank=True)
    event = models.CharField(max_length=30)
    detail = models.CharField(max_length=200, blank=True)

    class Meta:
        ordering = ["-at", "-id"]

    def __str__(self):
        return f"{self.at:%F %T} {self.event}"
