from django.db import migrations


def seed(apps, schema_editor):
    Role = apps.get_model("accounts", "AccessRole")
    Role.objects.get_or_create(
        key="dpo",
        defaults={
            "name": "DPO / Privacy",
            "description": "Lettura generale; scrittura e approvazioni nel modulo Privacy",
        },
    )


class Migration(migrations.Migration):
    dependencies = [("accounts", "0007_seed_spec_roles")]
    operations = [migrations.RunPython(seed, migrations.RunPython.noop)]
