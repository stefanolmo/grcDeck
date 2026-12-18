"""Esecuzione di un import riga per riga, ognuna in un savepoint; l'anteprima annulla tutto a fine corsa."""

from __future__ import annotations

from collections import Counter

from django.db import transaction

from apps.core.exceptions import ApiError

from .profiles import KEY_HEADER


def validate_headers(profile, headers: list[str]):
    known = set(profile.headers())
    unknown = [h for h in headers if h not in known]
    if unknown:
        raise ApiError("import_unknown_columns", 400, columns=unknown)
    if not headers:
        raise ApiError("import_empty", 400)
    required = getattr(profile, "required_headers", None)
    if required:
        if any(h not in headers for h in required):
            raise ApiError("import_missing_columns", 400)
    elif KEY_HEADER not in headers and "nome" not in headers and "etichetta_it" not in headers:
        raise ApiError("import_missing_columns", 400)


def run(profile, headers, rows, user, mode: str, commit: bool) -> tuple[list[dict], dict]:
    results = []
    present = set(headers)
    with transaction.atomic():
        for i, row in enumerate(rows, start=2):  # riga 1 = intestazioni
            try:
                with transaction.atomic():
                    action, key = profile.run_row(user, row, present, mode)
                results.append({"row": i, "action": action, "key": key, "error": None})
            except ApiError as e:
                results.append(
                    {
                        "row": i,
                        "action": "error",
                        "key": str(row.get(KEY_HEADER) or ""),
                        "error": {"code": e.code, **{k: v for k, v in e.extra.items()}},
                    }
                )
        if not commit:
            transaction.set_rollback(True)
    counts = Counter(r["action"] for r in results)
    summary = {k: counts.get(k, 0) for k in ("created", "updated", "unchanged", "skipped", "error")}
    summary["total"] = len(results)
    return results, summary
