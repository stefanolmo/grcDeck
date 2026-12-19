import io
from datetime import timedelta

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from django.utils import timezone
from rest_framework.test import APIClient

from apps.jobs import runner
from apps.jobs.models import Job, Schedule
from apps.notifications.models import Notification, NotificationSettings
from apps.policies import diff, extract
from apps.policies import services as pol
from apps.policies.models import Acknowledgement, Distribution, DocumentVersion
from tests.conftest import make_user

pytestmark = pytest.mark.django_db
P = "/api/policies/"


@pytest.fixture(autouse=True)
def _no_default_schedules():
    Schedule.objects.all().delete()


@pytest.fixture
def adm(api, admin_user):
    api.force_authenticate(admin_user)
    return api


def client(user):
    c = APIClient()
    c.force_authenticate(user)
    return c


def docx_bytes(*paragraphs):
    from docx import Document

    d = Document()
    for p in paragraphs:
        d.add_paragraph(p)
    buf = io.BytesIO()
    d.save(buf)
    return buf.getvalue()


def pdf_bytes(text="Politica di sicurezza"):
    """PDF minimo valido con una riga di testo."""
    stream = f"BT /F1 12 Tf 72 720 Td ({text}) Tj ET".encode()
    objs = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >>",
        b"<< /Length " + str(len(stream)).encode() + b" >>\nstream\n" + stream + b"\nendstream",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    ]
    out, offs = b"%PDF-1.4\n", []
    for i, o in enumerate(objs, start=1):
        offs.append(len(out))
        out += f"{i} 0 obj\n".encode() + o + b"\nendobj\n"
    xref = len(out)
    out += f"xref\n0 {len(objs) + 1}\n0000000000 65535 f \n".encode() + b"".join(
        f"{o:010d} 00000 n \n".encode() for o in offs
    )
    out += f"trailer\n<< /Size {len(objs) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF".encode()
    return out


def upload(adm, name, data):
    return adm.post(
        "/api/files/", {"file": SimpleUploadedFile(name, data)}, format="multipart"
    ).data["id"]


def mk_doc(adm, doc_type="POL", name="Politica di sicurezza", **extra):
    fields = {"doc_type": doc_type, **extra.pop("fields", {})}
    r = adm.post(P + "documents/", {"name": name, "fields": fields, **extra}, format="json")
    assert r.status_code == 201, r.data
    return r.data


def mk_version(adm, doc, number=None, notes="Prima emissione", file=None, expect=201):
    body = {
        "fields": {
            "document": doc["id"],
            "number": number or pol.next_number(type(pol_doc(doc))(), False)
            if False
            else (number or "1.0"),
            "change_notes": notes,
            **({"file": [file]} if file else {}),
        }
    }
    r = adm.post(P + "versions/", body, format="json")
    assert r.status_code == expect, r.data
    return r.data


def pol_doc(d):
    from apps.policies.models import Document

    return Document


def go(c, vid, to, note="", **kw):
    return c.post(f"{P}versions/{vid}/transition/", {"to": to, "note": note, **kw}, format="json")


def publish_organs(adm, vid, date="2027-03-01"):
    ref = upload(adm, "verbale.pdf", pdf_bytes("verbale"))
    return adm.post(
        f"{P}versions/{vid}/publish/",
        {"approval_date": date, "resolution_reference": "CdA 01/03/2027", "resolution_file": [ref]},
        format="json",
    )


def to_approval(adm, vid):
    assert go(adm, vid, "in_review").status_code == 200
    r = go(adm, vid, "in_approval")
    assert r.status_code == 200, r.data
    return r


def org(adm, name, parent=None):
    conns = {"organization-children__rev": [parent]} if parent else {}
    return adm.post(
        "/api/inventory/organizations/",
        {"name": name, "custom_fields": {"kind": "department"}, "connections": conns},
        format="json",
    ).data


def person(adm, name, unit, user=None):
    f = {"user": str(user.pk)} if user else {}
    return adm.post(
        "/api/inventory/people/",
        {"name": name, "fields": f, "connections": {"person-organization": [unit["id"]]}},
        format="json",
    ).data


def with_targets(adm, doc, *units):
    adm.patch(
        f"{P}documents/{doc['id']}/",
        {"connections": {"document-target-unit": [u["id"] for u in units]}},
        format="json",
    )


# --- calcoli puri -----------------------------------------------------------------------------------------------------
def test_diff_blocks_and_summary():
    a = "uno\ndue\ntre\nquattro"
    b = "uno\nDUE\ntre\nquattro\ncinque"
    blocks = diff.compare_texts(a, b)
    assert [x["op"] for x in blocks] == ["equal", "replace", "equal", "insert"]
    assert blocks[1] == {"op": "replace", "a": ["due"], "b": ["DUE"]}
    assert diff.summary(blocks) == {"added": 2, "removed": 1, "unchanged": 3}
    assert diff.compare_texts("x", "x") == [{"op": "equal", "a": ["x"], "b": ["x"]}]
    assert diff.compare_texts("", "") == []


def test_version_number_ordering_is_numeric_not_alphabetical():
    assert pol.number_key("1.10") > pol.number_key("1.9") and pol.number_key(
        "2.0"
    ) > pol.number_key("1.99")


def test_extract_docx_pdf_and_rejections():
    assert extract.extract(docx_bytes("Primo", "Secondo"), "a.docx") == "Primo\nSecondo"
    assert "Politica di sicurezza" in extract.extract(pdf_bytes(), "a.pdf")
    with pytest.raises(extract.Unsupported):
        extract.extract(b"solo testo", "a.txt")
    with pytest.raises(Exception):  # noqa: B017 — PDF malformato
        extract.extract(b"%PDF-1.4 rotto", "a.pdf")


# --- documento e numerazione -----------------------------------------------------------------------------------------------
def test_codes_per_type_defaults_and_type_is_immutable(adm):
    a, b, c = (
        mk_doc(adm, "POL"),
        mk_doc(adm, "POL", "Altra politica"),
        mk_doc(adm, "PRO", "Procedura"),
    )
    assert (a["fields"]["code"], b["fields"]["code"], c["fields"]["code"]) == (
        "POL-001",
        "POL-002",
        "PRO-001",
    )
    assert a["fields"]["review_period_months"] == 12 and a["fields"]["status"] == "draft"
    assert (
        adm.patch(f"{P}documents/{a['id']}/", {"fields": {"doc_type": "PRO"}}, format="json").data[
            "code"
        ]
        == "doc_type_immutable"
    )
    assert (
        adm.post(
            P + "documents/", {"name": "x", "fields": {"doc_type": "BOH"}}, format="json"
        ).status_code
        == 400
    )
    assert adm.get(P + "documents/", {"search": "POL-002"}).data["count"] == 1
    r = adm.patch(
        f"{P}documents/{a['id']}/",
        {"fields": {"policy_areas": ["a", "b"], "review_period_months": 6}},
        format="json",
    )
    assert (
        r.data["fields"]["policy_areas"] == ["a", "b"]
        and r.data["fields"]["review_period_months"] == 6
    )


def test_next_number_and_version_rules(adm):
    d = mk_doc(adm)
    assert adm.get(f"{P}documents/{d['id']}/next-number/").data["number"] == "1.0"
    v1 = mk_version(adm, d)
    assert v1["name"] == "POL-001 v1.0" and v1["fields"]["status"] == "draft"
    assert (
        adm.post(
            P + "versions/",
            {"fields": {"document": d["id"], "number": "1.1", "change_notes": "x"}},
            format="json",
        ).data["code"]
        == "version_in_flight"
    )
    assert adm.get(f"{P}documents/{d['id']}/next-number/").data["number"] == "1.1"
    assert adm.get(f"{P}documents/{d['id']}/next-number/", {"major": "1"}).data["number"] == "2.0"


def test_version_validation_notes_format_single_file_and_increasing(adm):
    d = mk_doc(adm)

    def bad(**f):
        return adm.post(P + "versions/", {"fields": {"document": d["id"], **f}}, format="json")

    assert bad(number="1.0").data["field"] == "change_notes"  # campo obbligatorio
    assert bad(number="uno", change_notes="x").data["code"] == "version_number_invalid"
    f1, f2 = upload(adm, "a.docx", docx_bytes("a")), upload(adm, "b.docx", docx_bytes("b"))
    assert bad(number="1.0", change_notes="x", file=[f1, f2]).data["code"] == "version_single_file"
    assert bad(number="1.0", change_notes="  ").status_code == 400
    v = mk_version(adm, d, "1.0")
    to_approval_ready = adm.patch(
        f"{P}versions/{v['id']}/", {"fields": {"file": [f1]}}, format="json"
    )
    assert to_approval_ready.status_code == 200
    publish_organs_helper = to_approval(adm, v["id"])
    assert publish_organs_helper.status_code == 200
    assert publish_organs(adm, v["id"]).status_code == 200
    assert bad(number="1.0", change_notes="x").data["code"] == "version_number_not_increasing"
    assert bad(number="0.9", change_notes="x").data["code"] == "version_number_not_increasing"
    assert bad(number="1.1", change_notes="x").status_code == 201


# --- estrazione del testo (job) e confronto ---------------------------------------------------------------------------------------
def make_published(adm, doc, number, data, name="f.docx", date="2027-03-01"):
    fid = upload(adm, name, data)
    v = mk_version(adm, doc, number, notes=f"modifiche {number}", file=fid)
    to_approval(adm, v["id"])
    r = publish_organs(adm, v["id"], date)
    assert r.status_code == 200, r.data
    return v


def test_text_extraction_runs_in_the_worker_and_is_not_exposed_by_the_api(adm):
    d = mk_doc(adm)
    fid = upload(adm, "politica.docx", docx_bytes("Articolo 1", "Articolo 2"))
    v = mk_version(adm, d, "1.0", file=fid)
    assert v["fields"]["extraction_status"] == "pending"
    assert Job.objects.filter(kind="policies.extract_text").count() == 1
    runner.run_due()
    row = DocumentVersion.objects.get(pk=v["id"])
    assert row.extraction_status == "done" and row.extracted_text == "Articolo 1\nArticolo 2"
    got = adm.get(f"{P}versions/{v['id']}/").data
    assert got["fields"]["extraction_status"] == "done" and "Articolo" not in str(got)
    # cambiando il file si rilegge
    adm.patch(
        f"{P}versions/{v['id']}/",
        {"fields": {"file": [upload(adm, "p2.pdf", pdf_bytes("Nuovo testo"))]}},
        format="json",
    )
    assert DocumentVersion.objects.get(pk=v["id"]).extraction_status == "pending"
    runner.run_due()
    assert "Nuovo testo" in DocumentVersion.objects.get(pk=v["id"]).extracted_text


@pytest.mark.parametrize(
    "name,data,expected",
    [
        ("note.txt", b"testo semplice", "unsupported"),
        ("rotto.pdf", b"%PDF-1.4 rotto", "failed"),
        ("vuoto.pdf", pdf_bytes(""), "empty"),
    ],
)
def test_extraction_outcomes(adm, name, data, expected):
    d = mk_doc(adm)
    v = mk_version(adm, d, "1.0", file=upload(adm, name, data))
    runner.run_due()
    assert DocumentVersion.objects.get(pk=v["id"]).extraction_status == expected


def test_compare_two_versions_with_notes(adm):
    d = mk_doc(adm)
    make_published(adm, d, "1.0", docx_bytes("Scopo", "Regole base", "Chiusura"))
    make_published(
        adm,
        d,
        "1.1",
        docx_bytes("Scopo", "Regole aggiornate", "Chiusura", "Allegato"),
        name="g.docx",
    )
    runner.run_due()
    r = adm.get(f"{P}documents/{d['id']}/compare/", {"a": "1.0", "b": "1.1"}).data
    assert (
        r["available"] and r["a"]["notes"] == "modifiche 1.0" and r["b"]["notes"] == "modifiche 1.1"
    )
    assert [b["op"] for b in r["blocks"]] == ["equal", "replace", "equal", "insert"] and r[
        "summary"
    ] == {"added": 2, "removed": 1, "unchanged": 2}
    assert adm.get(f"{P}documents/{d['id']}/compare/", {"a": "1.0", "b": "9.9"}).status_code == 404


def test_compare_unavailable_when_text_is_missing(adm):
    d = mk_doc(adm)
    make_published(adm, d, "1.0", b"testo semplice", name="n.txt")
    make_published(adm, d, "1.1", docx_bytes("x"))
    runner.run_due()
    r = adm.get(f"{P}documents/{d['id']}/compare/", {"a": "1.0", "b": "1.1"}).data
    assert r["available"] is False and r["blocks"] == [] and r["a"]["extraction"] == "unsupported"


# --- ciclo di vita: tipi con approvazione degli Organi -----------------------------------------------------------------------------
def test_lifecycle_with_organs_approval_mirrors_on_the_document(adm):
    d = mk_doc(adm)
    fid = upload(adm, "p.docx", docx_bytes("testo"))
    v = mk_version(adm, d, "1.0")
    assert adm.get(f"{P}documents/{d['id']}/").data["fields"]["status"] == "draft"
    assert go(adm, v["id"], "in_review").status_code == 200
    assert adm.get(f"{P}documents/{d['id']}/").data["fields"]["status"] == "in_review"
    r = go(adm, v["id"], "in_approval")
    assert r.data["code"] == "version_needs_file_and_notes"  # senza file non si può
    adm.patch(f"{P}versions/{v['id']}/", {"fields": {"file": [fid]}}, format="json")
    assert go(adm, v["id"], "in_approval").status_code == 200
    assert adm.get(f"{P}documents/{d['id']}/").data["fields"]["status"] == "in_approval"
    assert (
        adm.patch(f"{P}versions/{v['id']}/", {"fields": {"change_notes": "x"}}, format="json").data[
            "code"
        ]
        == "entity_locked"
    )
    # le delibere degli Organi vanno registrate
    assert go(adm, v["id"], "published").data["code"] == "approval_data_required"
    reg = adm.post(
        f"{P}versions/{v['id']}/publish/",
        {"approval_date": "2027-03-01", "resolution_reference": "CdA"},
        format="json",
    )
    assert reg.data["code"] == "approval_data_required"  # manca il verbale
    ok = publish_organs(adm, v["id"], "2027-03-01")
    assert ok.status_code == 200 and ok.data["status"] == "published"
    f = adm.get(f"{P}versions/{v['id']}/").data["fields"]
    assert (
        f["approved_at"] == "2027-03-01"
        and f["resolution_reference"] == "CdA 01/03/2027"
        and len(f["resolution_file"]) == 1
        and f["published_at"]
    )
    doc = adm.get(f"{P}documents/{d['id']}/").data["fields"]
    assert doc["status"] == "published" and doc["current_version"]["name"] == "POL-001 v1.0"
    assert doc["next_review_date"] == "2028-03-01"  # approvazione + 12 mesi


def test_new_version_keeps_the_old_one_in_force_until_published_then_supersedes_it(adm):
    d = mk_doc(adm)
    v1 = make_published(adm, d, "1.0", docx_bytes("uno"))
    v2 = mk_version(
        adm, d, "1.1", notes="aggiornamento", file=upload(adm, "b.docx", docx_bytes("due"))
    )
    doc = adm.get(f"{P}documents/{d['id']}/").data["fields"]
    assert (
        doc["status"] == "draft" and doc["current_version"]["name"] == "POL-001 v1.0"
    )  # in vigore la 1.0, bozza in corso
    assert adm.get(f"{P}versions/{v1['id']}/").data["fields"]["status"] == "published"
    to_approval(adm, v2["id"])
    assert adm.get(f"{P}documents/{d['id']}/").data["fields"]["status"] == "in_approval"
    publish_organs(adm, v2["id"], "2027-09-01")
    assert adm.get(f"{P}versions/{v1['id']}/").data["fields"]["status"] == "superseded"
    doc = adm.get(f"{P}documents/{d['id']}/").data["fields"]
    assert (
        doc["status"] == "published"
        and doc["current_version"]["name"] == "POL-001 v1.1"
        and doc["next_review_date"] == "2028-09-01"
    )


def test_rejection_returns_to_draft_and_withdrawal_retires_published_versions(adm):
    d = mk_doc(adm)
    v = mk_version(adm, d, "1.0", file=upload(adm, "p.docx", docx_bytes("t")))
    to_approval(adm, v["id"])
    assert go(adm, v["id"], "draft").data["code"] == "transition_note_required"
    assert go(adm, v["id"], "draft", "mancano gli allegati").status_code == 200
    to_approval(adm, v["id"])
    publish_organs(adm, v["id"])
    w = adm.post(f"{P}documents/{d['id']}/transition/", {"to": "withdrawn"}, format="json")
    assert w.data["code"] == "transition_note_required"
    w = adm.post(
        f"{P}documents/{d['id']}/transition/",
        {"to": "withdrawn", "note": "sostituito da un altro documento"},
        format="json",
    )
    assert w.status_code == 200 and w.data["fields"]["status"] == "withdrawn"
    assert adm.get(f"{P}versions/{v['id']}/").data["fields"]["status"] == "withdrawn"
    assert (
        adm.patch(f"{P}documents/{d['id']}/", {"name": "x"}, format="json").data["code"]
        == "entity_locked"
    )
    assert (
        adm.post(
            P + "versions/",
            {"fields": {"document": d["id"], "number": "1.1", "change_notes": "x"}},
            format="json",
        ).data["code"]
        == "document_withdrawn"
    )


# --- ciclo di vita: approvatore di funzione --------------------------------------------------------------------------------------------------
def test_function_head_approves_in_app_only_the_designated_user(adm):
    head = make_user("head@example.com", "contributor")
    other = make_user("ciso@example.com", "ciso")
    d = mk_doc(adm, "PRO", "Procedura accessi")
    v = mk_version(adm, d, "1.0", file=upload(adm, "p.docx", docx_bytes("proc")))
    assert go(adm, v["id"], "in_review").status_code == 200
    assert go(adm, v["id"], "in_approval").data["code"] == "document_approver_required"
    adm.patch(f"{P}documents/{d['id']}/", {"fields": {"approver": str(head.pk)}}, format="json")
    assert go(adm, v["id"], "in_approval").status_code == 200
    assert Notification.objects.filter(user=head, kind="approval_requested").count() == 1
    # un altro con il permesso `approve` generale non può approvare al posto del responsabile designato
    r = client(other).post(f"{P}versions/{v['id']}/publish/", {}, format="json")
    assert r.status_code == 403 and r.data["code"] == "only_designated_approver"
    c = client(type(head).objects.get(pk=head.pk))
    assert c.get(f"{P}versions/{v['id']}/").status_code == 200
    # può respingere (con nota) e approvare, anche senza il permesso `approve` generale
    assert go(c, v["id"], "draft").data["code"] == "transition_note_required"
    assert go(c, v["id"], "draft", "rivedere il punto 3").status_code == 200
    assert (
        go(adm, v["id"], "in_review").status_code == 200
        and go(adm, v["id"], "in_approval").status_code == 200
    )
    r = c.post(f"{P}versions/{v['id']}/publish/", {}, format="json")
    assert r.status_code == 200 and r.data["status"] == "published"
    f = adm.get(f"{P}versions/{v['id']}/").data["fields"]
    assert (
        f["approved_by"] == str(head.pk)
        and f["approved_at"] == timezone.localdate().isoformat()
        and not f["resolution_reference"]
    )


def test_designated_approver_without_view_permission_cannot_act(adm):
    head = (
        make_user("noview@example.com", "custom_noview")
        if False
        else make_user("nv@example.com", "contributor")
    )
    d = mk_doc(adm, "PRO", "P")
    adm.patch(f"{P}documents/{d['id']}/", {"fields": {"approver": str(head.pk)}}, format="json")
    v = mk_version(adm, d, "1.0", file=upload(adm, "p.docx", docx_bytes("x")))
    to_approval(adm, v["id"])
    adm.put(
        "/api/roles/contributor/permissions/",
        {"permissions": {"document_version": []}},
        format="json",
    )
    c = client(type(head).objects.get(pk=head.pk))
    r = c.post(f"{P}versions/{v['id']}/publish/", {}, format="json")
    assert r.status_code in (403, 404)  # non lo vede: non può approvare


# --- diffusione e prese visione -----------------------------------------------------------------------------------------------------------------
def setup_distribution(adm):
    root, sub, other = org(adm, "Direzione"), None, org(adm, "Amministrazione")
    sub = org(adm, "Reparto IT", parent=root["id"])
    users = {n: make_user(f"{n}@example.com") for n in ("anna", "bruno", "carla", "dario", "elena")}
    person(adm, "Anna", root, users["anna"])
    person(adm, "Bruno", sub, users["bruno"])  # in un'unità subordinata
    person(adm, "Carla", other, users["carla"])
    person(adm, "Dario", sub, users["dario"])  # utente disattivato
    users["dario"].is_active = False
    users["dario"].save()
    person(adm, "Senza utente", root)
    p_two = person(adm, "Elena", root, users["elena"])
    adm.patch(
        f"/api/inventory/people/{p_two['id']}/",
        {"connections": {"person-organization": [root["id"], other["id"]]}},
        format="json",
    )  # in due unità
    return root, sub, other, users


def test_recipients_include_subunits_dedupe_and_report_unreachable_people(adm):
    root, sub, other, users = setup_distribution(adm)
    d = mk_doc(adm)
    with_targets(adm, d, root, other)
    make_published(adm, d, "1.0", docx_bytes("t"))
    dist = Distribution.objects.get()
    assert dist.recipients == 4  # anna, bruno (subordinata), carla, elena (una sola volta)
    assert dist.unreachable == ["Dario", "Senza utente"]
    assert {u["name"] for u in dist.units} == {"Direzione", "Amministrazione"}
    assert set(Acknowledgement.objects.values_list("user__email", flat=True)) == {
        f"{n}@example.com" for n in ("anna", "bruno", "carla", "elena")
    }
    assert Notification.objects.filter(kind="acknowledgement_requested").count() == 4


def test_document_without_target_units_records_an_empty_distribution(adm):
    d = mk_doc(adm)
    make_published(adm, d, "1.0", docx_bytes("t"))
    dist = Distribution.objects.get()
    assert dist.recipients == 0 and dist.units == [] and Acknowledgement.objects.count() == 0


def test_acknowledgement_flow_open_then_confirm_and_isolation(adm):
    root, sub, other, users = setup_distribution(adm)
    d = mk_doc(adm)
    with_targets(adm, d, root)
    make_published(adm, d, "1.0", docx_bytes("contenuto del documento"))
    anna = client(users["anna"])
    mine = anna.get(P + "my-acknowledgements/").data
    assert (
        len(mine["pending"]) == 1
        and mine["pending"][0]["document"]["code"] == "POL-001"
        and mine["done"] == []
    )
    aid = mine["pending"][0]["id"]
    assert (
        anna.post(f"{P}acknowledgements/{aid}/confirm/", {}, format="json").data["code"]
        == "ack_not_opened"
    )
    assert (
        client(users["bruno"]).get(f"{P}acknowledgements/{aid}/file/").status_code == 404
    )  # non è la sua
    r = anna.get(f"{P}acknowledgements/{aid}/file/")
    assert (
        r.status_code == 200
        and "attachment" in r["Content-Disposition"]
        and r["X-Content-Type-Options"] == "nosniff"
    )
    assert Acknowledgement.objects.get(pk=aid).opened_at is not None
    assert (
        client(users["bruno"])
        .post(f"{P}acknowledgements/{aid}/confirm/", {}, format="json")
        .status_code
        == 404
    )
    ok = anna.post(f"{P}acknowledgements/{aid}/confirm/", {}, format="json")
    assert ok.status_code == 200 and ok.data["acknowledged_at"]
    again = anna.get(P + "my-acknowledgements/").data
    assert again["pending"] == [] and len(again["done"]) == 1
    assert (
        anna.post(f"{P}acknowledgements/{aid}/confirm/", {}, format="json").status_code == 200
    )  # idempotente


def test_distribution_report_by_unit_and_pending_acks_cancelled_on_supersede(adm):
    root, sub, other, users = setup_distribution(adm)
    d = mk_doc(adm)
    with_targets(adm, d, root, other)
    v1 = make_published(adm, d, "1.0", docx_bytes("uno"))
    a = client(users["anna"])
    aid = a.get(P + "my-acknowledgements/").data["pending"][0]["id"]
    a.get(f"{P}acknowledgements/{aid}/file/")
    a.post(f"{P}acknowledgements/{aid}/confirm/", {}, format="json")
    rep = adm.get(f"{P}documents/{d['id']}/distribution/").data[0]
    assert (
        rep["version"] == "1.0"
        and rep["total"] == 4
        and rep["read"] == 1
        and rep["percentage"] == 25
    )
    by = {u["unit"]: u for u in rep["by_unit"]}
    assert (
        by["Direzione"]["total"] == 3
        and by["Direzione"]["read"] == 1
        and by["Amministrazione"]["total"] == 2
    )  # Elena in due unità
    assert rep["distributions"][0]["unreachable"] == ["Dario", "Senza utente"]
    make_published(adm, d, "1.1", docx_bytes("due"), name="b.docx", date="2027-09-01")
    assert (
        Acknowledgement.objects.filter(version_id=v1["id"], cancelled_at__isnull=False).count() == 3
    )  # chi non aveva letto
    assert Acknowledgement.objects.filter(version__number="1.1").count() == 4
    assert (
        client(users["bruno"]).get(P + "my-acknowledgements/").data["pending"][0]["version"]
        == "1.1"
    )
    # ritirando il documento decadono anche quelle della nuova versione
    adm.post(
        f"{P}documents/{d['id']}/transition/",
        {"to": "withdrawn", "note": "ritirato"},
        format="json",
    )
    assert client(users["bruno"]).get(P + "my-acknowledgements/").data["pending"] == []


# --- solleciti e revisioni ---------------------------------------------------------------------------------------------------------------------------
def test_ack_reminders_are_sent_weekly_until_read(adm):
    root, sub, other, users = setup_distribution(adm)
    d = mk_doc(adm)
    with_targets(adm, d, other)
    make_published(adm, d, "1.0", docx_bytes("x"))
    NotificationSettings.objects.update_or_create(pk=1, defaults={"ack_reminder_days": 7})
    Notification.objects.all().delete()
    pol.reminders_job({})
    assert Notification.objects.count() == 0  # appena creata: nessun sollecito
    Acknowledgement.objects.update(created_at=timezone.now() - timedelta(days=8))
    pol.reminders_job({})
    assert (
        Notification.objects.filter(user=users["carla"], kind="acknowledgement_requested").count()
        == 1
    )
    pol.reminders_job({})
    assert (
        Notification.objects.filter(user=users["carla"]).count() == 1
    )  # un solo sollecito per intervallo
    Acknowledgement.objects.update(last_reminder_at=timezone.now() - timedelta(days=8))
    pol.reminders_job({})
    assert Notification.objects.filter(user=users["carla"]).count() == 2
    a = client(users["carla"]).get(P + "my-acknowledgements/").data["pending"][0]["id"]
    client(users["carla"]).get(f"{P}acknowledgements/{a}/file/")
    client(users["carla"]).post(f"{P}acknowledgements/{a}/confirm/", {}, format="json")
    Acknowledgement.objects.update(last_reminder_at=timezone.now() - timedelta(days=30))
    pol.reminders_job({})
    assert (
        Notification.objects.filter(user=users["carla"]).count() == 2
    )  # letto: niente più solleciti


def test_review_reminders_once_each_and_rearmed_by_a_new_review_date(adm, admin_user):
    owner = make_user("owner@example.com")
    d = mk_doc(adm, fields={"owner": str(owner.pk)})
    today = timezone.localdate()
    make_published(adm, d, "1.0", docx_bytes("x"), date=(today - timedelta(days=360)).isoformat())
    NotificationSettings.objects.update_or_create(pk=1, defaults={"default_reminder_days": 7})
    Notification.objects.all().delete()
    pol.reminders_job({})
    pol.reminders_job({})
    n = Notification.objects.filter(user=owner)
    assert n.count() == 1 and n[0].kind == "due_soon"  # revisione entro 5 giorni: una sola volta
    from apps.policies.models import Document

    Document.objects.filter(pk=d["id"]).update(next_review_date=today - timedelta(days=1))
    pol.reminders_job({})
    pol.reminders_job({})
    assert set(Notification.objects.filter(user=owner).values_list("kind", flat=True)) == {
        "due_soon",
        "overdue",
    }
    assert Notification.objects.filter(user=owner, kind="overdue").count() == 1
    # una nuova versione approvata sposta la scadenza e riarma i promemoria
    make_published(adm, d, "1.1", docx_bytes("y"), name="y.docx", date=today.isoformat())
    assert Document.objects.get(pk=d["id"]).review_overdue_notified_at is None


def test_reminders_job_is_scheduled_daily():
    runner.ensure_default_schedules()
    s = Schedule.objects.get(key="policies.reminders")
    assert (s.at_time.hour, s.at_time.minute) == (7, 30)


# --- permessi, import/export -------------------------------------------------------------------------------------------------------------------------------
def test_permissions_board_reads_viewer_cannot_write_and_delete_rules(adm):
    d = mk_doc(adm)
    v = mk_version(adm, d, "1.0")
    board = client(make_user("board@example.com", "board"))
    assert (
        board.get(f"{P}documents/{d['id']}/").status_code == 200
        and board.get(f"{P}versions/{v['id']}/").status_code == 200
    )
    assert board.patch(f"{P}documents/{d['id']}/", {"name": "x"}, format="json").status_code == 403
    viewer = client(make_user("v@example.com"))
    assert (
        viewer.post(
            P + "documents/", {"name": "x", "fields": {"doc_type": "POL"}}, format="json"
        ).status_code
        == 403
    )
    assert (
        viewer.get(f"{P}documents/{d['id']}/compare/", {"a": "1.0", "b": "1.0"}).status_code == 200
    )
    ciso = client(make_user("ciso@example.com", "ciso"))
    assert go(ciso, v["id"], "in_review").status_code == 200
    # un documento con versioni oltre la bozza non si cancella
    adm.patch(
        f"{P}versions/{v['id']}/",
        {"fields": {"file": [upload(adm, "p.docx", docx_bytes("t"))]}},
        format="json",
    )
    to_approval_state = go(adm, v["id"], "in_approval")
    assert to_approval_state.status_code == 200
    assert adm.delete(f"{P}documents/{d['id']}/").data["code"] == "document_not_deletable"
    d2 = mk_doc(adm, name="Bozza")
    mk_version(adm, d2, "1.0")
    assert adm.delete(f"{P}documents/{d2['id']}/").status_code == 204


def test_documents_import_export_and_links(adm):
    r = adm.post(
        "/api/importexport/entity:document/preview/",
        {
            "file": SimpleUploadedFile(
                "d.csv",
                b"nome,campo:doc_type,campo:policy_areas\nPolitica A,POL,a;b\nProcedura B,PRO,\n",
            )
        },
        format="multipart",
    )
    assert r.data["summary"]["created"] == 2, r.data["results"]
    adm.post(f"/api/importexport/jobs/{r.data['id']}/confirm/", {}, format="json")
    codes = sorted(x["fields"]["code"] for x in adm.get(P + "documents/").data["results"])
    assert codes == ["POL-001", "PRO-001"]
    exp = adm.get("/api/importexport/entity:document/export/", {"fmt": "csv"}).content.decode(
        "utf-8-sig"
    )
    assert "campo:doc_type" in exp and "POL" in exp
    fw = adm.post("/api/compliance/frameworks/", {"name": "NX"}, format="json").data
    req = adm.post(
        "/api/compliance/requirements/",
        {"name": "GV.PO-01.1", "fields": {"framework": fw["id"]}},
        format="json",
    ).data
    d = adm.get(P + "documents/").data["results"][0]
    adm.patch(
        f"{P}documents/{d['id']}/",
        {"connections": {"document-requirement": [req["id"]]}},
        format="json",
    )
    rel = adm.get(f"/api/compliance/requirements/{req['id']}/relations/").data
    assert any(g["key"] == "document-requirement" and g["count"] == 1 for g in rel)


def test_meta_exposes_document_machines_and_resources(adm):
    m = {e["key"]: e for e in adm.get("/api/meta").data["entities"]}
    assert m["document"]["module"] == "policies" and m["document_version"]["nav"] is False
    assert "approve" in m["document_version"]["permissions"] and m["document_version"]["machine"][
        "locked_states"
    ] == ["in_approval", "published", "superseded", "withdrawn"]
