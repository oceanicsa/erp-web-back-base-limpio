"""
Sincroniza pos_print_bridge_tenant_key_index (BD default) desde ConfiguracionGeneral tenant.

Tras desplegar admin core.0081 o si el emparejamiento responde PB_TENANT_002, ejecutar en el servidor:

  python manage.py migrate --noinput
  python manage.py sync_print_bridge_tenant_key_index
  python manage.py sync_print_bridge_tenant_key_index 12
"""

from __future__ import annotations

from django.core.management.base import BaseCommand

from ewoa.core.models.configuracion_general import ConfiguracionGeneral
from ewoa.core.models.suscriptor import SuscriptorEmpresa
from ewoa.pos.services.print_bridge_tenant_resolver import (
    sync_print_bridge_tenant_key_index,
)
from ewoa.pos_qr.services.tenant_context import bind_tenant_context_for_empresa


class Command(BaseCommand):
    help = "Sincroniza índice global tenant_key PrintBridge (default) desde cada BD empresa."

    def add_arguments(self, parser):
        parser.add_argument(
            "empresa_id",
            nargs="?",
            type=int,
            help="ID SuscriptorEmpresa; omitir para todas las activas.",
        )

    def handle(self, *args, **options):
        empresa_id = options.get("empresa_id")
        qs = SuscriptorEmpresa.objects.using("default").filter(activo=True)
        if empresa_id:
            qs = qs.filter(pk=empresa_id)
        total = 0
        synced = 0
        for empresa in qs.iterator():
            total += 1
            bind_tenant_context_for_empresa(empresa)
            key = ConfiguracionGeneral.get_text(
                "print_bridge_tenant_key",
                default="",
            ).strip()
            if not key:
                self.stdout.write(
                    self.style.WARNING(
                        f"Empresa {empresa.id}: sin print_bridge_tenant_key en tenant."
                    )
                )
                continue
            sync_print_bridge_tenant_key_index(empresa=empresa, tenant_key=key)
            synced += 1
            self.stdout.write(
                self.style.SUCCESS(f"Empresa {empresa.id}: índice actualizado.")
            )
        self.stdout.write(f"Listo: {synced}/{total} empresas con índice.")
