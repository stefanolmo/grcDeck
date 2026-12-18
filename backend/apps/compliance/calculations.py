"""Calcoli puri della conformità (nessun accesso al database)."""

from __future__ import annotations

import re
from collections import Counter

CODE_RE = re.compile(r"^([A-Z]{2})\.([A-Z]{2})-(\d+)\.(\d+)$")


def parse_code(code: str) -> dict | None:
    """``PR.AA-03.3`` → funzione ``PR``, categoria ``PR.AA``, misura ``PR.AA-03``, punto ``3``; ``None`` se non conforme."""
    m = CODE_RE.match((code or "").strip())
    if not m:
        return None
    f, c, meas, pt = m.groups()
    return {"function": f, "category": f"{f}.{c}", "measure": f"{f}.{c}-{meas}", "point": pt}


def classify(link_types: list[str]) -> str | None:
    """Diretto / Supporto / Diretto + Supporto dalla mappatura; ``None`` se il requisito non è mappato."""
    kinds = set(link_types)
    if kinds == {"direct", "support"}:
        return "direct_support"
    if kinds == {"direct"}:
        return "direct"
    if kinds == {"support"}:
        return "support"
    return None


AUTO_CLASSES = {
    "",
    "direct",
    "support",
    "direct_support",
}  # le altre (trasversale, regola) sono manuali


def weighted_summary(states: list[str | None], weights: dict[str, float | None]) -> dict:
    """Riepilogo di un insieme di requisiti: % = media pesata degli stati; i «non applicabile» (peso vuoto) sono esclusi
    dal calcolo; i non ancora valutati (``None``) si contano a parte e non entrano nella %."""
    counts = Counter(s for s in states if s is not None)
    scored = [weights[s] for s in states if s is not None and weights.get(s) is not None]
    return {
        "total": len(states),
        "not_assessed": sum(1 for s in states if s is None),
        "excluded": sum(1 for s in states if s is not None and weights.get(s) is None),
        "assessed": len(scored),
        "percentage": round(sum(scored) / len(scored) * 100, 1) if scored else None,
        "counts": dict(counts),
    }


def build_tree(rows: list[dict], weights: dict[str, float | None]) -> list[dict]:
    """Albero Funzione → Categoria → Misura → Punti. ``rows``: dict con function, category, measure, point, id, name, state."""

    def node(code, label_rows, children=None, **extra):
        return {
            "code": code,
            **weighted_summary([r["state"] for r in label_rows], weights),
            **extra,
            "children": children or [],
        }

    out = []
    for fn in sorted({r["function"] for r in rows}):
        fn_rows = [r for r in rows if r["function"] == fn]
        cats = []
        for cat in sorted({r["category"] for r in fn_rows}):
            cat_rows = [r for r in fn_rows if r["category"] == cat]
            meas = []
            for ms in sorted({r["measure"] for r in cat_rows}):
                ms_rows = [r for r in cat_rows if r["measure"] == ms]
                points = [
                    {
                        "code": r["name"],
                        "id": r["id"],
                        "point": r["point"],
                        "state": r["state"],
                        **weighted_summary([r["state"]], weights),
                        "children": [],
                    }
                    for r in sorted(
                        ms_rows,
                        key=lambda r: (int(r["point"]) if r["point"].isdigit() else 0, r["name"]),
                    )
                ]
                meas.append(node(ms, ms_rows, points, level="measure"))
            cats.append(node(cat, cat_rows, meas, level="category"))
        out.append(node(fn, fn_rows, cats, level="function"))
    return out
