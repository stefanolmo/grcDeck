import sys

from django.core.management.base import BaseCommand

from apps.jobs import runner


class Command(BaseCommand):
    help = "Esce con 0 se il worker ha dato segni di vita di recente (per l'healthcheck di Docker)."

    def handle(self, *args, **opts):
        sys.exit(0 if runner.worker_alive() else 1)
