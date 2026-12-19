from django.core.management.base import BaseCommand

from apps.catalogs.seed import seed_catalogs


class Command(BaseCommand):
    help = "Carica i dati iniziali (idempotente). Con --update riallinea anche le voci esistenti ai valori di seed."

    def add_arguments(self, parser):
        parser.add_argument("--update", action="store_true")

    def handle(self, *args, update=False, **opts):
        r = seed_catalogs(update=update)
        self.stdout.write(f"Cataloghi: {r['created']} create, {r['updated']} aggiornate")
        from apps.questionnaires import seed as qseed

        self.stdout.write(f"Template di questionario: {qseed.load_all()} nuovi")
        try:
            from apps.compliance import seed
        except ImportError:  # modulo spento
            return
        n = seed.load_all(update=update)
        self.stdout.write(
            f"Framework: {n['frameworks']} · requisiti: {n['requirements']} · scenari di rischio: {n['scenarios']} · collegamenti: {n['links']} (nuovi)"
        )
