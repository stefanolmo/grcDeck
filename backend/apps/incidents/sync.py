"""Sincronizzazione GLPI → incidenti: upsert per `glpi_id`, campi «di GRaCe» mai toccati, registro e avviso agli amministratori."""

from __future__ import annotations

from datetime import timedelta

from django.utils import timezone

from apps.accounts.models import Role, User
from apps.catalogs import queries
from apps.entities import services as entity_services
from apps.entities.registry import get_spec
from apps.jobs.registry import job, register_schedule
from apps.notifications.services import notify

from . import glpi
from .models import GlpiSettings, GlpiSyncLog, Incident

KEEP_LOGS = 200


def _category_for(name: str) -> str:
    n = (name or "").strip().lower()
    if not n:
        return ""
    for item in queries.items("incident_categories"):
        if (item.data.get("glpi_category") or "").strip().lower() == n:
            return item.code
    return ""


def _iso(dt):
    return dt.isoformat() if dt else None


def upsert(t: dict, cfg: GlpiSettings) -> str:
    """Crea o aggiorna un incidente da un ticket normalizzato. Ritorna «created» | «updated» | «same»."""
    spec = get_spec("incident")
    inc = Incident.objects.filter(glpi_id=t["glpi_id"]).first()
    if inc is None:
        cat = _category_for(t["glpi_category"])
        inc = entity_services.create(
            spec,
            None,
            name=t["name"],
            description=t["description"],
            fields={
                "occurred_at": _iso(t["occurred_at"]),
                "detected_at": _iso(t["detected_at"]),
                **({"category": cat} if cat else {}),
            },
            internal_fields={
                "glpi_id": t["glpi_id"],
                "glpi_url": t["glpi_url"],
                "glpi_status": t["glpi_status"],
                "glpi_category": t["glpi_category"],
                "glpi_requester": t["glpi_requester"],
                "closed_at": _iso(t["closed_at"]),
            },
        )
        _announce(inc, cat)
        Incident.objects.filter(pk=inc.pk).update(glpi_synced_at=timezone.now())
        return "created"
    changed = False
    if (inc.name, inc.description) != (t["name"], t["description"]):
        entity_services.update(spec, inc, None, name=t["name"], description=t["description"])
        changed = True
    edited = set(inc.glpi_edited or [])
    values = {k: t[k] for k in ("glpi_url", "glpi_status", "glpi_category", "glpi_requester")}
    values["closed_at"] = _iso(t["closed_at"])
    for f in ("occurred_at", "detected_at"):
        if f not in edited and t[f] is not None:
            values[f] = _iso(t[f])
    inc.refresh_from_db()
    before = {f.name: getattr(inc, f.name) for f in spec.fields if f.name in values}
    now_vals = {
        k: (glpi.parse_dt(v) if k.endswith("_at") and v else (None if k.endswith("_at") else v))
        for k, v in values.items()
    }
    if any((before[k] or None) != (now_vals[k] or None) for k in values):
        entity_services.set_computed(spec, inc, values, note="glpi")
        changed = True
    Incident.objects.filter(pk=inc.pk).update(glpi_synced_at=timezone.now())
    return "updated" if changed else "same"


def _announce(inc: Incident, category_code: str) -> None:
    item = queries.get("incident_categories", category_code) if category_code else None
    regimes = (item.data.get("suggested_regimes") or "").strip() if item else ""
    extra_it = f" Regimi suggeriti: {regimes}." if regimes else ""
    extra_en = f" Suggested regimes: {regimes}." if regimes else ""
    for u in User.objects.filter(is_active=True, role="ciso"):
        notify(
            u,
            "incident_imported",
            title={
                "it": f"Nuovo incidente importato da GLPI: {inc.name}.{extra_it}",
                "en": f"New incident imported from GLPI: {inc.name}.{extra_en}",
            },
            link=f"/incidents/incidents?open={inc.pk}",
        )


def _fail_episode(cfg: GlpiSettings, message: str) -> None:
    """Un solo avviso agli amministratori per episodio di errore (non uno ogni 15 minuti)."""
    if cfg.last_ok:
        for u in User.objects.filter(is_active=True, role=Role.ADMIN):
            notify(
                u,
                "glpi_sync_failed",
                title={
                    "it": f"Sincronizzazione GLPI fallita: {message[:150]}",
                    "en": f"GLPI synchronization failed: {message[:150]}",
                },
                link="/administration/glpi",
            )
    GlpiSettings.objects.filter(pk=cfg.pk).update(
        last_ok=False, failing_since=cfg.failing_since or timezone.now()
    )


def run_sync(*, manual: bool = False, client=None) -> GlpiSyncLog | None:
    cfg = GlpiSettings.load()
    if not (cfg.enabled or manual):
        return None
    log = GlpiSyncLog.objects.create(manual=manual)
    started = timezone.now()
    try:
        glpi.require_ready(cfg)
        client = client or glpi.get_client(cfg)
        since = (
            (cfg.last_sync_at - timedelta(minutes=5))
            if cfg.last_sync_at
            else started - timedelta(days=cfg.lookback_days)
        )
        first_error = ""
        for raw in client.list_tickets(since):
            try:
                result = upsert(glpi.normalize(raw, cfg), cfg)
            except Exception as exc:  # noqa: BLE001 — un ticket malformato non ferma gli altri
                log.errors += 1
                first_error = first_error or f"{type(exc).__name__}: {exc}"[:200]
                continue
            if result == "created":
                log.created += 1
            elif result == "updated":
                log.updated += 1
        log.ok, log.message = log.errors == 0, first_error
        GlpiSettings.objects.filter(pk=cfg.pk).update(
            last_sync_at=started, last_ok=True, failing_since=None
        )
    except glpi.GlpiError as exc:
        log.ok, log.message = False, f"{exc.code}: {exc.detail}"[:500]
        _fail_episode(cfg, log.message)
    except Exception as exc:  # noqa: BLE001
        log.ok, log.message = False, f"{type(exc).__name__}: {exc}"[:500]
        _fail_episode(cfg, log.message)
    log.finished_at = timezone.now()
    log.save()
    ids = list(GlpiSyncLog.objects.values_list("pk", flat=True)[KEEP_LOGS:])
    if ids:
        GlpiSyncLog.objects.filter(pk__in=ids).delete()
    return log


def test_connection(cfg: GlpiSettings, client=None) -> dict:
    """Prova token ed elenco: quanti ticket importerebbe (fino a 500) e qualche titolo, senza salvare nulla."""
    glpi.require_ready(cfg)
    client = client or glpi.get_client(cfg)
    since = timezone.now() - timedelta(days=cfg.lookback_days)
    sample, total = [], 0
    for raw in client.list_tickets(since, limit=500):
        total += 1
        if len(sample) < 5:
            t = glpi.normalize(raw, cfg)
            sample.append(
                {
                    "glpi_id": t["glpi_id"],
                    "title": t["name"],
                    "category": t["glpi_category"],
                    "status": t["glpi_status"],
                }
            )
    return {
        "ok": True,
        "total": total,
        "truncated": total >= 500,
        "sample": sample,
        "since": since.date().isoformat(),
    }


@job("incidents.glpi_sync")
def sync_job(payload=None):
    run_sync(manual=bool((payload or {}).get("manual")))


@job("incidents.glpi_tick")
def tick_job(payload=None):
    """Ogni minuto: se il connettore è attivo e l'intervallo è trascorso dall'ultimo tentativo (riuscito o no), sincronizza."""
    cfg = GlpiSettings.load()
    if not cfg.enabled:
        return
    last = GlpiSyncLog.objects.order_by("-started_at").first()
    if last is None or timezone.now() - last.started_at >= timedelta(
        minutes=max(cfg.interval_minutes, 1)
    ):
        run_sync()


register_schedule("incidents.glpi_tick", "incidents.glpi_tick", every_seconds=60)
