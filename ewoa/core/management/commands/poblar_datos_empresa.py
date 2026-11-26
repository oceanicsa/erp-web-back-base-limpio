"""
Pobla la base de datos de una empresa con datos de prueba (como poblar_datos_prueba.py
pero apuntando a la BD de la empresa por ID).

Requiere que la BD por defecto sea la del admin (login) para poder resolver
SuscriptorEmpresa; la población se hace en la BD de la empresa indicada.

Uso:
    python manage.py poblar_datos_empresa 10
    python manage.py poblar_datos_empresa 10 --cantidad 100
    python manage.py poblar_datos_empresa 10 --cantidad 50 --modulo inventory

Con Docker (testing):
    docker compose -f testing.yml -p erp-web-back-dev exec django \\
        python manage.py poblar_datos_empresa 10 --cantidad 100
"""

from django.core.management.base import BaseCommand
from django.db import connections

from ewoa.core.middleware import clear_current_db_name, set_current_db_name
from ewoa.core.services.company_db_resolver import get_company_db_name


class Command(BaseCommand):
    help = (
        "Pobla la BD de una empresa con datos de prueba. "
        "Equivalente a poblar_datos_prueba.py pero para la BD de la empresa indicada por ID."
    )

    def add_arguments(self, parser):
        parser.add_argument(
            "empresa_id",
            type=int,
            help="ID de SuscriptorEmpresa (ej.: 10).",
        )
        parser.add_argument(
            "--cantidad",
            type=int,
            default=10,
            help="Cantidad de registros por tipo (default: 10).",
        )
        parser.add_argument(
            "--modulo",
            choices=["basicos", "core", "inventory", "todos"],
            default="todos",
            help="Módulo a poblar (default: todos).",
        )

    def handle(self, *args, **options):
        empresa_id = options["empresa_id"]
        cantidad = options["cantidad"]
        modulo = options["modulo"]

        db_alias = get_company_db_name(empresa_id)
        if not db_alias:
            self.stderr.write(
                self.style.ERROR(
                    f"No existe SuscriptorEmpresa con id={empresa_id} o no se pudo resolver la BD"
                )
            )
            return

        self.stdout.write(
            f"Poblando datos en BD de la empresa: {db_alias} (id={empresa_id})"
        )
        self.stdout.write(f"Cantidad por tipo: {cantidad}, Módulo: {modulo}")

        # Verificar esquema en la BD de la empresa (usar conexión explícita, no default)
        if not self._verificar_esquema_empresa(db_alias):
            return

        # Igual que migrate_empresa e instalar_triggers_empresa: usar la BD de la empresa.
        # El router (DynamicDatabaseRouter) usa get_current_db_name(); al fijarlo aquí,
        # todo el ORM del script de población irá a connections[db_alias].
        set_current_db_name(db_alias)
        try:
            self._run_poblacion(cantidad, modulo)
        finally:
            clear_current_db_name()

        self.stdout.write(self.style.SUCCESS(f"Población completada en {db_alias}."))

    def _verificar_esquema_empresa(self, db_alias):
        """
        Comprueba que la BD de la empresa (db_alias) tenga la tabla inp_unidad_medida.
        Usa connections[db_alias] para consultar la BD de la empresa, no la default.
        """
        from django.db.utils import ProgrammingError

        try:
            with connections[db_alias].cursor() as cursor:
                cursor.execute(
                    """
                    SELECT 1 FROM information_schema.tables
                    WHERE table_schema = 'public' AND table_name = 'inp_unidad_medida'
                    """
                )
                if not cursor.fetchone():
                    self.stderr.write(
                        self.style.ERROR(
                            "La BD de la empresa no tiene el esquema completo "
                            "(falta la tabla inp_unidad_medida)."
                        )
                    )
                    self.stderr.write(
                        "Ejecute primero las migraciones en la BD de la empresa:\n"
                        f"  python manage.py migrate_empresa <id_empresa> --noinput"
                    )
                    return False
        except ProgrammingError as e:
            self.stderr.write(self.style.ERROR(f"No se pudo comprobar el esquema: {e}"))
            return False
        return True

    def _run_poblacion(self, cantidad, modulo):
        """Ejecuta la lógica de población (misma que poblar_datos_prueba.py)."""
        try:
            import poblar_datos_prueba as poblar
        except ImportError:
            msg = (
                "No se pudo importar poblar_datos_prueba. "
                "Asegúrate de ejecutar desde la raíz del proyecto (erp-web-back)."
            )
            self.stderr.write(self.style.ERROR(msg))
            return

        if modulo in ["basicos", "todos"]:
            self.stdout.write("")
            self.stdout.write("=" * 50)
            self.stdout.write("POBLANDO DATOS BÁSICOS")
            self.stdout.write("=" * 50)
            poblar.poblar_datos_basicos(cantidad)

        if modulo in ["core", "todos"]:
            self.stdout.write("")
            self.stdout.write("=" * 50)
            self.stdout.write("POBLANDO DATOS CORE")
            self.stdout.write("=" * 50)
            poblar.poblar_datos_core(cantidad)

        if modulo in ["inventory", "todos"]:
            self.stdout.write("")
            self.stdout.write("=" * 50)
            self.stdout.write("POBLANDO DATOS INVENTORY")
            self.stdout.write("=" * 50)
            poblar.poblar_datos_inventory(cantidad)
