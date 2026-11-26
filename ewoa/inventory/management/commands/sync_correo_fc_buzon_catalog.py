"""Rellena correo_fc_buzon_activo en catálogo desde cada tenant."""

from django.core.management.base import BaseCommand

from ewoa.core.middleware import clear_current_db_name, set_current_db_name
from ewoa.core.models.suscriptor import SuscriptorEmpresa
from ewoa.core.services.company_db_resolver import CompanyDbResolver
from ewoa.inventory.models.correo_factura_compra import CorreoFacturaCompraConfig
from ewoa.inventory.services.correo_factura_compra.catalog_sync import (
    set_correo_fc_buzon_activo,
)


class Command(BaseCommand):
    help = (
        "Sincroniza SuscriptorEmpresa.correo_fc_buzon_activo "
        "según CorreoFacturaCompraConfig en cada tenant."
    )

    def add_arguments(self, parser):
        parser.add_argument(
            "--empresa-id",
            type=int,
            default=None,
            help="Solo una empresa (SuscriptorEmpresa id)",
        )

    def handle(self, *args, **options):
        empresa_id = options.get("empresa_id")
        empresas = SuscriptorEmpresa.objects.using("default").filter(activo=True)
        if empresa_id:
            empresas = empresas.filter(id=empresa_id)

        actualizadas = 0
        for empresa in empresas.only("id").iterator():
            activo = False
            try:
                CompanyDbResolver.resolve_company_db(empresa.id)
                set_current_db_name(f"empresa_{empresa.id}")
                activo = CorreoFacturaCompraConfig.objects.filter(
                    activo=True
                ).exists()
            except Exception as exc:
                self.stdout.write(
                    self.style.WARNING(f"Empresa {empresa.id}: omitida ({exc})")
                )
            finally:
                clear_current_db_name()

            set_correo_fc_buzon_activo(empresa.id, activo)
            actualizadas += 1
            if activo:
                self.stdout.write(
                    self.style.SUCCESS(f"Empresa {empresa.id}: buzón FC activo")
                )

        self.stdout.write(f"Empresas revisadas: {actualizadas}")
