import signal
import time

from django.core.management.base import BaseCommand
from django.db import connection

from apps.jobs import runner


class Command(BaseCommand):
    help = "Worker: esegue i job in coda e quelli pianificati. Con --once fa un solo ciclo."

    def add_arguments(self, parser):
        parser.add_argument("--once", action="store_true")
        parser.add_argument(
            "--interval", type=int, default=10, help="secondi tra un ciclo e l'altro"
        )

    def handle(self, *args, once=False, interval=10, **opts):
        stop = []
        signal.signal(signal.SIGTERM, lambda *a: stop.append(1))
        signal.signal(signal.SIGINT, lambda *a: stop.append(1))
        self.stdout.write("worker avviato")
        while not stop:
            try:
                runner.beat()
                n = runner.run_due(worker="worker")
                if n:
                    self.stdout.write(f"{n} job eseguiti")
            except Exception as e:  # noqa: BLE001 — il worker non deve morire per un errore di ciclo
                self.stderr.write(f"errore nel ciclo: {e!r}")
                connection.close()  # connessione eventualmente caduta: si riapre al ciclo dopo
            if once:
                break
            for _ in range(interval):
                if stop:
                    break
                time.sleep(1)
        self.stdout.write("worker fermato")
