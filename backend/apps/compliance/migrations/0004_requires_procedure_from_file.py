"""Colonna «Proc.» delle misure rafforzate: una volta sola, imposta ``requires_procedure`` sui requisiti NIS già caricati.

Sui database nuovi i requisiti non ci sono ancora (li crea ``load_initial_grc_data``, che applica il file al primo caricamento);
qui si copre chi ha già i requisiti. Dopo questa migrazione un valore modificato a mano non viene più toccato."""

import csv
from pathlib import Path

from django.db import migrations

DATA = Path(__file__).resolve().parent.parent / "data" / "livelli_mitigazione_nis.csv"


def forwards(apps, schema_editor):
    Requirement = apps.get_model("compliance", "Requirement")
    if not DATA.exists():
        return
    with open(DATA, encoding="utf-8", newline="") as f:
        codes = [r["codice_requisito"] for r in csv.DictReader(f) if r.get("procedura") == "si"]
    Requirement.objects.filter(framework__name="NIS", name__in=codes).update(
        requires_procedure=True
    )


class Migration(migrations.Migration):
    dependencies = [("compliance", "0003_requirement_requires_procedure")]
    operations = [migrations.RunPython(forwards, migrations.RunPython.noop)]
