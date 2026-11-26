"""
Pobla retenciones por tipo de inventario (retefuente / reteICA).

Alimenta /api/contabilidad/tipo-inventario-retencion-cuenta-contable/
Requiere PUC cargado y tipos de inventario (p. ej. poblar_tipo_inventario_cuenta_contable).

Uso:
    python manage.py poblar_tipo_inventario_retencion_cuenta_contable
    python manage.py poblar_tipo_inventario_retencion_cuenta_contable 15 --force
"""

from django.core.management.base import BaseCommand
from django.db import connections
from django.db.utils import ProgrammingError

from ewoa.contabilidad.constants.tipo_inventario_retencion_cuenta_contable_defaults import (
    PLANTILLAS_RETENCION_TIPO_INVENTARIO,
)
from ewoa.contabilidad.services.poblar_tipo_inventario_retencion_cuenta_contable_loader import (
    poblar_tipo_inventario_retencion_cuenta_contable,
)
from ewoa.core.middleware import clear_current_db_name, set_current_db_name
from ewoa.core.services.company_db_resolver import get_company_db_name


class Command(BaseCommand):
    help = "Pobla retenciones por tipo de inventario (FC/FV, retefuente y reteICA)."

    def add_arguments(self, parser):
        parser.add_argument(
            "empresa_id",
            nargs="?",
            type=int,
            default=None,
            help="ID SuscriptorEmpresa. Sin ID: usa la BD default.",
        )
        parser.add_argument(
            "--force",
            action="store_true",
            help="Actualiza aunque ya existan registros.",
        )

    def handle(self, *args, **options):
        empresa_id = options["empresa_id"]
        force = options["force"]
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
            if not self._verificar_tablas(db_alias, empresa_id):
                return
            self.stdout.write(
                f"Poblando retenciones tipo inventario en {db_alias} "
                f"(empresa id={empresa_id})..."
            )
        else:
            self.stdout.write(
                "Poblando retenciones tipo inventario en la BD default..."
            )

        try:
            if db_alias:
                set_current_db_name(db_alias)
            resultado = poblar_tipo_inventario_retencion_cuenta_contable(
                using=db_alias, force=force
            )
        finally:
            if db_alias:
                clear_current_db_name()

        for aviso in resultado.advertencias:
            self.stdout.write(self.style.WARNING(f"⚠ {aviso}"))

        if resultado.creadas or resultado.actualizadas:
            self.stdout.write(
                self.style.SUCCESS(
                    f"✅ {resultado.creadas} creadas, "
                    f"{resultado.actualizadas} actualizadas."
                )
            )
        elif not PLANTILLAS_RETENCION_TIPO_INVENTARIO:
            self.stdout.write(
                "Sin seed de retención por grupo (parametrización del cliente)."
            )
        elif resultado.omitidas and not force:
            self.stdout.write("Sin cambios (ya existían).")
        else:
            self.stderr.write(
                self.style.ERROR("No se aplicó ningún cambio. Revise los avisos.")
            )

    def _verificar_tablas(self, db_alias: str, empresa_id: int) -> bool:
        tablas = (
            "ctp_plan_de_cuentas",
            "inp_tipo_inventario",
            "inp_tipo_inventario_retencion_cuenta_contable",
        )
        try:
            with connections[db_alias].cursor() as cursor:
                for tabla in tablas:
                    cursor.execute(
                        """
                        SELECT 1 FROM information_schema.tables
                        WHERE table_schema = 'public' AND table_name = %s
                        """,
                        [tabla],
                    )
                    if not cursor.fetchone():
                        self.stderr.write(
                            self.style.ERROR(
                                f"La BD de la empresa {empresa_id} no tiene la tabla {tabla}."
                            )
                        )
                        self.stderr.write(
                            "Ejecute primero:\n"
                            f"  python manage.py migrate_empresa {empresa_id} --noinput\n"
                            f"  python manage.py poblar_plan_de_cuentas {empresa_id}"
                        )
                        return False
        except ProgrammingError as exc:
            self.stderr.write(
                self.style.ERROR(f"No se pudo comprobar el esquema: {exc}")
            )
            return False
        return True
