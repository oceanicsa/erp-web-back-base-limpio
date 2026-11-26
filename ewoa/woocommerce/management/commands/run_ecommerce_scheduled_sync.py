"""
Ejecuta sincronización programada de productos si la hora coincide.

Uso (cron cada minuto o cada hora):
    python manage.py run_ecommerce_scheduled_sync

Requiere ``sync_schedule_enabled=True`` y ``sync_schedule_time`` en ``EcommerceConnection``.
"""

from django.core.management.base import BaseCommand
from django.utils import timezone

from ewoa.woocommerce.models.connection import (
    EcommerceConnection,
    EcommerceConnectionStatus,
)
from ewoa.woocommerce.services.product_sync_service import ProductSyncService


class Command(BaseCommand):
    help = "Sincronización diaria de productos e-commerce según hora configurada en el panel."

    def handle(self, *args, **options):
        conn = EcommerceConnection.get_singleton()
        if not conn:
            self.stdout.write("Sin conexión e-commerce configurada.")
            return
        if conn.status != EcommerceConnectionStatus.ACTIVE:
            self.stdout.write(f"Conexión en estado {conn.status}; no se ejecuta job.")
            return
        if not conn.sync_schedule_enabled or not conn.sync_schedule_time:
            self.stdout.write("Job programado deshabilitado.")
            return
        if not conn.sync_productos:
            self.stdout.write("Sync de productos desactivado.")
            return

        now = timezone.localtime()
        scheduled = conn.sync_schedule_time
        if (now.hour, now.minute) != (scheduled.hour, scheduled.minute):
            self.stdout.write(
                f"Hora actual {now.hour:02d}:{now.minute:02d} != programada "
                f"{scheduled.hour:02d}:{scheduled.minute:02d}; omitido."
            )
            return

        self.stdout.write("Iniciando sync programado de productos...")
        result = ProductSyncService().sincronizar(usuario_username="scheduled_job")
        self.stdout.write(self.style.SUCCESS(str(result)))
