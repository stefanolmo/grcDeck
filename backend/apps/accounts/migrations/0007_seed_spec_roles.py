from django.db import migrations

# Ruoli di partenza della specifica (§17). Si creano una sola volta: restano modificabili ed eliminabili.
# I permessi predefiniti sono nel codice (rbac.SEED_RULES): le nuove risorse li ereditano.
ROLES = [
    (
        "ciso",
        "Responsabile sicurezza / CISO",
        "Lettura e scrittura su tutti i moduli; approvazioni",
    ),
    (
        "risk_analyst",
        "Analista rischi e conformità",
        "Inventario, rischi, controlli, azioni, terze parti, incidenti",
    ),
    (
        "owner",
        "Owner / Articolazione",
        "Lettura generale; modifica di azioni e requisiti della propria articolazione",
    ),
    (
        "tech_referent",
        "Referente tecnico",
        "Compila gli assessment assegnati; legge le proprie forniture",
    ),
    (
        "board",
        "Organi di amministrazione e direttivi",
        "Sola lettura di piano di trattamento, politiche, dashboard",
    ),
    ("auditor", "Auditor", "Sola lettura di tutto; scrittura nel modulo Audit"),
]


def seed(apps, schema_editor):
    Role = apps.get_model("accounts", "AccessRole")
    for key, name, desc in ROLES:
        Role.objects.get_or_create(key=key, defaults={"name": name, "description": desc})


class Migration(migrations.Migration):
    dependencies = [("accounts", "0006_rolepermission_scopes")]
    operations = [migrations.RunPython(seed, migrations.RunPython.noop)]
