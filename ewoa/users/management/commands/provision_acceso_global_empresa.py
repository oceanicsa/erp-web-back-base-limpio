"""
Provisiona usuarios con acceso global en una empresa concreta.

Uso:
    python manage.py provision_acceso_global_empresa --empresa-id=123
"""

from django.core.management.base import BaseCommand, CommandError

from ewoa.users.services.global_empresa_access_service import (
    estado_provision_soporte_empresa,
    provisionar_acceso_global_en_empresa,
)


class Command(BaseCommand):
    help = "Provisiona cuentas de acceso global (soporte) en una empresa."

    def add_arguments(self, parser):
        parser.add_argument(
            "--empresa-id",
            type=int,
            required=True,
            help="ID de SuscriptorEmpresa en la BD default.",
        )

    def handle(self, *args, **options):
        empresa_id = int(options["empresa_id"])
        resultados = provisionar_acceso_global_en_empresa(empresa_id)
        errores = [r for r in resultados if r.error and not r.skipped]
        creados = sum(1 for r in resultados if r.created)
        omitidos = sum(1 for r in resultados if r.skipped)

        estado = estado_provision_soporte_empresa(empresa_id)
        soporte_ok = bool(estado.get("soporte_ok"))
        self.stdout.write(
            f"empresa_id={empresa_id} procesados={len(resultados)} "
            f"creados={creados} omitidos={omitidos} errores={len(errores)} "
            f"soporte_ok={soporte_ok} "
            f"default_ok={estado.get('default_ok')} "
            f"tenant_ok={estado.get('tenant_ok')} "
            f"username={estado.get('username')}"
        )
        for r in errores[:10]:
            self.stdout.write(self.style.WARNING(f"  error: {r.error}"))

        if not resultados and not errores:
            self.stdout.write(
                self.style.WARNING(
                    "No hay plantillas con acceso_todas_empresas activas."
                )
            )
        if not soporte_ok:
            raise CommandError(
                f"Usuario soporte incompleto en empresa {empresa_id}: "
                f"default_ok={estado.get('default_ok')} "
                f"tenant_ok={estado.get('tenant_ok')} "
                f"username={estado.get('username')}"
            )
        if errores:
            raise CommandError(
                f"Provisionamiento incompleto en empresa {empresa_id}: "
                f"{errores[0].error}"
            )
