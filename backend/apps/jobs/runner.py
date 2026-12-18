"""Esecuzione dei job: claim con ``SELECT … FOR UPDATE SKIP LOCKED`` (più worker senza doppioni)."""

from __future__ import annotations

import logging
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from django.conf import settings
from django.db import transaction
from django.utils import timezone

from .models import Heartbeat, Job, Schedule
from .registry import PermanentJobError, default_schedules, handler_for

log = logging.getLogger(__name__)
STALE_AFTER = timedelta(
    minutes=15
)  # un job «running» più vecchio è di un worker morto: si rimette in coda
BACKOFF_BASE = 30  # secondi: 30, 60, 120, …


def enqueue(kind: str, payload: dict | None = None, *, run_at=None, max_attempts: int = 5) -> Job:
    return Job.objects.create(
        kind=kind, payload=payload or {}, run_at=run_at or timezone.now(), max_attempts=max_attempts
    )


def ensure_default_schedules(sender=None, **kwargs):
    """Crea le pianificazioni predefinite mancanti (non tocca quelle esistenti)."""
    for d in default_schedules():
        s, created = Schedule.objects.get_or_create(
            key=d.key,
            defaults={
                "kind": d.kind,
                "every_seconds": d.every_seconds,
                "at_time": d.at_time,
                "weekday": d.weekday,
                "payload": d.payload or {},
            },
        )
        if created:
            s.next_run_at = compute_next(s, timezone.now())
            s.save(update_fields=["next_run_at"])


def compute_next(s: Schedule, after: datetime) -> datetime:
    """Prossima esecuzione dopo ``after`` (sempre nel futuro)."""
    if s.every_seconds:
        return after + timedelta(seconds=s.every_seconds)
    tz = ZoneInfo(settings.TIME_ZONE)
    local = after.astimezone(tz)
    at = s.at_time or datetime.min.time()
    candidate = datetime.combine(local.date(), at, tzinfo=tz)
    if s.weekday is not None:
        candidate += timedelta(days=(s.weekday - candidate.weekday()) % 7)
    while candidate <= local:
        candidate += timedelta(days=7 if s.weekday is not None else 1)
    return candidate.astimezone(ZoneInfo("UTC"))


def materialize_schedules(now) -> int:
    n = 0
    with transaction.atomic():
        for s in Schedule.objects.select_for_update(skip_locked=True).filter(
            enabled=True, next_run_at__lte=now
        ):
            enqueue(s.kind, s.payload, run_at=now)
            s.last_run_at = now
            s.next_run_at = compute_next(s, now)
            s.save(update_fields=["last_run_at", "next_run_at"])
            n += 1
    return n


def requeue_stale(now) -> int:
    return Job.objects.filter(status=Job.Status.RUNNING, locked_at__lt=now - STALE_AFTER).update(
        status=Job.Status.QUEUED, locked_by="", locked_at=None
    )


def _claim(now, worker: str) -> Job | None:
    with transaction.atomic():
        j = (
            Job.objects.select_for_update(skip_locked=True)
            .filter(status=Job.Status.QUEUED, run_at__lte=now)
            .order_by("run_at", "created_at")
            .first()
        )
        if j is None:
            return None
        j.status, j.locked_at, j.locked_by = Job.Status.RUNNING, now, worker
        j.attempts += 1
        j.save(update_fields=["status", "locked_at", "locked_by", "attempts"])
        return j


def _execute(j: Job, now):
    fn = handler_for(j.kind)
    try:
        if fn is None:
            raise PermanentJobError(f"job sconosciuto: {j.kind}")
        fn(j.payload)
    except PermanentJobError as e:
        _finish(j, Job.Status.FAILED, str(e), now)
    except Exception as e:  # noqa: BLE001 — qualsiasi errore di un handler si ritenta con backoff
        log.exception("job %s fallito", j.kind)
        if j.attempts >= j.max_attempts:
            _finish(j, Job.Status.FAILED, repr(e)[:2000], now)
        else:
            delay = timedelta(seconds=BACKOFF_BASE * 2 ** (j.attempts - 1))
            Job.objects.filter(pk=j.pk).update(
                status=Job.Status.QUEUED,
                run_at=now + delay,
                last_error=repr(e)[:2000],
                locked_at=None,
                locked_by="",
            )
    else:
        _finish(j, Job.Status.DONE, "", now)


def _finish(j: Job, status, error: str, now):
    Job.objects.filter(pk=j.pk).update(
        status=status, last_error=error, finished_at=now, locked_at=None, locked_by=""
    )


def run_due(now=None, worker: str = "worker", limit: int = 50) -> int:
    """Un ciclo: pianificazioni scadute → coda, poi esegue fino a ``limit`` job pronti. Ritorna i job eseguiti."""
    now = now or timezone.now()
    requeue_stale(now)
    materialize_schedules(now)
    done = 0
    while done < limit and (j := _claim(now, worker)) is not None:
        _execute(j, now)
        done += 1
    return done


def beat(name: str = "worker"):
    Heartbeat.objects.update_or_create(name=name, defaults={"beat_at": timezone.now()})


def worker_alive(name: str = "worker", max_age: int = 120) -> bool:
    hb = Heartbeat.objects.filter(name=name).first()
    return bool(hb and (timezone.now() - hb.beat_at).total_seconds() <= max_age)
