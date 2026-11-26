"""Ejecuta conexiones pull/envío programadas por el usuario (hora + cada N días).

Infraestructura: invocar cada minuto (EventBridge/cron servidor), igual que
``run_ecommerce_scheduled_sync`` — el usuario no configura cron, solo la hora en el
panel vía PATCH conexión.
"""

from django.core.management.base import BaseCommand

from ewoa.integraciones.services.conexion_programada_runner_service import (
    ejecutar_conexiones_programadas_pendientes,
)


class Command(BaseCommand):
    help = (
        "Ejecuta conexiones de integración con programacion_habilitada "
        "cuando coincide programacion_hora e intervalo en días."
    )

    def add_arguments(self, parser):
        parser.add_argument(
            "--empresa",
            type=int,
            default=None,
            help="Solo SuscriptorEmpresa id (pruebas ops).",
        )

    def handle(self, *args, **options):
        stats = ejecutar_conexiones_programadas_pendientes(
            empresa_id=options.get("empresa"),
        )
        self.stdout.write(
            f"Empresas={stats['empresas']} evaluadas={stats['evaluadas']} "
            f"ejecutadas={stats['ejecutadas']} errores={stats['errores']}"
        )
