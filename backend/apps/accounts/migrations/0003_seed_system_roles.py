from django.db import migrations

ROLES = [
    ("viewer", "Viewer", "Sola lettura"),
    ("contributor", "Contributor", "Legge, crea e modifica"),
    ("manager", "Manager", "Legge, crea, modifica ed elimina; accede ai workflow"),
    ("admin", "Admin", "Accesso completo e amministrazione"),
]


def seed(apps, schema_editor):
    AccessRole = apps.get_model("accounts", "AccessRole")
    for key, name, description in ROLES:
        AccessRole.objects.update_or_create(
            key=key, defaults={"name": name, "description": description, "is_system": True}
        )


class Migration(migrations.Migration):
    dependencies = [("accounts", "0002_accessrole_alter_user_role_rolepermission")]
    operations = [migrations.RunPython(seed, migrations.RunPython.noop)]
