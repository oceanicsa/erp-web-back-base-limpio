"""Pobla cuentas contrapartida para recibos POS ingreso/egreso."""

from django.core.management.base import BaseCommand
from django.db import connections
from django.db.utils import ProgrammingError

from ewoa.contabilidad.services.poblar_pos_recibo_cuenta_contable_loader import (
    poblar_pos_recibo_cuenta_contable,
)
from ewoa.core.middleware import clear_current_db_name, set_current_db_name
from ewoa.core.services.company_db_resolver import get_company_db_name


class Command(BaseCommand):
    help = "Pobla cuentas contrapartida para recibos ingreso/egreso POS."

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
            if not self._verificar_tabla(db_alias, empresa_id):
                return
            self.stdout.write(
                f"Poblando cuentas POS recibo en {db_alias} (empresa id={empresa_id})..."
            )
        else:
            self.stdout.write("Poblando cuentas POS recibo en la BD default...")

        try:
            if db_alias:
                set_current_db_name(db_alias)
            resultado = poblar_pos_recibo_cuenta_contable(using=db_alias, force=force)
        finally:
            if db_alias:
                clear_current_db_name()

        for aviso in resultado.advertencias:
            self.stdout.write(self.style.WARNING(f"⚠ {aviso}"))

        if resultado.creadas or resultado.actualizadas:
            self.stdout.write(
                self.style.SUCCESS(
                    f"Listo: {resultado.creadas} creada(s), "
                    f"{resultado.actualizadas} actualizada(s), "
                    f"{resultado.omitidas} omitida(s)."
                )
            )
        else:
            self.stdout.write("Sin cambios.")

    def _verificar_tabla(self, db_alias: str, empresa_id: int) -> bool:
        try:
            with connections[db_alias].cursor() as cursor:
                cursor.execute(
                    "SELECT 1 FROM information_schema.tables "
                    "WHERE table_name = 'ttp_pos_recibo_cuenta_contable' LIMIT 1"
                )
                if cursor.fetchone() is None:
                    self.stderr.write(
                        self.style.ERROR(
                            f"La tabla ttp_pos_recibo_cuenta_contable no existe en "
                            f"{db_alias}. Ejecute migrate contabilidad en empresa "
                            f"{empresa_id}."
                        )
                    )
                    return False
        except ProgrammingError as exc:
            self.stderr.write(self.style.ERROR(str(exc)))
            return False
        return True
