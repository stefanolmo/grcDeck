from __future__ import annotations

import hashlib
import uuid

from django.conf import settings
from django.db.models import Q
from django.http import FileResponse
from rest_framework import mixins, status, viewsets
from rest_framework.decorators import action
from rest_framework.pagination import PageNumberPagination
from rest_framework.parsers import MultiPartParser
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts import rbac
from apps.core.exceptions import ApiError
from apps.core.permissions import HasResourcePermission, IsAdminRole

from . import connections, origins, scoping, services
from .models import (
    Connection,
    ConnectionDefinition,
    CustomFieldDefinition,
    FileEntry,
    Revision,
)
from .registry import EntitySpec, all_specs, get_spec
from .serializers import (
    ConnectionDefinitionSerializer,
    CustomFieldDefinitionSerializer,
    EntityWriteSerializer,
    file_info,
    present,
)

METHOD_ACTION = {
    "GET": "view",
    "HEAD": "view",
    "OPTIONS": "view",
    "POST": "create",
    "PUT": "edit",
    "PATCH": "edit",
    "DELETE": "delete",
}


class EntityPagination(PageNumberPagination):
    page_size = 50
    page_size_query_param = "page_size"
    max_page_size = 200


class EntityViewSet(
    mixins.ListModelMixin,
    mixins.RetrieveModelMixin,
    mixins.CreateModelMixin,
    mixins.UpdateModelMixin,
    mixins.DestroyModelMixin,
    viewsets.GenericViewSet,
):
    """CRUD generico: le sottoclassi sono generate da ``make_viewset`` per ogni entità."""

    spec: EntitySpec
    permission_classes = [HasResourcePermission]
    pagination_class = EntityPagination
    serializer_class = EntityWriteSerializer
    http_method_names = ["get", "post", "patch", "delete", "head", "options"]

    @property
    def resource(self):
        return self.spec.key

    def required_action(self, request):
        if getattr(self, "action", None) == "transition":
            return "view"  # il permesso vero (transition/approve) lo verifica services.transition
        return METHOD_ACTION.get(request.method, "edit")

    # --- query -------------------------------------------------------------------------
    def get_queryset(self):
        qs = scoping.restrict(
            self.spec.model.objects.all().prefetch_related("responsible_users"),
            self.spec,
            self.request.user,
            "view",
        )
        p = self.request.query_params
        if q := p.get("search", "").strip():
            cond = Q(name__icontains=q)
            for sf in self.spec.search_fields:
                cond |= Q(**{f"{sf}__icontains": q})
            if q.lstrip("#").isdigit():
                cond |= Q(incremental_id=int(q.lstrip("#")))
            if (n := _code_number(self.spec, q)) is not None:
                cond |= Q(incremental_id=n)
            qs = qs.filter(cond)
        if after := p.get("updated_after"):
            from django.utils.dateparse import parse_datetime

            dt = parse_datetime(after)
            if dt is None:
                raise ApiError("invalid_filter", 400, field="updated_after")
            qs = qs.filter(updated_at__gt=dt)
        if raw_ids := p.get("ids"):  # per risolvere i nomi di elementi già collegati
            try:
                qs = qs.filter(pk__in=[uuid.UUID(i) for i in raw_ids.split(",")][:200])
            except ValueError as exc:
                raise ApiError("invalid_filter", 400, field="ids") from exc
        if ct := p.get("connected_to"):
            qs = self._filter_connected(qs, ct)
        for key, value in p.items():  # cf.<nome>=<valore>
            if key.startswith("cf."):
                name = key[3:]
                if not CustomFieldDefinition.objects.filter(
                    entity_type=self.spec.key, name=name, is_active=True
                ).exists():
                    raise ApiError("invalid_filter", 400, field=key)
                qs = qs.filter(**{f"custom_fields__{name}": _coerce(value)})
        for (
            key,
            value,
        ) in p.items():  # f.<nome>[__gte|__lte|__in|__isnull]=<valore> sui campi di modello
            if key.startswith("f."):
                qs = self._filter_model_field(qs, key[2:], value)
        if p.get("assigned_to") == "me":  # «le mie»: responsabile o campo utente di assegnazione
            cond = Q(responsible_users=self.request.user)
            for name in self.spec.assigned_fields:
                cond |= Q(**{f"{name}_id": self.request.user.pk})
            qs = qs.filter(cond).distinct()
        if p.get("unit") == "mine":
            if not (self.spec.unit_connection or self.spec.unit_self):
                raise ApiError("invalid_filter", 400, field="unit")
            qs = qs.filter(
                scoping._unit_members(self.spec, scoping.user_unit_ids(self.request.user))
            )
        if unit_id := p.get(
            "unit_id"
        ):  # un'articolazione e le sue subordinate (link della Dashboard)
            if not (self.spec.unit_connection or self.spec.unit_self):
                raise ApiError("invalid_filter", 400, field="unit_id")
            try:
                root = uuid.UUID(unit_id)
            except ValueError as exc:
                raise ApiError("invalid_filter", 400, field="unit_id") from exc
            qs = qs.filter(scoping._unit_members(self.spec, scoping._descendants({root})))
        if user_id := p.get("responsible"):
            qs = qs.filter(responsible_users__pk=user_id)
        ordering = p.get("ordering", "incremental_id")
        allowed = {"incremental_id", "name", "created_at", "updated_at"}
        if ordering.lstrip("-") not in allowed:
            raise ApiError("invalid_filter", 400, field="ordering")
        return qs.order_by(ordering, "pk")

    def _filter_model_field(self, qs, name: str, value: str):
        name, _, lookup = name.partition("__")
        f = self.spec.field(name)
        if f is None or lookup not in ("", "gte", "lte", "in", "isnull"):
            raise ApiError("invalid_filter", 400, field=f"f.{name}")
        if lookup == "isnull":
            return qs.filter(**{f"{name}__isnull": value == "true"})
        if lookup in ("gte", "lte"):
            if f.type not in ("date", "datetime", "number"):
                raise ApiError("invalid_filter", 400, field=f"f.{name}")
            return qs.filter(**{f"{name}__{lookup}": value})
        if lookup == "in":
            return qs.filter(**{f"{name}__in": [v for v in value.split(",") if v]})
        if f.type in ("multi_select", "multi_catalog"):
            return qs.filter(**{f"{name}__contains": [value]})
        if f.type == "bool":
            return qs.filter(**{name: value == "true"})
        if f.type in ("user", "ref"):
            return qs.filter(**{f"{name}_id": value})
        return qs.filter(**{name: value})

    def _filter_connected(self, qs, value: str):
        try:
            other_type, other_id = value.split(":", 1)
            other_id = uuid.UUID(other_id)
        except ValueError as exc:
            raise ApiError("invalid_filter", 400, field="connected_to") from exc
        me = self.spec.key
        ids = set(
            Connection.objects.filter(
                from_type=other_type, from_id=other_id, to_type=me
            ).values_list("to_id", flat=True)
        ) | set(
            Connection.objects.filter(to_type=other_type, to_id=other_id, from_type=me).values_list(
                "from_id", flat=True
            )
        )
        return qs.filter(pk__in=ids)

    # --- azioni ------------------------------------------------------------------------
    def list(self, request, *args, **kwargs):
        qs = self.filter_queryset(self.get_queryset())
        page = self.paginate_queryset(qs)
        return self.get_paginated_response(present(self.spec, list(page)))

    def retrieve(self, request, *args, **kwargs):
        return Response(present(self.spec, [self.get_object()])[0])

    def _payload(self, request, partial):
        data = request.data
        if self.spec.name_derived and not partial and not data.get("name"):
            data = {**data, "name": "-"}  # il nome vero lo deriva l'hook before_save
        ser = EntityWriteSerializer(data=data, partial=partial)
        ser.is_valid(raise_exception=True)
        return ser.validated_data

    def create(self, request, *args, **kwargs):
        d = self._payload(request, partial=False)
        obj = services.create(
            self.spec,
            request.user,
            name=d["name"],
            description=d.get("description", ""),
            custom_fields=d.get("custom_fields"),
            connections_payload=d.get("connections"),
            responsible_users=d.get("responsible_users"),
            fields=d.get("fields"),
        )
        return Response(present(self.spec, [self._reload(obj)])[0], status=status.HTTP_201_CREATED)

    def _editable_object(self, request):
        obj = self.get_object()
        if not scoping.in_scope(obj, self.spec, request.user, "edit"):
            raise ApiError("permission_denied", 403)
        return obj

    def partial_update(self, request, *args, **kwargs):
        d = self._payload(request, partial=True)
        obj = services.update(
            self.spec,
            self._editable_object(request),
            request.user,
            expected_version=d.pop("version", None),
            **d,
        )
        return Response(present(self.spec, [self._reload(obj)])[0])

    def destroy(self, request, *args, **kwargs):
        services.delete(self.spec, self._editable_object(request), request.user)
        return Response(status=status.HTTP_204_NO_CONTENT)

    def _reload(self, obj):
        return self.spec.model.objects.prefetch_related("responsible_users").get(pk=obj.pk)

    @action(detail=True, methods=["get"], url_path="relations")
    def relations(self, request, pk=None):
        """Elementi collegati, con nome e percorso, raggruppati per tipo di collegamento.

        Per i tipi che l'utente non può vedere si restituisce solo il numero (``hidden``): niente nomi."""
        obj = self.get_object()
        conns = connections.read_one(self.spec.key, obj.pk)
        out = []
        for link in connections.links_for(self.spec.key):
            ids = conns.get(link.key) or []
            if not ids:
                continue
            target = get_spec(link.target)
            visible = target is not None and request.user.can(link.target, "view")
            items = []
            if visible:
                visible_qs = scoping.restrict(
                    target.model.objects.filter(pk__in=ids), target, request.user, "view"
                )
                items = [
                    {
                        "id": str(o.pk),
                        "incremental_id": o.incremental_id,
                        "code": target.code(o.incremental_id),
                        "name": o.name,
                        "type": link.target,
                        "path": target.path,
                    }
                    for o in visible_qs.order_by("name")
                ]
            out.append(
                {
                    "key": link.key,
                    "labels": link.labels,
                    "forward": link.forward,
                    "hierarchical": link.definition.hierarchical,
                    "target": link.target,
                    "count": len(ids),
                    "items": items,
                    "hidden": len(ids) - len(items),
                }
            )
        out.extend(origins.extra_relations(self.spec.key, obj, request.user))
        return Response(out)

    @action(detail=True, methods=["get"], url_path="transitions")
    def transitions(self, request, pk=None):
        """Transizioni disponibili dallo stato attuale per l'utente (i guard si valutano all'esecuzione)."""
        from apps.core.statemachine import get_machine

        machine = get_machine(self.spec.key)
        if machine is None:
            return Response({"state": None, "transitions": []})
        obj = self.get_object()
        current = getattr(obj, machine.field)
        return Response(
            {
                "state": current,
                "transitions": [
                    {
                        "to": t.to,
                        "permission": t.permission,
                        "note_required": t.note_required,
                        "label": t.label,
                    }
                    for t in machine.available(current)
                    if request.user.can(self.spec.key, t.permission)
                    or (t.allow and t.allow(obj, request.user))
                ],
            }
        )

    @action(detail=True, methods=["post"], url_path="transition")
    def transition(self, request, pk=None):
        to = request.data.get("to")
        if not isinstance(to, str) or not to:
            raise ApiError("invalid_transition", 400)
        obj = services.transition(
            self.spec, self.get_object(), request.user, to, str(request.data.get("note") or "")
        )
        return Response(present(self.spec, [self._reload(obj)])[0])

    @action(detail=True, methods=["get"], url_path="history")
    def history(self, request, pk=None):
        obj = self.get_object()
        revs = Revision.objects.filter(entity_type=self.spec.key, entity_id=obj.pk)
        return Response(
            [
                {
                    "version": r.version,
                    "action": r.action,
                    "changes": r.changes,
                    "note": r.note,
                    "user": r.user_email,
                    "created_at": r.created_at,
                }
                for r in revs
            ]
        )

    @action(detail=True, methods=["get"], url_path=r"history/(?P<version>\d+)")
    def history_detail(self, request, pk=None, version=None):
        obj = self.get_object()
        rev = Revision.objects.filter(
            entity_type=self.spec.key, entity_id=obj.pk, version=int(version)
        ).first()
        if rev is None:
            raise ApiError("not_found", 404)
        return Response(
            {
                "version": rev.version,
                "action": rev.action,
                "changes": rev.changes,
                "note": rev.note,
                "user": rev.user_email,
                "created_at": rev.created_at,
                "snapshot": rev.snapshot,
            }
        )


def _machine_meta(m):
    if m is None:
        return None
    return {
        "initial": m.initial,
        "states": list(m.states),
        "locked_states": list(m.locked_states),
        "transitions": [
            {
                "sources": list(t.sources),
                "to": t.to,
                "permission": t.permission,
                "note_required": t.note_required,
            }
            for t in m.transitions
        ],
    }


def _code_number(spec, q: str):
    """«SYS-012» (o «sys-12») → 12, se il prefisso è quello del tipo."""
    if not spec.prefix:
        return None
    head, _, tail = q.strip().partition("-")
    if head.upper() == spec.prefix and tail.isdigit():
        return int(tail)
    return None


def _coerce(value: str):
    if value in ("true", "false"):
        return value == "true"
    try:
        return int(value)
    except ValueError:
        try:
            return float(value)
        except ValueError:
            return value


def make_viewset(spec: EntitySpec):
    return type(f"{spec.model.__name__}ViewSet", (EntityViewSet,), {"spec": spec})


# --- Meta: tutto quello che serve alla UI generica -----------------------------------------
class MetaView(APIView):
    def get(self, request):
        user = request.user
        defs: dict[str, list] = {}
        for d in CustomFieldDefinition.objects.filter(is_active=True):
            defs.setdefault(d.entity_type, []).append(
                {
                    "name": d.name,
                    "type": d.type,
                    "labels": d.labels,
                    "help_text": d.help_text,
                    "options": d.options,
                    "required": d.required,
                    "default": d.default,
                }
            )
        from apps.core.statemachine import get_machine

        entities = []
        for s in all_specs():
            perms = [a for a in rbac.resource_actions(s.key) if user.can(s.key, a)]
            if "view" not in perms:
                continue
            entities.append(
                {
                    "key": s.key,
                    "module": s.module,
                    "path": s.path,
                    "aliases": list(s.aliases),
                    "permissions": perms,
                    "prefix": s.prefix,
                    "nav": s.nav,
                    "machine": _machine_meta(get_machine(s.key)),
                    "unit_supported": bool(s.unit_connection or s.unit_self),
                    "list_fields": list(s.list_fields),
                    "filter_fields": list(s.filter_fields),
                    "fields": [
                        {
                            "name": f.name,
                            "type": f.type,
                            "required": f.required,
                            "editable": f.editable,
                            "catalog": f.catalog,
                            "ref_entity": f.ref_entity,
                            "choices": list(f.choices),
                            "computed_by": f.computed_by,
                            "unit": f.unit,
                        }
                        for f in s.fields
                    ],
                    "custom_fields": defs.get(s.key, []),
                    "connections": [
                        {
                            "key": link.key,
                            "target": link.target,
                            "labels": link.labels,
                            "forward": link.forward,
                            "hierarchical": link.definition.hierarchical,
                        }
                        for link in connections.links_for(s.key)
                    ],
                }
            )
        return Response({"entities": entities})


# --- Amministrazione: definizioni ----------------------------------------------------------
class CustomFieldDefinitionViewSet(viewsets.ModelViewSet):
    permission_classes = [IsAdminRole]
    serializer_class = CustomFieldDefinitionSerializer
    queryset = CustomFieldDefinition.objects.all()
    http_method_names = [
        "get",
        "post",
        "patch",
        "head",
        "options",
    ]  # si disattivano, non si cancellano
    pagination_class = None

    def get_queryset(self):
        qs = super().get_queryset()
        if et := self.request.query_params.get("entity_type"):
            qs = qs.filter(entity_type=et)
        return qs


class ConnectionDefinitionViewSet(viewsets.ModelViewSet):
    permission_classes = [IsAdminRole]
    serializer_class = ConnectionDefinitionSerializer
    queryset = ConnectionDefinition.objects.all()
    http_method_names = ["get", "post", "patch", "delete", "head", "options"]
    pagination_class = None

    def perform_destroy(self, instance):
        if instance.is_system:
            raise ApiError("system_protected", 403)
        instance.delete()  # le Connection collegate cadono in cascata


# --- File ----------------------------------------------------------------------------------
class FileUploadView(APIView):
    parser_classes = [MultiPartParser]

    def post(self, request):
        f = request.FILES.get("file")
        if f is None:
            raise ApiError("file_required", 400)
        limit = settings.MAX_UPLOAD_MB * 1024 * 1024
        if f.size > limit:
            raise ApiError("file_too_large", 413, max_mb=settings.MAX_UPLOAD_MB)
        if f.size == 0:
            raise ApiError("file_empty", 400)
        digest = hashlib.sha256()
        for chunk in f.chunks():
            digest.update(chunk)
        f.seek(0)
        entry = FileEntry(
            name=(f.name or "file")[:255].replace("/", "_").replace("\\", "_"),
            content_type=(f.content_type or "")[:127],
            size=f.size,
            sha256=digest.hexdigest(),
            uploaded_by=request.user,
        )
        entry.file.save(str(entry.pk), f, save=False)
        entry.save()
        return Response(file_info(entry), status=status.HTTP_201_CREATED)


class FileDownloadView(APIView):
    def get(self, request, pk):
        entry = FileEntry.objects.filter(pk=pk).first()
        if entry is None:
            raise ApiError("not_found", 404)
        resp = FileResponse(entry.file.open("rb"), as_attachment=True, filename=entry.name)
        resp["X-Content-Type-Options"] = "nosniff"
        resp["Content-Security-Policy"] = "default-src 'none'; sandbox"
        return resp


def get_viewsets():
    return [(s, make_viewset(s)) for s in all_specs() if get_spec(s.key)]


class GlobalSearchView(APIView):
    """Ricerca per nome o #id su tutti i tipi di elemento che l'utente può vedere."""

    MAX_PER_TYPE = 5

    def get(self, request):
        q = request.query_params.get("q", "").strip()
        if len(q) < 2:
            return Response({"results": []})
        try:
            per_type = max(1, min(int(request.query_params.get("limit", self.MAX_PER_TYPE)), 10))
        except ValueError:
            per_type = self.MAX_PER_TYPE
        digits = q.lstrip("#")
        results = []
        for spec in all_specs():
            if not request.user.can(spec.key, "view"):
                continue
            cond = Q(name__icontains=q)
            for sf in spec.search_fields:
                cond |= Q(**{f"{sf}__icontains": q})
            if digits.isdigit():
                cond |= Q(incremental_id=int(digits))
            if (n := _code_number(spec, q)) is not None:
                cond |= Q(incremental_id=n)
            qs = scoping.restrict(spec.model.objects.filter(cond), spec, request.user, "view")
            for o in qs.order_by("name")[:per_type]:
                results.append(
                    {
                        "type": spec.key,
                        "id": str(o.pk),
                        "incremental_id": o.incremental_id,
                        "code": spec.code(o.incremental_id),
                        "name": o.name,
                        "path": spec.path,
                    }
                )
        return Response({"results": results})
