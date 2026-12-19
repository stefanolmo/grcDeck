from __future__ import annotations

import uuid
from datetime import timedelta

from django.http import FileResponse
from django.utils import timezone
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.core.exceptions import ApiError
from apps.entities import scoping, services
from apps.entities.models import Connection, ConnectionDefinition, FileEntry
from apps.entities.registry import get_spec

from . import services as pol
from .diff import compare_texts, summary
from .models import Acknowledgement, Distribution


def _need(user, resource: str, action: str):
    if not user.can(resource, action):
        raise ApiError("permission_denied", 403)


def _get(key: str, pk, user, action="view"):
    spec = get_spec(key)
    obj = scoping.restrict(spec.model.objects.filter(pk=pk), spec, user, action).first()
    if obj is None:
        raise ApiError("not_found", 404)
    return obj


class NextNumberView(APIView):
    def get(self, request, pk):
        _need(request.user, "document_version", "view")
        doc = _get("document", pk, request.user)
        return Response(
            {"number": pol.next_number(doc, major=request.query_params.get("major") == "1")}
        )


class CompareView(APIView):
    """Confronto del testo estratto di due versioni (affiancato nell'interfaccia) con le note di modifica."""

    def get(self, request, pk):
        _need(request.user, "document_version", "view")
        doc = _get("document", pk, request.user)
        a = doc.versions.filter(number=request.query_params.get("a", "")).first()
        b = doc.versions.filter(number=request.query_params.get("b", "")).first()
        if a is None or b is None:
            raise ApiError("not_found", 404)

        def head(v):
            return {
                "number": v.number,
                "status": v.status,
                "notes": v.change_notes,
                "extraction": v.extraction_status,
            }

        available = all(v.extraction_status == "done" for v in (a, b))
        blocks = compare_texts(a.extracted_text, b.extracted_text) if available else []
        return Response(
            {
                "a": head(a),
                "b": head(b),
                "available": available,
                "blocks": blocks,
                "summary": summary(blocks) if available else None,
            }
        )


class PublishView(APIView):
    """Pubblica una versione in approvazione. Tipi con approvazione degli Organi: si registrano data, estremi e verbale della
    delibera; tipi con approvatore di funzione: approva in app l'utente designato."""

    def post(self, request, pk):
        v = _get("document_version", pk, request.user)
        d = request.data
        obj = services.transition(
            get_spec("document_version"),
            v,
            request.user,
            "published",
            str(d.get("note") or ""),
            data={
                "approval_date": d.get("approval_date"),
                "resolution_reference": d.get("resolution_reference"),
                "resolution_file": d.get("resolution_file") or [],
            },
        )
        return Response({"id": str(obj.pk), "status": obj.status})


class DistributionView(APIView):
    """Diffusioni di un documento e stato delle prese visione, per versione e per articolazione."""

    def get(self, request, pk):
        _need(request.user, "document_version", "view")
        doc = _get("document", pk, request.user)
        out = []
        for v in doc.versions.exclude(status="draft").order_by("-published_at", "-incremental_id"):
            dists = list(Distribution.objects.filter(version=v))
            if not dists and v.status not in ("published", "superseded", "withdrawn"):
                continue
            acks = list(Acknowledgement.objects.filter(version=v).select_related("user"))
            live = [a for a in acks if a.cancelled_at is None]
            read = [a for a in live if a.acknowledged_at]
            out.append(
                {
                    "version": v.number,
                    "status": v.status,
                    "published_at": v.published_at,
                    "distributions": [
                        {
                            "created_at": d.created_at,
                            "units": d.units,
                            "recipients": d.recipients,
                            "unreachable": d.unreachable,
                        }
                        for d in dists
                    ],
                    "total": len(live),
                    "read": len(read),
                    "percentage": round(len(read) / len(live) * 100) if live else None,
                    "by_unit": _by_unit(dists[0].units if dists else [], live),
                    "users": [
                        {
                            "name": a.user.full_name,
                            "email": a.user.email,
                            "opened_at": a.opened_at,
                            "acknowledged_at": a.acknowledged_at,
                        }
                        for a in live
                    ],
                }
            )
        return Response(out)


def _by_unit(units: list[dict], acks: list[Acknowledgement]) -> list[dict]:
    """Percentuale di prese visione per articolazione (un utente conta nelle unità cui appartiene)."""
    person, d = (
        get_spec("person"),
        ConnectionDefinition.objects.filter(name="person-organization").first(),
    )
    if not (person and d and units):
        return []
    by_user = {a.user_id: a for a in acks}
    out = []
    for u in units:
        expanded = scoping._descendants({uuid.UUID(u["id"])})
        pids = Connection.objects.filter(definition=d, to_id__in=expanded).values_list(
            "from_id", flat=True
        )
        uids = {p.user_id for p in person.model.objects.filter(pk__in=pids) if p.user_id}
        mine = [by_user[i] for i in uids if i in by_user]
        read = sum(1 for a in mine if a.acknowledged_at)
        out.append(
            {
                "unit": u["name"],
                "total": len(mine),
                "read": read,
                "percentage": round(read / len(mine) * 100) if mine else None,
            }
        )
    return out


class MyAcknowledgementsView(APIView):
    """«Documenti da leggere» dell'utente (e le letture recenti). Basta essere autenticati."""

    def get(self, request):
        qs = Acknowledgement.objects.filter(
            user=request.user, cancelled_at__isnull=True
        ).select_related("version__document")
        cutoff = timezone.now() - timedelta(days=90)
        items = []
        for a in qs.order_by("acknowledged_at", "-created_at"):
            if a.acknowledged_at and a.acknowledged_at < cutoff:
                continue
            v = a.version
            items.append(
                {
                    "id": a.pk,
                    "document": {
                        "id": str(v.document_id),
                        "code": v.document.code,
                        "name": v.document.name,
                    },
                    "version": v.number,
                    "published_at": v.published_at,
                    "opened_at": a.opened_at,
                    "acknowledged_at": a.acknowledged_at,
                    "change_notes": v.change_notes,
                }
            )
        return Response(
            {
                "pending": [i for i in items if not i["acknowledged_at"]],
                "done": [i for i in items if i["acknowledged_at"]],
            }
        )


class AckFileView(APIView):
    """Apre il file della versione da leggere (registra l'apertura): solo il destinatario della presa visione."""

    def get(self, request, pk):
        a = (
            Acknowledgement.objects.filter(pk=pk, user=request.user, cancelled_at__isnull=True)
            .select_related("version")
            .first()
        )
        if a is None or not a.version.file:
            raise ApiError("not_found", 404)
        entry = FileEntry.objects.filter(pk=a.version.file[0]).first()
        if entry is None:
            raise ApiError("not_found", 404)
        if a.opened_at is None:
            Acknowledgement.objects.filter(pk=a.pk).update(opened_at=timezone.now())
        resp = FileResponse(entry.file.open("rb"), as_attachment=True, filename=entry.name)
        resp["X-Content-Type-Options"] = "nosniff"
        resp["Content-Security-Policy"] = "default-src 'none'; sandbox"
        return resp


class AckConfirmView(APIView):
    def post(self, request, pk):
        a = Acknowledgement.objects.filter(
            pk=pk, user=request.user, cancelled_at__isnull=True
        ).first()
        if a is None:
            raise ApiError("not_found", 404)
        if a.acknowledged_at:
            return Response({"id": a.pk, "acknowledged_at": a.acknowledged_at})
        if a.opened_at is None:
            raise ApiError("ack_not_opened", 409)  # prima si apre il documento, poi si conferma
        Acknowledgement.objects.filter(pk=a.pk).update(acknowledged_at=timezone.now())
        a.refresh_from_db()
        return Response({"id": a.pk, "acknowledged_at": a.acknowledged_at})
