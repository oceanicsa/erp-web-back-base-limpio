"""
Cron recordatorios cita (~1 h antes).
"""

from django.core.management.base import BaseCommand

from ewoa.agenda.services.cron_runner import (
    AgendaRecordatoriosCronBusy,
    AgendaRecordatoriosCronRunner,
    agenda_recordatorios_cron_lock,
)


class Command(BaseCommand):
    help = "Envía recordatorios de agenda 1 h antes (empresas con flag catálogo)"

    def add_arguments(self, parser):
        parser.add_argument(
            "--empresa-id",
            type=int,
            default=None,
            help="Solo una empresa (debug)",
        )
        parser.add_argument(
            "--legacy-all-active",
            action="store_true",
            help="Ignora índice agenda_recordatorios_cron_activo",
        )

    def handle(self, *args, **options):
        try:
            with agenda_recordatorios_cron_lock():
                total = AgendaRecordatoriosCronRunner.procesar(
                    empresa_id=options.get("empresa_id"),
                    legacy_all_active=options.get("legacy_all_active", False),
                )
        except AgendaRecordatoriosCronBusy:
            self.stderr.write("Otra instancia del cron ya está en ejecución.")
            return
        self.stdout.write(
            "Recordatorios: enviados=%(enviados)s omitidos=%(omitidos)s "
            "errores=%(errores)s" % total
        )
