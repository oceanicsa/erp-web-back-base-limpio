"""
Actualiza el catálogo maestro de gastos (HU-01 v2) y opcionalmente asigna
conceptos de retención sugeridos.

Requiere para --asignar-conceptos:
  - Conceptos 2026 en tenant (sync desde admin / poblar_conceptos_retencion).
  - PUC con cuentas 23652501, 23652502, 236801 (p. ej. poblar_plan_de_cuentas).

Uso:
    python manage.py poblar_gastos_catalogo
    python manage.py poblar_gastos_catalogo 317
    python manage.py poblar_gastos_catalogo 317 --asignar-conceptos
    python manage.py poblar_gastos_catalogo 317 --asignar-conceptos --force-conceptos
"""

from django.core.management.base import BaseCommand
from django.db import connections
from django.db.utils import ProgrammingError

from ewoa.core.middleware import clear_current_db_name, set_current_db_name
from ewoa.core.services.company_db_resolver import get_company_db_name
from ewoa.inventory.services.poblar_gastos_catalogo_loader import poblar_gastos_catalogo


class Command(BaseCommand):
    help = (
        "Actualiza catálogo de gastos (21 ítems) y opcionalmente asigna "
        "conceptos de retención sugeridos por gasto."
    )

    def add_arguments(self, parser):
        parser.add_argument(
            "empresa_id",
            nargs="?",
            type=int,
            default=None,
            help="ID SuscriptorEmpresa. Sin ID: BD default.",
        )
        parser.add_argument(
            "--asignar-conceptos",
            action="store_true",
            help="Crea/actualiza ttp_gasto_retencion_cuenta_contable con concepto sugerido.",
        )
        parser.add_argument(
            "--force-conceptos",
            action="store_true",
            help="Con --asignar-conceptos: actualiza concepto aunque ya exista regla.",
        )

    def handle(self, *args, **options):
        empresa_id = options["empresa_id"]
        db_alias = None

        if empresa_id is not None:
            db_alias = get_company_db_name(empresa_id)
            if not db_alias:
                self.stderr.write(
                    self.style.ERROR(
                        f"No existe SuscriptorEmpresa id={empresa_id} "
                        "o no se resolvió la BD."
                    )
                )
                return
            if not self._verificar_tablas(db_alias, empresa_id):
                return
            self.stdout.write(
                f"Poblando gastos en {db_alias} (empresa id={empresa_id})..."
            )
        else:
            self.stdout.write("Poblando gastos en la BD default...")

        try:
            if db_alias:
                set_current_db_name(db_alias)
            resultado = poblar_gastos_catalogo(
                using=db_alias,
                asignar_conceptos=options["asignar_conceptos"],
                force_conceptos=options["force_conceptos"],
            )
        finally:
            if db_alias:
                clear_current_db_name()

        for aviso in resultado.advertencias:
            self.stdout.write(self.style.WARNING(f"⚠ {aviso}"))

        self.stdout.write(
            self.style.SUCCESS(
                f"Gastos: {resultado.gastos_creados} creados, "
                f"{resultado.gastos_actualizados} actualizados, "
                f"{resultado.gastos_desactivados} desactivados, "
                f"{resultado.gastos_eliminados} eliminados."
            )
        )
        if options["asignar_conceptos"]:
            self.stdout.write(
                f"Conceptos: {resultado.conceptos_asignados} asignados, "
                f"{resultado.conceptos_actualizados} actualizados, "
                f"{resultado.conceptos_eliminados} eliminados (sin retención)."
            )

    def _verificar_tablas(self, db_alias: str, empresa_id: int) -> bool:
        try:
            conn = connections[db_alias]
            conn.ensure_connection()
            with conn.cursor() as cursor:
                cursor.execute("SELECT 1 FROM ttp_gastos LIMIT 1")
        except ProgrammingError:
            self.stderr.write(
                self.style.ERROR(
                    f"La BD de empresa {empresa_id} ({db_alias}) no tiene "
                    "ttp_gastos. Ejecute migrate_empresa primero."
                )
            )
            return False
        return True
