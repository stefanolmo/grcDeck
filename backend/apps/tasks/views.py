from rest_framework.response import Response
from rest_framework.views import APIView

from apps.core.exceptions import ApiError
from apps.entities import scoping, services
from apps.entities.registry import get_spec

from .models import Action, ActionUpdate


def _present(u: ActionUpdate) -> dict:
    return {
        "id": u.pk,
        "author": u.author_email,
        "text": u.text,
        "progress": u.progress,
        "created_at": u.created_at,
    }


class ActionUpdatesView(APIView):
    """Diario di avanzamento di un'azione. Aggiungere una voce è consentito anche a azione bloccata
    (verificata/annullata) e a chi ne è assegnatario o responsabile senza permesso di modifica."""

    def _action(self, request, pk) -> Action:
        if not request.user.can("action", "view"):
            raise ApiError("permission_denied", 403)
        spec = get_spec("action")
        a = scoping.restrict(Action.objects.filter(pk=pk), spec, request.user, "view").first()
        if a is None:
            raise ApiError("not_found", 404)
        return a

    def get(self, request, pk):
        a = self._action(request, pk)
        return Response([_present(u) for u in a.updates.all()])

    def post(self, request, pk):
        a = self._action(request, pk)
        user = request.user
        involved = a.assignee_id == user.pk or a.responsible_users.filter(pk=user.pk).exists()
        can_edit = user.can("action", "edit") and scoping.in_scope(
            a, get_spec("action"), user, "edit"
        )
        if not (can_edit or involved):
            raise ApiError("permission_denied", 403)
        text = str(request.data.get("text") or "").strip()
        if not text or len(text) > 5000:
            raise ApiError("invalid_update_text", 400)
        progress = request.data.get("progress")
        if progress is not None:
            if (
                isinstance(progress, bool)
                or not isinstance(progress, int | float)
                or not 0 <= progress <= 100
            ):
                raise ApiError("invalid_progress", 400)
        entry = ActionUpdate.objects.create(
            action=a, author=user, author_email=user.email, text=text, progress=progress
        )
        if progress is not None and a.status not in ("verified", "cancelled"):
            services.update(get_spec("action"), a, user, fields={"progress": progress})
        return Response(_present(entry), status=201)
