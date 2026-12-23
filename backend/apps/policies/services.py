"""Servizi del modulo Policy: ciclo dei documenti, diffusione, prese visione, estrazione del testo, promemoria."""

from __future__ import annotations

from datetime import date, timedelta

from django.db import transaction
from django.utils import timezone

from apps.catalogs import queries
from apps.entities import hooks, scoping, services
from apps.entities.models import Connection, ConnectionDefinition
from apps.entities.registry import get_spec
from apps.jobs.registry import job, register_schedule

from .models import IN_FLIGHT, Acknowledgement, Distribution, Document, DocumentVersion


def number_key(number: str) -> tuple[int, int]:
    major, _, minor = number.partition(".")
    return int(major), int(minor or 0)


def next_number(document: Document, major: bool = False) -> str:
    """Numero proposto per la prossima versione: 1.0 la prima, poi +0.1 (o +1.0 con ``major``)."""
    nums = [number_key(v.number) for v in document.versions.all()]
    if not nums:
        return "1.0"
    top = max(nums)
    return f"{top[0] + 1}.0" if major else f"{top[0]}.{top[1] + 1}"


def type_rules(doc_type: str) -> dict:
    item = queries.get("document_types", doc_type)
    return dict(item.data) if item else {}


# --- specchio del documento -------------------------------------------------------------------------------------------------
def add_months(d: date, months: int) -> date:
    from apps.tasks.actions import add_months as _add

    return _add(d, months)


def sync_document(doc: Document) -> None:
    """Stato, versione corrente e prossima revisione del documento, calcolati dalle sue versioni."""
    doc.refresh_from_db()
    if doc.status == "withdrawn":
        return
    versions = list(doc.versions.all())
    published = sorted(
        [v for v in versions if v.status == "published"], key=lambda v: number_key(v.number)
    )
    inflight = [v for v in versions if v.status in IN_FLIGHT]
    current = published[-1] if published else None
    status = inflight[0].status if inflight else ("published" if current else "draft")
    nxt = None
    if current and doc.review_period_months:
        base = current.approved_at or current.published_at
        nxt = add_months(base, doc.review_period_months) if base else None
    before = doc.next_review_date
    services.set_computed(
        get_spec("document"),
        doc,
        {
            "status": status,
            "current_version": str(current.pk) if current else None,
            "next_review_date": nxt.isoformat() if nxt else None,
        },
        note="versions",
    )
    if before != nxt:  # nuova scadenza: i promemoria si riarmano
        Document.objects.filter(pk=doc.pk).update(
            review_notified_at=None, review_overdue_notified_at=None
        )
    doc.refresh_from_db()
    hooks.emit_write(
        get_spec("document"), doc, None, "sync"
    )  # chi dipende dallo stato del documento (es. piani di continuità) si riallinea


# --- destinatari e diffusione ------------------------------------------------------------------------------------------------------
def target_units(doc: Document) -> list:
    d = ConnectionDefinition.objects.filter(name="document-target-unit").first()
    org = get_spec("organization")
    if d is None or org is None:
        return []
    ids = Connection.objects.filter(definition=d, from_id=doc.pk).values_list("to_id", flat=True)
    return list(org.model.objects.filter(pk__in=ids))


def recipients(units: list) -> tuple[list, list[str]]:
    """Utenti attivi delle articolazioni (con le subordinate) via Persona → Organizzazione, e persone senza utente."""
    person, d = (
        get_spec("person"),
        ConnectionDefinition.objects.filter(name="person-organization").first(),
    )
    if not units or person is None or d is None:
        return [], []
    expanded = scoping._descendants({u.pk for u in units})
    pids = set(
        Connection.objects.filter(definition=d, to_id__in=expanded).values_list(
            "from_id", flat=True
        )
    )
    users, unreachable = {}, []
    for p in person.model.objects.filter(pk__in=pids).select_related("user").order_by("name"):
        if p.user_id and p.user.is_active:
            users[p.user_id] = p.user
        else:
            unreachable.append(p.name)
    return list(users.values()), unreachable


@transaction.atomic
def distribute(version: DocumentVersion, user) -> Distribution:
    """Alla pubblicazione: registra la diffusione e crea una presa visione per ogni utente destinatario."""
    from apps.notifications.services import notify

    doc = version.document
    units = target_units(doc)
    users, unreachable = recipients(units)
    dist = Distribution.objects.create(
        version=version,
        units=[{"id": str(u.pk), "name": u.name} for u in units],
        recipients=len(users),
        unreachable=unreachable,
        by=user,
    )
    for u in users:
        _, created = Acknowledgement.objects.get_or_create(version=version, user=u)
        if created:
            notify(
                u,
                "acknowledgement_requested",
                title={
                    "it": f"Da leggere: {doc.code} {doc.name} (v{version.number})",
                    "en": f"To read: {doc.code} {doc.name} (v{version.number})",
                },
                link="/policies/to-read",
            )
    return dist


def cancel_pending_acks(versions) -> None:
    Acknowledgement.objects.filter(
        version__in=versions, acknowledged_at__isnull=True, cancelled_at__isnull=True
    ).update(cancelled_at=timezone.now())


# --- estrazione del testo -------------------------------------------------------------------------------------------------------------
@job("policies.extract_text")
def extract_text_job(payload):
    from apps.entities.models import FileEntry

    from . import extract

    v = DocumentVersion.objects.filter(pk=payload["version_id"]).first()
    if v is None or not v.file:
        return
    fid = str(v.file[0])
    entry = FileEntry.objects.filter(pk=fid).first()
    status, text = "failed", ""
    if entry is not None:
        try:
            with entry.file.open("rb") as f:
                data = f.read()
            text = extract.extract(data, entry.name)
            status = "done" if text.strip() else "empty"
        except extract.Unsupported:
            status = "unsupported"
        except Exception:  # noqa: BLE001 — file malformato: si segnala, non si ritenta
            status = "failed"
    DocumentVersion.objects.filter(pk=v.pk).update(
        extraction_status=status, extracted_text=text, extracted_file_id=fid
    )


# --- promemoria (job giornalieri) ---------------------------------------------------------------------------------------------------------
@job("policies.reminders")
def reminders_job(payload):
    from apps.notifications.models import NotificationSettings
    from apps.notifications.services import notify

    cfg = NotificationSettings.load()
    now = timezone.now()
    cutoff = now - timedelta(days=cfg.ack_reminder_days)
    pending = Acknowledgement.objects.filter(
        acknowledged_at__isnull=True,
        cancelled_at__isnull=True,
        version__status="published",
        user__is_active=True,
    ).select_related("version__document", "user")
    for a in pending:
        if (a.last_reminder_at or a.created_at) <= cutoff:
            d = a.version.document
            notify(
                a.user,
                "acknowledgement_requested",
                title={
                    "it": f"Promemoria: leggi {d.code} {d.name} (v{a.version.number})",
                    "en": f"Reminder: read {d.code} {d.name} (v{a.version.number})",
                },
                link="/policies/to-read",
            )
            Acknowledgement.objects.filter(pk=a.pk).update(last_reminder_at=now)
    today = timezone.localdate()
    lead = timedelta(days=cfg.default_reminder_days)
    docs = Document.objects.filter(
        status__in=["published", "in_review", "in_approval", "draft"],
        next_review_date__isnull=False,
    )
    for d in docs.select_related("owner"):
        recipients_ = {u.pk: u for u in d.responsible_users.all()}
        if d.owner and d.owner.is_active:
            recipients_[d.owner.pk] = d.owner
        if d.next_review_date < today and d.review_overdue_notified_at is None:
            for u in recipients_.values():
                notify(
                    u,
                    "overdue",
                    title={
                        "it": f"Revisione scaduta: {d.code} {d.name}",
                        "en": f"Review overdue: {d.code} {d.name}",
                    },
                    link=f"/policies/documents?open={d.pk}",
                )
            Document.objects.filter(pk=d.pk).update(review_overdue_notified_at=today)
        elif today <= d.next_review_date <= today + lead and d.review_notified_at is None:
            for u in recipients_.values():
                notify(
                    u,
                    "due_soon",
                    title={
                        "it": f"Revisione del documento entro il {d.next_review_date:%d/%m/%Y}: {d.code} {d.name}",
                        "en": f"Document review due by {d.next_review_date:%Y-%m-%d}: {d.code} {d.name}",
                    },
                    link=f"/policies/documents?open={d.pk}",
                )
            Document.objects.filter(pk=d.pk).update(review_notified_at=today)


register_schedule(
    "policies.reminders", "policies.reminders", at_time=__import__("datetime").time(7, 30)
)
