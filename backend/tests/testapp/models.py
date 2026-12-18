"""Entità solo per i test del motore (tabella creata senza migrazioni, solo con GRC_TESTING)."""

from django.db import models

from apps.core.statemachine import Machine, Transition, register_machine
from apps.entities.modelfields import FieldSpec
from apps.entities.models import EntityBase
from apps.entities.registry import register_entity


class Widget(EntityBase):
    status = models.CharField(max_length=30, blank=True)
    factor = models.CharField(max_length=60, blank=True)
    factors = models.JSONField(default=list, blank=True)
    due = models.DateField(null=True, blank=True)
    score = models.FloatField(null=True, blank=True)
    flag = models.BooleanField(default=False)

    class Meta(EntityBase.Meta):
        app_label = "testapp"


def _need_note(obj, user, note):
    from apps.core.exceptions import ApiError

    if obj.score is None:
        raise ApiError("guard_score_missing", 409)


EFFECTS = []

register_entity(
    Widget,
    key="widget",
    module="testmod",
    plural="widgets",
    prefix="WID",
    code_digits=4,
    fields=[
        FieldSpec(
            "status", "select", editable=False, choices=("draft", "review", "approved", "void")
        ),
        FieldSpec("factor", "catalog", catalog="context_factors"),
        FieldSpec("factors", "multi_catalog", catalog="context_factors"),
        FieldSpec("due", "date"),
        FieldSpec("score", "number"),
        FieldSpec("flag", "bool"),
    ],
)
register_machine(
    Machine(
        "widget",
        "draft",
        ("draft", "review", "approved", "void"),
        (
            Transition(("draft",), "review"),
            Transition(("review",), "draft"),
            Transition(
                ("review",),
                "approved",
                permission="approve",
                guard=_need_note,
                effects=(lambda o, u, n: EFFECTS.append((o.pk, n)),),
            ),
            Transition(("draft", "review"), "void", note_required=True),
        ),
    )
)
