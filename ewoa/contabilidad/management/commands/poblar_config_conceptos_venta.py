"""
Pobla cuentas contables de conceptos de venta (propina, bolsa, domicilio, flete).

Requiere poblar_plan_de_cuentas.

Uso:
    python manage.py poblar_config_conceptos_venta
    python manage.py poblar_config_conceptos_venta 15 --force
"""

from django.core.management.base import BaseCommand
from django.db import connections
from django.db.utils import ProgrammingError

from ewoa.contabilidad.services.poblar_config_conceptos_venta_loader import (
    poblar_config_conceptos_venta,
)
from ewoa.core.middleware import clear_current_db_name, set_current_db_name
from ewoa.core.services.company_db_resolver import get_company_db_name


class Command(BaseCommand):
    help = "Pobla cuentas contables de conceptos de venta."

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
            help="Actualiza aunque ya existan cuentas asignadas.",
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
                f"Poblando conceptos de venta en {db_alias} "
                f"(empresa id={empresa_id})..."
            )
        else:
            self.stdout.write("Poblando conceptos de venta en la BD default...")

        try:
            if db_alias:
                set_current_db_name(db_alias)
            resultado = poblar_config_conceptos_venta(using=db_alias, force=force)
        finally:
            if db_alias:
                clear_current_db_name()

        for aviso in resultado.advertencias:
            self.stdout.write(self.style.WARNING(f"⚠ {aviso}"))

        if resultado.asignadas:
            self.stdout.write(
                self.style.SUCCESS(f"✅ {resultado.asignadas} cuenta(s) asignada(s).")
            )
        elif resultado.omitidas and not force:
            self.stdout.write("Sin cambios (ya existían).")
        else:
            self.stderr.write(
                self.style.ERROR("No se aplicó ningún cambio. Revise los avisos.")
            )

    def _verificar_tablas(self, db_alias: str, empresa_id: int) -> bool:
        tablas = ("ctp_plan_de_cuentas", "ttp_config_conceptos_venta_empresa")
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
