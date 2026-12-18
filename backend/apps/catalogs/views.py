from rest_framework.response import Response
from rest_framework.views import APIView

from apps.core.exceptions import ApiError
from apps.core.permissions import IsAdminRole

from . import services
from .models import CatalogItem
from .registry import all_catalogs, get_catalog


def _item(o: CatalogItem) -> dict:
    return {
        "id": str(o.pk),
        "code": o.code,
        "labels": o.labels,
        "description": o.description,
        "order": o.order,
        "is_active": o.is_active,
        "data": o.data,
        "version": o.version,
    }


def _spec_dict(s) -> dict:
    return {
        "key": s.key,
        "single": s.single,
        "fields": [
            {
                "name": f.name,
                "type": f.type,
                "required": f.required,
                "choices": list(f.choices),
                "ref": f.ref,
            }
            for f in s.fields
        ],
    }


class CatalogIndexView(APIView):
    """Elenco dei cataloghi (schema). Lettura per ogni utente autenticato."""

    def get(self, request):
        return Response([_spec_dict(s) for s in all_catalogs()])


class CatalogItemsView(APIView):
    def _spec(self, key):
        spec = get_catalog(key)
        if spec is None:
            raise ApiError("not_found", 404)
        return spec

    def get_permissions(self):
        return [IsAdminRole()] if self.request.method != "GET" else super().get_permissions()

    def get(self, request, key):
        spec = self._spec(key)
        qs = CatalogItem.objects.filter(catalog=spec.key)
        if request.query_params.get("active") == "1":
            qs = qs.filter(is_active=True)
        return Response(
            {**_spec_dict(spec), "items": [_item(o) for o in qs.order_by("order", "code")]}
        )

    def post(self, request, key):
        spec = self._spec(key)
        d = request.data
        obj = services.create_item(
            spec,
            request.user,
            code=d.get("code"),
            labels=d.get("labels"),
            description=d.get("description", ""),
            order=d.get("order"),
            data=d.get("data"),
            is_active=d.get("is_active", True),
        )
        return Response(_item(obj), status=201)


class CatalogItemView(CatalogItemsView):
    def patch(self, request, key, pk):
        spec = self._spec(key)
        obj = CatalogItem.objects.filter(catalog=spec.key, pk=pk).first()
        if obj is None:
            raise ApiError("not_found", 404)
        expected = request.data.get("version")
        if expected is not None and expected != obj.version:
            raise ApiError("edit_conflict", 409, current_version=obj.version)
        allowed = {
            k: v
            for k, v in request.data.items()
            if k in {"code", "labels", "description", "order", "is_active", "data"}
        }
        return Response(_item(services.update_item(spec, obj, request.user, **allowed)))
