from rest_framework.response import Response
from rest_framework.views import APIView

from apps.core.exceptions import ApiError
from apps.entities import scoping
from apps.entities.registry import get_spec

from . import services


def _need(user, resource: str, action: str = "view"):
    if not user.can(resource, action):
        raise ApiError("permission_denied", 403)


class SystemBiaView(APIView):
    """«Come è calcolata» la criticità del sistema, più rilevanza, mitigazione e qualificazioni."""

    def get(self, request, pk):
        _need(request.user, "system")
        spec = get_spec("system")
        system = (
            scoping.restrict(spec.model.objects.all(), spec, request.user, "view")
            .filter(pk=pk)
            .first()
        )
        if system is None:
            raise ApiError("not_found", 404)
        return Response(services.system_bia(system))


class HierarchyReportView(APIView):
    def get(self, request):
        _need(request.user, "process")
        return Response({"results": services.hierarchy_report()})
