"""Procesa eventos de contabilización pendientes en Redis."""

import time

from django.conf import settings
from django.core.management.base import BaseCommand
from django.db import close_old_connections
from redis.exceptions import ConnectionError as RedisConnectionError

from ewoa.contabilidad.services.contabilidad_event_consumer_service import (
    ContabilidadEventConsumerService,
)
from ewoa.core.queue.client import reset_events_redis_client
from ewoa.core.queue.exceptions import EventQueueConnectionError, EventQueueConsumeError


class Command(BaseCommand):
    help = "Consume el stream Redis de contabilidad y genera comprobantes contables."

    def add_arguments(self, parser):
        parser.add_argument(
            "--once",
            action="store_true",
            help="Procesa un solo lote y termina.",
        )
        parser.add_argument(
            "--loop",
            action="store_true",
            help="Bucle continuo hasta interrupción (por defecto si no se pasa --once).",
        )
        parser.add_argument(
            "--count",
            type=int,
            default=None,
            help="Máximo de mensajes por lote.",
        )

    def handle(self, *args, **options):
        once = options["once"]
        loop = options["loop"] or not once
        count = options["count"]

        if once:
            close_old_connections()
            procesados = ContabilidadEventConsumerService.process_batch(count=count)
            self.stdout.write(
                self.style.SUCCESS(f"Lote procesado: {procesados} mensaje(s).")
            )
            return

        retry_seconds = int(
            getattr(settings, "CONTABILIDAD_EVENTS_REDIS_RETRY_SECONDS", 10)
        )
        self.stdout.write("Consumidor contabilidad en ejecución (Ctrl+C para salir)...")
        while True:
            try:
                # Workers de larga duración: RDS/PgBouncer cierran idle connections.
                close_old_connections()
                procesados = ContabilidadEventConsumerService.process_batch(count=count)
                if procesados:
                    self.stdout.write(f"Procesados: {procesados}")
            except KeyboardInterrupt:
                self.stdout.write("Detenido.")
                break
            except (
                EventQueueConnectionError,
                EventQueueConsumeError,
                RedisConnectionError,
            ) as exc:
                reset_events_redis_client()
                self.stderr.write(
                    self.style.WARNING(
                        f"Redis no disponible ({exc}). "
                        f"Reintento en {retry_seconds}s..."
                    )
                )
                time.sleep(retry_seconds)
            finally:
                close_old_connections()
