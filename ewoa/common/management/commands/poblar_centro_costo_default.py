"""Crea el centro de costo 01 y lo asocia a la bodega principal del tenant.

Uso:
  python manage.py poblar_centro_costo_default
  python manage.py poblar_centro_costo_default 362
"""

from django.core.management.base import BaseCommand, CommandError

from ewoa.common.services.centro_costo_default_service import (
    asegurar_centro_costo_default_bodega,
)
from ewoa.core.middleware import clear_current_db_name, set_current_db_name
from ewoa.core.services.company_db_resolver import get_company_db_name


class Command(BaseCommand):
    help = (
        "Crea el centro de costo 01 y lo vincula a la bodega destino: "
        "Principal activa (prefijo 01), si no cualquier bodega activa; "
        "si no hay activas, reactiva una existente o crea Principal."
    )

    def add_arguments(self, parser):
        parser.add_argument(
            "empresa_id",
            nargs="?",
            type=int,
            default=None,
            help="ID SuscriptorEmpresa. Sin ID: usa la BD default / DATABASE_URL.",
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
                        "o no se pudo resolver la BD."
                    )
                )
                return
            self.stdout.write(
                self.style.NOTICE(f"Tenant: {db_alias} (empresa_id={empresa_id})")
            )
            set_current_db_name(db_alias)

        try:
            resultado = asegurar_centro_costo_default_bodega()
        finally:
            if db_alias:
                clear_current_db_name()

        if resultado.get("omitido"):
            raise CommandError(
                "No se pudo asegurar centro de costo 01 "
                f"({resultado.get('motivo') or 'desconocido'})."
            )

        self.stdout.write(
            self.style.SUCCESS(
                "Centro de costo 01 listo "
                f"(id={resultado['centro_costo_id']}, "
                f"creado={resultado['centro_costo_creado']}, "
                f"bodega_id={resultado['bodega_id']}, "
                f"bodega_creada={resultado.get('bodega_creada')}, "
                f"bodega_reactivada={resultado.get('bodega_reactivada')}, "
                f"asociado={resultado['bodega_asociada']})."
            )
        )
