from django.http import HttpResponse
from django.utils import timezone
from rest_framework.parsers import MultiPartParser
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.core.exceptions import ApiError

from . import files, profiles, runner
from .models import ImportJob

MAX_UPLOAD = 20 * 1024 * 1024


def _profile(key):
    p = profiles.get_profile(key)
    if p is None:
        raise ApiError("not_found", 404)
    return p


def _job_dict(job: ImportJob, with_results=True) -> dict:
    d = {
        "id": str(job.id),
        "profile": job.profile,
        "mode": job.mode,
        "status": job.status,
        "filename": job.filename,
        "summary": job.summary,
        "created_at": job.created_at,
        "finished_at": job.finished_at,
    }
    if with_results:
        d["results"] = [r for r in job.results if r["action"] in ("error",)][:500] + [
            r for r in job.results if r["action"] != "error"
        ][:500]
    return d


class ProfilesView(APIView):
    def get(self, request):
        return Response(
            [
                {
                    "key": p.key,
                    "kind": p.kind,
                    "title_key": p.title_key,
                    "can_import": profiles.can_import(request.user, p),
                    "can_export": profiles.can_export(request.user, p),
                    "headers": p.headers(),
                }
                for p in profiles.all_profiles(request.user)
            ]
        )


class ExportView(APIView):
    def get(self, request, key):
        p = _profile(key)
        if not profiles.can_export(request.user, p):
            raise ApiError("permission_denied", 403)
        fmt = "csv" if request.query_params.get("fmt") == "csv" else "xlsx"
        if request.query_params.get("template") == "1":
            headers, rows = p.headers(), []
        else:
            headers, rows = p.export_rows(request.user)
        content, ctype, ext = files.write_table(headers, rows, fmt)
        name = key.replace(":", "_") + (
            "_modello" if request.query_params.get("template") == "1" else ""
        )
        resp = HttpResponse(content, content_type=ctype)
        resp["Content-Disposition"] = f'attachment; filename="{name}.{ext}"'
        resp["X-Content-Type-Options"] = "nosniff"
        return resp


class PreviewView(APIView):
    parser_classes = [MultiPartParser]

    def post(self, request, key):
        p = _profile(key)
        if not profiles.can_import(request.user, p):
            raise ApiError("permission_denied", 403)
        f = request.FILES.get("file")
        if f is None:
            raise ApiError("file_required", 400)
        if f.size > MAX_UPLOAD:
            raise ApiError("file_too_large", 413, max_mb=MAX_UPLOAD // (1024 * 1024))
        mode = "new_only" if request.data.get("mode") == "new_only" else "upsert"
        headers, rows = files.read_table(f.read(), f.name or "")
        runner.validate_headers(p, headers)
        results, summary = runner.run(p, headers, rows, request.user, mode, commit=False)
        job = ImportJob.objects.create(
            profile=key,
            mode=mode,
            filename=(f.name or "")[:255],
            headers=headers,
            rows=rows,
            results=results,
            summary=summary,
            user=request.user,
        )
        return Response(_job_dict(job), status=201)


class ConfirmView(APIView):
    def post(self, request, pk):
        job = ImportJob.objects.filter(pk=pk, user=request.user).first()
        if job is None:
            raise ApiError("not_found", 404)
        if job.status == ImportJob.Status.DONE:
            raise ApiError("import_already_done", 409)
        p = _profile(job.profile)
        if not profiles.can_import(request.user, p):
            raise ApiError("permission_denied", 403)
        if job.summary.get("error") and not request.data.get("skip_errors"):
            raise ApiError("import_has_errors", 409, errors=job.summary["error"])
        results, summary = runner.run(p, job.headers, job.rows, request.user, job.mode, commit=True)
        job.results, job.summary, job.status = results, summary, ImportJob.Status.DONE
        job.finished_at = timezone.now()
        job.rows = []  # non serve più conservare i dati importati
        job.save()
        return Response(_job_dict(job))


class ReportView(APIView):
    def get(self, request, pk):
        job = ImportJob.objects.filter(pk=pk, user=request.user).first()
        if job is None:
            raise ApiError("not_found", 404)
        rows = [
            [
                r["row"],
                r["action"],
                r["key"],
                (r["error"] or {}).get("code", ""),
                "; ".join(f"{k}={v}" for k, v in (r["error"] or {}).items() if k != "code"),
            ]
            for r in job.results
        ]
        content, ctype, ext = files.write_table(
            ["riga", "esito", "codice", "errore", "dettagli"], rows, "csv"
        )
        resp = HttpResponse(content, content_type=ctype)
        resp["Content-Disposition"] = f'attachment; filename="report_import.{ext}"'
        return resp
