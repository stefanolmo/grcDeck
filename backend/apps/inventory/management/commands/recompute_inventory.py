from django.core.management.base import BaseCommand

from apps.entities.registry import get_spec
from apps.inventory import derived


class Command(BaseCommand):
    help = "Ricalcola i campi derivati dell'Inventario (criticità BIA dei sistemi, abbinamento persone-utenti)."

    def handle(self, *args, **opts):
        sys_spec, person = get_spec("system"), get_spec("person")
        n = (
            derived.recompute_systems(sys_spec.model.objects.values_list("pk", flat=True))
            if sys_spec
            else 0
        )
        m = (
            sum(
                derived.link_person_to_user(p)
                for p in person.model.objects.filter(user__isnull=True)
            )
            if person
            else 0
        )
        self.stdout.write(f"Sistemi aggiornati: {n}; persone abbinate: {m}")
