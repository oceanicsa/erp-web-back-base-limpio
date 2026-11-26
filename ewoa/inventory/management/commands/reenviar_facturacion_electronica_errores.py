"""
Reenvía facturación electrónica de documentos con estado_envio=ERROR y fecha del día.

El comando obtiene el listado de empresas activas desde la BD del Admin
(ADMIN_DATABASE_URL) y, por cada empresa, resuelve la conexión a su BD (empresa_N),
busca DocumentoElectronico en estado ERROR con documento.fecha=hoy y ejecuta
la misma lógica que el endpoint enviar_facturacion_electronica.

Requisito: ADMIN_DATABASE_URL configurado para consultar SuscriptorEmpresa en el Admin.

Uso:
    python manage.py reenviar_facturacion_electronica_errores --dry-run
    python manage.py reenviar_facturacion_electronica_errores --empresa-id=15 --dry-run
"""

import logging
import os

from django.core.management.base import BaseCommand, CommandError
from django.db import connections
from django.utils import timezone

from ewoa.core.services.company_db_resolver import (
    CompanyDbResolver,
    get_empresas_activas_desde_admin,
)
from ewoa.inventory.models.documentos import DocumentoElectronico, EstadoEnvioChoices
from ewoa.inventory.services.reenvio_facturacion_electronica_service import (
    ejecutar_envio_facturacion_electronica,
)

logger = logging.getLogger(__name__)


class Command(BaseCommand):
    help = (
        "Obtiene empresas activas del Admin y reenvía facturación electrónica (estado ERROR, fecha hoy) "
        "en la BD de cada empresa. Requiere ADMIN_DATABASE_URL."
    )

    def add_arguments(self, parser):
        parser.add_argument(
            "--empresa-id",
            type=int,
            default=None,
            help="Si se indica, solo se procesa esta empresa (SuscriptorEmpresa.id).",
        )
        parser.add_argument(
            "--dry-run",
            action="store_true",
            help="Solo listar empresas y documentos que se reenviarían, sin ejecutar envío.",
        )

    def handle(self, *args, **options):
        dry_run = options.get("dry_run", False)
        empresa_id_filter = options.get("empresa_id")
        today = timezone.now().date()

        if not os.environ.get("ADMIN_DATABASE_URL"):
            raise CommandError(
                "ADMIN_DATABASE_URL no está configurado. Este comando necesita conectarse "
                "al Admin para obtener el listado de empresas activas y sus BDs."
            )

        if empresa_id_filter is not None:
            empresas = [
                e
                for e in get_empresas_activas_desde_admin()
                if e["id"] == empresa_id_filter
            ]
            if not empresas:
                raise CommandError(
                    f"No se encontró empresa activa con id={empresa_id_filter} en el Admin, "
                    "o no se pudo conectar al Admin."
                )
        else:
            empresas = get_empresas_activas_desde_admin()
            if not empresas:
                self.stdout.write(
                    self.style.WARNING(
                        "No hay empresas activas en el Admin o no se pudo conectar. "
                        "Compruebe ADMIN_DATABASE_URL."
                    )
                )
                return

        self.stdout.write(
            f"Empresas a procesar: {len(empresas)} (fecha documento: {today})"
        )

        total_ok = 0
        total_err = 0

        for emp in empresas:
            company_id = emp["id"]
            nit = emp.get("nit", "")
            bd_schema = emp.get("bd_schema", "")
            self.stdout.write("")
            self.stdout.write(
                f"--- Empresa id={company_id} NIT={nit} BD={bd_schema} ---"
            )

            try:
                db_name = CompanyDbResolver.resolve_company_db(company_id)
            except Exception as e:
                logger.exception(
                    "Error resolviendo BD para empresa %s: %s", company_id, e
                )
                self.stderr.write(
                    self.style.ERROR(f"  No se pudo conectar a la BD: {e}")
                )
                total_err += 1
                continue

            qs = (
                DocumentoElectronico.objects.using(db_name)
                .filter(
                    estado_envio=EstadoEnvioChoices.ERROR,
                    documento__fecha=today,
                )
                .select_related("documento", "documento__tipo_de_documento")
                .order_by("documento_id")
            )
            documentos = list(qs)
            count = len(documentos)

            if count == 0:
                self.stdout.write(
                    self.style.SUCCESS(
                        f"  Sin documentos con estado ERROR y fecha {today}."
                    )
                )
                try:
                    connections[db_name].close()
                except Exception:
                    pass
                continue

            self.stdout.write(f"  Documentos con ERROR y fecha {today}: {count}")
            for doc_elec in documentos:
                doc = doc_elec.documento
                self.stdout.write(
                    f"    - documento_id={doc.id} "
                    f"({doc.tipo_de_documento.codigo} {doc.prefijo}-{doc.numero_documento})"
                )

            if dry_run:
                try:
                    connections[db_name].close()
                except Exception:
                    pass
                continue

            ok = 0
            err = 0
            for doc_elec in documentos:
                doc_id = doc_elec.documento_id
                try:
                    ejecutar_envio_facturacion_electronica(
                        documento_id=doc_id,
                        db_name=db_name,
                        user=None,
                    )
                    ok += 1
                    self.stdout.write(
                        self.style.SUCCESS(f"    Enviado documento_id={doc_id}")
                    )
                except Exception as e:
                    err += 1
                    logger.exception(
                        "Error reenviando documento_id=%s (empresa %s): %s",
                        doc_id,
                        company_id,
                        e,
                    )
                    self.stderr.write(
                        self.style.ERROR(f"    Error documento_id={doc_id}: {e}")
                    )

            total_ok += ok
            total_err += err
            self.stdout.write(
                self.style.SUCCESS(
                    f"  Empresa {company_id}: {ok} enviados, {err} errores."
                )
            )

            try:
                connections[db_name].close()
            except Exception:
                pass

        self.stdout.write("")
        self.stdout.write(
            self.style.SUCCESS(
                f"Reenvío finalizado: {total_ok} enviados, {total_err} errores."
            )
        )
        if dry_run:
            self.stdout.write(
                self.style.WARNING("Dry-run: no se envió ningún documento.")
            )
