from __future__ import annotations

from django.contrib.auth import get_user_model
from rest_framework import serializers

from . import connections, modelfields
from .models import ConnectionDefinition, CustomFieldDefinition, FieldType, FileEntry
from .registry import EntitySpec, get_spec
from .services import active_definitions

User = get_user_model()


def file_info(f: FileEntry) -> dict:
    return {"id": str(f.pk), "name": f.name, "size": f.size, "content_type": f.content_type}


class EntityWriteSerializer(serializers.Serializer):
    """Valida la forma del payload. La validazione di dominio (campi, relazioni) è nel service."""

    name = serializers.CharField(max_length=255, trim_whitespace=True)
    description = serializers.CharField(required=False, allow_blank=True, max_length=20_000)
    custom_fields = serializers.DictField(required=False)
    fields = serializers.DictField(required=False)
    connections = serializers.DictField(child=serializers.ListField(), required=False)
    responsible_users = serializers.ListField(child=serializers.UUIDField(), required=False)
    version = serializers.IntegerField(required=False, min_value=1)

    def validate_responsible_users(self, ids):
        ids = list(dict.fromkeys(ids))
        users = User.objects.filter(pk__in=ids, is_active=True)
        if users.count() != len(ids):
            raise serializers.ValidationError("unknown_user")
        return list(users)


def _ref_value(value, names: dict) -> dict | None:
    return {"id": value, "name": names.get(value, "")} if value else None


def present(spec: EntitySpec, objs: list) -> list[dict]:
    """Serializza una lista di entità con query batch (connections, file)."""
    ids = [o.pk for o in objs]
    conn_map = connections.read_many(spec.key, ids)
    defs = active_definitions(spec.key)
    file_names = [n for n, d in defs.items() if d.type == FieldType.FILE]
    file_ids = {fid for o in objs for n in file_names for fid in (o.custom_fields.get(n) or [])}
    mf_files = [f.name for f in spec.fields if f.type == "files"]
    file_ids |= {fid for o in objs for n in mf_files for fid in (getattr(o, n) or [])}
    files = {str(f.pk): f for f in FileEntry.objects.filter(pk__in=file_ids)}
    ref_names: dict[str, dict[str, str]] = {}
    for f in spec.fields:
        if f.type == "ref":
            target = get_spec(f.ref_entity or "")
            wanted = {getattr(o, f.name + "_id") for o in objs if getattr(o, f.name + "_id")}
            ref_names[f.name] = (
                {
                    str(pk): name
                    for pk, name in target.model.objects.filter(pk__in=wanted).values_list(
                        "pk", "name"
                    )
                }
                if target
                else {}
            )

    out = []
    for o in objs:
        cf = {}
        for name, d in defs.items():
            v = o.custom_fields.get(name)
            if d.type == FieldType.FILE:
                v = [file_info(files[i]) for i in (v or []) if i in files]
            cf[name] = v
        out.append(
            {
                "id": str(o.pk),
                "incremental_id": o.incremental_id,
                "code": spec.code(o.incremental_id),
                "name": o.name,
                "description": o.description,
                "fields": {
                    f.name: (
                        [file_info(files[i]) for i in modelfields.read(f, o) if i in files]
                        if f.type == "files"
                        else _ref_value(modelfields.read(f, o), ref_names[f.name])
                        if f.type == "ref"
                        else modelfields.read(f, o)
                    )
                    for f in spec.fields
                },
                "custom_fields": cf,
                "connections": {k: sorted(v) for k, v in conn_map[o.pk].items()},
                "responsible_users": [
                    {"id": str(u.pk), "email": u.email, "full_name": u.full_name}
                    for u in o.responsible_users.all()
                ],
                "version": o.version,
                "created_at": o.created_at,
                "updated_at": o.updated_at,
            }
        )
    return out


# --- Definizioni (amministrazione) -----------------------------------------------------
class LabelsField(serializers.DictField):
    child = serializers.CharField(allow_blank=True, max_length=200)

    def to_internal_value(self, data):
        value = super().to_internal_value(data)
        if not any(v.strip() for v in value.values()):
            raise serializers.ValidationError("labels_required")
        return {k: v.strip() for k, v in value.items() if k in ("it", "en")}


class CustomFieldDefinitionSerializer(serializers.ModelSerializer):
    labels = LabelsField()
    help_text = serializers.DictField(child=serializers.CharField(allow_blank=True), required=False)

    class Meta:
        model = CustomFieldDefinition
        fields = [
            "id",
            "entity_type",
            "name",
            "labels",
            "help_text",
            "type",
            "options",
            "required",
            "default",
            "position",
            "is_active",
        ]
        read_only_fields = ["id", "name"]

    def validate_entity_type(self, v):

        if get_spec(v) is None:
            raise serializers.ValidationError("unknown_entity_type")
        return v

    def validate(self, attrs):
        from .fields import FieldError, clean_value, validate_definition

        inst = self.instance
        if inst is not None:
            for immutable in ("entity_type", "type"):
                if immutable in attrs and attrs[immutable] != getattr(inst, immutable):
                    raise serializers.ValidationError({immutable: "immutable"})
        type_ = attrs.get("type", inst.type if inst else None)
        options = attrs.get("options", inst.options if inst else [])
        try:
            attrs["options"] = validate_definition(
                type_=type_,
                options=options,
                default=attrs.get("default"),
                required=attrs.get("required", False),
            )
        except FieldError as exc:
            raise serializers.ValidationError({"options": exc.code}) from exc
        default = attrs.get("default", inst.default if inst else None)
        if default is not None:
            probe = CustomFieldDefinition(type=type_, options=attrs["options"], required=False)
            try:
                attrs["default"] = clean_value(probe, default)
            except FieldError as exc:
                raise serializers.ValidationError({"default": exc.code}) from exc
        return attrs

    def create(self, validated):
        import secrets
        import string

        from django.utils.text import slugify

        base = slugify(validated["labels"].get("en") or validated["labels"].get("it") or "field")
        base = (base or "field")[:30]
        alphabet = string.ascii_letters + string.digits
        validated["name"] = f"{base}-{''.join(secrets.choice(alphabet) for _ in range(8))}"
        return super().create(validated)


class ConnectionDefinitionSerializer(serializers.ModelSerializer):
    forward_labels = LabelsField()
    reverse_labels = LabelsField()

    class Meta:
        model = ConnectionDefinition
        fields = [
            "id",
            "name",
            "from_type",
            "to_type",
            "forward_labels",
            "reverse_labels",
            "hierarchical",
            "is_system",
            "is_active",
        ]
        read_only_fields = ["id", "name", "is_system"]

    def validate(self, attrs):
        from .registry import get_spec

        inst = self.instance
        for side in ("from_type", "to_type"):
            if side in attrs:
                if inst is not None and attrs[side] != getattr(inst, side):
                    raise serializers.ValidationError({side: "immutable"})
                if get_spec(attrs[side]) is None:
                    raise serializers.ValidationError({side: "unknown_entity_type"})
        ft = attrs.get("from_type", inst.from_type if inst else None)
        tt = attrs.get("to_type", inst.to_type if inst else None)
        if attrs.get("hierarchical") and ft != tt:
            raise serializers.ValidationError({"hierarchical": "requires_same_type"})
        if inst is not None and inst.is_system:
            for locked in ("hierarchical",):
                if locked in attrs and attrs[locked] != getattr(inst, locked):
                    raise serializers.ValidationError({locked: "system_locked"})
        return attrs

    def create(self, validated):
        import secrets
        import string

        from django.utils.text import slugify

        base = (
            slugify(
                validated["forward_labels"].get("en")
                or validated["forward_labels"].get("it")
                or "link"
            )[:30]
            or "link"
        )
        alphabet = string.ascii_letters + string.digits
        validated["name"] = f"{base}-{''.join(secrets.choice(alphabet) for _ in range(8))}"
        return super().create(validated)
