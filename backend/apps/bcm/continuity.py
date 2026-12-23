"""Piani di continuità e test di ripristino (§12.9, §12.10): date dei test, voci con obiettivi dalla BIA, proposte, copertura."""

from __future__ import annotations

from datetime import date, time

from django.utils import timezone

from apps.accounts.models import User
from apps.catalogs import queries
from apps.entities import services as entity_services
from apps.entities.models import Connection, ConnectionDefinition, Counter
from apps.entities.registry import get_spec
from apps.jobs.registry import job, register_schedule
from apps.notifications.services import notify

from . import derived
from .models import ContinuityPlan, ContinuityTest, ContinuityTestItem, ContinuityTestProgram


def add_months(d: date, n: int) -> date:
    from apps.tasks.actions import add_months as _add

    return _add(d, n)


def linked(def_name: str, from_id=None, to_id=None) -> list:
    d = ConnectionDefinition.objects.filter(name=def_name).first()
    if d is None:
        return []
    if from_id is not None:
        return list(
            Connection.objects.filter(definition=d, from_id=from_id).values_list("to_id", flat=True)
        )
    return list(
        Connection.objects.filter(definition=d, to_id=to_id).values_list("from_id", flat=True)
    )


# --- piani -------------------------------------------------------------------------------------------------------------------
def plan_is_current(plan: ContinuityPlan) -> bool:
    """Vigente = il documento ha una versione pubblicata in vigore (non una revisione in corso) e non è ritirato."""
    d = plan.document
    return bool(d and d.current_version_id and d.status != "withdrawn")


def type_frequency(plan_type: str) -> int | None:
    item = queries.get("continuity_plan_types", plan_type) if plan_type else None
    return item.data.get("test_frequency_months") if item else None


def frequency(plan: ContinuityPlan) -> int | None:
    return plan.test_frequency_months or type_frequency(plan.plan_type)


def recompute_plan(plan: ContinuityPlan) -> bool:
    """Stato (dal documento) e prossimo test (ultimo test + periodicità). Ritorna se è cambiato qualcosa."""
    plan.refresh_from_db()
    status = "current" if plan_is_current(plan) else "not_current"
    freq = frequency(plan)
    nxt = add_months(plan.last_test_date, freq) if plan.last_test_date and freq else None
    if (plan.status, plan.next_test_date) == (status, nxt):
        return False
    entity_services.set_computed(
        get_spec("continuity_plan"),
        plan,
        {"status": status, "next_test_date": nxt.isoformat() if nxt else None},
        note="plan",
    )
    if plan.next_test_date != nxt:  # nuova scadenza: il promemoria si riarma
        ContinuityPlan.objects.filter(pk=plan.pk).update(test_due_notified_at=None)
    return True


def plan_objectives(plan: ContinuityPlan) -> dict:
    """Obiettivi RTO/RPO delle attività e dei sistemi coperti, dalla BIA vigente (§12.9)."""
    pspec, sspec = get_spec("process"), get_spec("system")
    acts = pspec.model.objects.filter(pk__in=linked("plan-process", from_id=plan.pk))
    syss = sspec.model.objects.filter(pk__in=linked("plan-system", from_id=plan.pk))
    served = derived.served_activities([s.pk for s in syss])
    out_sys = []
    for s in syss:
        rtos = [a.rto_reference for a in served.get(s.pk, []) if a.rto_reference is not None]
        rpos = [a.rpo for a in served.get(s.pk, []) if a.rpo is not None]
        out_sys.append(
            {
                "id": str(s.pk),
                "code": sspec.code(s.incremental_id),
                "name": s.name,
                "rto": min(rtos) if rtos else None,
                "rpo": min(rpos) if rpos else None,
                "guaranteed_rto": s.recovery_time_guaranteed,
                "guaranteed_rpo": s.rpo_guaranteed,
            }
        )
    return {
        "activities": [
            {
                "id": str(a.pk),
                "code": pspec.code(a.incremental_id),
                "name": a.name,
                "rto": a.rto_reference,
                "rpo": a.rpo,
                "criticality": a.own_criticality or None,
            }
            for a in acts
        ],
        "systems": out_sys,
    }


# --- test --------------------------------------------------------------------------------------------------------------------
def test_year(t: ContinuityTest) -> int:
    if t.planned_date:
        return t.planned_date.year
    if t.program_id and t.program.year:
        return t.program.year
    return timezone.localdate().year


def new_test_code(year: int) -> str:
    return f"TST-{year}-{Counter.next(f'continuity_test:{year}'):02d}"


def expected_for_system(system) -> tuple[int | None, int | None]:
    served = derived.served_activities([system.pk]).get(system.pk, [])
    rtos = [a.rto_reference for a in served if a.rto_reference is not None]
    rpos = [a.rpo for a in served if a.rpo is not None]
    return (min(rtos) if rtos else None, min(rpos) if rpos else None)


def sync_items(test: ContinuityTest, user=None) -> None:
    """Una voce per ogni sistema e attività in ambito, con gli obiettivi precompilati dalla BIA; si tolgono solo quelle senza risultati."""
    ispec, sspec, pspec = get_spec("continuity_test_item"), get_spec("system"), get_spec("process")
    want_sys = set(linked("test-system", from_id=test.pk))
    want_act = set(linked("test-process", from_id=test.pk))
    have = {(i.system_id, i.activity_id): i for i in test.items.all()}
    for sid in want_sys:
        if (sid, None) not in have:
            s = sspec.model.objects.get(pk=sid)
            rto, rpo = expected_for_system(s)
            entity_services.create(
                ispec,
                user,
                name=s.name,
                fields={"test": str(test.pk), "expected_rto": rto, "expected_rpo": rpo},
                internal_fields={"system": str(sid)},
            )
    for aid in want_act:
        if (None, aid) not in have:
            a = pspec.model.objects.get(pk=aid)
            entity_services.create(
                ispec,
                user,
                name=a.name,
                fields={
                    "test": str(test.pk),
                    "expected_rto": a.rto_reference,
                    "expected_rpo": a.rpo,
                },
                internal_fields={"activity": str(aid)},
            )
    for (sid, aid), item in have.items():
        gone = (sid and sid not in want_sys) or (aid and aid not in want_act)
        if gone and item.measured_recovery is None and not item.outcome:
            entity_services.delete(ispec, item, user)


def test_errors_for_execution(t: ContinuityTest) -> list[str]:
    errors = []
    if not t.executed_date:
        errors.append("executed_date_required")
    if not t.overall_outcome:
        errors.append("overall_outcome_required")
    items = list(t.items.all())
    if not items:
        errors.append("items_required")
    elif any(not i.outcome or i.measured_recovery is None for i in items):
        errors.append("results_required")
    return errors


def test_actions(t: ContinuityTest):
    from apps.tasks.models import Action

    return Action.objects.filter(origin_type="continuity_test", origin_id=str(t.pk))


def findings_handled(t: ContinuityTest) -> bool:
    """Se qualcosa non è andato bene serve almeno una azione di rimedio (``rimedio_test``) collegata al test."""
    bad = t.overall_outcome != "passed" or t.items.filter(outcome="failed").exists()
    return not bad or test_actions(t).exists()


def apply_executed(t: ContinuityTest, user, note: str = "") -> None:
    """Dopo l'esecuzione: ultimo/prossimo test dei piani coperti. Le proposte sui sistemi **non** si applicano da sole."""
    for pid in linked("test-plan", from_id=t.pk):
        plan = ContinuityPlan.objects.filter(pk=pid).first()
        if plan is None:
            continue
        if plan.last_test_date is None or (
            t.executed_date and t.executed_date > plan.last_test_date
        ):
            entity_services.set_computed(
                get_spec("continuity_plan"),
                plan,
                {"last_test_date": t.executed_date.isoformat()},
                note="test",
            )
        recompute_plan(plan)


def proposals(t: ContinuityTest) -> list[dict]:
    """Aggiornamenti proposti di ``recovery_time_guaranteed`` / ``rpo_guaranteed`` dai valori misurati (da confermare)."""
    if t.status not in ("executed", "closed"):
        return []
    sspec = get_spec("system")
    out = []
    for i in t.items.filter(system__isnull=False, proposal_applied=False).select_related("system"):
        s = i.system
        change = {}
        if i.measured_recovery is not None and i.measured_recovery != s.recovery_time_guaranteed:
            change["recovery_time_guaranteed"] = {
                "from": s.recovery_time_guaranteed,
                "to": i.measured_recovery,
            }
        if i.measured_data_loss is not None and i.measured_data_loss != s.rpo_guaranteed:
            change["rpo_guaranteed"] = {"from": s.rpo_guaranteed, "to": i.measured_data_loss}
        if change:
            out.append(
                {
                    "item": str(i.pk),
                    "system": str(s.pk),
                    "code": sspec.code(s.incremental_id),
                    "name": s.name,
                    "changes": change,
                }
            )
    return out


def apply_proposals(t: ContinuityTest, user, item_ids: list) -> int:
    sspec = get_spec("system")
    n = 0
    wanted = {p["item"]: p for p in proposals(t)}
    for iid in item_ids:
        p = wanted.get(str(iid))
        if p is None:
            continue
        system = sspec.model.objects.get(pk=p["system"])
        values = {k: v["to"] for k, v in p["changes"].items()}
        entity_services.update(sspec, system, user, fields=values)
        item = ContinuityTestItem.objects.get(pk=iid)
        entity_services.set_computed(
            get_spec("continuity_test_item"), item, {"proposal_applied": True}, note="proposal"
        )
        n += 1
    return n


def program_proposals(program: ContinuityTestProgram) -> list[dict]:
    """Piani vigenti da testare nell'anno del programma (mai testati o con prossimo test entro fine anno) e non ancora pianificati."""
    end = date(program.year, 12, 31)
    planned = set()
    for t in program.tests.exclude(status="cancelled"):
        planned |= set(linked("test-plan", from_id=t.pk))
    today = timezone.localdate()
    out = []
    for p in ContinuityPlan.objects.filter(status="current").order_by("incremental_id"):
        if p.pk in planned:
            continue
        if p.next_test_date is None or p.next_test_date <= end:
            out.append(
                {
                    "id": str(p.pk),
                    "code": get_spec("continuity_plan").code(p.incremental_id),
                    "name": p.name,
                    "last_test_date": p.last_test_date,
                    "next_test_date": p.next_test_date,
                    "overdue": bool(p.next_test_date and p.next_test_date < today),
                    "never_tested": p.last_test_date is None,
                }
            )
    return out


def plan_test(
    program: ContinuityTestProgram, plan: ContinuityPlan, user, *, test_type: str, planned_date=None
) -> ContinuityTest:
    """Pianifica un test per un piano: ambito (sistemi e attività) preso dal piano."""
    tspec = get_spec("continuity_test")
    t = entity_services.create(
        tspec,
        user,
        name=f"Test {plan.name}",
        fields={"program": str(program.pk), "test_type": test_type, "planned_date": planned_date},
        connections_payload={
            "test-plan": [str(plan.pk)],
            "test-system": [str(x) for x in linked("plan-system", from_id=plan.pk)],
            "test-process": [str(x) for x in linked("plan-process", from_id=plan.pk)],
        },
    )
    return t


# --- copertura (§12.9) e coerenza (§12.7) --------------------------------------------------------------------------------------
def critical_levels() -> set[str]:
    """Criticità «alta» = i due livelli più alti della scala (Medio-alto e Alto)."""
    order = derived.scale_order()
    return set(order[-2:])


def coverage() -> dict:
    pspec = get_spec("process")
    plans = list(ContinuityPlan.objects.order_by("incremental_id"))
    by_act: dict = {}
    for p in plans:
        for aid in linked("plan-process", from_id=p.pk):
            by_act.setdefault(aid, []).append(p)
    crit = critical_levels()
    parent = {a.pk: a.parent_id for a in pspec.model.objects.all()}
    rows = []
    for a in pspec.model.objects.filter(is_leaf=True, status="attiva").order_by("incremental_id"):
        found, cur, direct = {}, a.pk, True
        while cur:
            for p in by_act.get(cur, []):
                found.setdefault(p.pk, (p, "direct" if direct else "ancestor"))
            cur, direct = parent.get(cur), False
        current = [(p, how) for p, how in found.values() if p.status == "current"]
        rows.append(
            {
                "id": str(a.pk),
                "code": pspec.code(a.incremental_id),
                "name": a.name,
                "criticality": a.own_criticality or None,
                "critical": (a.own_criticality or "") in crit,
                "plans": [
                    {
                        "id": str(p.pk),
                        "code": get_spec("continuity_plan").code(p.incremental_id),
                        "via": how,
                        "current": p.status == "current",
                    }
                    for p, how in found.values()
                ],
                "covered": bool(current),
            }
        )
    return {
        "plans": [
            {
                "id": str(p.pk),
                "code": get_spec("continuity_plan").code(p.incremental_id),
                "name": p.name,
                "status": p.status,
            }
            for p in plans
        ],
        "activities": rows,
        "uncovered_critical": sum(1 for r in rows if r["critical"] and not r["covered"]),
    }


def coherence_checks(campaign) -> list[dict]:
    out = []
    for r in coverage()["activities"]:
        if r["critical"] and not r["covered"]:
            out.append(
                {
                    "code": "critical_without_plan",
                    "entity": "process",
                    "id": r["id"],
                    "label": f"{r['code']} {r['name']}",
                }
            )
    today = timezone.localdate()
    pspec = get_spec("continuity_plan")
    for p in ContinuityPlan.objects.filter(status="current", next_test_date__lt=today):
        out.append(
            {
                "code": "plan_test_overdue",
                "entity": "continuity_plan",
                "id": str(p.pk),
                "label": f"{pspec.code(p.incremental_id)} {p.name}",
            }
        )
    # ultimo test eseguito per ogni sistema/attività: tempo di ripristino misurato oltre l'RTO atteso
    latest: dict = {}
    for i in (
        ContinuityTestItem.objects.filter(test__status__in=("executed", "closed"))
        .select_related("test", "system", "activity")
        .order_by("test__executed_date", "created_at")
    ):
        latest[(i.system_id, i.activity_id)] = i
    for i in latest.values():
        if (
            i.measured_recovery is not None
            and i.expected_rto is not None
            and i.measured_recovery > i.expected_rto
        ):
            tgt = i.system or i.activity
            out.append(
                {
                    "code": "last_test_exceeds_rto",
                    "entity": "system" if i.system_id else "process",
                    "id": str(tgt.pk),
                    "label": tgt.name,
                    "guaranteed": i.measured_recovery,
                    "rto": i.expected_rto,
                }
            )
    return out


# --- promemoria --------------------------------------------------------------------------------------------------------------
def _recipients(obj) -> list:
    users = list(obj.responsible_users.filter(is_active=True))
    return users or list(User.objects.filter(is_active=True, role="ciso"))


def reminders(day: date | None = None) -> None:
    """Piani da testare (prossimo test entro 30 giorni o scaduto) e test pianificati a 7 giorni, una volta ciascuno."""
    day = day or timezone.localdate()
    pspec = get_spec("continuity_plan")
    for p in ContinuityPlan.objects.filter(
        status="current", next_test_date__isnull=False, test_due_notified_at__isnull=True
    ):
        if (p.next_test_date - day).days <= 30:
            ContinuityPlan.objects.filter(pk=p.pk).update(test_due_notified_at=day)
            late = p.next_test_date < day
            for u in _recipients(p):
                notify(
                    u,
                    "overdue" if late else "due_soon",
                    title={
                        "it": f"Piano {pspec.code(p.incremental_id)} da testare{' (scaduto)' if late else f' entro il {p.next_test_date:%d/%m/%Y}'}",
                        "en": f"Plan {pspec.code(p.incremental_id)} to be tested{' (overdue)' if late else f' by {p.next_test_date:%Y-%m-%d}'}",
                    },
                    link=f"/bcm/plans?open={p.pk}",
                )
    for t in ContinuityTest.objects.filter(
        status="planned", planned_date__isnull=False, soon_notified_at__isnull=True
    ):
        if 0 <= (t.planned_date - day).days <= 7:
            ContinuityTest.objects.filter(pk=t.pk).update(soon_notified_at=day)
            for u in _recipients(t):
                notify(
                    u,
                    "due_soon",
                    title={
                        "it": f"Test {t.code} il {t.planned_date:%d/%m/%Y}",
                        "en": f"Test {t.code} on {t.planned_date:%Y-%m-%d}",
                    },
                    link=f"/bcm/tests?open={t.pk}",
                )


@job("bcm.test_reminders")
def test_reminders_job(payload=None):
    reminders()


register_schedule("bcm.test_reminders", "bcm.test_reminders", at_time=time(7, 50))
