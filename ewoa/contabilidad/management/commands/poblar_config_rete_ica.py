"""
Sembrar default ReteICA empresa (1% + cuenta 236801 FC/FV) si no existe.

Uso:
  python manage.py poblar_config_rete_ica
  python manage.py poblar_config_rete_ica 362
"""

from django.core.management.base import BaseCommand

from ewoa.contabilidad.models.config_rete_ica import PCT_ICA_PORCENTAJE_DEFAULT
from ewoa.contabilidad.services.resolver_pct_ica import (
    CUENTA_RETEICA_EMPRESA_DEFAULT,
    asegurar_cuentas_reteica_empresa_default,
    obtener_o_crear_config_empresa,
)
from ewoa.core.middleware import clear_current_db_name, set_current_db_name
from ewoa.core.services.company_db_resolver import get_company_db_name


class Command(BaseCommand):
    help = (
        "Crea la config ReteICA de empresa con 1% y cuenta "
        f"{CUENTA_RETEICA_EMPRESA_DEFAULT} (FC/FV) si aún no existen."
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
                f"Poblando config ReteICA en {db_alias} (empresa id={empresa_id})..."
            )
        else:
            self.stdout.write("Poblando config ReteICA en la BD default...")

        mensaje_exito = None
        try:
            if db_alias:
                set_current_db_name(db_alias)
            registro = obtener_o_crear_config_empresa(
                pct_ica=PCT_ICA_PORCENTAJE_DEFAULT,
                modificado_por_usuario=False,
                using=db_alias,
            )
            registro = asegurar_cuentas_reteica_empresa_default(
                registro, using=db_alias
            )
            fc = getattr(registro.cuenta_reteica_fc, "cuenta_contable", None) or "—"
            fv = getattr(registro.cuenta_reteica_fv, "cuenta_contable", None) or "—"
            mensaje_exito = (
                f"Config ReteICA empresa id={registro.id} pct={registro.pct_ica}% "
                f"fc={fc} fv={fv} "
                f"(modificado_por_usuario={registro.modificado_por_usuario})"
            )
        finally:
            if db_alias:
                clear_current_db_name()

        if mensaje_exito:
            self.stdout.write(self.style.SUCCESS(mensaje_exito))
