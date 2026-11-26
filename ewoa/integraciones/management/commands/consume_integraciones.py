"""
Consumidor Redis de la pasarela de integraciones.
"""

from __future__ import annotations

import time

from django.core.management.base import BaseCommand
from django.utils import timezone

from ewoa.integraciones.services.conexion_programada_runner_service import (
    ejecutar_conexiones_programadas_pendientes,
)
from ewoa.integraciones.services.integracion_consumer_service import (
    IntegracionEventConsumerService,
)


class Command(BaseCommand):
    help = "Consume eventos Redis de integraciones (mensajes y webhooks)."

    def add_arguments(self, parser):
        parser.add_argument(
            "--loop",
            action="store_true",
            help="Ejecutar en bucle (proceso worker).",
        )
        parser.add_argument(
            "--count",
            type=int,
            default=10,
            help="Mensajes por lote.",
        )
        parser.add_argument(
            "--sleep",
            type=float,
            default=2.0,
            help="Segundos entre lotes en modo --loop.",
        )
        parser.add_argument(
            "--con-programacion",
            action="store_true",
            help=(
                "Opcional: evaluar conexiones programadas en el loop (no recomendado; "
                "usar cron horario run_integraciones_conexiones_programadas)."
            ),
        )

    def handle(self, *args, **options):
        count = options["count"]
        if options["loop"]:
            ultimo_slot_hora_programacion: str | None = None
            while True:
                n = IntegracionEventConsumerService.process_batch(count=count)
                if n:
                    self.stdout.write(f"Procesados: {n}")
                if options["con_programacion"]:
                    now_local = timezone.localtime()
                    slot = now_local.strftime("%Y-%m-%d %H")
                    if slot != ultimo_slot_hora_programacion:
                        ultimo_slot_hora_programacion = slot
                        stats = ejecutar_conexiones_programadas_pendientes()
                        if stats["ejecutadas"] or stats["errores"]:
                            self.stdout.write(
                                f"Programadas {timezone.now().isoformat()}: " f"{stats}"
                            )
                time.sleep(options["sleep"])
        else:
            n = IntegracionEventConsumerService.process_batch(count=count)
            self.stdout.write(self.style.SUCCESS(f"Procesados: {n}"))
