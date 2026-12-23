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
        (
            F("framework", "text"),
            # regola con cui i criteri (catalogo «regulatory_qualification_criteria») attribuiscono la qualificazione (§12.6bis, §20.1ter)
            F("rule", "enum", choices=("all", "any")),
            # la qualificazione richiede il riferimento al Modello dei Beni ICT (procedura DIRC 11)
            F("asset_model", "bool"),
        ),
        seed=(
            _row(
                "SIGNIFICATIVO",
                "Sistema significativo",
                "Significant system",
                framework="NIS",
                rule="all",
                asset_model=False,
            ),
            _row(
                "BENE_ICT",
                "Bene ICT",
                "ICT asset",
                framework="PSNC",
                rule="all",
                asset_model=True,
            ),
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
            # il tipo conta come «procedura documentata» per i requisiti che la richiedono (§ misure rafforzate)
            F("is_procedure", "bool"),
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
                is_procedure=True,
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
            _row("rimedio_test", "Rimedio da test di continuità", "Continuity test remediation"),
            _row("generica", "Generica", "Generic"),
        ),
    )
)


def _regimes(others, cand):
    d = cand["data"]
    if d.get("base") == "previous" and not (d.get("previous_step") or "").strip():
        raise ApiError("catalog_rule_param", 400, field="previous_step")
    for k in ("offset_hours", "offset_months", "remind_before_hours"):
        if d.get(k) is not None and d[k] < 0:
            raise ApiError("catalog_rule_param", 400, field=k)
    if d.get("psnc_table") not in (None, "", "1", "2"):
        raise ApiError("catalog_rule_param", 400, field="psnc_table")


register_catalog(
    CatalogSpec(
        "notification_regimes",
        (
            F("regime", "enum", required=True, choices=("nis", "psnc", "gdpr")),
            F("base", "enum", required=True, choices=("awareness", "previous")),
            F("previous_step", "text"),
            F("offset_hours", "int"),
            F("offset_months", "int"),
            F("psnc_table", "text"),
            F("remind_half", "bool"),
            F("remind_before_hours", "int"),
        ),
        validate=_regimes,
        # Valori iniziali di §10.4: DA VERIFICARE con l'Ufficio legale (si aggiornano da Amministrazione).
        seed=(
            _row(
                "NIS_PRE",
                "NIS – Pre-notifica al CSIRT Italia",
                "NIS – Early warning to CSIRT Italia",
                regime="nis",
                base="awareness",
                offset_hours=24,
                remind_half=True,
                remind_before_hours=1,
            ),
            _row(
                "NIS_NOTIF",
                "NIS – Notifica",
                "NIS – Notification",
                regime="nis",
                base="awareness",
                offset_hours=72,
                remind_half=True,
                remind_before_hours=1,
            ),
            _row(
                "NIS_INTERIM",
                "NIS – Relazione intermedia (su richiesta del CSIRT)",
                "NIS – Intermediate report (on CSIRT request)",
                regime="nis",
                base="awareness",
                remind_half=False,
                remind_before_hours=0,
            ),
            _row(
                "NIS_FINAL",
                "NIS – Relazione finale (1 mese dall'invio della notifica)",
                "NIS – Final report (1 month after the notification)",
                regime="nis",
                base="previous",
                previous_step="NIS_NOTIF",
                offset_months=1,
                remind_half=True,
                remind_before_hours=24,
            ),
            _row(
                "PSNC_T1",
                "PSNC – Notifica (incidenti Tabella 1)",
                "PSNC – Notification (Table 1 incidents)",
                regime="psnc",
                base="awareness",
                offset_hours=6,
                psnc_table="1",
                remind_half=True,
                remind_before_hours=1,
            ),
            _row(
                "PSNC_T2",
                "PSNC – Notifica (incidenti Tabella 2)",
                "PSNC – Notification (Table 2 incidents)",
                regime="psnc",
                base="awareness",
                offset_hours=1,
                psnc_table="2",
                remind_half=True,
                remind_before_hours=0,
            ),
            _row(
                "GDPR_NOTIF",
                "GDPR – Notifica al Garante (art. 33)",
                "GDPR – Notification to the supervisory authority (art. 33)",
                regime="gdpr",
                base="awareness",
                offset_hours=72,
                remind_half=True,
                remind_before_hours=1,
            ),
        ),
    )
)
register_catalog(
    CatalogSpec(
        "incident_categories",
        (F("glpi_category", "text"), F("suggested_regimes", "text")),
        seed=(
            _row("MALWARE", "Malware", "Malware"),
            _row("ACCESSO_NON_AUTORIZZATO", "Accesso non autorizzato", "Unauthorized access"),
            _row("PERDITA_DATI", "Perdita o furto di dati", "Data loss or theft"),
            _row("INDISPONIBILITA", "Indisponibilità del servizio", "Service unavailability"),
            _row("PHISHING", "Phishing / ingegneria sociale", "Phishing / social engineering"),
            _row("FORNITORE", "Incidente presso un fornitore", "Supplier incident"),
            _row("ALTRO", "Altro", "Other"),
        ),
    )
)
# --- Privacy (§13): valori iniziali = enumerazioni dello stesso GDPR (art. 6 e 9); da validare con il consulente legale. ---
register_catalog(
    CatalogSpec(
        "legal_bases",
        seed=(
            _row("ART6_A", "Consenso (art. 6.1.a)", "Consent (art. 6(1)(a))"),
            _row(
                "ART6_B",
                "Esecuzione di un contratto o misure precontrattuali (art. 6.1.b)",
                "Contract or pre-contractual steps (art. 6(1)(b))",
            ),
            _row("ART6_C", "Obbligo legale (art. 6.1.c)", "Legal obligation (art. 6(1)(c))"),
            _row("ART6_D", "Interessi vitali (art. 6.1.d)", "Vital interests (art. 6(1)(d))"),
            _row(
                "ART6_E",
                "Interesse pubblico o pubblici poteri (art. 6.1.e)",
                "Public interest or official authority (art. 6(1)(e))",
            ),
            _row(
                "ART6_F", "Legittimo interesse (art. 6.1.f)", "Legitimate interests (art. 6(1)(f))"
            ),
        ),
    )
)
register_catalog(
    CatalogSpec(
        "art9_conditions",
        seed=(
            _row("ART9_A", "Consenso esplicito (art. 9.2.a)", "Explicit consent (art. 9(2)(a))"),
            _row(
                "ART9_B",
                "Diritto del lavoro e della sicurezza sociale (art. 9.2.b)",
                "Employment and social security law (art. 9(2)(b))",
            ),
            _row("ART9_C", "Interessi vitali (art. 9.2.c)", "Vital interests (art. 9(2)(c))"),
            _row(
                "ART9_D",
                "Organizzazioni senza scopo di lucro (art. 9.2.d)",
                "Not-for-profit bodies (art. 9(2)(d))",
            ),
            _row(
                "ART9_E",
                "Dati resi pubblici dall'interessato (art. 9.2.e)",
                "Data made public by the data subject (art. 9(2)(e))",
            ),
            _row(
                "ART9_F", "Diritti in sede giudiziaria (art. 9.2.f)", "Legal claims (art. 9(2)(f))"
            ),
            _row(
                "ART9_G",
                "Interesse pubblico rilevante (art. 9.2.g)",
                "Substantial public interest (art. 9(2)(g))",
            ),
            _row(
                "ART9_H",
                "Medicina preventiva o del lavoro, diagnosi, cure (art. 9.2.h)",
                "Preventive or occupational medicine, care (art. 9(2)(h))",
            ),
            _row("ART9_I", "Sanità pubblica (art. 9.2.i)", "Public health (art. 9(2)(i))"),
            _row(
                "ART9_J",
                "Archiviazione, ricerca, statistica (art. 9.2.j)",
                "Archiving, research, statistics (art. 9(2)(j))",
            ),
        ),
    )
)
register_catalog(
    CatalogSpec(
        "data_subject_categories",
        seed=(
            _row("DIPENDENTI", "Dipendenti", "Employees"),
            _row("CANDIDATI", "Candidati", "Candidates"),
            _row("CLIENTI", "Clienti", "Customers"),
            _row("FORNITORI", "Fornitori e collaboratori", "Suppliers and contractors"),
            _row("UTENTI", "Utenti dei servizi", "Service users"),
            _row("MINORI", "Minori", "Minors"),
            _row("VISITATORI", "Visitatori", "Visitors"),
            _row("ALTRO", "Altro", "Other"),
        ),
    )
)
register_catalog(
    CatalogSpec(
        "dpia_levels",
        (F("value", "int", required=True),),
        seed=(
            _row("TRASCURABILE", "Trascurabile", "Negligible", value=1),
            _row("LIMITATA", "Limitata", "Limited", value=2),
            _row("SIGNIFICATIVA", "Significativa", "Significant", value=3),
            _row("MASSIMA", "Massima", "Maximum", value=4),
        ),
    )
)
register_catalog(
    CatalogSpec(
        "dpia_bands",
        (
            F("min", "int", required=True),
            F("max", "int", required=True),
            F("tone", "enum", choices=TONES),
        ),
        validate=_bands,
        seed=(
            _row("BASSO", "Basso", "Low", min=1, max=3, tone="ok"),
            _row("MEDIO", "Medio", "Medium", min=4, max=6, tone="warn"),
            _row("ALTO", "Alto", "High", min=8, max=9, tone="high"),
            _row("MOLTO_ALTO", "Molto alto", "Very high", min=12, max=16, tone="critical"),
        ),
    )
)

_LEVELS = (
    ("CRITICA", "Critica", "Critical"),
    ("ALTA", "Alta", "High"),
    ("MEDIA", "Media", "Medium"),
    ("BASSA", "Bassa", "Low"),
)
_TONES_BY_LEVEL = {"CRITICA": "critical", "ALTA": "high", "MEDIA": "warn", "BASSA": "ok"}
for _key in ("supply_classification", "supply_risk_level"):
    register_catalog(
        CatalogSpec(
            _key,
            (F("tone", "enum", choices=TONES),),
            seed=tuple(_row(c, it, en, tone=_TONES_BY_LEVEL[c]) for c, it, en in _LEVELS),
        )
    )

_TRIGGERS = (
    "on_contract_created",
    "days_before_contract_end",
    "periodic",
    "after_assessment",
    "manual",
)


def _rules(others, cand):
    d = cand["data"]
    t = d.get("trigger")
    if t == "days_before_contract_end" and not (d.get("days") or 0) > 0:
        raise ApiError("catalog_rule_param", 400, field="days")
    if t == "periodic" and not (d.get("months") or 0) > 0:
        raise ApiError("catalog_rule_param", 400, field="months")
    if t == "after_assessment" and not d.get("after_type"):
        raise ApiError("catalog_rule_param", 400, field="after_type")
    if d.get("recipient") == "role" and not (d.get("recipient_role") or "").strip():
        raise ApiError("catalog_rule_param", 400, field="recipient_role")
    if d.get("escalation_after_days") and not (d.get("escalation_role") or "").strip():
        raise ApiError("catalog_rule_param", 400, field="escalation_role")


register_catalog(
    CatalogSpec(
        "assessment_rules",
        (
            F("assessment_type", "catalog", required=True, ref="assessment_types"),
            F("trigger", "enum", required=True, choices=_TRIGGERS),
            F("days", "int"),
            F("months", "int"),
            F("classification", "catalog", ref="supply_classification"),
            F("after_type", "catalog", ref="assessment_types"),
            F("only_outcomes", "text"),
            F(
                "recipient",
                "enum",
                required=True,
                choices=("technical_referent", "supplier_contact", "role"),
            ),
            F("recipient_role", "text"),
            F("deadline_days", "int", required=True),
            F("reminder_every_days", "int"),
            F("escalation_after_days", "int"),
            F("escalation_role", "text"),
        ),
        validate=_rules,
        seed=(
            _row(
                "R_FABBISOGNO",
                "Fabbisogno alla creazione del contratto",
                "Needs on contract creation",
                assessment_type="FABBISOGNO",
                trigger="on_contract_created",
                recipient="technical_referent",
                deadline_days=30,
                reminder_every_days=7,
                escalation_after_days=45,
                escalation_role="ciso",
            ),
            _row(
                "R_CLASSIFICAZIONE",
                "Classificazione dopo il fabbisogno",
                "Classification after needs",
                assessment_type="CLASSIFICAZIONE",
                trigger="after_assessment",
                after_type="FABBISOGNO",
                recipient="technical_referent",
                deadline_days=30,
                reminder_every_days=7,
                escalation_after_days=45,
                escalation_role="ciso",
            ),
            _row(
                "R_ANALISI",
                "Analisi dei rischi dopo la classificazione",
                "Risk analysis after classification",
                assessment_type="ANALISI_RISCHI",
                trigger="after_assessment",
                after_type="CLASSIFICAZIONE",
                recipient="technical_referent",
                deadline_days=30,
                reminder_every_days=7,
                escalation_after_days=45,
                escalation_role="ciso",
            ),
            _row(
                "R_QUEST_FORNITORE",
                "Questionario al fornitore (classificazione alta o critica)",
                "Supplier questionnaire (high or critical)",
                assessment_type="QUESTIONARIO_FORNITORE",
                trigger="after_assessment",
                after_type="CLASSIFICAZIONE",
                only_outcomes="ALTA,CRITICA",
                recipient="supplier_contact",
                deadline_days=30,
                reminder_every_days=7,
                escalation_after_days=21,
                escalation_role="ciso",
            ),
            _row(
                "R_RIESAME_CRITICA",
                "Riesame periodico – critica",
                "Periodic review – critical",
                assessment_type="CLASSIFICAZIONE",
                trigger="periodic",
                months=12,
                classification="CRITICA",
                recipient="technical_referent",
                deadline_days=30,
                reminder_every_days=7,
                escalation_after_days=45,
                escalation_role="ciso",
            ),
            _row(
                "R_RIESAME_ALTA",
                "Riesame periodico – alta",
                "Periodic review – high",
                assessment_type="CLASSIFICAZIONE",
                trigger="periodic",
                months=24,
                classification="ALTA",
                recipient="technical_referent",
                deadline_days=30,
                reminder_every_days=7,
                escalation_after_days=45,
                escalation_role="ciso",
            ),
            _row(
                "R_RIESAME_MEDIA",
                "Riesame periodico – media",
                "Periodic review – medium",
                assessment_type="CLASSIFICAZIONE",
                trigger="periodic",
                months=36,
                classification="MEDIA",
                recipient="technical_referent",
                deadline_days=30,
                reminder_every_days=7,
                escalation_after_days=45,
                escalation_role="ciso",
            ),
            _row(
                "R_RIESAME_BASSA",
                "Riesame periodico – bassa",
                "Periodic review – low",
                assessment_type="CLASSIFICAZIONE",
                trigger="periodic",
                months=36,
                classification="BASSA",
                recipient="technical_referent",
                deadline_days=30,
                reminder_every_days=7,
                escalation_after_days=45,
                escalation_role="ciso",
            ),
            _row(
                "R_SCADENZA",
                "Riesame prima della scadenza del contratto",
                "Review before contract end",
                assessment_type="CLASSIFICAZIONE",
                trigger="days_before_contract_end",
                days=90,
                recipient="technical_referent",
                deadline_days=30,
                reminder_every_days=7,
                escalation_after_days=45,
                escalation_role="ciso",
            ),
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
                template="FABBISOGNO",
            ),
            _row(
                "CLASSIFICAZIONE",
                "Classificazione della fornitura",
                "Supply classification",
                recipient="interno",
                template="CLASSIFICAZIONE",
            ),
            _row(
                "ANALISI_RISCHI",
                "Analisi dei rischi",
                "Risk analysis",
                recipient="interno",
                template="ANALISI_RISCHI",
            ),
            _row(
                "QUESTIONARIO_FORNITORE",
                "Questionario di sicurezza del fornitore",
                "Supplier security questionnaire",
                recipient="fornitore",
                template="QUEST_FORNITORE",
            ),
        ),
    )
)

# Scala di criticità / impatto BIA (§12.5): cinque livelli con i testi della procedura.
BIA_HELP = {
    "BASSO": "Irrilevante perturbazione operativa dei servizi, senza perdite finanziarie.",
    "MEDIO_BASSO": "Lieve perturbazione operativa, senza perdite finanziarie.",
    "MEDIO": "Moderata perturbazione operativa, senza perdite finanziarie.",
    "MEDIO_ALTO": "Grave perturbazione operativa dei servizi o perdite finanziarie.",
    "ALTO": "Come Medio-alto e, in più, ripercussioni su altre persone fisiche o giuridiche con perdite materiali o immateriali considerevoli. Corrisponde a «significativo» ai sensi dell'art. 25, comma 4, del Decreto NIS.",
}
register_catalog(
    CatalogSpec(
        "bia_scale",
        seed=(
            _row("BASSO", "Basso", "Low", desc=BIA_HELP["BASSO"]),
            _row("MEDIO_BASSO", "Medio-basso", "Medium-low", desc=BIA_HELP["MEDIO_BASSO"]),
            _row("MEDIO", "Medio", "Medium", desc=BIA_HELP["MEDIO"]),
            _row("MEDIO_ALTO", "Medio-alto", "Medium-high", desc=BIA_HELP["MEDIO_ALTO"]),
            _row("ALTO", "Alto", "High", desc=BIA_HELP["ALTO"]),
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


# --- Continuità operativa (§12, §18.2) ---------------------------------------------------------------------------------
def _unavailability_bands(others, cand):
    d = cand["data"]
    lo, hi = d.get("from"), d.get("to")
    if lo is None or lo < 0 or (hi is not None and hi < lo):
        raise ApiError("catalog_band_range", 400)
    if cand["is_active"]:
        for o in others:
            if not o.is_active:
                continue
            olo, ohi = o.data.get("from"), o.data.get("to")
            if (hi is None or olo <= hi) and (ohi is None or lo <= ohi):
                raise ApiError("catalog_band_overlap", 400, other=o.code)
        if hi is None and any(o.is_active and o.data.get("to") is None for o in others):
            raise ApiError("catalog_single_residual", 400)


register_catalog(
    CatalogSpec(
        "unavailability_bands",
        (F("from", "int", required=True), F("to", "int")),
        validate=_unavailability_bands,
        seed=(
            _row("F1", "0–45 min", "0–45 min", **{"from": 0, "to": 45}),
            _row("F2", "46–90 min", "46–90 min", **{"from": 46, "to": 90}),
            _row("F3", "91–150 min", "91–150 min", **{"from": 91, "to": 150}),
            _row("F4", "151 min–24 h", "151 min–24 h", **{"from": 151, "to": 1440}),
            _row("F5", "oltre 24 h", "over 24 h", **{"from": 1441, "to": None}),
        ),
    )
)
# Tabella 1: fascia di indisponibilità (RTO) → criticità del sistema. Una riga per fascia (il codice è quello della fascia).
register_catalog(
    CatalogSpec(
        "rto_criticality",
        (F("criticality", "catalog", required=True, ref="bia_scale"),),
        seed=(
            _row("F1", "0–45 min", "0–45 min", criticality="ALTO"),
            _row("F2", "46–90 min", "46–90 min", criticality="MEDIO_ALTO"),
            _row("F3", "91–150 min", "91–150 min", criticality="MEDIO"),
            _row("F4", "151 min–24 h", "151 min–24 h", criticality="MEDIO_BASSO"),
            _row("F5", "oltre 24 h", "over 24 h", criticality="BASSO"),
        ),
    )
)
register_catalog(
    CatalogSpec(
        "mitigation_levels",
        seed=(
            _row("L1", "L1", "L1"),
            _row("L2", "L2", "L2"),
            _row("L3", "L3", "L3"),
            _row("L4", "L4", "L4"),
        ),
    )
)
# Categorie di rilevanza in ordine crescente; il livello di mitigazione è il massimo applicabile (i livelli sono cumulativi).
register_catalog(
    CatalogSpec(
        "relevance_categories",
        (F("mitigation_level", "catalog", ref="mitigation_levels"),),
        seed=(
            _row("MINIMO", "Impatto minimo", "Minimal impact", mitigation_level="L1"),
            _row("BASSO", "Impatto basso", "Low impact", mitigation_level="L2"),
            _row("MEDIO", "Impatto medio", "Medium impact", mitigation_level="L3"),
            _row("ALTO", "Impatto alto", "High impact", mitigation_level="L4"),
        ),
    )
)
# Da importare dall'Elenco categorizzato comunicato ad ACN (punto aperto §20.1): nessun valore inventato.
# Macro-aree dell'Elenco categorizzato (fornite dal responsabile, 23/12/2026): la categoria di rilevanza predefinita non è
# stata indicata, resta vuota (si imposta qui o per singola attività).
register_catalog(
    CatalogSpec(
        "nis_macro_areas",
        (F("relevance_category", "catalog", ref="relevance_categories"),),
        seed=(
            _row("MONITORAGGIO_CONTROLLO", "Monitoraggio e controllo", "Monitoring and control"),
            _row(
                "PRODUZIONE_ENERGIA",
                "Produzione di beni e servizi - Energia elettrica",
                "Production of goods and services - Electricity",
            ),
            _row(
                "RICERCA_SVILUPPO",
                "Ricerca, sviluppo e progettazione",
                "Research, development and design",
            ),
            _row("GESTIONE_FINANZIARIA", "Gestione finanziaria", "Financial management"),
            _row("GESTIONE_CLIENTI", "Gestione dei clienti", "Customer management"),
            _row(
                "GESTIONE_RISORSE_UMANE",
                "Gestione delle risorse umane",
                "Human resources management",
            ),
            _row(
                "COMUNICAZIONE_MARKETING",
                "Comunicazione e marketing",
                "Communication and marketing",
            ),
            _row("GESTIONE_AMMINISTRATIVA", "Gestione amministrativa", "Administrative management"),
        ),
    )
)
# Normative specifiche (per ora NIS 2 e PSNC). I riferimenti sono quelli già citati nella specifica.
register_catalog(
    CatalogSpec(
        "specific_regulations",
        (F("reference", "text"),),
        seed=(
            _row("NIS2", "NIS 2", "NIS 2", reference="d.lgs. 138/2024"),
            _row(
                "PSNC",
                "PSNC - Perimetro di Sicurezza Nazionale Cibernetica",
                "PSNC - National Cybersecurity Perimeter",
                reference="DPCM 131/2020; DPCM 81/2021",
            ),
        ),
    )
)
register_catalog(
    CatalogSpec(
        "regulatory_qualification_criteria",
        (F("qualification", "catalog", required=True, ref="regulatory_qualifications"),),
        seed=(
            _row(
                "BENE_ICT_A",
                "Costituisce una componente dell'infrastruttura necessaria allo svolgimento dell'attività o all'erogazione del servizio per cui l'azienda rientra nell'ambito della normativa",
                "It is a component of the infrastructure needed to carry out the activity or deliver the service for which the company falls within the scope of the regulation",
                qualification="BENE_ICT",
            ),
            _row(
                "BENE_ICT_B",
                "In caso di incidente causerebbe l'interruzione totale della funzione o del servizio essenziale per cui l'azienda è inclusa nel PSNC, oppure la compromissione di disponibilità, integrità o riservatezza dei dati trattati ai fini della funzione o del servizio essenziali (art. 7, c. 2, lett. b, DPCM 131/2020)",
                "In the event of an incident it would cause the total interruption of the essential function or service for which the company is included in the PSNC, or the compromise of availability, integrity or confidentiality of the data processed for that essential function or service (art. 7(2)(b), DPCM 131/2020)",
                qualification="BENE_ICT",
            ),
            _row(
                "SIGNIFICATIVO_A",
                "Costituisce una componente dell'infrastruttura che contribuisce in modo determinante alla sicurezza dell'attività/servizio supportato",
                "It is a component of the infrastructure that contributes decisively to the security of the supported activity/service",
                qualification="SIGNIFICATIVO",
            ),
            _row(
                "SIGNIFICATIVO_B",
                "Se compromesso causerebbe un impatto significativo su riservatezza, integrità o disponibilità dell'attività/servizio supportato",
                "If compromised it would cause a significant impact on the confidentiality, integrity or availability of the supported activity/service",
                qualification="SIGNIFICATIVO",
            ),
        ),
    )
)
# Periodicità di test per tipo di piano: nessun valore dato dalla specifica (§18.2), da definire.
register_catalog(
    CatalogSpec(
        "continuity_plan_types",
        (F("test_frequency_months", "int"),),
        seed=(
            _row("PCO", "Piano di continuità operativa", "Business continuity plan"),
            _row("DR", "Disaster recovery", "Disaster recovery"),
            _row("CRISI", "Gestione delle crisi", "Crisis management"),
            _row("RIPRISTINO", "Piano di ripristino di sistema", "System recovery plan"),
        ),
    )
)
register_catalog(
    CatalogSpec(
        "continuity_test_types",
        seed=(
            _row("TABLETOP", "Tabletop/simulazione", "Tabletop/simulation"),
            _row("BACKUP", "Ripristino da backup", "Restore from backup"),
            _row("FAILOVER", "Failover/switchover DR", "DR failover/switchover"),
            _row("TECNICO", "Test tecnico di ripristino", "Technical recovery test"),
            _row("COMPLETA", "Esercitazione completa", "Full exercise"),
        ),
    )
)
