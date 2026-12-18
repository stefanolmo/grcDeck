"""Hook dell'entità Azione: notifiche di assegnazione e cambio di stato, priorità «manuale»."""

from __future__ import annotations

from apps.entities import hooks, services
from apps.entities.models import Revision


def _last_revision(obj):
    return (
        Revision.objects.filter(entity_type="action", entity_id=obj.pk).order_by("-version").first()
    )


def _notify(users, kind, it, en, obj):
    from apps.notifications.services import notify

    for u in users:
        notify(u, kind, title={"it": it, "en": en}, link=f"/tasks/actions?open={obj.pk}")


@hooks.on_write("action")
def _on_action_write(spec, obj, user, event):
    code = spec.code(obj.incremental_id)
    actor = getattr(user, "pk", None)
    rev = _last_revision(obj)
    changes = rev.changes if rev else []
    if (
        event in ("create", "update")
        and obj.priority
        and (event == "create" or "fields.priority" in changes)
    ):
        if obj.priority_source != "manual" and rev and rev.user_id is not None:
            services.set_computed(spec, obj, {"priority_source": "manual"}, note="priority")
    if event == "create" or (event == "update" and "fields.assignee" in changes):
        if obj.assignee and obj.assignee.pk != actor:
            _notify(
                [obj.assignee],
                "assignment",
                f"Nuova azione assegnata: {code} {obj.name}",
                f"Action assigned to you: {code} {obj.name}",
                obj,
            )
    if event == "transition":
        targets = {u.pk: u for u in obj.responsible_users.all()}
        if obj.assignee:
            targets[obj.assignee.pk] = obj.assignee
        targets.pop(actor, None)
        _notify(
            targets.values(),
            "state_change",
            f"Azione {code}: nuovo stato «{obj.status}»",
            f"Action {code}: new status “{obj.status}”",
            obj,
        )
