"""Testi d'aiuto della scala BIA (§12.5): sostituiscono la nota «scala provvisoria»; le descrizioni già personalizzate non si toccano."""

from django.db import migrations

HELP = {
    "BASSO": "Irrilevante perturbazione operativa dei servizi, senza perdite finanziarie.",
    "MEDIO_BASSO": "Lieve perturbazione operativa, senza perdite finanziarie.",
    "MEDIO": "Moderata perturbazione operativa, senza perdite finanziarie.",
    "MEDIO_ALTO": "Grave perturbazione operativa dei servizi o perdite finanziarie.",
    "ALTO": "Come Medio-alto e, in più, ripercussioni su altre persone fisiche o giuridiche con perdite materiali o immateriali considerevoli. Corrisponde a «significativo» ai sensi dell'art. 25, comma 4, del Decreto NIS.",
}


def forwards(apps, schema_editor):
    Item = apps.get_model("catalogs", "CatalogItem")
    for code, text in HELP.items():
        for it in Item.objects.filter(catalog="bia_scale", code=code):
            if not it.description or it.description.startswith("Scala provvisoria"):
                it.description = text
                it.save(update_fields=["description"])


class Migration(migrations.Migration):
    dependencies = [("catalogs", "0001_initial")]
    operations = [migrations.RunPython(forwards, migrations.RunPython.noop)]
