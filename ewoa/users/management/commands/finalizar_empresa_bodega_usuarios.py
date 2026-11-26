"""
Paso final: asigna empresa_id + bodega_id en default y tenant.

Uso (tras terminar migrate/sync del tenant):
    python manage.py finalizar_empresa_bodega_usuarios --empresa-id=348
"""

from django.core.management.base import BaseCommand, CommandError

from ewoa.users.utils import finalizar_asignacion_empresa_bodega_usuarios


class Command(BaseCommand):
    help = (
        "Paso final post-provision: escribe empresa_id y bodega_id "
        "en users_user del tenant (y repara default si falta)."
    )

    def add_arguments(self, parser):
        parser.add_argument(
            "--empresa-id",
            type=int,
            required=True,
            help="ID de SuscriptorEmpresa en la BD default.",
        )

    def handle(self, *args, **options):
        empresa_id = int(options["empresa_id"])
        resultado = finalizar_asignacion_empresa_bodega_usuarios(empresa_id)
        if resultado.get("skipped"):
            raise CommandError(
                f"Paso final diferido empresa_id={empresa_id}: "
                f"{resultado.get('reason')} "
                "(el tenant aún no tiene migrate completo)."
            )
        self.stdout.write(
            self.style.SUCCESS(
                f"empresa_id={empresa_id} usuarios={resultado.get('usuarios')} "
                f"tenant_ok={resultado.get('tenant_ok')}"
            )
        )
