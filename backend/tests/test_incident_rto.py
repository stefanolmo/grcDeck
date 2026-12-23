"""4.2d — indisponibilità oltre l'RTO → incidente da notificare (§10.5) e avvisi."""

from datetime import UTC, datetime

import pytest

from apps.bcm import calculations as calc
from apps.bcm import derived
from apps.entities import services as entity_services
from apps.entities.registry import get_spec
from apps.incidents import rto
from apps.incidents.models import Incident, IncidentActivityImpact, IncidentNotification
from apps.notifications.models import Notification
from tests.conftest import make_user
from tests.supply_helpers import client

pytestmark = pytest.mark.django_db
INC = "/api/incidents/incidents/"
IMP = "/api/incidents/activity-impacts/"
ACT = "/api/inventory/activities/"
SYS = "/api/inventory/systems/"


def t(d, h, m=0):
    return datetime(2027, 3, d, h, m, tzinfo=UTC)


W = [
    {
        "label": "Mercato",
        "weekdays": [0, 1, 2, 3, 4],
        "time_from": "08:00",
        "time_to": "12:00",
        "rto": 30,
        "rto_rationale": "x",
    }
]
NIGHT = [
    {
        "label": "Notte",
        "weekdays": [4],
        "time_from": "22:00",
        "time_to": "06:00",
        "rto": 15,
        "rto_rationale": "x",
    }
]


# --- RTO applicabile (funzione pura) --------------------------------------------------------------------------------------------
def test_applicable_rto_single_windows_and_outside():
    assert calc.applicable_rto(True, 90, None, [], t(1, 7), t(1, 9))[0] == 90
    # lunedì 1 marzo 2027: 07:30–07:50 tutto fuori fascia → RTO fuori fascia
    rto_, basis = calc.applicable_rto(False, None, 240, W, t(1, 7, 30), t(1, 7, 50))
    assert rto_ == 240 and basis["outside"] is True and basis["windows"] == []
    # attraversa l'inizio della fascia: il minimo tra fascia e fuori fascia
    rto_, basis = calc.applicable_rto(False, None, 240, W, t(1, 7, 30), t(1, 8, 10))
    assert rto_ == 30 and basis["windows"] == ["Mercato"] and basis["outside"] is True
    # tutta dentro la fascia
    rto_, basis = calc.applicable_rto(False, None, 240, W, t(1, 9), t(1, 9, 10))
    assert rto_ == 30 and basis["outside"] is False
    # istante singolo fuori fascia / sabato
    assert calc.applicable_rto(False, None, 240, W, t(1, 13), t(1, 13))[0] == 240
    assert calc.applicable_rto(False, None, 240, W, t(6, 9), t(6, 10))[0] == 240
    # fascia senza RTO fuori fascia: conta solo la fascia toccata
    assert calc.applicable_rto(False, None, None, W, t(1, 7, 30), t(1, 8, 10))[0] == 30
    assert calc.applicable_rto(False, None, None, W, t(1, 13), t(1, 14))[0] is None


def test_applicable_rto_across_midnight_and_week_boundary():
    # venerdì 5 marzo 23:00 → sabato 6 marzo 01:00 dentro la fascia 22:00–06:00 di venerdì
    rto_, basis = calc.applicable_rto(False, None, 240, NIGHT, t(5, 23), t(6, 1))
    assert rto_ == 15 and basis["outside"] is False
    # sabato 05:30 → 06:30: finisce la fascia di venerdì e inizia l'orario normale
    rto_, basis = calc.applicable_rto(False, None, 240, NIGHT, t(6, 5, 30), t(6, 6, 30))
    assert rto_ == 15 and basis["outside"] is True
    # sabato sera: la fascia è solo del venerdì
    assert calc.applicable_rto(False, None, 240, NIGHT, t(6, 23), t(7, 1))[0] == 240
    # più giorni: tocca la notte del venerdì in mezzo
    assert calc.applicable_rto(False, None, 240, NIGHT, t(5, 12), t(6, 12))[0] == 15


# --- scenario ----------------------------------------------------------------------------------------------------------------------
@pytest.fixture
def adm(admin_user):
    return client(admin_user)


def set_bia(pid, **values):
    spec = get_spec("process")
    entity_services.set_computed(spec, spec.model.objects.get(pk=pid), values, note="test")
    derived.recompute_nodes()


def mk_act(adm, name, **bia):
    pid = adm.post(ACT, {"name": name}, format="json").data["id"]
    if bia:
        set_bia(pid, **bia)
    return pid


def mk_incident(adm, **fields):
    body = {"name": "Interruzione SCADA", "fields": {"detected_at": t(1, 6).isoformat(), **fields}}
    r = adm.post(INC, body, format="json")
    assert r.status_code == 201, r.data
    return r.data


def impact(adm, inc, act, start, end=None, expect=201):
    body = {
        "fields": {
            "incident": inc,
            "activity": act,
            "outage_start": start.isoformat(),
            "outage_end": end.isoformat() if end else None,
        }
    }
    r = adm.post(IMP, body, format="json")
    assert r.status_code == expect, r.data
    return r.data


def test_impact_computes_rto_breach_and_validates_dates(adm):
    a = mk_act(adm, "Telecontrollo", sl_homogeneous=True, rto_single=60, rto_reference=60, rpo=10)
    inc = mk_incident(adm)
    done = impact(adm, inc["id"], a, t(1, 9), t(1, 10, 30))
    f = done["fields"]
    assert (
        done["name"] == "Telecontrollo" and f["applicable_rto"] == 60 and f["rto_breached"] is True
    )
    assert f["rto_breach_at"].startswith("2027-03-01T10:00") and f["rto_basis"]["basis"] == "single"
    fast = impact(
        adm,
        inc["id"],
        mk_act(adm, "Altro", sl_homogeneous=True, rto_single=120, rto_reference=120),
        t(1, 9),
        t(1, 10),
    )
    assert fast["fields"]["rto_breached"] is False
    bad = adm.post(
        IMP,
        {
            "fields": {
                "incident": inc["id"],
                "activity": a,
                "outage_start": t(1, 10).isoformat(),
                "outage_end": t(1, 9).isoformat(),
            }
        },
        format="json",
    )
    assert bad.status_code == 400 and bad.data["code"] == "outage_dates_invalid"
    # attività senza RTO: nessun superamento
    none = impact(adm, inc["id"], mk_act(adm, "Senza BIA"), t(1, 9), t(1, 20))
    assert none["fields"]["applicable_rto"] is None and none["fields"]["rto_breached"] is False
    # un incidente chiuso non si tocca
    Incident.objects.filter(pk=inc["id"]).update(status="closed")
    assert adm.delete(f"{IMP}{done['id']}/").status_code == 409


def test_breach_proposes_significance_notifies_once_and_applies_only_on_confirmation(adm):
    ciso = make_user("ciso@example.com", "ciso")
    a = mk_act(adm, "Telecontrollo", sl_homogeneous=True, rto_single=60, rto_reference=60)
    inc = mk_incident(adm)
    impact(adm, inc["id"], a, t(1, 9), t(1, 11))  # concluso: 2 h > 60 min
    state = adm.get(f"{INC}{inc['id']}/").data["fields"]["rto_proposal"]
    p = state["proposal"]
    assert (
        p["activity"] == "Telecontrollo"
        and p["rto"] == 60
        and p["breach_at"].startswith("2027-03-01T10:00")
    )
    assert "oltre l'RTO di 1 h" in p["rationale"] and p["awareness_at"].startswith(
        "2027-03-01T10:00"
    )  # max(detected_at, breach_at)
    assert Notification.objects.filter(user=ciso, kind="rto_breach").count() == 1
    # la proposta NON si applica da sola
    f = adm.get(f"{INC}{inc['id']}/").data["fields"]
    assert f["significant_nis"] is False
    rto.evaluate(Incident.objects.get(pk=inc["id"]))
    assert Notification.objects.filter(user=ciso, kind="rto_breach").count() == 1  # una sola volta
    # solo chi può modificare l'incidente conferma
    viewer = client(make_user("v@example.com", "viewer"))
    assert viewer.post(
        f"/api/incidents/incidents/{inc['id']}/rto-proposal/", {"action": "apply"}, format="json"
    ).status_code in (403, 404)
    r = adm.post(
        f"/api/incidents/incidents/{inc['id']}/rto-proposal/", {"action": "apply"}, format="json"
    )
    assert r.status_code == 200 and r.data["significant_nis"] is True
    f = adm.get(f"{INC}{inc['id']}/").data["fields"]
    assert (
        f["significant_nis"] is True
        and "oltre l'RTO" in f["significance_rationale"]
        and f["awareness_at"].startswith("2027-03-01T10:00")
    )
    assert IncidentNotification.objects.filter(
        incident_id=inc["id"], regime="nis"
    ).exists()  # parte il countdown NIS
    assert f["rto_proposal"].get("proposal") is None
    assert (
        adm.post(
            f"/api/incidents/incidents/{inc['id']}/rto-proposal/",
            {"action": "apply"},
            format="json",
        ).data["code"]
        == "no_rto_proposal"
    )


def test_dismissed_proposals_do_not_come_back(adm):
    a = mk_act(adm, "Telecontrollo", sl_homogeneous=True, rto_single=60, rto_reference=60)
    inc = mk_incident(adm)
    impact(adm, inc["id"], a, t(1, 9), t(1, 11))
    r = adm.post(
        f"/api/incidents/incidents/{inc['id']}/rto-proposal/", {"action": "dismiss"}, format="json"
    )
    assert r.status_code == 200 and r.data["rto_proposal"].get("proposal") is None
    rto.evaluate(Incident.objects.get(pk=inc["id"]))
    assert adm.get(f"{INC}{inc['id']}/").data["fields"]["rto_proposal"].get("proposal") is None
    # un'altra attività oltre l'RTO riapre la proposta
    b = mk_act(adm, "Reportistica", sl_homogeneous=True, rto_single=30, rto_reference=30)
    impact(adm, inc["id"], b, t(1, 9), t(1, 11))
    assert (
        adm.get(f"{INC}{inc['id']}/").data["fields"]["rto_proposal"]["proposal"]["activity"]
        == "Reportistica"
    )


def test_ongoing_outage_warns_before_the_breach_then_proposes(adm):
    ciso = make_user("ciso@example.com", "ciso")
    a = mk_act(adm, "Telecontrollo", sl_homogeneous=True, rto_single=60, rto_reference=60)
    inc = mk_incident(adm)
    imp = impact(adm, inc["id"], a, t(1, 9))  # in corso
    assert imp["fields"]["rto_breached"] is False and imp["fields"]["outage_end"] is None
    rto.watch(t(1, 9, 20))  # mancano 40 minuti: nessun avviso
    assert Notification.objects.filter(user=ciso, kind="rto_breach").count() == 0
    rto.watch(t(1, 9, 40))  # mancano 20 minuti: avviso prima del superamento
    rto.watch(t(1, 9, 45))
    notes = Notification.objects.filter(user=ciso, kind="rto_breach")
    assert notes.count() == 1 and "Superamento RTO tra 20 minuti" in notes[0].title["it"]
    assert adm.get(f"{INC}{inc['id']}/").data["fields"]["rto_proposal"].get("proposal") is None
    rto.watch(t(1, 10, 5))  # superato: proposta + avviso
    assert adm.get(f"{INC}{inc['id']}/").data["fields"]["rto_proposal"]["proposal"]["rto"] == 60
    assert Notification.objects.filter(user=ciso, kind="rto_breach").count() == 2
    # concluderla riallinea i valori
    r = adm.patch(
        f"{IMP}{imp['id']}/", {"fields": {"outage_end": t(1, 9, 30).isoformat()}}, format="json"
    )
    assert r.data["fields"]["rto_breached"] is False


def test_rto_shrinks_as_the_outage_reaches_a_critical_window(adm):
    a = mk_act(
        adm, "Offerte", sl_homogeneous=False, rto_outside=240, critical_windows=W, rto_reference=30
    )
    inc = mk_incident(adm, detected_at=t(1, 5).isoformat())
    imp = impact(adm, inc["id"], a, t(1, 6))  # lunedì 06:00, in corso: fuori fascia → RTO 240
    assert imp["fields"]["applicable_rto"] == 240
    obj = IncidentActivityImpact.objects.get(pk=imp["id"])
    rto.refresh(obj, t(1, 8, 30))  # ora tocca la fascia 08:00–12:00 → min(30, 240)
    obj.refresh_from_db()
    assert (
        obj.applicable_rto == 30
        and obj.rto_breached is True
        and obj.rto_basis["windows"] == ["Mercato"]
    )


def test_suggestions_come_from_the_systems_involved_and_skip_registered_activities(adm):
    a = mk_act(adm, "Telecontrollo", rto_reference=45, rpo=10)
    b = mk_act(adm, "Reportistica", rto_reference=600, rpo=60)
    s = adm.post(
        SYS,
        {
            "name": "SCADA",
            "fields": {"system_type": "SOFTWARE"},
            "connections": {"system-process": [a, b]},
        },
        format="json",
    ).data["id"]
    inc = adm.post(
        INC,
        {
            "name": "x",
            "fields": {"detected_at": t(1, 6).isoformat()},
            "connections": {"incident-system": [s]},
        },
        format="json",
    ).data
    sug = adm.get(f"/api/incidents/incidents/{inc['id']}/impact-suggestions/").data["results"]
    assert [x["name"] for x in sug] == ["Telecontrollo", "Reportistica"] and sug[0]["via"] == [
        "SCADA"
    ]  # per RTO crescente
    impact(adm, inc["id"], a, t(1, 9), t(1, 9, 20))
    assert [
        x["name"]
        for x in adm.get(f"/api/incidents/incidents/{inc['id']}/impact-suggestions/").data[
            "results"
        ]
    ] == ["Reportistica"]


def test_already_significant_incident_gets_no_proposal_and_job_is_scheduled(adm):
    from apps.jobs import runner
    from apps.jobs.models import Schedule

    a = mk_act(adm, "Telecontrollo", sl_homogeneous=True, rto_single=60, rto_reference=60)
    inc = mk_incident(adm, significant_nis=True, significance_rationale="già valutato")
    impact(adm, inc["id"], a, t(1, 9), t(1, 12))
    assert adm.get(f"{INC}{inc['id']}/").data["fields"]["rto_proposal"].get("proposal") is None
    runner.ensure_default_schedules()
    assert Schedule.objects.get(key="incidents.rto_watch").every_seconds == 300
