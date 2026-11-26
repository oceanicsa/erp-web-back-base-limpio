"""
Django management command para poblar la tabla FormaDePago con datos maestros.

Uso:
    python manage.py poblar_formas_pago
    python manage.py poblar_formas_pago 12
"""

import os

from django.core.management.base import BaseCommand
from django.db import connection, connections
from django.db.utils import ProgrammingError

from ewoa.core.middleware import clear_current_db_name, set_current_db_name
from ewoa.core.services.company_db_resolver import get_company_db_name
from ewoa.inventory.models.forma_pago import FormaDePago

FORMAS_PAGO_ESPERADAS = 8


class Command(BaseCommand):
    """Management command para poblar FormaDePago con datos maestros."""

    help = (
        "Pobla la tabla FormaDePago con datos maestros relacionados con MedioPagoDian. "
        "Con ID de empresa: solo la BD de esa empresa."
    )

    def add_arguments(self, parser):
        parser.add_argument(
            "empresa_id",
            nargs="?",
            type=int,
            default=None,
            help="ID SuscriptorEmpresa. Sin ID: usa la BD default.",
        )

    def _sql_path(self, filename: str) -> str:
        return os.path.join(
            os.path.dirname(__file__),
            "..",
            "..",
            "sql",
            filename,
        )

    def _connection(self, using: str | None):
        return connections[using] if using else connection

    def _ejecutar_sql(self, filename: str, *, using: str | None = None) -> None:
        sql_file_path = self._sql_path(filename)
        if not os.path.exists(sql_file_path):
            self.stdout.write(
                self.style.ERROR(f"❌ No se encontró el archivo SQL: {sql_file_path}")
            )
            return
        with open(sql_file_path, encoding="utf-8") as f:
            sql_script = f.read()
        with self._connection(using).cursor() as cursor:
            cursor.execute(sql_script)

    def _contar_formas(self, using: str | None) -> int:
        qs = FormaDePago.objects
        if using:
            qs = qs.using(using)
        return qs.count()

    def handle(self, *args, **options):
        empresa_id = options["empresa_id"]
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
                f"Poblando formas de pago en {db_alias} (empresa id={empresa_id})..."
            )
        else:
            self.stdout.write("Poblando formas de pago en la BD default...")

        try:
            if db_alias:
                set_current_db_name(db_alias)

            count = self._contar_formas(db_alias)
            if count == 0:
                self.stdout.write(
                    "🚀 Cargando datos maestros de Formas de Pago (inicial)..."
                )
                self._ejecutar_sql("poblar_forma_pago.sql", using=db_alias)
            else:
                self.stdout.write(
                    f"Formas de pago existentes: {count}. "
                    f"Sincronizando catálogo (esperadas: {FORMAS_PAGO_ESPERADAS})..."
                )
                self._ejecutar_sql("poblar_forma_pago_catalogo.sql", using=db_alias)

            count_final = self._contar_formas(db_alias)
            self.stdout.write(
                self.style.SUCCESS(
                    f"✅ Formas de pago listas ({count_final} registros)."
                )
            )

            self._ejecutar_sql("poblar_forma_pago_plazo_credito.sql", using=db_alias)
            self.stdout.write(
                self.style.SUCCESS("✅ Plazo de Crédito verificado (30 días al 100%)")
            )
        finally:
            if db_alias:
                clear_current_db_name()

    def _verificar_tablas(self, db_alias: str, empresa_id: int) -> bool:
        tablas = ("ttp_forma_pago", "inventory_mediopagodian")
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
                            f"Ejecute: python manage.py migrate_empresa {empresa_id} --noinput"
                        )
                        return False
        except ProgrammingError as exc:
            self.stderr.write(
                self.style.ERROR(f"No se pudo comprobar el esquema: {exc}")
            )
            return False
        return True
