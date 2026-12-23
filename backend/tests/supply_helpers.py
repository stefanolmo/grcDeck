"""Utilità comuni ai test di terze parti e portale."""

from rest_framework.test import APIClient

from apps.questionnaires import seed as qseed
from tests.conftest import make_user

Q = "/api/questionnaires/"
S = "/api/suppliers/"

# Dettagli delle qualificazioni (criteri soddisfatti + motivazione): richiesti per assegnarle a un sistema (§12.6bis)
QUAL_DETAILS = {
    "BENE_ICT": {"criteria": ["BENE_ICT_A", "BENE_ICT_B"], "rationale": "test"},
    "SIGNIFICATIVO": {"criteria": ["SIGNIFICATIVO_A", "SIGNIFICATIVO_B"], "rationale": "test"},
}


def T(s):
    return {"it": s, "en": s}


def choice(code, text, options, required=True):
    return {
        "code": code,
        "type": "single_choice",
        "required": required,
        "text": T(text),
        "options": [{"code": c, "label": T(c), "score": s} for c, s in options],
    }


def struct(questions, bands, target=None):
    out = {
        "sections": [{"code": "s1", "title": T("Sezione"), "questions": questions}],
        "outcome": {"bands": bands},
    }
    if target:
        out["outcome"]["target"] = {"entity": "contract", "field": target}
    return out


LEVELS = [
    {"min": 0, "max": 1, "code": "BASSA", "label": T("Bassa")},
    {"min": 2, "max": 4, "code": "MEDIA", "label": T("Media")},
    {"min": 5, "max": 8, "code": "ALTA", "label": T("Alta")},
    {"min": 9, "max": 100, "code": "CRITICA", "label": T("Critica")},
]
STRUCTS = {
    "FABBISOGNO": struct(
        [choice("q1", "Serve?", [("si", 1), ("no", 0)])],
        [{"min": 0, "max": 10, "code": "OK", "label": T("Ok")}],
    ),
    "CLASSIFICAZIONE": struct(
        [choice("q1", "Impatto", [("crit", 10), ("alta", 6), ("media", 3), ("bassa", 1)])],
        LEVELS,
        "supply_classification",
    ),
    "ANALISI_RISCHI": struct(
        [choice("q1", "Rischio", [("alto", 6), ("medio", 3), ("basso", 1)])],
        LEVELS,
        "supply_risk_level",
    ),
    "QUEST_FORNITORE": struct(
        [
            {
                "code": "q1",
                "type": "short_text",
                "required": True,
                "text": T("Referente sicurezza"),
            },
            {"code": "q2", "type": "attachment", "text": T("Evidenze"), "max_files": 2},
        ],
        [{"min": 0, "max": 100, "code": "OK", "label": T("Ok")}],
    ),
}


def client(user):
    c = APIClient()
    c.force_authenticate(user)
    return c


def publish_templates(adm, codes=tuple(STRUCTS)):
    """Carica i template iniziali e li pubblica con le strutture di prova."""
    qseed.load_all()
    for code in codes:
        t = adm.get(f"{Q}templates/", {"search": code}).data["results"][0]
        v = adm.get(f"{Q}versions/", {"f.template": t["id"]}).data["results"][0]
        r = adm.patch(
            f"{Q}versions/{v['id']}/", {"fields": {"structure": STRUCTS[code]}}, format="json"
        )
        assert r.status_code == 200, r.data
        r = adm.post(f"{Q}versions/{v['id']}/transition/", {"to": "published"}, format="json")
        assert r.status_code == 200, r.data


def mk_contract(
    adm, name="Fornitura cloud", referent=None, contacts=None, custom_fields=None, **fields
):
    body = {
        "name": name,
        "fields": {"supply_status": "in_valutazione", **fields},
        "custom_fields": custom_fields or {},
    }
    if referent is not None:
        body["fields"]["technical_referent"] = str(referent.pk)
    if contacts is not None:
        body["fields"]["supplier_contacts"] = contacts
    r = adm.post("/api/inventory/contracts/", body, format="json")
    assert r.status_code == 201, r.data
    return r.data


CONTACT = {
    "name": "Mario Rossi",
    "role": "Security",
    "email": "mario@fornitore.example",
    "phone": "",
    "language": "it",
}


def referent(email="ref@example.com"):
    return make_user(email, "tech_referent")


def instances(adm, contract_id=None, **flt):
    params = {"page_size": 100, **flt}
    if contract_id:
        params["f.contract"] = contract_id
    return adm.get(f"{S}assessments/".replace("suppliers", "suppliers"), params).data["results"]
