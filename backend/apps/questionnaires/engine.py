"""Motore dei questionari (§8): funzioni pure, senza database.

Struttura di una versione di template (JSON)::

    {"scoring": {"mode": "sum" | "weighted"},
     "outcome": {"bands": [{"min", "max", "code", "label": {"it","en"}}],
                 "rules": [{"when": <condizione>, "code", "label"}],      # valutate per prime, nell'ordine
                 "target": {"entity", "field"}},                          # campo dell'oggetto valutato da scrivere
     "sections": [{"code", "title": {"it","en"}, "description", "show_if": <condizione>,
                   "questions": [{"code", "text", "help", "type", "required", "weight", "show_if",
                                  "options": [{"code","label","score"}],   # scelte
                                  "yes_score", "no_score",                 # sì/no
                                  "min", "max", "step"?,                   # numero
                                  "scale": {"min","max","min_label","max_label","scores"?},
                                  "max_files"}]}]}

Condizione: ``{"all": [...]}`` | ``{"any": [...]}`` | ``{"q": codice, "op": eq|in|contains|gt|lt, "value": ...}``.
Una condizione può citare solo domande che precedono (sezioni e domande in ordine); una domanda nascosta vale
«senza risposta» anche per le condizioni delle domande successive. Gli stessi casi di prova
(`tests/data/questionnaire_cases.json`) girano su questo modulo e sull'equivalente TypeScript del frontend.
"""

from __future__ import annotations

import re
from datetime import date

TYPES = (
    "short_text",
    "long_text",
    "yes_no",
    "single_choice",
    "multi_choice",
    "number",
    "date",
    "scale",
    "attachment",
)
OPS = ("eq", "in", "contains", "gt", "lt")
SCORING = ("sum", "weighted")
CODE_RE = re.compile(r"^[A-Za-z][A-Za-z0-9_.-]{0,39}$")
MAX_TEXT = 20000


# --- struttura ---------------------------------------------------------------------------------------------------------
def questions(struct: dict):
    """(sezione, domanda) in ordine di documento."""
    for s in struct.get("sections") or []:
        for q in s.get("questions") or []:
            yield s, q


def _is_num(v) -> bool:
    return isinstance(v, int | float) and not isinstance(v, bool)


def _text(v) -> bool:
    return isinstance(v, dict) and isinstance(v.get("it"), str) and bool(v["it"].strip())


def validate_structure(struct, *, for_publish: bool = False) -> list[dict]:
    """Elenco di errori ``{"path", "code"}`` (vuoto = valida). In bozza si accetta una struttura incompleta;
    per la pubblicazione (``for_publish``) servono almeno una domanda e i testi in italiano."""
    errs: list[dict] = []

    def err(path, code):
        errs.append({"path": path, "code": code})

    if not isinstance(struct, dict):
        return [{"path": "", "code": "structure_invalid"}]
    scoring = struct.get("scoring") or {}
    if scoring.get("mode", "sum") not in SCORING:
        err("scoring.mode", "scoring_mode_invalid")
    seen_s, seen_q = set(), {}
    order: list[str] = []  # domande già incontrate (ordine di documento)
    sections = struct.get("sections") or []
    if not isinstance(sections, list):
        return [{"path": "sections", "code": "structure_invalid"}]
    if for_publish and not any(s.get("questions") for s in sections if isinstance(s, dict)):
        err("sections", "no_questions")

    def check_cond(c, path, visible_before: list[str]):
        if not isinstance(c, dict):
            return err(path, "condition_invalid")
        if "all" in c or "any" in c:
            key = "all" if "all" in c else "any"
            if len(c) != 1 or not isinstance(c[key], list) or not c[key]:
                return err(path, "condition_invalid")
            for i, sub in enumerate(c[key]):
                check_cond(sub, f"{path}.{key}[{i}]", visible_before)
            return None
        code, op = c.get("q"), c.get("op")
        if code not in visible_before:
            return err(
                path, "condition_unknown_question"
            )  # inesistente, successiva o la domanda stessa
        if op not in OPS or "value" not in c:
            return err(path, "condition_invalid")
        v = c["value"]
        if op == "in" and not isinstance(v, list):
            err(path, "condition_invalid")
        if op in ("gt", "lt") and not _is_num(v):
            err(path, "condition_invalid")
        return None

    for si, s in enumerate(sections):
        sp = f"sections[{si}]"
        if not isinstance(s, dict):
            err(sp, "structure_invalid")
            continue
        if not CODE_RE.match(str(s.get("code", ""))):
            err(f"{sp}.code", "code_invalid")
        elif s["code"] in seen_s:
            err(f"{sp}.code", "code_duplicate")
        seen_s.add(s.get("code"))
        if for_publish and not _text(s.get("title")):
            err(f"{sp}.title", "text_required")
        if s.get("show_if") is not None:
            check_cond(s["show_if"], f"{sp}.show_if", list(order))
        for qi, q in enumerate(s.get("questions") or []):
            qp = f"{sp}.questions[{qi}]"
            if not isinstance(q, dict):
                err(qp, "structure_invalid")
                continue
            code = str(q.get("code", ""))
            if not CODE_RE.match(code):
                err(f"{qp}.code", "code_invalid")
            elif code in seen_q or code in seen_s:
                err(f"{qp}.code", "code_duplicate")
            if q.get("type") not in TYPES:
                err(f"{qp}.type", "type_invalid")
            if for_publish and not _text(q.get("text")):
                err(f"{qp}.text", "text_required")
            if q.get("show_if") is not None:
                check_cond(q["show_if"], f"{qp}.show_if", list(order))
            if q.get("weight") is not None and (not _is_num(q["weight"]) or q["weight"] < 0):
                err(f"{qp}.weight", "weight_invalid")
            _check_question(q, qp, err, for_publish)
            seen_q[code] = q
            order.append(code)
    # esito
    out = struct.get("outcome") or {}
    for i, b in enumerate(out.get("bands") or []):
        p = f"outcome.bands[{i}]"
        if not (_is_num(b.get("min")) and _is_num(b.get("max"))) or b["min"] > b["max"]:
            err(p, "band_range")
        if not str(b.get("code", "")).strip():
            err(f"{p}.code", "code_invalid")
    bands = sorted(
        (b for b in (out.get("bands") or []) if _is_num(b.get("min")) and _is_num(b.get("max"))),
        key=lambda b: b["min"],
    )
    for a, b in zip(bands, bands[1:], strict=False):
        if b["min"] <= a["max"]:
            err("outcome.bands", "band_overlap")
            break
    for i, r in enumerate(out.get("rules") or []):
        p = f"outcome.rules[{i}]"
        if not str(r.get("code", "")).strip():
            err(f"{p}.code", "code_invalid")
        check_cond(r.get("when"), f"{p}.when", list(order))
    t = out.get("target")
    if t is not None and not (
        isinstance(t, dict) and str(t.get("entity", "")).strip() and str(t.get("field", "")).strip()
    ):
        err("outcome.target", "target_invalid")
    return errs


def _check_question(q, qp, err, for_publish):
    t = q.get("type")
    if t in ("single_choice", "multi_choice"):
        opts = q.get("options") or []
        if for_publish and len(opts) < 2:
            err(f"{qp}.options", "options_required")
        seen = set()
        for i, o in enumerate(opts):
            op = f"{qp}.options[{i}]"
            if not isinstance(o, dict) or not CODE_RE.match(str(o.get("code", ""))):
                err(f"{op}.code", "code_invalid")
            elif o["code"] in seen:
                err(f"{op}.code", "code_duplicate")
            else:
                seen.add(o["code"])
            if isinstance(o, dict):
                if o.get("score") is not None and not _is_num(o["score"]):
                    err(f"{op}.score", "score_invalid")
                if for_publish and not _text(o.get("label")):
                    err(f"{op}.label", "text_required")
    elif t == "yes_no":
        for k in ("yes_score", "no_score"):
            if q.get(k) is not None and not _is_num(q[k]):
                err(f"{qp}.{k}", "score_invalid")
    elif t == "number":
        lo, hi = q.get("min"), q.get("max")
        for k, v in (("min", lo), ("max", hi)):
            if v is not None and not _is_num(v):
                err(f"{qp}.{k}", "range_invalid")
        if _is_num(lo) and _is_num(hi) and lo > hi:
            err(qp, "range_invalid")
    elif t == "scale":
        sc = q.get("scale") or {}
        lo, hi = sc.get("min"), sc.get("max")
        if not (isinstance(lo, int) and isinstance(hi, int)) or lo >= hi or hi - lo > 20:
            err(f"{qp}.scale", "scale_invalid")
        for k, v in (sc.get("scores") or {}).items():
            if not _is_num(v):
                err(f"{qp}.scale.scores.{k}", "score_invalid")
    elif t == "attachment":
        mf = q.get("max_files")
        if mf is not None and not (isinstance(mf, int) and 1 <= mf <= 10):
            err(f"{qp}.max_files", "range_invalid")


# --- condizioni e visibilità ------------------------------------------------------------------------------------------------
def eval_condition(cond, answers: dict) -> bool:
    if cond is None:
        return True
    if "all" in cond:
        return all(eval_condition(c, answers) for c in cond["all"])
    if "any" in cond:
        return any(eval_condition(c, answers) for c in cond["any"])
    a = answers.get(cond["q"])
    if a is None or a == "" or a == []:
        return False
    v, op = cond["value"], cond["op"]
    if op == "eq":
        return v in a if isinstance(a, list) else _same(a, v)
    if op == "in":
        vals = v if isinstance(v, list) else [v]
        return any(_same(x, y) for x in (a if isinstance(a, list) else [a]) for y in vals)
    if op == "contains":
        if isinstance(a, list):
            return any(_same(x, v) for x in a)
        return isinstance(a, str) and isinstance(v, str) and v.lower() in a.lower()
    if op in ("gt", "lt"):
        if not _is_num(a) or not _is_num(v):
            return False
        return a > v if op == "gt" else a < v
    return False


def _same(a, b) -> bool:
    if _is_num(a) and _is_num(b):
        return a == b
    return type(a) is type(b) and a == b


def visibility(struct: dict, answers: dict) -> tuple[set, set, dict]:
    """(sezioni visibili, domande visibili, risposte «effettive»: solo quelle di domande visibili)."""
    eff: dict = {}
    vs, vq = set(), set()
    for s in struct.get("sections") or []:
        if not eval_condition(s.get("show_if"), eff):
            continue
        vs.add(s["code"])
        for q in s.get("questions") or []:
            if eval_condition(q.get("show_if"), eff):
                vq.add(q["code"])
                if q["code"] in answers and answers[q["code"]] is not None:
                    eff[q["code"]] = answers[q["code"]]
    return vs, vq, eff


# --- validazione delle risposte ------------------------------------------------------------------------------------------------------
def is_empty(v) -> bool:
    return v is None or v == "" or v == []


def check_answer(q: dict, v, *, file_exists=None) -> str | None:
    """Codice d'errore se il valore non è ammesso per il tipo della domanda (None = ok). Valore vuoto = ok."""
    if is_empty(v):
        return None
    t = q["type"]
    if t in ("short_text", "long_text"):
        if not isinstance(v, str) or len(v) > (500 if t == "short_text" else MAX_TEXT):
            return "answer_invalid"
    elif t == "yes_no":
        if not isinstance(v, bool):
            return "answer_invalid"
    elif t == "single_choice":
        if v not in {o["code"] for o in q.get("options") or []}:
            return "answer_invalid"
    elif t == "multi_choice":
        codes = {o["code"] for o in q.get("options") or []}
        if not isinstance(v, list) or any(x not in codes for x in v) or len(set(v)) != len(v):
            return "answer_invalid"
    elif t == "number":
        if not _is_num(v):
            return "answer_invalid"
        if (q.get("min") is not None and v < q["min"]) or (
            q.get("max") is not None and v > q["max"]
        ):
            return "answer_out_of_range"
    elif t == "date":
        try:
            date.fromisoformat(v)
        except (TypeError, ValueError):
            return "answer_invalid"
    elif t == "scale":
        sc = q.get("scale") or {}
        if not isinstance(v, int) or isinstance(v, bool) or not sc["min"] <= v <= sc["max"]:
            return "answer_out_of_range"
    elif t == "attachment":
        if not isinstance(v, list) or len(v) > (q.get("max_files") or 5):
            return "answer_invalid"
        if file_exists is not None and not all(file_exists(str(x)) for x in v):
            return "answer_invalid"
    return None


def validate_answers(
    struct: dict, answers: dict, *, complete: bool, file_exists=None
) -> list[dict]:
    """Errori per domanda. ``complete=True`` (invio): le domande visibili obbligatorie devono avere risposta."""
    errs = []
    by_code = {q["code"]: q for _, q in questions(struct)}
    for code in answers:
        if code not in by_code:
            errs.append({"question": code, "code": "unknown_question"})
    _, vq, eff = visibility(struct, answers)
    for code, q in by_code.items():
        if code not in vq:
            continue
        bad = check_answer(q, eff.get(code), file_exists=file_exists)
        if bad:
            errs.append({"question": code, "code": bad})
        elif complete and q.get("required") and is_empty(eff.get(code)):
            errs.append({"question": code, "code": "answer_required"})
    return errs


# --- punteggio ed esito ------------------------------------------------------------------------------------------------------------------------
def _q_score(q: dict, v) -> float:
    t = q["type"]
    if is_empty(v):
        return 0
    if t == "single_choice":
        return next((o.get("score") or 0 for o in q.get("options") or [] if o["code"] == v), 0)
    if t == "multi_choice":
        sc = {o["code"]: o.get("score") or 0 for o in q.get("options") or []}
        return sum(sc.get(x, 0) for x in v)
    if t == "yes_no":
        return (q.get("yes_score") or 0) if v else (q.get("no_score") or 0)
    if t == "scale":
        scores = (q.get("scale") or {}).get("scores")
        return scores.get(str(v), 0) if scores else v
    return 0


def _q_max(q: dict) -> float:
    t = q["type"]
    if t == "single_choice":
        return max([o.get("score") or 0 for o in q.get("options") or []] or [0])
    if t == "multi_choice":
        return sum(max(o.get("score") or 0, 0) for o in q.get("options") or [])
    if t == "yes_no":
        return max(q.get("yes_score") or 0, q.get("no_score") or 0)
    if t == "scale":
        sc = q.get("scale") or {}
        if sc.get("scores"):
            return max(sc["scores"].values())
        return sc.get("max", 0)
    return 0


def compute_score(struct: dict, answers: dict) -> dict:
    weighted = (struct.get("scoring") or {}).get("mode", "sum") == "weighted"
    _, vq, eff = visibility(struct, answers)
    total = mx = 0
    for _, q in questions(struct):
        if q["code"] not in vq:
            continue
        w = (q.get("weight") if q.get("weight") is not None else 1) if weighted else 1
        total += _q_score(q, eff.get(q["code"])) * w
        mx += _q_max(q) * w
    return {"score": _clean(total), "max": _clean(mx)}


def _clean(n):
    n = round(n, 6)
    return int(n) if n == int(n) else n


def compute_outcome(struct: dict, answers: dict, score) -> dict | None:
    """Prima la prima regola «se risposta X allora esito Y» che scatta, poi la fascia di punteggio."""
    out = struct.get("outcome") or {}
    _, _, eff = visibility(struct, answers)
    for r in out.get("rules") or []:
        if eval_condition(r.get("when"), eff):
            return {"code": r["code"], "label": r.get("label") or {}, "source": "rule"}
    for b in out.get("bands") or []:
        if b["min"] <= score <= b["max"]:
            return {"code": b["code"], "label": b.get("label") or {}, "source": "band"}
    return None


def evaluate(struct: dict, answers: dict) -> dict:
    vs, vq, eff = visibility(struct, answers)
    s = compute_score(struct, answers)
    return {
        "visible_sections": sorted(vs),
        "visible_questions": sorted(vq),
        "answers": eff,
        **s,
        "outcome": compute_outcome(struct, answers, s["score"]),
    }
