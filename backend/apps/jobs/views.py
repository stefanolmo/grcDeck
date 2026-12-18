from django.db.models import Count
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.core.permissions import IsAdminRole

from . import runner
from .models import Job, Schedule


class SystemStatusView(APIView):
    """Stato del worker e della coda (solo amministratori)."""

    permission_classes = [IsAdminRole]

    def get(self, request):
        counts = {r["status"]: r["n"] for r in Job.objects.values("status").annotate(n=Count("pk"))}
        failed = Job.objects.filter(status=Job.Status.FAILED).order_by("-finished_at")[:10]
        return Response(
            {
                "worker_alive": runner.worker_alive(),
                "queue": {s: counts.get(s, 0) for s in ("queued", "running", "done", "failed")},
                "schedules": [
                    {
                        "key": s.key,
                        "enabled": s.enabled,
                        "last_run_at": s.last_run_at,
                        "next_run_at": s.next_run_at,
                    }
                    for s in Schedule.objects.order_by("key")
                ],
                "failed": [
                    {
                        "id": str(j.id),
                        "kind": j.kind,
                        "error": j.last_error[:300],
                        "finished_at": j.finished_at,
                    }
                    for j in failed
                ],
            }
        )
