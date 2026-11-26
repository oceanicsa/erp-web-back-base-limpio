"""
Pobla el catálogo ctp_tipo_comprobante con los tipos estándar de contabilidad.

Incluye RI/RE para recibos POS (flags pos_recibo_ingreso / pos_recibo_egreso).

Uso (BD empresa activa en contexto):
    python manage.py poblar_tipos_comprobante_contabilidad

Uso (empresa por ID, resuelve BD tenant):
    python manage.py poblar_tipos_comprobante_contabilidad 13
    python manage.py poblar_tipos_comprobante_contabilidad 13 --force

Docker (testing):
    docker exec ewoa_testing2_django python manage.py poblar_tipos_comprobante_contabilidad 13 --force
"""

from __future__ import annotations

from django.core.management.base import BaseCommand
from django.db import connections
from django.db.utils import ProgrammingError

from ewoa.contabilidad.constants.tipos_comprobante_contabilidad_defaults import (
    PLANTILLAS_TIPOS_COMPROBANTE_CONTABILIDAD,
)
from ewoa.contabilidad.services.poblar_tipos_comprobante_contabilidad_loader import (
    poblar_tipos_comprobante_contabilidad,
)
from ewoa.core.middleware import clear_current_db_name, set_current_db_name
from ewoa.core.services.company_db_resolver import get_company_db_name


class Command(BaseCommand):
    help = "Pobla tipos de comprobante contables (ctp_tipo_comprobante)."

    def add_arguments(self, parser):
        parser.add_argument(
            "empresa_id",
            nargs="?",
            type=int,
            default=None,
            help="ID SuscriptorEmpresa (ej.: 13). Si se omite, usa la BD default.",
        )
        parser.add_argument(
            "--force",
            action="store_true",
            help="Actualiza descripción, clase, flags y activa registros por código.",
        )

    def handle(self, *args, **options):
        empresa_id = options["empresa_id"]
        force: bool = options["force"]
        db_alias = None

        if empresa_id is not None:
            db_alias = get_company_db_name(empresa_id)
            if not db_alias:
                self.stderr.write(
                    self.style.ERROR(
                        f"No existe SuscriptorEmpresa con id={empresa_id} "
                        "o no se pudo resolver la BD."
                    )
                )
                return
            if not self._verificar_tabla_tipo_comprobante(db_alias, empresa_id):
                return
            self.stdout.write(
                f"Poblando tipos de comprobante en BD {db_alias} "
                f"(empresa id={empresa_id})..."
            )
        else:
            self.stdout.write("Poblando tipos de comprobante en la BD default...")

        try:
            if db_alias:
                set_current_db_name(db_alias)
            resultado = poblar_tipos_comprobante_contabilidad(
                using=db_alias, force=force
            )
        finally:
            if db_alias:
                clear_current_db_name()

        for aviso in resultado.advertencias:
            self.stdout.write(self.style.WARNING(f"⚠ {aviso}"))

        self.stdout.write(
            self.style.SUCCESS(
                f"Listo. Creados: {resultado.creados}, actualizados: {resultado.actualizados}, "
                f"sin cambios: {resultado.existentes} "
                f"(catálogo: {len(PLANTILLAS_TIPOS_COMPROBANTE_CONTABILIDAD)} tipos)."
            )
        )

    def _verificar_tabla_tipo_comprobante(self, db_alias: str, empresa_id: int) -> bool:
        try:
            with connections[db_alias].cursor() as cursor:
                cursor.execute(
                    """
                    SELECT 1 FROM information_schema.tables
                    WHERE table_schema = 'public'
                      AND table_name = 'ctp_tipo_comprobante'
                    """
                )
                if not cursor.fetchone():
                    self.stderr.write(
                        self.style.ERROR(
                            f"La BD de la empresa {empresa_id} no tiene la tabla "
                            "ctp_tipo_comprobante."
                        )
                    )
                    self.stderr.write(
                        "Ejecute primero:\n"
                        f"  python manage.py migrate_empresa {empresa_id} --noinput"
                    )
                    return False
        except ProgrammingError as exc:
            self.stderr.write(
                self.style.ERROR(f"No se pudo comprobar el esquema: {exc}")
            )
            return False
        return True
