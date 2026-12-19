"""Template iniziali di §9.1: vuoti (le domande si caricano dall'editor). Creazione solo se mancano."""

from apps.entities import services
from apps.entities.registry import get_spec

from .models import QuestionnaireTemplate

TEMPLATES = (
    ("FABBISOGNO", "Identificazione del fabbisogno", "fornitura_interno"),
    ("CLASSIFICAZIONE", "Classificazione della fornitura", "fornitura_interno"),
    ("ANALISI_RISCHI", "Analisi dei rischi della fornitura", "fornitura_interno"),
    ("QUEST_FORNITORE", "Questionario di sicurezza del fornitore", "fornitore_esterno"),
)


def load_all() -> int:
    n = 0
    tspec, vspec = get_spec("questionnaire_template"), get_spec("questionnaire_version")
    for code, name, usage in TEMPLATES:
        if QuestionnaireTemplate.objects.filter(code=code).exists():
            continue
        t = services.create(tspec, None, name=name, fields={"code": code, "usage": usage})
        services.create(vspec, None, name="", fields={"template": str(t.pk)})
        n += 1
    return n
