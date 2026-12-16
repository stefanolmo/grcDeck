from django.core.management.base import BaseCommand

from apps.accounts.authconfig import load_row


class Command(BaseCommand):
    help = "Recupero accessi: riabilita il login con password (e opzionalmente disattiva Entra ID)."

    def add_arguments(self, parser):
        parser.add_argument("--disable-entra", action="store_true")

    def handle(self, *args, **opts):
        row = load_row()
        row.local_login_enabled = True
        if opts["disable_entra"]:
            row.entra_enabled = False
        row.save()
        self.stdout.write(self.style.SUCCESS("Login locale riabilitato."))
