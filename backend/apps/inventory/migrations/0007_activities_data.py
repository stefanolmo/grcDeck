"""Processo → Attività e servizi (§12.2): nessun dato viene perso.

- ogni attività esistente diventa «attiva»;
- livello, foglia e padre si ricavano dai collegamenti `process-children` già presenti (con più padri vale il primo per codice;
  profondità e padri multipli anomali non si correggono: li segnala il report «Coerenza BIA»);
- l'articolazione responsabile (`owner_unit`) si copia da `process-organization` solo se ce n'è una sola;
- i valori provvisori `bia_criticality` / `nis_categorization` restano com'erano (provvisori fino alla prima campagna chiusa);
- le fonti dei sistemi già «computed» restano tali (= criticità provvisoria).
"""

from django.db import migrations


def forwards(apps, schema_editor):
    Process = apps.get_model("inventory", "Process")
    Connection = apps.get_model("entities", "Connection")
    Definition = apps.get_model("entities", "ConnectionDefinition")

    Process.objects.filter(status="").update(status="attiva")
    d = Definition.objects.filter(name="process-children").first()
    if d is not None:
        parents: dict = {}
        for c in Connection.objects.filter(definition=d).order_by("from_id"):
            parents.setdefault(c.to_id, []).append(c.from_id)
        order = dict(Process.objects.values_list("pk", "incremental_id"))
        first_parent = {
            child: min((p for p in ps if p in order), key=order.__getitem__)
            for child, ps in parents.items()
            if any(p in order for p in ps)
        }
        children = set(first_parent.values()) | {
            p for ps in parents.values() for p in ps if p in order
        }

        def depth(pk):
            seen, n = {pk}, 1
            while pk in first_parent:
                pk = first_parent[pk]
                if (
                    pk in seen
                ):  # ciclo: impossibile con i controlli del motore, ma non si resta in loop
                    break
                seen.add(pk)
                n += 1
            return n

        for p in Process.objects.all():
            p.level = depth(p.pk)
            p.is_leaf = p.pk not in children
            p.parent_id = first_parent.get(p.pk)
            p.save(update_fields=["level", "is_leaf", "parent"])

    o = Definition.objects.filter(name="process-organization").first()
    if o is not None:
        units: dict = {}
        for c in Connection.objects.filter(definition=o):
            units.setdefault(c.from_id, []).append(c.to_id)
        Organization = apps.get_model("inventory", "Organization")
        valid = set(Organization.objects.values_list("pk", flat=True))
        for pid, us in units.items():
            if len(us) == 1 and us[0] in valid:
                Process.objects.filter(pk=pid, owner_unit__isnull=True).update(owner_unit_id=us[0])


def backwards(apps, schema_editor):
    # i nuovi campi si eliminano con la migrazione 0006; i valori provvisori non sono stati toccati
    pass


class Migration(migrations.Migration):
    dependencies = [
        ("inventory", "0006_bia_activities_and_systems"),
        ("entities", "0001_initial"),
    ]
    operations = [migrations.RunPython(forwards, backwards)]
