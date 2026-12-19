from django.db import migrations


def flag(apps, schema_editor):
    """Dati iniziali per le installazioni esistenti: R16 e R39 mostrano privilegi e tipi di operazione (specifica §5.6)."""
    RiskScenario = apps.get_model("risk", "RiskScenario")
    RiskScenario.objects.filter(code__in=["R16", "R39"]).update(show_operation_context=True)


class Migration(migrations.Migration):
    dependencies = [("risk", "0002_scenario_operation_context")]
    operations = [migrations.RunPython(flag, migrations.RunPython.noop)]
