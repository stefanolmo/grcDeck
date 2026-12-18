from django.conf import settings
from django.db import models
from django.utils import timezone

from apps.core.statemachine import Machine, Transition, register_machine
from apps.entities.modelfields import FieldSpec
from apps.entities.models import EntityBase
from apps.entities.registry import register_entity

# Stati (specifica §15): aperta, in corso, completata, verificata, sospesa, annullata
OPEN, IN_PROGRESS, COMPLETED, VERIFIED, SUSPENDED, CANCELLED = (
    "open",
    "in_progress",
    "completed",
    "verified",
    "suspended",
    "cancelled",
)
STATES = (OPEN, IN_PROGRESS, COMPLETED, VERIFIED, SUSPENDED, CANCELLED)
ACTIVE_STATES = (OPEN, IN_PROGRESS, SUSPENDED)


class Action(EntityBase):
    """Unica entità per ogni attività: misure di trattamento, rimedi, azioni da incidenti/assessment, adempimenti…"""

    action_type = models.CharField(max_length=60, blank=True)
    assignee = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )
    priority = models.CharField(max_length=60, blank=True)
    priority_source = models.CharField(max_length=10, blank=True)  # manual | inherited
    start_date = models.DateField(null=True, blank=True)
    due_date = models.DateField(null=True, blank=True, db_index=True)
    status = models.CharField(max_length=20, blank=True, db_index=True)
    progress = models.FloatField(null=True, blank=True)
    evidence = models.JSONField(default=list, blank=True)  # id di FileEntry
    recurrence_months = models.PositiveSmallIntegerField(null=True, blank=True)
    recurrence_of = models.CharField(max_length=40, blank=True)  # codice dell'azione da cui deriva
    completed_at = models.DateField(null=True, blank=True)
    verified_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )
    verified_at = models.DateField(null=True, blank=True)
    origin_type = models.CharField(max_length=40, blank=True)
    origin_id = models.CharField(max_length=64, blank=True)
    origin_label = models.CharField(max_length=300, blank=True)
    # promemoria già inviati (non fanno parte dello storico: sono contabilità interna)
    due_notified_at = models.DateField(null=True, blank=True)
    overdue_notified_at = models.DateField(null=True, blank=True)

    class Meta(EntityBase.Meta):
        pass


class ActionUpdate(models.Model):
    """Diario di avanzamento: voci aggiunte nel tempo, anche quando l'azione è bloccata."""

    action = models.ForeignKey(Action, on_delete=models.CASCADE, related_name="updates")
    author = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+"
    )
    author_email = models.CharField(max_length=254, blank=True)
    text = models.TextField()
    progress = models.FloatField(null=True, blank=True)
    created_at = models.DateTimeField(default=timezone.now, db_index=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.action_id} {self.created_at:%Y-%m-%d}"


def _register():
    from . import actions as a

    register_entity(
        Action,
        key="action",
        module="tasks",
        plural="actions",
        prefix="AZ",
        code_digits=4,
        unit_connection="action-organization",
        assigned_fields=("assignee",),
        fields=[
            FieldSpec(
                "action_type", "catalog", required=True, catalog="action_types", default="generica"
            ),
            FieldSpec("status", "select", editable=False, choices=STATES),
            FieldSpec("assignee", "user"),
            FieldSpec("priority", "catalog", catalog="action_priorities"),
            FieldSpec("priority_source", "select", editable=False, choices=("manual", "inherited")),
            FieldSpec("start_date", "date"),
            FieldSpec("due_date", "date"),
            FieldSpec("progress", "number", min_value=0, max_value=100),
            FieldSpec("evidence", "files"),
            FieldSpec("recurrence_months", "number", min_value=1, max_value=120),
            FieldSpec("recurrence_of", "text", editable=False),
            FieldSpec("completed_at", "date", editable=False),
            FieldSpec("verified_by", "user", editable=False),
            FieldSpec("verified_at", "date", editable=False),
            FieldSpec("origin_type", "text", editable=False),
            FieldSpec("origin_id", "text", editable=False),
            FieldSpec("origin_label", "text", editable=False),
        ],
        list_fields=("action_type", "status", "assignee", "priority", "due_date"),
        filter_fields=("action_type", "status", "priority"),
    )
    register_machine(
        Machine(
            "action",
            OPEN,
            STATES,
            (
                Transition((OPEN, SUSPENDED), IN_PROGRESS),
                Transition((OPEN, IN_PROGRESS), SUSPENDED),
                Transition(
                    (OPEN, IN_PROGRESS),
                    COMPLETED,
                    guard=a.guard_complete,
                    prepare=a.prepare_complete,
                    effects=(a.effect_recurrence,),
                ),
                Transition(
                    (COMPLETED,),
                    IN_PROGRESS,
                    note_required=True,
                    prepare=a.prepare_reopen_completed,
                ),
                Transition((COMPLETED,), VERIFIED, guard=a.guard_verify, prepare=a.prepare_verify),
                Transition(ACTIVE_STATES, CANCELLED, note_required=True),
                # Riapertura: serve la motivazione e una nuova autorizzazione (permesso `approve`)
                Transition(
                    (VERIFIED,),
                    IN_PROGRESS,
                    permission="approve",
                    note_required=True,
                    prepare=a.prepare_reopen_verified,
                ),
                Transition((CANCELLED,), OPEN, permission="approve", note_required=True),
            ),
            locked_states=(VERIFIED, CANCELLED),
        )
    )


_register()
