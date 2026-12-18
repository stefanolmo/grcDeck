"""Profili di import/export: colonne, chiave di business, conversioni e scrittura tramite i ``services``.

Regole di colonna: una colonna **assente** dal file lascia il dato invariato; una colonna **presente**
con cella vuota lo svuota. I collegamenti sono elenchi di codici (``HW-001;HW-002``).
"""

from __future__ import annotations

from dataclasses import dataclass

from apps.catalogs import services as catalog_services
from apps.catalogs.models import CatalogItem
from apps.catalogs.registry import CatalogSpec, all_catalogs, get_catalog
from apps.core.exceptions import ApiError
from apps.entities import connections as conns
from apps.entities import scoping, services
from apps.entities.models import CustomFieldDefinition, FieldType
from apps.entities.registry import EntitySpec, all_specs, get_spec
from apps.entities.serializers import present

from . import columns as cols

KEY_HEADER = "codice"
MODEL_KIND = {
    "text": "text",
    "long_text": "text",
    "number": "number",
    "date": "date",
    "bool": "bool",
    "select": "text",
    "ref": "ref",
    "text_list": "lines",
    "catalog": "text",
    "multi_select": "list",
    "multi_catalog": "list",
    "user": "user",
}
CF_KIND = {
    FieldType.TEXT: "text",
    FieldType.LONG_TEXT: "text",
    FieldType.LINK: "text",
    FieldType.NUMBER: "number",
    FieldType.DATE: "date",
    FieldType.CHECKBOX: "bool",
    FieldType.SELECT: "text",
    FieldType.MULTI_SELECT: "list",
}


@dataclass
class Col:
    header: str
    kind: str
    ref: str = ""  # nome del campo / chiave di collegamento


class EntityProfile:
    kind = "entity"

    def __init__(self, spec: EntitySpec):
        self.spec = spec
        self.key = f"entity:{spec.key}"
        self.resource = spec.key
        self.title_key = f"entities.{spec.key}"

    # --- colonne ---------------------------------------------------------------------
    def columns(self) -> list[Col]:
        s = self.spec
        out = [
            Col(KEY_HEADER, "text", "code"),
            Col("nome", "text", "name"),
            Col("descrizione", "text", "description"),
            Col("responsabili", "user_list", "responsible"),
        ]
        out += [
            Col(f"campo:{f.name}", MODEL_KIND[f.type], f.name)
            for f in s.fields
            if f.editable and f.type != "files"
        ]
        for d in CustomFieldDefinition.objects.filter(entity_type=s.key, is_active=True).order_by(
            "position", "name"
        ):
            if d.type in CF_KIND:
                out.append(Col(f"cf:{d.name}", CF_KIND[d.type], d.name))
        out += [Col(f"link:{link.key}", "code_list", link.key) for link in conns.links_for(s.key)]
        return out

    def headers(self) -> list[str]:
        return [c.header for c in self.columns()]

    # --- codici ----------------------------------------------------------------------
    def _number(self, spec: EntitySpec, code: str) -> int | None:
        code = code.strip()
        if code.startswith("#") and code[1:].isdigit():
            return int(code[1:])
        head, _, tail = code.partition("-")
        if spec.prefix and head.upper() == spec.prefix and tail.isdigit():
            return int(tail)
        return None

    def _link_ids(self, link_key: str, codes: list[str]) -> list[str]:
        link = next(link for link in conns.links_for(self.spec.key) if link.key == link_key)
        target = get_spec(link.target)
        ids = []
        for c in codes:
            n = self._number(target, c) if target else None
            obj = target.model.objects.filter(incremental_id=n).first() if n else None
            if obj is None:
                raise cols.CellError("unknown_link", value=c, link=link_key)
            ids.append(str(obj.pk))
        return ids

    def _ref_id(self, field, name: str):
        """Nome dell'entità riferita → id (per i campi ``ref``, che nei file si indicano per nome)."""
        target = get_spec(field.ref_entity)
        obj = target.model.objects.filter(name=name).first() if target else None
        if obj is None:
            raise cols.CellError("unknown_reference", value=name)
        return str(obj.pk)

    def _find_by_business_key(self, row: dict, present_headers: set):
        """Chiave di business dichiarata dall'entità (es. framework+codice): se il file la contiene, ha la precedenza."""
        spec = self.spec
        if not spec.business_key:
            return None
        lookup = {}
        for name in spec.business_key:
            header = "nome" if name == "name" else f"campo:{name}"
            if header not in present_headers or row.get(header) in (None, ""):
                return None
            f = spec.field(name)
            value = str(row[header]).strip() if name == "name" else row[header]
            if f is not None and f.type == "ref":
                try:
                    lookup[f"{name}_id"] = self._ref_id(f, str(value).strip())
                except cols.CellError as e:
                    raise ApiError(
                        "import_cell", 400, column=header, reason=e.code, **e.extra
                    ) from e
            else:
                lookup[name] = value
        return spec.model.objects.filter(**lookup).first()

    def find(self, key_value):
        n = self._number(self.spec, str(key_value))
        if n is None:
            raise ApiError("import_bad_code", 400, value=str(key_value))
        obj = self.spec.model.objects.filter(incremental_id=n).first()
        if obj is None:
            raise ApiError("import_code_not_found", 400, value=str(key_value))
        return obj

    # --- riga ------------------------------------------------------------------------
    def run_row(self, user, row: dict, present_headers: set, mode: str):
        spec = self.spec
        obj = self._find_by_business_key(row, present_headers)
        if obj is None and row.get(KEY_HEADER) not in (None, ""):
            obj = self.find(row[KEY_HEADER])
        if obj is not None and mode == "new_only":
            return "skipped", spec.code(obj.incremental_id)
        kw: dict = {}
        fields: dict = {}
        cf: dict = {}
        links: dict = {}
        for c in self.columns():
            if c.header not in present_headers or c.header == KEY_HEADER:
                continue
            try:
                v = cols.parse(c.kind, row.get(c.header))
            except cols.CellError as e:
                raise ApiError("import_cell", 400, column=c.header, reason=e.code, **e.extra) from e
            try:
                if c.ref == "name":
                    kw["name"] = v or ""
                elif c.ref == "description":
                    kw["description"] = v or ""
                elif c.ref == "responsible":
                    kw["responsible_users"] = cols.user_ids(v)
                elif c.header.startswith("campo:"):
                    f = spec.field(c.ref)
                    fields[c.ref] = self._ref_id(f, v) if (f.type == "ref" and v) else v
                elif c.header.startswith("cf:"):
                    cf[c.ref] = v
                else:
                    links[c.ref] = self._link_ids(c.ref, v)
            except cols.CellError as e:
                raise ApiError("import_cell", 400, column=c.header, reason=e.code, **e.extra) from e
        if fields:
            kw["fields"] = fields
        if cf:
            kw["custom_fields"] = cf
        if links:
            kw["connections"] = links
        if obj is None:
            if not kw.get("name"):
                raise ApiError("import_name_required", 400)
            created = services.create(
                spec,
                user,
                name=kw.pop("name"),
                description=kw.pop("description", ""),
                custom_fields=kw.get("custom_fields"),
                connections_payload=kw.get("connections"),
                responsible_users=kw.get("responsible_users"),
                fields=kw.get("fields"),
            )
            return "created", spec.code(created.incremental_id)
        before = obj.version
        updated = services.update(spec, obj, user, **kw)
        return ("updated" if updated.version != before else "unchanged"), spec.code(
            obj.incremental_id
        )

    # --- export ----------------------------------------------------------------------
    def export_rows(self, user) -> tuple[list[str], list[list]]:
        spec = self.spec
        columns = self.columns()
        qs = scoping.restrict(
            spec.model.objects.all().prefetch_related("responsible_users"), spec, user, "view"
        )
        objs = list(qs.order_by("incremental_id"))
        data = present(spec, objs)
        # id → codice dei target, in batch
        want: dict[str, set] = {}
        links = {link.key: link for link in conns.links_for(spec.key)}
        for d in data:
            for k, ids in d["connections"].items():
                want.setdefault(links[k].target, set()).update(ids)
        codes: dict[str, str] = {}
        for tkey, ids in want.items():
            t = get_spec(tkey)
            if t:
                for o in t.model.objects.filter(pk__in=ids):
                    codes[str(o.pk)] = t.code(o.incremental_id)
        ref_names: dict = {}
        for f in spec.fields:
            if f.type == "ref" and f.ref_entity and get_spec(f.ref_entity):
                t = get_spec(f.ref_entity)
                ref_names.update({(f.name, str(o.pk)): o.name for o in t.model.objects.all()})
        rows = []
        for d in data:
            row = []
            for c in columns:
                if c.ref == "code":
                    v = d["code"]
                elif c.ref == "name":
                    v = d["name"]
                elif c.ref == "description":
                    v = d["description"]
                elif c.ref == "responsible":
                    v = [u["email"] for u in d["responsible_users"]]
                elif c.header.startswith("campo:"):
                    v = d["fields"].get(c.ref)
                    if c.kind == "ref" and v:
                        v = ref_names.get((c.ref, v), v)
                elif c.header.startswith("cf:"):
                    v = d["custom_fields"].get(c.ref)
                else:
                    v = sorted(codes.get(i, i) for i in d["connections"].get(c.ref, []))
                row.append(cols.fmt(c.kind, v))
            rows.append(row)
        return [c.header for c in columns], rows


class CatalogProfile:
    kind = "catalog"

    def __init__(self, spec: CatalogSpec):
        self.spec = spec
        self.key = f"catalog:{spec.key}"
        self.resource = None  # solo amministratori
        self.title_key = f"catalogs.{spec.key}"

    def columns(self) -> list[Col]:
        out = [
            Col(KEY_HEADER, "text", "code"),
            Col("etichetta_it", "text", "label_it"),
            Col("etichetta_en", "text", "label_en"),
            Col("descrizione", "text", "description"),
            Col("ordine", "number", "order"),
            Col("attivo", "bool", "active"),
        ]
        for f in self.spec.fields:
            kind = {"int": "number", "number": "number", "bool": "bool"}.get(f.type, "text")
            out.append(Col(f"dato:{f.name}", kind, f.name))
        return out

    def headers(self):
        return [c.header for c in self.columns()]

    def run_row(self, user, row: dict, present_headers: set, mode: str):
        code = str(row.get(KEY_HEADER) or "").strip()
        if not code:
            raise ApiError("import_code_required", 400)
        obj = CatalogItem.objects.filter(catalog=self.spec.key, code=code).first()
        if obj is not None and mode == "new_only":
            return "skipped", code
        vals: dict = {}
        data: dict = {}
        for c in self.columns():
            if c.header not in present_headers or c.header == KEY_HEADER:
                continue
            try:
                v = cols.parse(c.kind, row.get(c.header))
            except cols.CellError as e:
                raise ApiError("import_cell", 400, column=c.header, reason=e.code) from e
            if c.header.startswith("dato:"):
                data[c.ref] = v
            else:
                vals[c.ref] = v
        labels = {}
        if "label_it" in vals or obj is None:
            labels["it"] = vals.get("label_it") or ""
        if "label_en" in vals or obj is None:
            labels["en"] = vals.get("label_en") or ""
        if obj is None:
            catalog_services.create_item(
                self.spec,
                user,
                code=code,
                labels=labels,
                description=vals.get("description") or "",
                order=vals.get("order"),
                data=data,
                is_active=True if vals.get("active") is None else vals["active"],
            )
            return "created", code
        kw: dict = {}
        if labels:
            kw["labels"] = {**obj.labels, **{k: v for k, v in labels.items() if v}}
        if "description" in vals:
            kw["description"] = vals["description"] or ""
        if vals.get("order") is not None:
            kw["order"] = vals["order"]
        if vals.get("active") is not None:
            kw["is_active"] = vals["active"]
        if data:
            kw["data"] = data
        before = obj.version
        updated = catalog_services.update_item(self.spec, obj, user, **kw)
        return ("updated" if updated.version != before else "unchanged"), code

    def export_rows(self, user):
        columns = self.columns()
        rows = []
        for o in CatalogItem.objects.filter(catalog=self.spec.key).order_by("order", "code"):
            row = []
            for c in columns:
                v = (
                    {
                        "code": o.code,
                        "label_it": o.labels.get("it", ""),
                        "label_en": o.labels.get("en", ""),
                        "description": o.description,
                        "order": o.order,
                        "active": o.is_active,
                    }.get(c.ref)
                    if not c.header.startswith("dato:")
                    else o.data.get(c.ref)
                )
                row.append(cols.fmt(c.kind, v))
            rows.append(row)
        return [c.header for c in columns], rows


class RiskLinkProfile:
    """Mappatura rischio ↔ requisito: colonne ``rischio, framework, requisito, tipo`` (diretto|supporto)."""

    kind = "links"
    key = "links:risk_requirements"
    resource = "requirement"
    title_key = "importexport.riskLinks"
    required_headers = ("rischio", "framework", "requisito", "tipo")

    def headers(self):
        return list(self.required_headers)

    def run_row(self, user, row: dict, present_headers: set, mode: str):
        from apps.compliance import services as comp
        from apps.compliance.models import Requirement, RiskRequirementLink
        from apps.risk.models import RiskScenario

        missing = [h for h in self.required_headers if not str(row.get(h) or "").strip()]
        if missing:
            raise ApiError("import_cell", 400, column=missing[0], reason="required")
        kind = {"diretto": "direct", "supporto": "support"}.get(str(row["tipo"]).strip().lower())
        if kind is None:
            raise ApiError("import_cell", 400, column="tipo", reason="invalid_link_type")
        sc = RiskScenario.objects.filter(code=str(row["rischio"]).strip()).first()
        rq = Requirement.objects.filter(
            framework__name=str(row["framework"]).strip(), name=str(row["requisito"]).strip()
        ).first()
        if sc is None:
            raise ApiError(
                "import_cell",
                400,
                column="rischio",
                reason="unknown_link",
                value=str(row["rischio"]),
            )
        if rq is None:
            raise ApiError(
                "import_cell",
                400,
                column="requisito",
                reason="unknown_link",
                value=str(row["requisito"]),
            )
        key = f"{sc.code} → {rq.framework.name} {rq.name}"
        link = RiskRequirementLink.objects.filter(scenario=sc, requirement=rq).first()
        if link is not None and mode == "new_only":
            return "skipped", key
        if link is not None and link.link_type == kind:
            return "unchanged", key
        RiskRequirementLink.objects.update_or_create(
            scenario=sc, requirement=rq, defaults={"link_type": kind}
        )
        comp.recompute_classification(rq)
        return ("updated" if link is not None else "created"), key

    def export_rows(self, user):
        from apps.compliance.models import RiskRequirementLink

        rows = [
            [
                lk.scenario.code,
                lk.requirement.framework.name,
                lk.requirement.name,
                "diretto" if lk.link_type == "direct" else "supporto",
            ]
            for lk in RiskRequirementLink.objects.select_related(
                "scenario", "requirement__framework"
            ).order_by("scenario__code", "requirement__framework__name", "requirement__name")
        ]
        return self.headers(), rows


def get_profile(key: str):
    if key == RiskLinkProfile.key:
        return RiskLinkProfile()
    kind, _, name = key.partition(":")
    if kind == "entity":
        spec = get_spec(name)
        return EntityProfile(spec) if spec else None
    if kind == "catalog":
        spec = get_catalog(name)
        return CatalogProfile(spec) if spec else None
    return None


def all_profiles(user) -> list:
    out = []
    for s in all_specs():
        if user.can(s.key, "import") or user.can(s.key, "export"):
            out.append(EntityProfile(s))
    if (
        get_spec("requirement")
        and get_spec("risk_scenario")
        and (user.can("requirement", "import") or user.can("requirement", "export"))
    ):
        out.append(RiskLinkProfile())
    if user.is_admin:
        out += [CatalogProfile(c) for c in all_catalogs()]
    return out


def can_import(user, profile) -> bool:
    return user.is_admin if profile.resource is None else user.can(profile.resource, "import")


def can_export(user, profile) -> bool:
    return user.is_admin if profile.resource is None else user.can(profile.resource, "export")
