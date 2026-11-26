"""
Django management command para poblar la tabla PlanDeCuentas con el PUC base.

Uso:
    python manage.py poblar_plan_de_cuentas
    python manage.py poblar_plan_de_cuentas --force
    python manage.py poblar_plan_de_cuentas 15 --force

Con Docker (testing):
    docker exec ewoa_testing_local_django python manage.py poblar_plan_de_cuentas 15 --force
"""

from django.core.management.base import BaseCommand
from django.db import connections
from django.db.utils import ProgrammingError

from ewoa.contabilidad.services.poblar_plan_de_cuentas_loader import (
    cargar_plan_de_cuentas_desde_csv,
    puc_ya_cargado,
    ruta_csv_puc,
)
from ewoa.core.middleware import clear_current_db_name, set_current_db_name
from ewoa.core.services.company_db_resolver import get_company_db_name


class Command(BaseCommand):
    """Management command para poblar PlanDeCuentas desde PUC.csv."""

    help = (
        "Pobla ctp_plan_de_cuentas con el PUC completo "
        "(clases 1-9 + catálogo en contabilidad/sql/PUC.csv). "
        "Con ID de empresa: solo la BD de esa empresa (como migrate_empresa)."
    )

    def add_arguments(self, parser):
        parser.add_argument(
            "empresa_id",
            nargs="?",
            type=int,
            default=None,
            help="ID de SuscriptorEmpresa (ej.: 15). Sin ID: usa la BD default.",
        )
        parser.add_argument(
            "--force",
            action="store_true",
            help="Recarga el PUC aunque ya exista la cuenta 110505.",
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
                        "o no se pudo resolver la BD"
                    )
                )
                return
            if not self._verificar_tabla_plan_cuentas(db_alias, empresa_id):
                return
            self.stdout.write(
                f"Poblando plan de cuentas en BD {db_alias} (empresa id={empresa_id})..."
            )

        if not options["force"] and self._puc_ya_cargado(db_alias):
            from ewoa.contabilidad.models.plan_de_cuentas import PlanDeCuentas

            qs = PlanDeCuentas.objects
            if db_alias:
                qs = qs.using(db_alias)
            count = qs.count()
            self.stdout.write(
                self.style.SUCCESS(
                    f"✅ El plan de cuentas ya está cargado ({count} registros). "
                    "Use --force para recargar desde PUC.csv."
                )
            )
            return

        ruta = ruta_csv_puc()
        self.stdout.write(f"🚀 Cargando plan de cuentas desde {ruta}...")

        try:
            if db_alias:
                set_current_db_name(db_alias)
            procesados, total = self._cargar(ruta, db_alias)
        except FileNotFoundError as exc:
            self.stdout.write(self.style.ERROR(f"❌ {exc}"))
            return
        except Exception as exc:
            self.stdout.write(
                self.style.ERROR(f"❌ Error al cargar plan de cuentas: {exc}")
            )
            raise
        finally:
            if db_alias:
                clear_current_db_name()

        self.stdout.write(
            self.style.SUCCESS(
                f"✅ Plan de cuentas procesado: {procesados} cuentas, "
                f"total en tabla: {total}"
            )
        )

    def _verificar_tabla_plan_cuentas(self, db_alias: str, empresa_id: int) -> bool:
        try:
            with connections[db_alias].cursor() as cursor:
                cursor.execute(
                    """
                    SELECT 1 FROM information_schema.tables
                    WHERE table_schema = 'public'
                      AND table_name = 'ctp_plan_de_cuentas'
                    """
                )
                if not cursor.fetchone():
                    self.stderr.write(
                        self.style.ERROR(
                            f"La BD de la empresa {empresa_id} no tiene la tabla "
                            "ctp_plan_de_cuentas."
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

    def _puc_ya_cargado(self, db_alias: str | None) -> bool:
        from ewoa.contabilidad.models.plan_de_cuentas import PlanDeCuentas

        qs = PlanDeCuentas.objects.filter(cuenta_contable="110505")
        if db_alias:
            qs = qs.using(db_alias)
        return qs.exists()

    def _cargar(self, ruta: str, db_alias: str | None) -> tuple[int, int]:
        if db_alias:
            return cargar_plan_de_cuentas_desde_csv(ruta, using=db_alias)
        return cargar_plan_de_cuentas_desde_csv(ruta)
