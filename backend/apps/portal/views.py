"""API del portale fornitori: `/api/portal/…`. Nessuna autenticazione di GRaCe: solo token + codice monouso + cookie di sessione dedicato."""

from __future__ import annotations

import hashlib

from django.conf import settings
from django.http import FileResponse
from rest_framework.parsers import MultiPartParser
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts.events import client_ip
from apps.core.exceptions import ApiError
from apps.entities import services as entity_services
from apps.entities.models import FileEntry
from apps.entities.registry import get_spec
from apps.notifications.services import notify
from apps.questionnaires import engine

from . import files as filecheck
from . import services
from .models import PortalFile, PortalSettings


def meta(request) -> dict:
    return {"ip": client_ip(request) or "", "ua": request.META.get("HTTP_USER_AGENT", "")}


class PortalView(APIView):
    authentication_classes: list = []  # mai la sessione interna: il portale ha le sue credenziali
    permission_classes = [AllowAny]

    def initial(self, request, *args, **kwargs):
        super().initial(request, *args, **kwargs)
        if not services.hit(f"ip:{meta(request)['ip']}", 120):
            raise ApiError("rate_limited", 429)
        if (
            request.method not in ("GET", "HEAD", "OPTIONS")
            and request.META.get("HTTP_X_GRC_PORTAL") != "1"
        ):
            raise ApiError(
                "csrf_failed", 403
            )  # un form di un altro sito non può impostare intestazioni personalizzate


class TokenView(PortalView):
    def _access(self, request, token):
        a = services.find_access(token)
        if a is None:
            services.log(None, meta(request), "token_invalid")
            raise ApiError("portal_link_invalid", 404)
        if not services.hit(f"tok:{a.pk}", 60):
            raise ApiError("rate_limited", 429)
        return a


def _masked(email: str) -> str:
    local, _, domain = email.partition("@")
    return f"{local[:1]}***@{domain}"


class StateView(TokenView):
    def get(self, request, token):
        a = self._access(request, token)
        st = services.access_state(a)
        if st != "valid":
            services.log(a, meta(request), f"link_{st}")
            raise ApiError("portal_link_unavailable", 410, state=st)
        ready = services.session_access(request.COOKIES.get(services.COOKIE))
        cfg = PortalSettings.load()
        return Response(
            {
                "state": "ready" if ready is not None and ready.pk == a.pk else "code_required",
                "contact": _masked(a.contact_email),
                "language": a.language,
                "otp_minutes": cfg.otp_minutes,
            }
        )


class CodeView(TokenView):
    def post(self, request, token):
        a = self._access(request, token)
        if services.access_state(a) != "valid":
            raise ApiError("portal_link_unavailable", 410)
        services.request_code(a, meta(request))
        return Response({"sent": True, "contact": _masked(a.contact_email)})


class VerifyView(TokenView):
    def post(self, request, token):
        a = self._access(request, token)
        if services.access_state(a) != "valid":
            raise ApiError("portal_link_unavailable", 410)
        key = services.verify_code(a, str(request.data.get("code", "")), meta(request))
        cfg = PortalSettings.load()
        resp = Response({"state": "ready"})
        resp.set_cookie(
            services.COOKIE,
            key,
            max_age=cfg.session_minutes * 60,
            httponly=True,
            secure=settings.SECURE_COOKIES,
            samesite="Strict",
            path="/api/portal/",
        )
        return resp


class SessionView(PortalView):
    """Base delle view che richiedono la sessione del portale (cookie)."""

    def initial(self, request, *args, **kwargs):
        super().initial(request, *args, **kwargs)
        self.access = services.session_access(request.COOKIES.get(services.COOKIE))
        if self.access is None:
            raise ApiError("portal_session_required", 401)
        if not services.hit(f"sess:{self.access.pk}", 240):
            raise ApiError("rate_limited", 429)

    def response_obj(self):
        r = self.access.instance.response
        if r is None:
            raise ApiError("not_found", 404)
        return r


class FormView(SessionView):
    def get(self, request):
        a = self.access
        inst, r = a.instance, self.response_obj()
        c = inst.contract
        cfg = PortalSettings.load()
        v = r.template_version
        return Response(
            {
                "intro": {"it": cfg.intro_it, "en": cfg.intro_en},
                "header": {"subject": c.subject or c.name, "contract": c.name},
                "due_date": inst.due_date,
                "template": {"name": v.template.name},
                "structure": v.structure,
                "answers": r.answers or {},
                "version": r.version,
                "status": r.status,
                "editable": r.status == "draft",
                "review_comments": r.review_comments or {} if r.status == "draft" else {},
                "contact": _masked(a.contact_email),
                "language": a.language,
            }
        )

    def patch(self, request):
        r = self.response_obj()
        if r.status != "draft":
            raise ApiError("response_answers_locked", 409)
        answers = request.data.get("answers")
        if not isinstance(answers, dict):
            raise ApiError("answers_invalid", 400)
        allowed = set(
            str(i)
            for i in PortalFile.objects.filter(access__instance=self.access.instance).values_list(
                "file_id", flat=True
            )
        )
        for _, q in engine.questions(r.template_version.structure):
            if q["type"] == "attachment" and isinstance(answers.get(q["code"]), list):
                if any(str(x) not in allowed for x in answers[q["code"]]):
                    raise ApiError("file_not_allowed", 400)
        obj = entity_services.update(
            get_spec("questionnaire_response"),
            r,
            None,
            expected_version=request.data.get("version"),
            fields={"answers": answers},
        )
        services.log(self.access, meta(request), "save")
        return Response({"version": obj.version})


class SubmitView(SessionView):
    def post(self, request):
        r = self.response_obj()
        entity_services.transition(get_spec("questionnaire_response"), r, None, "submitted", "")
        services.log(self.access, meta(request), "submit")
        inst = self.access.instance
        ref = inst.contract.technical_referent
        if ref is not None:
            notify(
                ref,
                "state_change",
                title={
                    "it": f"Questionario compilato dal fornitore: {inst.name}",
                    "en": f"Questionnaire completed by the supplier: {inst.name}",
                },
                link=f"/suppliers/assessments?open={inst.pk}",
            )
        return Response({"status": "submitted"})


class UploadView(SessionView):
    parser_classes = [MultiPartParser]

    def post(self, request):
        r = self.response_obj()
        if r.status != "draft":
            raise ApiError("response_answers_locked", 409)
        f = request.FILES.get("file")
        if f is None:
            raise ApiError("file_required", 400)
        if f.size > filecheck.MAX_BYTES:
            raise ApiError("file_too_large", 413, max_mb=filecheck.MAX_BYTES // (1024 * 1024))
        data = f.read()
        bad = filecheck.check(f.name or "", data)
        if bad:
            services.log(self.access, meta(request), "file_rejected", bad)
            raise ApiError(bad, 400)
        name = (f.name or "file")[:255].replace("/", "_").replace("\\", "_")
        entry = FileEntry(
            name=name, content_type="", size=len(data), sha256=hashlib.sha256(data).hexdigest()
        )
        entry.file.save(str(entry.pk), f, save=False)
        entry.save()
        PortalFile.objects.create(access=self.access, file=entry)
        services.log(self.access, meta(request), "file_uploaded", name)
        return Response({"id": str(entry.pk), "name": entry.name, "size": entry.size}, status=201)


class DownloadView(SessionView):
    def get(self, request, pk):
        pf = (
            PortalFile.objects.filter(access__instance=self.access.instance, file_id=pk)
            .select_related("file")
            .first()
        )
        if pf is None:
            raise ApiError("not_found", 404)
        resp = FileResponse(pf.file.file.open("rb"), as_attachment=True, filename=pf.file.name)
        resp["X-Content-Type-Options"] = "nosniff"
        resp["Content-Security-Policy"] = "default-src 'none'; sandbox"
        return resp


class LogoutView(SessionView):
    def post(self, request):
        services.logout(request.COOKIES.get(services.COOKIE))
        resp = Response({"ok": True})
        resp.delete_cookie(services.COOKIE, path="/api/portal/")
        return resp
