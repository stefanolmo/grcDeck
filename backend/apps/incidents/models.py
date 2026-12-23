from django.db import models
from django.utils import timezone

from apps.entities.modelfields import FieldSpec
from apps.entities.models import EntityBase
from apps.entities.registry import register_entity

INCIDENT_STATES = ("new", "in_evaluation", "in_handling", "resolved", "closed")
NOTIFICATION_STATES = ("to_send", "sent", "not_due")
SEVERITIES = ("low", "medium", "high", "critical")
REGIMES = ("nis", "psnc", "gdpr")


class Incident(EntityBase):
    """Incidente (§10.3). I campi «di GLPI» si aggiornano a ogni sincronizzazione; quelli «di GRaCe» non si sovrascrivono mai.
    ``name``/``description`` = titolo e descrizione (in sola lettura se l'incidente viene da GLPI)."""

    glpi_id = models.CharField(max_length=40, blank=True, db_index=True)
    glpi_url = models.CharField(max_length=500, blank=True)
    glpi_status = models.CharField(max_length=120, blank=True)
    glpi_category = models.CharField(max_length=200, blank=True)
    glpi_requester = models.CharField(max_length=200, blank=True)
    glpi_edited = models.JSONField(
        default=list, blank=True
    )  # campi di data ritoccati a mano: la sincronizzazione li lascia stare
    glpi_synced_at = models.DateTimeField(null=True, blank=True)
    occurred_at = models.DateTimeField(null=True, blank=True)
    detected_at = models.DateTimeField(null=True, blank=True)
    awareness_at = models.DateTimeField(null=True, blank=True)
    closed_at = models.DateTimeField(null=True, blank=True)
    status = models.CharField(max_length=20, blank=True, db_index=True)
    category = models.CharField(max_length=60, blank=True)
    severity = models.CharField(max_length=10, blank=True)
    cia_impact = models.JSONField(default=list, blank=True)
    significant_nis = models.BooleanField(default=False)
    significance_rationale = models.TextField(blank=True)
    psnc_relevant = models.BooleanField(default=False)
    psnc_table = models.CharField(max_length=1, blank=True)
    personal_data_breach = models.BooleanField(default=False)
    root_cause = models.TextField(blank=True)
    lessons_learned = models.TextField(blank=True)
    # superamento dell'RTO (§10.5): proposta di «incidente significativo NIS» da confermare + proposte già scartate
    rto_proposal = models.JSONField(default=dict, blank=True)

    class Meta(EntityBase.Meta):
        constraints = [
            *EntityBase.Meta.constraints,
            models.UniqueConstraint(
                fields=["glpi_id"], condition=~models.Q(glpi_id=""), name="incident_unique_glpi"
            ),
        ]


class IncidentNotification(EntityBase):
    """Un passo di notifica di un regime attivo (§10.4), con scadenza calcolata e controllo di invio."""

    incident = models.ForeignKey(Incident, on_delete=models.CASCADE, related_name="notifications")
    regime = models.CharField(max_length=10, blank=True)
    step = models.CharField(
        max_length=60, blank=True
    )  # codice del catalogo «Regimi e scadenze di notifica»
    window_start = models.DateTimeField(null=True, blank=True)  # da quando decorre il termine
    due_at = models.DateTimeField(null=True, blank=True, db_index=True)
    status = models.CharField(max_length=10, blank=True, db_index=True)
    sent_at = models.DateTimeField(null=True, blank=True)
    protocol_reference = models.CharField(max_length=200, blank=True)
    attachment = models.JSONField(default=list, blank=True)
    not_due_reason = models.TextField(blank=True)
    auto_not_due = models.BooleanField(
        default=False
    )  # «non dovuta» messa dal sistema perché il regime non è più attivo
    # promemoria già inviati (fuori dallo storico)
    half_notified_at = models.DateTimeField(null=True, blank=True)
    before_notified_at = models.DateTimeField(null=True, blank=True)
    overdue_notified_at = models.DateTimeField(null=True, blank=True)

    class Meta(EntityBase.Meta):
        pass


class IncidentActivityImpact(EntityBase):
    """Attività o servizio reso indisponibile da un incidente (§10.5): l'RTO applicabile dice quando va notificato."""

    incident = models.ForeignKey(
        Incident, on_delete=models.CASCADE, related_name="activity_impacts"
    )
    activity = models.ForeignKey(
        "inventory.Process", on_delete=models.PROTECT, related_name="incident_impacts"
    )
    outage_start = models.DateTimeField(null=True, blank=True)
    outage_end = models.DateTimeField(null=True, blank=True)  # vuoto = indisponibilità in corso
    notes = models.TextField(blank=True)
    applicable_rto = models.PositiveIntegerField(null=True, blank=True)
    rto_basis = models.JSONField(default=dict, blank=True)
    rto_breach_at = models.DateTimeField(null=True, blank=True)
    rto_breached = models.BooleanField(default=False)
    warned_at = models.DateTimeField(null=True, blank=True)
    breach_notified_at = models.DateTimeField(null=True, blank=True)

    class Meta(EntityBase.Meta):
        pass


class GlpiSettings(models.Model):
    """Connettore GLPI (riga unica, pk=1): API v2 con OAuth client credentials; credenziali cifrate a riposo."""

    enabled = models.BooleanField(default=False)
    base_url = models.CharField(max_length=300, blank=True)
    client_id_enc = models.TextField(blank=True)
    client_secret_enc = models.TextField(blank=True)
    # GLPI 11: la «client credentials» vale solo per l'ambito inventory → si usa il grant «password» con un utente dedicato
    username_enc = models.TextField(blank=True)
    password_enc = models.TextField(blank=True)
    scope = models.CharField(max_length=100, default="api")
    verify_certificate = models.BooleanField(default=True)
    filter = models.CharField(max_length=500, blank=True)  # filtro RSQL (categorie ITIL, entità…)
    interval_minutes = models.PositiveSmallIntegerField(default=15)
    lookback_days = models.PositiveSmallIntegerField(
        default=90
    )  # prima sincronizzazione: quanto indietro
    mapping = models.JSONField(
        default=dict, blank=True
    )  # sovrascrive i valori predefiniti (vedi glpi.DEFAULT_MAPPING)
    last_sync_at = models.DateTimeField(null=True, blank=True)
    last_ok = models.BooleanField(default=True)
    failing_since = models.DateTimeField(null=True, blank=True)

    def __str__(self):
        return "GLPI settings"

    @classmethod
    def load(cls) -> "GlpiSettings":
        obj, _ = cls.objects.get_or_create(pk=1)
        return obj


class GlpiSyncLog(models.Model):
    started_at = models.DateTimeField(default=timezone.now)
    finished_at = models.DateTimeField(null=True, blank=True)
    created = models.PositiveIntegerField(default=0)
    updated = models.PositiveIntegerField(default=0)
    errors = models.PositiveIntegerField(default=0)
    ok = models.BooleanField(default=True)
    message = models.TextField(blank=True)
    manual = models.BooleanField(default=False)

    class Meta:
        ordering = ["-started_at", "-id"]

    def __str__(self):
        return f"{self.started_at:%F %T} {'ok' if self.ok else 'errore'}"


register_entity(
    Incident,
    key="incident",
    module="incidents",
    plural="incidents",
    prefix="INC",
    code_digits=4,
    search_fields=("glpi_id",),
    fields=[
        FieldSpec("glpi_id", "text", editable=False, max_length=40),
        FieldSpec("glpi_url", "text", editable=False, max_length=500),
        FieldSpec("glpi_status", "text", editable=False, max_length=120),
        FieldSpec("glpi_category", "text", editable=False, max_length=200),
        FieldSpec("glpi_requester", "text", editable=False, max_length=200),
        FieldSpec("occurred_at", "datetime"),
        FieldSpec("detected_at", "datetime"),
        FieldSpec("awareness_at", "datetime"),
        FieldSpec("closed_at", "datetime", editable=False),
        FieldSpec("status", "select", editable=False, choices=INCIDENT_STATES),
        FieldSpec("category", "catalog", catalog="incident_categories"),
        FieldSpec("severity", "select", choices=SEVERITIES),
        FieldSpec("cia_impact", "multi_select", choices=("R", "I", "D")),
        FieldSpec("significant_nis", "bool"),
        FieldSpec("significance_rationale", "long_text"),
        FieldSpec("rto_proposal", "json", editable=False),
        FieldSpec("psnc_relevant", "bool"),
        FieldSpec("psnc_table", "select", choices=("1", "2")),
        FieldSpec("personal_data_breach", "bool"),
        FieldSpec("root_cause", "long_text"),
        FieldSpec("lessons_learned", "long_text"),
    ],
    list_fields=("status", "severity", "category", "awareness_at", "glpi_id"),
    filter_fields=("status", "severity", "category"),
)
register_entity(
    IncidentNotification,
    key="incident_notification",
    module="incidents",
    plural="notifications",
    nav=False,
    name_derived=True,
    business_key=("incident", "step"),
    fields=[
        FieldSpec("incident", "ref", required=True, ref_entity="incident"),
        FieldSpec("regime", "select", editable=False, choices=REGIMES),
        FieldSpec("step", "text", editable=False, max_length=60),
        FieldSpec("window_start", "datetime", editable=False),
        FieldSpec("due_at", "datetime", editable=False),
        FieldSpec("status", "select", editable=False, choices=NOTIFICATION_STATES),
        FieldSpec("sent_at", "datetime", editable=False),
        FieldSpec("protocol_reference", "text", editable=False, max_length=200),
        FieldSpec("attachment", "files", editable=False),
        FieldSpec("not_due_reason", "long_text", editable=False),
    ],
    list_fields=("incident", "regime", "step", "due_at", "status"),
    filter_fields=("incident", "regime", "status"),
)

register_entity(
    IncidentActivityImpact,
    key="incident_activity_impact",
    module="incidents",
    plural="activity-impacts",
    nav=False,
    name_derived=True,
    fields=[
        FieldSpec("incident", "ref", required=True, ref_entity="incident"),
        FieldSpec("activity", "ref", required=True, ref_entity="process"),
        FieldSpec("outage_start", "datetime", required=True),
        FieldSpec("outage_end", "datetime"),
        FieldSpec("notes", "long_text"),
        FieldSpec("applicable_rto", "number", editable=False, unit="minutes"),
        FieldSpec("rto_basis", "json", editable=False),
        FieldSpec("rto_breach_at", "datetime", editable=False),
        FieldSpec("rto_breached", "bool", editable=False),
    ],
    list_fields=("activity", "outage_start", "outage_end", "applicable_rto", "rto_breached"),
    filter_fields=("incident",),
)
