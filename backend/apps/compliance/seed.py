"""Dati iniziali del blocco Controlli/Rischi (specifica §18): framework, requisiti, scenari e mappatura.

I CSV sono in ``apps/compliance/data`` (copia di ``docs/spec/seed``). Idempotente: crea ciò che manca;
con ``update=True`` riallinea anche le voci esistenti ai valori del file. Scrive tramite i ``services`` (storico incluso).
"""

from __future__ import annotations

import csv
from pathlib import Path

from apps.entities import services
from apps.entities.registry import get_spec

DATA = Path(__file__).parent / "data"
CLASS_MAP = {
    "Diretto": "direct",
    "Supporto": "support",
    "Diretto + Supporto": "direct_support",
    "Trasversale": "transversal",
    "Regola normativa / adempimento": "rule",
}
LINK_MAP = {"diretto": "direct", "supporto": "support"}
# Scenari per cui il pannello di valutazione mostra privilegi e tipi di operazione dei sistemi (specifica §5.6: R16, R39)
OPERATION_CONTEXT = {"R16", "R39"}
FRAMEWORKS = {
    "NIS": dict(
        source="Misure di sicurezza ACN (NIS 2)",
        default_scope="organization",
        default_scope_qualifications=[],
    ),
    "PSNC": dict(
        source="Perimetro di Sicurezza Nazionale Cibernetica",
        default_scope="qualified_systems",
        default_scope_qualifications=["BENE_ICT"],
    ),
}


def _rows(name: str) -> list[dict]:
    with open(DATA / name, encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


def _upsert(
    spec, lookup: dict, name: str, fields: dict, update: bool, internal=None, description=None
):
    """Crea (o con ``update`` riallinea) l'entità identificata da ``lookup`` sulle colonne del modello."""
    obj = spec.model.objects.filter(**lookup).first()
    if obj is None:
        return services.create(
            spec,
            None,
            name=name,
            description=description or "",
            fields=fields,
            internal_fields=internal,
        ), "created"
    if not update:
        return obj, "kept"
    updated = services.update(
        spec,
        obj,
        None,
        name=name,
        fields=fields,
        **({"description": description} if description is not None else {}),
    )
    return updated, "updated"


def load_mitigation_levels(rq_spec, nis, update: bool = False) -> int:
    """Livello di mitigazione L1–L4 dei requisiti NIS delle misure rafforzate (§12.6bis, file ``livelli_mitigazione_nis.csv``).

    Sono gli stessi requisiti NIS già caricati: si imposta solo il livello, e solo se manca (un valore messo da un utente
    non si tocca; con ``update`` si riallinea al file). «procedura» = il requisito richiede una procedura documentata (`requires_procedure`); «ambito_politiche» non è ancora usato."""
    from apps.catalogs import queries

    valid = set(queries.codes("mitigation_levels"))
    n = 0
    for r in _rows("livelli_mitigazione_nis.csv"):
        if r["livello"] not in valid:
            continue
        obj = rq_spec.model.objects.filter(framework=nis, name=r["codice_requisito"]).first()
        if obj is None:
            continue
        # il file si applica una volta per requisito (primo caricamento, quando il livello manca): da lì in poi un valore
        # modificato a mano resta com'è; con ``update`` si riallinea al file
        first = not obj.mitigation_level
        want = {}
        if (first or update) and obj.mitigation_level != r["livello"]:
            want["mitigation_level"] = r["livello"]
        proc = r.get("procedura") == "si"  # «Proc.» = procedura documentata richiesta
        if (first or update) and obj.requires_procedure != proc:
            want["requires_procedure"] = proc
        if want:
            services.update(rq_spec, obj, None, fields=want)
            n += 1
    return n


def load_all(update: bool = False) -> dict:
    out = {"frameworks": 0, "requirements": 0, "scenarios": 0, "links": 0, "levels": 0}
    fw_spec, rq_spec, sc_spec = (
        get_spec("framework"),
        get_spec("requirement"),
        get_spec("risk_scenario"),
    )
    if not (fw_spec and rq_spec and sc_spec):
        return out
    from .models import RiskRequirementLink
    from .services import recompute_classification

    fws = {}
    for name, f in FRAMEWORKS.items():
        obj, res = _upsert(fw_spec, {"name": name}, name, {**f, "active": True}, update)
        fws[name] = obj
        out["frameworks"] += res == "created"

    reqs = {}
    for r in _rows("requisiti_nis_psnc.csv"):
        fw = fws[r["framework"]]
        obj, res = _upsert(
            rq_spec,
            {"framework": fw, "name": r["codice"]},
            r["codice"],
            {"framework": str(fw.pk), "classification": CLASS_MAP[r["classificazione"]]},
            update,
            description=r["testo"],
        )
        reqs[(r["framework"], r["codice"])] = obj
        out["requirements"] += res == "created"

    out["levels"] = load_mitigation_levels(rq_spec, fws["NIS"], update)

    scs = {}
    for r in _rows("catalogo_rischi.csv"):
        factors = [x for x in r["fattori_applicabilita_proposti"].split(";") if x]
        fields = {
            "code": r["codice"],
            "scope": "system" if r["ambito"] == "sistema" else "transversal",
            "threats": [x for x in r["minacce"].split("\n") if x.strip()],
            "vulnerabilities": [x for x in r["vulnerabilita"].split("\n") if x.strip()],
            "cia_dimensions": [x for x in r["dimensioni_rid"].split(";") if x],
            "applicability_factors": factors,
            "active": True,
        }
        obj, res = _upsert(
            sc_spec,
            {"code": r["codice"]},
            r["titolo"],
            fields,
            update,
            internal={"factors_to_verify": bool(factors)},
        )
        scs[r["codice"]] = obj
        out["scenarios"] += res == "created"

    existing = set(RiskRequirementLink.objects.values_list("scenario_id", "requirement_id"))
    new = []
    for r in _rows("mappatura_rischi_requisiti.csv"):
        sc, rq = scs[r["rischio"]], reqs[(r["framework"], r["requisito"])]
        if (sc.pk, rq.pk) not in existing:
            new.append(
                RiskRequirementLink(scenario=sc, requirement=rq, link_type=LINK_MAP[r["tipo"]])
            )
    RiskRequirementLink.objects.bulk_create(new, ignore_conflicts=True)
    out["links"] = len(new)
    if new:
        for rq in {link.requirement for link in new}:
            recompute_classification(rq)
    return out
