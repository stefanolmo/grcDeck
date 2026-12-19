import copy
import json
from pathlib import Path

import pytest
from rest_framework.test import APIClient

from apps.entities.registry import get_spec
from apps.questionnaires import engine, seed
from apps.questionnaires import services as qs
from apps.questionnaires.models import QuestionnaireTemplate, TemplateVersion
from tests.conftest import make_user

pytestmark = pytest.mark.django_db
Q = "/api/questionnaires/"
DATA = json.loads((Path(__file__).parent / "data" / "questionnaire_cases.json").read_text())


def client(user):
    c = APIClient()
    c.force_authenticate(user)
    return c


@pytest.fixture
def adm(admin_user):
    return client(admin_user)


def T(s):
    return {"it": s, "en": s}


# --- motore (stessi casi del frontend) ----------------------------------------------------------------------------------------------
@pytest.mark.parametrize("case", DATA["cases"], ids=[c["name"] for c in DATA["cases"]])
def test_shared_engine_cases(case):
    struct = {**copy.deepcopy(DATA["structure"]), **case.get("struct_patch", {})}
    assert engine.validate_structure(struct, for_publish=True) == []
    r = engine.evaluate(struct, case["answers"])
    e = case["expect"]
    if "visible_questions" in e:
        assert r["visible_questions"] == e["visible_questions"]
    if "visible_sections" in e:
        assert r["visible_sections"] == e["visible_sections"]
    if "answers" in e:
        assert r["answers"] == e["answers"]
    for k in ("score", "max"):
        if k in e:
            assert r[k] == e[k]
    if "outcome" in e:
        assert (r["outcome"] or {}).get("code") == e["outcome"]
    if "source" in e:
        assert r["outcome"]["source"] == e["source"]


def cond(q, op, value):
    return {"q": q, "op": op, "value": value}


@pytest.mark.parametrize(
    "c,answers,expected",
    [
        (cond("a", "eq", True), {"a": True}, True),
        (cond("a", "eq", 1), {"a": True}, False),  # il booleano non è un numero
        (cond("a", "eq", ["x"]), {"a": "x"}, False),
        (cond("a", "in", ["x", "y"]), {"a": "y"}, True),
        (cond("a", "in", ["x", "y"]), {"a": ["z", "y"]}, True),
        (cond("a", "contains", "ci"), {"a": "Ciao"}, True),
        (cond("a", "contains", "x"), {"a": ["x", "y"]}, True),
        (cond("a", "gt", 3), {"a": 4}, True),
        (cond("a", "gt", 3), {"a": 3}, False),
        (cond("a", "lt", 3), {"a": 2.5}, True),
        (cond("a", "gt", 3), {"a": "9"}, False),
        (cond("a", "eq", "x"), {}, False),
        (cond("a", "eq", "x"), {"a": ""}, False),
        ({"all": [cond("a", "eq", 1), cond("b", "eq", 2)]}, {"a": 1, "b": 2}, True),
        ({"all": [cond("a", "eq", 1), cond("b", "eq", 2)]}, {"a": 1, "b": 3}, False),
        ({"any": [cond("a", "eq", 1), cond("b", "eq", 2)]}, {"a": 0, "b": 2}, True),
        (None, {}, True),
    ],
)
def test_condition_operators(c, answers, expected):
    assert engine.eval_condition(c, answers) is expected


def base_struct():
    return {
        "sections": [
            {
                "code": "s1",
                "title": T("S"),
                "questions": [
                    {"code": "q1", "type": "yes_no", "text": T("Q1"), "required": True},
                    {
                        "code": "q2",
                        "type": "short_text",
                        "text": T("Q2"),
                        "required": True,
                        "show_if": cond("q1", "eq", True),
                    },
                ],
            }
        ]
    }


@pytest.mark.parametrize(
    "mutate,path,code",
    [
        (
            lambda s: s["sections"][0]["questions"][0].update(show_if=cond("q1", "eq", 1)),
            "sections[0].questions[0].show_if",
            "condition_unknown_question",
        ),
        (
            lambda s: s["sections"][0]["questions"][0].update(show_if=cond("q2", "eq", 1)),
            "sections[0].questions[0].show_if",
            "condition_unknown_question",
        ),  # successiva
        (
            lambda s: s["sections"][0]["questions"][1].update(show_if=cond("zz", "eq", 1)),
            "sections[0].questions[1].show_if",
            "condition_unknown_question",
        ),
        (
            lambda s: s["sections"][0]["questions"][1].update(show_if=cond("q1", "boh", 1)),
            "sections[0].questions[1].show_if",
            "condition_invalid",
        ),
        (
            lambda s: s["sections"][0]["questions"][1].update(show_if={"all": []}),
            "sections[0].questions[1].show_if",
            "condition_invalid",
        ),
        (
            lambda s: s["sections"][0]["questions"][1].update(show_if=cond("q1", "gt", "x")),
            "sections[0].questions[1].show_if",
            "condition_invalid",
        ),
        (
            lambda s: s["sections"][0]["questions"][1].update(code="q1"),
            "sections[0].questions[1].code",
            "code_duplicate",
        ),
        (
            lambda s: s["sections"][0]["questions"][1].update(code="1 no"),
            "sections[0].questions[1].code",
            "code_invalid",
        ),
        (
            lambda s: s["sections"][0]["questions"][1].update(type="boh"),
            "sections[0].questions[1].type",
            "type_invalid",
        ),
        (
            lambda s: s["sections"][0]["questions"][1].update(weight=-1),
            "sections[0].questions[1].weight",
            "weight_invalid",
        ),
        (
            lambda s: s["sections"][0]["questions"].append(
                {"code": "q3", "type": "scale", "scale": {"min": 3, "max": 3}}
            ),
            "sections[0].questions[2].scale",
            "scale_invalid",
        ),
        (
            lambda s: s["sections"][0]["questions"].append(
                {"code": "q3", "type": "number", "min": 5, "max": 1}
            ),
            "sections[0].questions[2]",
            "range_invalid",
        ),
        (
            lambda s: s["sections"][0].update(code="q1"),
            None,
            None,
        ),  # sezione col codice di una domanda: duplicato
        (lambda s: s.update(scoring={"mode": "boh"}), "scoring.mode", "scoring_mode_invalid"),
        (
            lambda s: s.update(
                outcome={
                    "bands": [{"min": 0, "max": 5, "code": "A"}, {"min": 5, "max": 9, "code": "B"}]
                }
            ),
            "outcome.bands",
            "band_overlap",
        ),
        (
            lambda s: s.update(outcome={"bands": [{"min": 5, "max": 1, "code": "A"}]}),
            "outcome.bands[0]",
            "band_range",
        ),
        (
            lambda s: s.update(outcome={"rules": [{"when": cond("nope", "eq", 1), "code": "A"}]}),
            "outcome.rules[0].when",
            "condition_unknown_question",
        ),
        (
            lambda s: s.update(outcome={"target": {"entity": "contract"}}),
            "outcome.target",
            "target_invalid",
        ),
    ],
)
def test_structure_validation_errors(mutate, path, code):
    s = base_struct()
    mutate(s)
    errs = engine.validate_structure(s)
    assert errs, "attesa almeno un'anomalia"
    if path:
        assert {"path": path, "code": code} in errs


def test_structure_publish_requires_texts_options_and_questions():
    assert engine.validate_structure({"sections": []}) == []  # la bozza vuota è ammessa
    assert {"path": "sections", "code": "no_questions"} in engine.validate_structure(
        {"sections": []}, for_publish=True
    )
    s = base_struct()
    s["sections"][0]["questions"][0]["text"] = {"it": " "}
    s["sections"][0]["questions"].append(
        {
            "code": "q3",
            "type": "single_choice",
            "text": T("x"),
            "options": [{"code": "a", "label": T("a")}],
        }
    )
    errs = engine.validate_structure(s, for_publish=True)
    assert {"path": "sections[0].questions[0].text", "code": "text_required"} in errs
    assert {"path": "sections[0].questions[2].options", "code": "options_required"} in errs
    assert engine.validate_structure(s) == []  # in bozza va bene


@pytest.mark.parametrize(
    "q,v,bad",
    [
        ({"type": "short_text"}, "x" * 501, "answer_invalid"),
        ({"type": "short_text"}, 5, "answer_invalid"),
        ({"type": "yes_no"}, "si", "answer_invalid"),
        ({"type": "yes_no"}, False, None),
        ({"type": "single_choice", "options": [{"code": "a"}]}, "b", "answer_invalid"),
        (
            {"type": "multi_choice", "options": [{"code": "a"}, {"code": "b"}]},
            ["a", "a"],
            "answer_invalid",
        ),
        ({"type": "multi_choice", "options": [{"code": "a"}]}, "a", "answer_invalid"),
        ({"type": "number", "min": 0, "max": 5}, 6, "answer_out_of_range"),
        ({"type": "number"}, True, "answer_invalid"),
        ({"type": "number", "min": 0}, 0, None),
        ({"type": "date"}, "2027-02-30", "answer_invalid"),
        ({"type": "date"}, "2027-02-28", None),
        ({"type": "scale", "scale": {"min": 1, "max": 5}}, 6, "answer_out_of_range"),
        ({"type": "scale", "scale": {"min": 1, "max": 5}}, 3, None),
        ({"type": "attachment", "max_files": 1}, ["a", "b"], "answer_invalid"),
        ({"type": "short_text"}, "", None),
    ],
)
def test_answer_types(q, v, bad):
    assert engine.check_answer({"code": "q", **q}, v) == bad


def test_validate_answers_required_visible_only_and_unknown():
    s = base_struct()
    assert engine.validate_answers(s, {"q1": True}, complete=True) == [
        {"question": "q2", "code": "answer_required"}
    ]
    assert (
        engine.validate_answers(s, {"q1": False}, complete=True) == []
    )  # q2 nascosta: non obbligatoria
    assert engine.validate_answers(s, {"q1": False}, complete=False) == []
    assert (
        engine.validate_answers(s, {"q1": True}, complete=False) == []
    )  # bozza: incompleta ma valida
    assert engine.validate_answers(s, {"zz": 1}, complete=False) == [
        {"question": "zz", "code": "unknown_question"}
    ]
    # False è una risposta, non un campo vuoto
    s["sections"][0]["questions"][0]["required"] = True
    assert engine.validate_answers(s, {"q1": False}, complete=True) == []


# --- template, versioni, ciclo di vita -------------------------------------------------------------------------------------------------------
def mk_template(adm, code="TPL", usage="generico", name="Template"):
    r = adm.post(
        Q + "templates/", {"name": name, "fields": {"code": code, "usage": usage}}, format="json"
    )
    assert r.status_code == 201, r.data
    return r.data


def mk_version(adm, tpl, struct=None, expect=201):
    r = adm.post(
        Q + "versions/",
        {"fields": {"template": tpl["id"], **({"structure": struct} if struct else {})}},
        format="json",
    )
    assert r.status_code == expect, r.data
    return r.data


def publish(adm, vid, expect=200):
    r = adm.post(f"{Q}versions/{vid}/transition/", {"to": "published"}, format="json")
    assert r.status_code == expect, r.data
    return r


def published_version(adm, struct=None, code="TPL"):
    t = mk_template(adm, code=code)
    v = mk_version(adm, t, struct or DATA["structure"])
    publish(adm, v["id"])
    return t, v


def test_template_codes_usage_catalog_and_seed(adm, db):
    t = mk_template(adm)
    assert t["fields"]["usage"] == "generico"
    dup = adm.post(
        Q + "templates/",
        {"name": "x", "fields": {"code": "TPL", "usage": "generico"}},
        format="json",
    )
    assert dup.status_code == 409
    assert (
        adm.post(
            Q + "templates/",
            {"name": "x", "fields": {"code": "1x", "usage": "generico"}},
            format="json",
        ).data["code"]
        == "code_invalid"
    )
    assert (
        adm.post(
            Q + "templates/", {"name": "x", "fields": {"code": "OK", "usage": "boh"}}, format="json"
        ).status_code
        == 400
    )
    assert seed.load_all() == 4 and seed.load_all() == 0  # idempotente
    qt = QuestionnaireTemplate.objects.get(code="QUEST_FORNITORE")
    assert qt.usage == "fornitore_esterno"
    v = qt.versions.get()
    assert (
        v.status == "draft"
        and v.structure == {"sections": []}
        and v.number == 1
        and v.name == "QUEST_FORNITORE v1"
    )


def test_version_lifecycle_publish_lock_withdraw_and_new_draft_copies_last(adm):
    t = mk_template(adm)
    v1 = mk_version(adm, t, DATA["structure"])
    assert v1["fields"]["number"] == 1 and v1["fields"]["status"] == "draft"
    assert (
        mk_version(adm, t, expect=409)
        and adm.post(Q + "versions/", {"fields": {"template": t["id"]}}, format="json").data["code"]
        == "version_draft_exists"
    )
    # in bozza la struttura si modifica
    edited = copy.deepcopy(DATA["structure"])
    edited["sections"][0]["title"] = T("Cambiato")
    assert (
        adm.patch(
            f"{Q}versions/{v1['id']}/", {"fields": {"structure": edited}}, format="json"
        ).status_code
        == 200
    )
    publish(adm, v1["id"])
    got = adm.get(f"{Q}versions/{v1['id']}/").data["fields"]
    assert got["status"] == "published" and got["published_at"]
    # da pubblicata è immutabile e non si cancella
    assert (
        adm.patch(
            f"{Q}versions/{v1['id']}/", {"fields": {"structure": edited}}, format="json"
        ).data["code"]
        == "entity_locked"
    )
    assert adm.delete(f"{Q}versions/{v1['id']}/").status_code in (409, 403)
    assert adm.delete(f"{Q}templates/{t['id']}/").data["code"] == "template_not_deletable"
    # la nuova versione parte dalla struttura dell'ultima emessa
    v2 = mk_version(adm, t)
    assert v2["fields"]["number"] == 2 and v2["fields"]["structure"]["sections"][0]["title"] == T(
        "Cambiato"
    )
    assert (
        adm.post(f"{Q}versions/{v1['id']}/transition/", {"to": "withdrawn"}, format="json").data[
            "code"
        ]
        == "transition_note_required"
    )
    assert (
        adm.post(
            f"{Q}versions/{v1['id']}/transition/",
            {"to": "withdrawn", "note": "sostituito"},
            format="json",
        ).status_code
        == 200
    )
    assert adm.delete(f"{Q}versions/{v2['id']}/").status_code == 204
    # l'uso non cambia dopo la pubblicazione
    assert (
        adm.patch(f"{Q}templates/{t['id']}/", {"fields": {"usage": "dpia"}}, format="json").data[
            "code"
        ]
        == "usage_locked"
    )
    assert (
        adm.patch(f"{Q}templates/{t['id']}/", {"name": "Altro nome"}, format="json").status_code
        == 200
    )


def test_publish_checks_structure_and_draft_accepts_incomplete(adm):
    t = mk_template(adm)
    v = mk_version(adm, t)  # struttura vuota: ok in bozza
    r = publish(adm, v["id"], expect=400)
    assert r.data["code"] == "structure_invalid" and r.data["errors"][0]["code"] == "no_questions"
    bad = copy.deepcopy(DATA["structure"])
    bad["sections"][0]["questions"][2]["show_if"] = cond(
        "q_multi", "eq", "x"
    )  # riferimento a domanda successiva
    r = adm.patch(f"{Q}versions/{v['id']}/", {"fields": {"structure": bad}}, format="json")
    assert r.status_code == 400 and r.data["code"] == "structure_invalid"
    assert (
        adm.patch(
            f"{Q}versions/{v['id']}/", {"fields": {"structure": "boh"}}, format="json"
        ).status_code
        == 400
    )


def test_evaluate_preview_endpoint(adm):
    _, v = published_version(adm)
    r = adm.post(
        f"{Q}versions/{v['id']}/evaluate/",
        {"answers": {"q_type": "b", "q_n": 50, "q_extra": True}},
        format="json",
    ).data
    assert r["score"] == 13 and r["outcome"]["code"] == "ALTA" and r["errors"] == []
    bad = adm.post(
        f"{Q}versions/{v['id']}/evaluate/", {"answers": {"q_type": "zz"}}, format="json"
    ).data
    assert bad["errors"] == [{"question": "q_type", "code": "answer_invalid"}]


# --- risposte --------------------------------------------------------------------------------------------------------------------------
def mk_response(adm, v, expect=201, **fields):
    r = adm.post(
        Q + "responses/", {"fields": {"template_version": v["id"], **fields}}, format="json"
    )
    assert r.status_code == expect, r.data
    return r.data


def tr(c, rid, to, note="", expect=200):
    r = c.post(f"{Q}responses/{rid}/transition/", {"to": to, "note": note}, format="json")
    assert r.status_code == expect, r.data
    return r


def test_response_needs_published_version_and_defaults_respondent(adm, admin_user):
    t = mk_template(adm)
    draft = mk_version(adm, t, DATA["structure"])
    assert (
        adm.post(
            Q + "responses/", {"fields": {"template_version": draft["id"]}}, format="json"
        ).data["code"]
        == "version_not_published"
    )
    publish(adm, draft["id"])
    r = mk_response(adm, draft)
    assert (
        r["fields"]["respondent"] == str(admin_user.pk)
        and r["fields"]["status"] == "draft"
        and r["name"] == "TPL v1"
    )


def test_draft_autosave_validation_and_submit_flow(adm):
    _, v = published_version(adm)
    r = mk_response(adm, v)
    rid = r["id"]
    # bozza: incompleta ma valida; il valore sbagliato no
    ok = adm.patch(
        f"{Q}responses/{rid}/",
        {"fields": {"answers": {"q_n": 50}}, "version": r["version"]},
        format="json",
    )
    assert ok.status_code == 200
    bad = adm.patch(
        f"{Q}responses/{rid}/", {"fields": {"answers": {"q_type": "zz"}}}, format="json"
    )
    assert bad.data["code"] == "answers_invalid" and bad.data["errors"][0]["question"] == "q_type"
    stale = adm.patch(
        f"{Q}responses/{rid}/",
        {"fields": {"answers": {"q_n": 51}}, "version": r["version"]},
        format="json",
    )
    assert stale.status_code == 409 and stale.data["code"] == "edit_conflict"
    # invio: manca la domanda obbligatoria
    miss = tr(adm, rid, "submitted", expect=409)
    assert miss.data["code"] == "answers_invalid" and miss.data["errors"] == [
        {"question": "q_type", "code": "answer_required"}
    ]
    cur = adm.get(f"{Q}responses/{rid}/").data["version"]
    adm.patch(
        f"{Q}responses/{rid}/",
        {
            "fields": {"answers": {"q_type": "a", "q_n": 5, "q_extra": True, "q_scale": 3}},
            "version": cur,
        },
        format="json",
    )
    tr(adm, rid, "submitted")
    f = adm.get(f"{Q}responses/{rid}/").data["fields"]
    # q_extra (nascosta: tipo ≠ b) e q_scale (sezione nascosta: numero ≤ 10) sono scartate
    assert f["answers"] == {"q_type": "a", "q_n": 5}
    assert (
        f["score"] == 1
        and f["max_score"] == 10
        and f["outcome"]["code"] == "BASSA"
        and f["submitted_at"]
    )
    # dopo l'invio le risposte non si toccano
    locked = adm.patch(
        f"{Q}responses/{rid}/", {"fields": {"answers": {"q_type": "b"}}}, format="json"
    )
    assert locked.status_code == 409 and locked.data["code"] == "response_answers_locked"


def test_review_cycle_reject_reopen_and_approve(adm):
    _, v = published_version(adm)
    r = mk_response(adm, v)
    rid = r["id"]
    adm.patch(
        f"{Q}responses/{rid}/",
        {"fields": {"answers": {"q_type": "b", "q_n": 1, "q_extra": False}}},
        format="json",
    )
    tr(adm, rid, "submitted")
    assert tr(adm, rid, "approved", expect=409)  # prima in revisione
    tr(adm, rid, "in_review")
    cur = adm.get(f"{Q}responses/{rid}/").data["version"]
    c = adm.patch(
        f"{Q}responses/{rid}/",
        {"fields": {"review_comments": {"q_type": "Motivare la scelta"}}, "version": cur},
        format="json",
    )
    assert c.status_code == 200
    bad = adm.patch(
        f"{Q}responses/{rid}/", {"fields": {"review_comments": {"inesistente": "x"}}}, format="json"
    )
    assert bad.status_code == 400
    assert tr(adm, rid, "rejected", expect=400).data["code"] == "transition_note_required"
    tr(adm, rid, "rejected", "da integrare")
    assert (
        adm.patch(
            f"{Q}responses/{rid}/", {"fields": {"answers": {"q_type": "a"}}}, format="json"
        ).data["code"]
        == "entity_locked"
    )
    tr(adm, rid, "draft")  # il compilatore riapre
    adm.patch(
        f"{Q}responses/{rid}/", {"fields": {"answers": {"q_type": "a", "q_n": 1}}}, format="json"
    )
    tr(adm, rid, "submitted")
    tr(adm, rid, "in_review")
    tr(adm, rid, "approved")
    assert adm.get(f"{Q}responses/{rid}/").data["fields"]["status"] == "approved"
    assert (
        adm.patch(f"{Q}responses/{rid}/", {"name": "x"}, format="json").data["code"]
        == "entity_locked"
    )


def test_outcome_applied_to_the_subject_field_through_registered_handler(adm, admin_user):
    calls = []
    saved = dict(qs.OUTCOME_TARGETS)
    qs.register_outcome_target(
        "contract", "supply_classification", lambda sid, val, user: calls.append((sid, val))
    )
    try:
        con = adm.post("/api/inventory/contracts/", {"name": "Contratto"}, format="json").data
        _, v = published_version(adm)
        assert (
            mk_response(adm, v, subject_type="boh", subject_id=con["id"], expect=400)["code"]
            == "subject_unknown"
        )
        r = mk_response(adm, v, subject_type="contract", subject_id=con["id"])
        adm.patch(
            f"{Q}responses/{r['id']}/",
            {"fields": {"answers": {"q_type": "b", "q_n": 50, "q_extra": True}}},
            format="json",
        )
        tr(adm, r["id"], "submitted")
        tr(adm, r["id"], "in_review")
        assert calls == []  # l'esito si scrive solo all'approvazione
        tr(adm, r["id"], "approved")
        assert calls == [(con["id"], "ALTA")]
        assert adm.get(f"{Q}responses/{r['id']}/").data["fields"]["outcome"]["applied"] is True
    finally:
        qs.OUTCOME_TARGETS.clear()
        qs.OUTCOME_TARGETS.update(saved)


def test_form_endpoint_embeds_structure_and_permissions(adm, admin_user):
    _, v = published_version(adm)
    tech = make_user("tech@example.com", "tech_referent")
    r = mk_response(adm, v, respondent=str(tech.pk))
    mine = client(tech)
    f = mine.get(f"{Q}responses/{r['id']}/form/").data
    assert (
        f["can_edit"] is True
        and f["can_review"] is False
        and f["structure"]["sections"]
        and f["template"]["code"] == "TPL"
    )
    # l'altro referente non la vede; l'amministratore sì e può rivedere solo dopo l'invio
    other = client(make_user("tech2@example.com", "tech_referent"))
    assert other.get(f"{Q}responses/{r['id']}/form/").status_code == 404
    assert other.get(f"{Q}responses/{r['id']}/").status_code == 404
    mine.patch(
        f"{Q}responses/{r['id']}/",
        {"fields": {"answers": {"q_type": "a", "q_n": 5}}},
        format="json",
    )
    tr(mine, r["id"], "submitted")
    assert mine.get(f"{Q}responses/{r['id']}/form/").data["can_edit"] is False
    assert tr(mine, r["id"], "in_review", expect=403)
    assert adm.get(f"{Q}responses/{r['id']}/form/").data["can_review"] is True
    # il referente non può gestire i template
    assert (
        mine.post(
            Q + "templates/",
            {"name": "x", "fields": {"code": "ZZ", "usage": "generico"}},
            format="json",
        ).status_code
        == 403
    )
    assert mine.get(Q + "templates/").status_code == 403


def test_review_comments_only_for_approvers(adm):
    _, v = published_version(adm)
    tech = make_user("tech@example.com", "tech_referent")
    r = mk_response(adm, v, respondent=str(tech.pk))
    mine = client(tech)
    mine.patch(f"{Q}responses/{r['id']}/", {"fields": {"answers": {"q_type": "a"}}}, format="json")
    tr(mine, r["id"], "submitted")
    denied = mine.patch(
        f"{Q}responses/{r['id']}/", {"fields": {"review_comments": {"q_type": "x"}}}, format="json"
    )
    assert denied.status_code in (403, 409)


# --- import/export JSON --------------------------------------------------------------------------------------------------------------------
def test_template_json_roundtrip_and_import_rules(adm):
    t, v = published_version(adm, code="EXP")
    out = adm.get(f"{Q}templates/{t['id']}/export/").data
    assert (
        out["format"] == "grace-questionnaire-template/1"
        and out["code"] == "EXP"
        and out["versions"][0]["status"] == "published"
    )
    assert out["versions"][0]["structure"] == DATA["structure"]
    # codice esistente: aggiunge una bozza, una sola volta
    assert adm.post(Q + "import/", {"data": out, "dry_run": True}, format="json").data == {
        "action": "new_version",
        "ok": True,
    }
    r = adm.post(Q + "import/", {"data": out}, format="json")
    assert r.status_code == 201 and r.data["action"] == "imported"
    assert (
        adm.post(Q + "import/", {"data": out}, format="json").data["code"] == "version_draft_exists"
    )
    # codice nuovo: crea il template (mai pubblicato)
    out["code"] = "COPIA"
    r = adm.post(Q + "import/", {"data": out}, format="json")
    assert r.status_code == 201
    new = TemplateVersion.objects.get(pk=r.data["version"])
    assert (
        new.status == "draft"
        and new.template.code == "COPIA"
        and new.structure == DATA["structure"]
    )
    # formati e strutture non validi
    assert (
        adm.post(Q + "import/", {"data": {"format": "altro"}}, format="json").data["code"]
        == "import_format_invalid"
    )
    broken = copy.deepcopy(out)
    broken["code"] = "ROTTO"
    broken["versions"][0]["structure"]["sections"][0]["questions"][0]["type"] = "boh"
    assert (
        adm.post(Q + "import/", {"data": broken}, format="json").data["code"] == "structure_invalid"
    )
    assert not QuestionnaireTemplate.objects.filter(code="ROTTO").exists()


def test_permissions_ciso_manages_viewer_only_reads(adm):
    t, v = published_version(adm)
    ciso = client(make_user("ciso@example.com", "ciso"))
    assert (
        ciso.post(
            Q + "templates/",
            {"name": "C", "fields": {"code": "CIS", "usage": "generico"}},
            format="json",
        ).status_code
        == 201
    )
    viewer = client(make_user("v@example.com"))
    assert viewer.get(f"{Q}templates/{t['id']}/").status_code == 200
    assert (
        viewer.post(
            Q + "templates/",
            {"name": "C", "fields": {"code": "VV", "usage": "generico"}},
            format="json",
        ).status_code
        == 403
    )
    assert viewer.get(f"{Q}templates/{t['id']}/export/").status_code == 403  # solo lettura
    assert viewer.post(Q + "import/", {"data": {}}, format="json").status_code == 403
    assert get_spec("questionnaire_template") and get_spec(
        "questionnaire_response"
    ).assigned_fields == ("respondent",)
