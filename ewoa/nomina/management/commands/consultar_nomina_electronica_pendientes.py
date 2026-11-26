"""
Encola consultas DIAN (zipkey) para nóminas en pendiente de autorización.
"""

from django.core.management.base import BaseCommand

from ewoa.core.routers import ensure_company_database
from ewoa.core.services.company_db_resolver import get_empresa_from_default
from ewoa.nomina.services.faclatam.consulta_pendientes_service import (
    procesar_lote_consultas_pendientes,
)


class Command(BaseCommand):
    help = (
        "Encola status/zip FacLatam para NominaElectronica pendientes "
        "(máx. 6 consultas por documento, paridad IPC)."
    )

    def add_arguments(self, parser):
        parser.add_argument(
            "--company-id",
            type=int,
            required=True,
            help="ID SuscriptorEmpresa (tenant).",
        )
        parser.add_argument(
            "--limite",
            type=int,
            default=50,
            help="Máximo de documentos a procesar en esta ejecución.",
        )

    def handle(self, *args, **options):
        company_id = options["company_id"]
        limite = options["limite"]
        empresa = get_empresa_from_default(company_id)
        if empresa is None:
            self.stderr.write(f"Empresa {company_id} no encontrada.")
            return
        using_db = ensure_company_database(empresa) or "default"
        n = procesar_lote_consultas_pendientes(
            company_id=company_id,
            using_db=using_db,
            limite=limite,
        )
        self.stdout.write(
            self.style.SUCCESS(
                f"Consultas zipkey encoladas: {n} (empresa={company_id}, db={using_db})"
            )
        )
