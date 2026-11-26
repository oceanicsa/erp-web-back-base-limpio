"""
Semilla RC (CxC recibo de caja) y CE (CxP comprobante de egreso) en tenant.

Uso (DATABASE_URL apunta al schema tenant):
    python manage.py poblar_tipos_comprobante_cxc_cxp

Uso (empresa por ID admin):
    python manage.py poblar_tipos_comprobante_cxc_cxp 496
"""

from __future__ import annotations

from django.core.management.base import BaseCommand
from django.db import connections
from django.db.utils import ProgrammingError

from ewoa.contabilidad.services.tipo_comprobante_cxc_cxp_seed_service import (
    asegurar_tipos_comprobante_cxc_cxp,
)
from ewoa.core.middleware import clear_current_db_name, set_current_db_name
from ewoa.core.services.company_db_resolver import get_company_db_name


class Command(BaseCommand):
    help = (
        "Asegura tipos comprobante RC (recibo de caja CxC) y CE (egreso CxP) "
        "en ctp_tipo_comprobante (BD tenant)."
    )

    def add_arguments(self, parser):
        parser.add_argument(
            "empresa_id",
            nargs="?",
            type=int,
            default=None,
            help="ID SuscriptorEmpresa. Sin ID: usa BD default / DATABASE_URL.",
        )

    def handle(self, *args, **options):
        empresa_id = options["empresa_id"]
        db_alias = None

        if empresa_id is not None:
            db_alias = get_company_db_name(empresa_id)
            if not db_alias:
                self.stderr.write(
                    self.style.ERROR(
                        f"No existe SuscriptorEmpresa con id={empresa_id} "
                        "o no se pudo resolver la BD tenant."
                    )
                )
                return
            if not self._verificar_columnas_cxc_cxp(db_alias, empresa_id):
                return
            self.stdout.write(
                f"Sembrando RC/CE en BD {db_alias} (empresa_id={empresa_id})…"
            )
        else:
            if not self._verificar_columnas_cxc_cxp_default():
                return
            self.stdout.write("Sembrando RC/CE en la BD default…")

        try:
            if db_alias:
                set_current_db_name(db_alias)
            asegurar_tipos_comprobante_cxc_cxp(using=db_alias)
        finally:
            if db_alias:
                clear_current_db_name()

        self.stdout.write(self.style.SUCCESS("RC/CE CxC/CxP listos (idempotente)."))

    def _verificar_columnas_cxc_cxp(self, db_alias: str, empresa_id: int) -> bool:
        try:
            with connections[db_alias].cursor() as cursor:
                return self._columnas_cxc_cxp_existen(cursor, empresa_id)
        except ProgrammingError as exc:
            self.stderr.write(
                self.style.ERROR(f"No se pudo comprobar el esquema tenant: {exc}")
            )
            return False

    def _verificar_columnas_cxc_cxp_default(self) -> bool:
        try:
            with connections["default"].cursor() as cursor:
                return self._columnas_cxc_cxp_existen(cursor, None)
        except ProgrammingError as exc:
            self.stderr.write(
                self.style.ERROR(f"No se pudo comprobar el esquema tenant: {exc}")
            )
            return False

    def _columnas_cxc_cxp_existen(self, cursor, empresa_id: int | None) -> bool:
        cursor.execute(
            """
            SELECT 1
            FROM information_schema.columns
            WHERE table_schema = 'public'
              AND table_name = 'ctp_tipo_comprobante'
              AND column_name = 'cxc_recibo_de_caja'
            LIMIT 1
            """
        )
        if cursor.fetchone():
            return True
        ctx = f"empresa {empresa_id}" if empresa_id else "BD default"
        self.stderr.write(
            self.style.ERROR(
                f"Faltan columnas CxC/CxP en ctp_tipo_comprobante ({ctx}). "
                "Ejecute migrate_empresa en el ERP."
            )
        )
        return False
