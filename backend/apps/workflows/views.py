from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.core.exceptions import ApiError
from apps.core.permissions import IsAdminRole
from apps.entities.models import Revision

from . import services


class MachinesView(APIView):
    permission_classes = [IsAdminRole]

    def get(self, request):
        return Response({"results": services.summary()})


class MachineView(APIView):
    permission_classes = [IsAdminRole]

    def get(self, request, entity):
        return Response(services.detail(entity))


class TransitionView(APIView):
    permission_classes = [IsAdminRole]

    def put(self, request, entity, key):
        services.save_override(entity, key, request.user, dict(request.data))
        return Response(services.detail(entity))

    def delete(self, request, entity, key):
        services.base_or_404(entity)
        services.reset_override(entity, key, request.user)
        return Response(services.detail(entity))


class StateLabelsView(APIView):
    permission_classes = [IsAdminRole]

    def put(self, request, entity):
        services.save_labels(entity, request.user, request.data.get("labels"))
        return Response(services.detail(entity))


class HistoryView(APIView):
    permission_classes = [IsAdminRole]

    def get(self, request, entity):
        services.base_or_404(entity)
        revs = Revision.objects.filter(entity_type=f"workflow:{entity}").order_by("-created_at")[
            :200
        ]
        return Response(
            {
                "results": [
                    {
                        "action": r.action,
                        "version": r.version,
                        "user": r.user_email,
                        "created_at": r.created_at,
                        "changes": r.changes,
                        "snapshot": r.snapshot,
                    }
                    for r in revs
                ]
            }
        )


class ExportView(APIView):
    permission_classes = [IsAdminRole]

    def get(self, request):
        return Response(services.export_config())


class ImportView(APIView):
    permission_classes = [IsAdminRole]

    def post(self, request):
        if not isinstance(request.data, dict):
            raise ApiError("workflow_import_invalid", 400)
        return Response(services.import_config(request.user, dict(request.data)))


class LabelsView(APIView):
    """Etichette degli stati personalizzate: servono a tutta l'interfaccia, quindi le legge ogni utente autenticato."""

    permission_classes = [IsAuthenticated]

    def get(self, request):
        return Response(services.state_labels())
