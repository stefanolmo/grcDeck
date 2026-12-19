"""Definizione dei cataloghi di Amministrazione (specifica §3, valori iniziali §18.2).

Il codice di business legge i cataloghi dal database: qui ci sono solo lo *schema* e il *seed* iniziale
(creato se manca, mai sovrascritto: l'admin può modificare tutto).
"""

from __future__ import annotations

from apps.core.exceptions import ApiError

from .registry import CatalogField as F
from .registry import CatalogSpec, register_catalog

TONES = ("neutral", "info", "ok", "warn", "high", "critical")


def _row(code, it, en=None, order=None, desc="", **data):
    return {"code": code, "it": it, "en": en or it, "description": desc, "data": data}


def _unique(field_name):
    def check(others, cand):
        v = cand["data"].get(field_name)
        if cand["is_active"] and any(o.data.get(field_name) == v for o in others if o.is_active):
            raise ApiError("catalog_duplicate_value", 400, field=field_name)

    return check


def _bands(others, cand):
    lo, hi = cand["data"].get("min"), cand["data"].get("max")
    if lo is None or hi is None or lo > hi:
        raise ApiError("catalog_band_range", 400)
    if cand["is_active"]:
        for o in others:
            if o.is_active and not (hi < o.data["min"] or lo > o.data["max"]):
                raise ApiError("catalog_band_overlap", 400, other=o.code)


def _groups(others, cand):
    if not cand["is_active"]:
        return
    prio = cand["data"].get("rule_priority")
    for o in others:
        if o.is_active and o.data.get("rule_priority") == prio:
            raise ApiError("catalog_duplicate_value", 400, field="rule_priority")
    if cand["data"].get("rule_factor") is None and any(
        o.is_active and o.data.get("rule_factor") is None for o in others
    ):
        raise ApiError("catalog_single_residual", 400)


register_catalog(
    CatalogSpec(
        "probability_scale",
        (F("value", "int", required=True),),
        seed=(
            _row("RARO", "Raro", "Rare", value=2),
            _row("IMPROBABILE", "Improbabile", "Unlikely", value=4),
            _row("MODERATO", "Moderato", "Moderate", value=6),
            _row("POSSIBILE", "Possibile", "Possible", value=8),
            _row("PROBABILE", "Probabile", "Likely", value=10),
        ),
        validate=_unique("value"),
    )
)
register_catalog(
    CatalogSpec(
        "impact_scale",
        (F("value", "int", required=True),),
        seed=(
            _row("BASSO", "Basso", "Low", value=2),
            _row("MEDIO_BASSO", "Medio-basso", "Medium-low", value=4),
            _row("MEDIO", "Medio", "Medium", value=6),
            _row("MEDIO_ALTO", "Medio-alto", "Medium-high", value=8),
            _row("ALTO", "Alto", "High", value=10),
        ),
        validate=_unique("value"),
    )
)
register_catalog(
    CatalogSpec(
        "risk_bands",
        (
            F("min", "int", required=True),
            F("max", "int", required=True),
            F("tone", "enum", required=True, choices=TONES),
            F("action_priority", "catalog", ref="action_priorities"),
        ),
        seed=(
            _row("BASSO", "Basso", "Low", min=4, max=24, tone="ok", action_priority="BASSA"),
            _row("MEDIO", "Medio", "Medium", min=25, max=63, tone="warn", action_priority="MEDIA"),
            _row("ALTO", "Alto", "High", min=64, max=100, tone="critical", action_priority="ALTA"),
        ),
        validate=_bands,
    )
)
register_catalog(
    CatalogSpec(
        "acceptance_threshold",
        (F("score", "int", required=True),),
        single=True,
        seed=(
            _row(
                "threshold",
                "Soglia di accettabilità",
                "Acceptance threshold",
                desc="Un rischio con punteggio residuo attuale superiore alla soglia richiede trattamento.",
                score=24,
            ),
        ),
    )
)
register_catalog(
    CatalogSpec(
        "context_factors",
        seed=(
            _row(
                "esposizione_esterna",
                "Esposizione esterna",
                "External exposure",
                desc="sistema direttamente esposto verso l'esterno o caratterizzato da modalità di accesso remoto",
            ),
            _row(
                "terze_parti",
                "Terze parti",
                "Third parties",
                desc="sistema o servizio gestito da fornitori, in outsourcing, in cloud/SaaS o con accessi da parte di terze parti",
            ),
            _row(
                "privilegi",
                "Privilegi",
                "Privileges",
                desc="presenza di funzioni amministrative o di utenze/accessi privilegiati rilevanti",
            ),
            _row(
                "dati_rilevanti",
                "Dati rilevanti",
                "Relevant data",
                desc="trattamento di informazioni riservate, sensibili o comunque rilevanti",
            ),
        ),
    )
)
register_catalog(
    CatalogSpec(
        "homogeneous_groups",
        (
            F("rule_factor", "catalog", ref="context_factors"),
            F("rule_priority", "int", required=True),
        ),
        seed=(
            _row(
                "G1",
                "Sistemi esposti verso l'esterno",
                "Externally exposed systems",
                rule_factor="esposizione_esterna",
                rule_priority=1,
            ),
            _row(
                "G2",
                "Sistemi esternalizzati o con dipendenza rilevante da terze parti",
                "Outsourced systems or with significant third-party dependency",
                rule_factor="terze_parti",
                rule_priority=2,
            ),
            _row(
                "G3",
                "Sistemi interni critici o privilegiati",
                "Critical or privileged internal systems",
                rule_factor="privilegi",
                rule_priority=3,
            ),
            _row(
                "G4",
                "Sistemi interni ordinari e di supporto",
                "Ordinary and supporting internal systems",
                rule_factor=None,
                rule_priority=4,
            ),
        ),
        validate=_groups,
    )
)
register_catalog(
    CatalogSpec(
        "regulatory_qualifications",
        (F("framework", "text"),),
        seed=(
            _row("SIGNIFICATIVO", "Sistema significativo", "Significant system", framework="NIS"),
            _row("BENE_ICT", "Bene ICT", "ICT asset", framework="PSNC"),
        ),
    )
)
register_catalog(
    CatalogSpec(
        "system_types",
        seed=(
            _row("SOFTWARE", "Software/applicativo", "Software/application"),
            _row("INFRASTRUTTURA", "Infrastruttura/hardware", "Infrastructure/hardware"),
            _row("RETE", "Rete", "Network"),
            _row("DATI", "Dati/archivio", "Data/archive"),
            _row("CLOUD", "Servizio cloud/SaaS", "Cloud/SaaS service"),
        ),
    )
)
register_catalog(
    CatalogSpec(
        "operation_types",
        seed=(
            _row("CONSULTAZIONE", "Solo consultazione", "Read only"),
            _row("MODIFICA", "Modifica dati", "Data modification"),
            _row("AMMINISTRAZIONE", "Operazioni amministrative", "Administrative operations"),
        ),
    )
)
register_catalog(
    CatalogSpec(
        "treatment_options",
        (
            F("measures", "enum", required=True, choices=("required", "optional", "none")),
            F("rationale_required", "bool"),
            F("expected_equals_current", "bool"),
        ),
        seed=(
            _row(
                "evitare",
                "Evitare",
                "Avoid",
                measures="optional",
                rationale_required=True,
                expected_equals_current=False,
            ),
            _row(
                "mitigare",
                "Mitigare",
                "Mitigate",
                measures="required",
                rationale_required=False,
                expected_equals_current=False,
            ),
            _row(
                "trasferire",
                "Trasferire",
                "Transfer",
                measures="required",
                rationale_required=False,
                expected_equals_current=False,
            ),
            _row(
                "accettare",
                "Accettare",
                "Accept",
                measures="none",
                rationale_required=True,
                expected_equals_current=True,
            ),
        ),
    )
)
register_catalog(
    CatalogSpec(
        "requirement_status_weights",
        (F("weight", "number"),),  # vuoto = escluso dal calcolo
        seed=(
            _row("attuato", "Attuato", "Implemented", weight=1),
            _row(
                "parzialmente_attuato", "Parzialmente attuato", "Partially implemented", weight=0.5
            ),
            _row("non_attuato", "Non attuato", "Not implemented", weight=0),
            _row("non_applicabile", "Non applicabile", "Not applicable", weight=None),
        ),
    )
)
register_catalog(
    CatalogSpec(
        "document_types",
        (
            F("approver", "enum", required=True, choices=("organi", "responsabile_funzione")),
            F("review_months", "int", required=True),
            F("prefix", "text", required=True),
        ),
        seed=(
            _row("POL", "Politica", "Policy", approver="organi", review_months=12, prefix="POL"),
            _row(
                "PRO",
                "Procedura",
                "Procedure",
                approver="responsabile_funzione",
                review_months=12,
                prefix="PRO",
            ),
            _row(
                "IST",
                "Istruzione / standard tecnico",
                "Instruction / technical standard",
                approver="responsabile_funzione",
                review_months=12,
                prefix="IST",
            ),
            _row("PIA", "Piano", "Plan", approver="organi", review_months=12, prefix="PIA"),
        ),
    )
)
register_catalog(
    CatalogSpec(
        "questionnaire_usages",
        seed=(
            _row("fornitura_interno", "Fornitura – compilazione interna", "Supply – internal"),
            _row("fornitore_esterno", "Fornitore – compilazione esterna", "Supplier – external"),
            _row("dpia", "DPIA", "DPIA"),
            _row("audit", "Checklist di audit", "Audit checklist"),
            _row("bia", "BIA", "BIA"),
            _row("generico", "Generico", "Generic"),
        ),
    )
)
_AREAS = {
    "a": "gestione del rischio",
    "b": "ruoli e responsabilità",
    "c": "affidabilità delle risorse umane",
    "d": "conformità e audit di sicurezza",
    "e": "gestione dei rischi per la sicurezza informatica della catena di approvvigionamento",
    "f": "gestione degli asset",
    "g": "gestione delle vulnerabilità",
    "h": "continuità operativa, ripristino in caso di disastro e gestione delle crisi informatiche",
    "i": "gestione dell'autenticazione, delle identità digitali e del controllo accessi",
    "j": "sicurezza fisica",
    "k": "formazione del personale e consapevolezza",
    "l": "sicurezza dei dati",
    "m": "sviluppo, configurazione, manutenzione e dismissione dei sistemi informativi e di rete",
    "n": "protezione delle reti e delle comunicazioni",
    "o": "monitoraggio degli eventi di sicurezza",
    "p": "risposta agli incidenti e ripristino",
}
register_catalog(
    CatalogSpec(
        "policy_areas",
        seed=tuple(_row(k, v, v) for k, v in _AREAS.items()),  # EN: da tradurre dall'admin
    )
)
register_catalog(
    CatalogSpec(
        "action_types",
        seed=(
            _row("misura_trattamento", "Misura di trattamento", "Treatment measure"),
            _row("rimedio_audit", "Rimedio da audit", "Audit remediation"),
            _row("azione_incidente", "Azione da incidente", "Incident action"),
            _row(
                "azione_fornitore", "Azione da assessment fornitore", "Supplier assessment action"
            ),
            _row("adempimento_normativo", "Adempimento normativo", "Regulatory obligation"),
            _row("revisione_documento", "Revisione documento", "Document review"),
            _row("generica", "Generica", "Generic"),
        ),
    )
)
register_catalog(
    CatalogSpec(
        "assessment_types",
        (
            F("recipient", "enum", required=True, choices=("interno", "fornitore")),
            F("template", "text"),  # codice del template di questionario (blocco 3.6)
        ),
        seed=(
            _row(
                "FABBISOGNO",
                "Identificazione del fabbisogno",
                "Needs identification",
                recipient="interno",
            ),
            _row(
                "CLASSIFICAZIONE",
                "Classificazione della fornitura",
                "Supply classification",
                recipient="interno",
            ),
            _row("ANALISI_RISCHI", "Analisi dei rischi", "Risk analysis", recipient="interno"),
            _row(
                "QUESTIONARIO_FORNITORE",
                "Questionario di sicurezza del fornitore",
                "Supplier security questionnaire",
                recipient="fornitore",
            ),
        ),
    )
)

# Scala di criticità BIA: PROVVISORIA (la metodologia BIA non è ancora definita, specifica §12/§20.1).
# Per ora usa le stesse cinque etichette della scala di impatto, così la mappatura BIA→impatto è l'identità.
register_catalog(
    CatalogSpec(
        "bia_scale",
        seed=(
            _row(
                "BASSO",
                "Basso",
                "Low",
                desc="Scala provvisoria: sostituire con quella della metodologia BIA.",
            ),
            _row("MEDIO_BASSO", "Medio-basso", "Medium-low"),
            _row("MEDIO", "Medio", "Medium"),
            _row("MEDIO_ALTO", "Medio-alto", "Medium-high"),
            _row("ALTO", "Alto", "High"),
        ),
    )
)
# Categorizzazione NIS di attività/servizi: nessun valore finché non è definita la metodologia (§12).
register_catalog(CatalogSpec("nis_categorization", seed=()))

register_catalog(
    CatalogSpec(
        "action_priorities",
        (F("tone", "enum", choices=TONES),),
        seed=(
            _row("ALTA", "Alta", "High", tone="critical"),
            _row("MEDIA", "Media", "Medium", tone="warn"),
            _row("BASSA", "Bassa", "Low", tone="info"),
        ),
    )
)

# Mappatura criticità BIA → livello di impatto proposto. Valori iniziali: identità per codice (la scala BIA provvisoria
# usa le stesse etichette dell'impatto); da rivedere quando sarà definita la metodologia BIA.
register_catalog(
    CatalogSpec(
        "bia_impact_map",
        (F("impact", "catalog", required=True, ref="impact_scale"),),
        seed=(
            _row("BASSO", "Basso", "Low", impact="BASSO"),
            _row("MEDIO_BASSO", "Medio-basso", "Medium-low", impact="MEDIO_BASSO"),
            _row("MEDIO", "Medio", "Medium", impact="MEDIO"),
            _row("MEDIO_ALTO", "Medio-alto", "Medium-high", impact="MEDIO_ALTO"),
            _row("ALTO", "Alto", "High", impact="ALTO"),
        ),
    )
)
