"""
Provisiona un usuario con acceso a todas las empresas (existentes y futuras).

Uso:
    python manage.py provision_usuario_acceso_global --email=soporte@empresa.com
    python manage.py provision_usuario_acceso_global --email=soporte@empresa.com --password=MiClave123
    python manage.py provision_usuario_acceso_global --email=soporte@empresa.com --todas-empresas
"""

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from ewoa.users.services.global_empresa_access_service import habilitar_acceso_global


class Command(BaseCommand):
    help = (
        "Habilita acceso global multi-empresa para un usuario y lo provisiona "
        "en empresas activas con BD disponible. Por defecto en local solo "
        "procesa BDs tenant que conectan en este entorno (no RDS remoto)."
    )

    def add_arguments(self, parser):
        parser.add_argument(
            "--email",
            required=True,
            help="Correo del usuario (sin prefijo de empresa).",
        )
        parser.add_argument(
            "--password",
            default="",
            help="Contraseña en claro (opcional si el usuario ya existe).",
        )
        parser.add_argument(
            "--name",
            default="",
            help="Nombre completo a mostrar.",
        )
        parser.add_argument(
            "--first-name",
            default="",
            dest="first_name",
            help="Nombre.",
        )
        parser.add_argument(
            "--last-name",
            default="",
            dest="last_name",
            help="Apellido.",
        )
        parser.add_argument(
            "--todas-empresas",
            action="store_true",
            help=(
                "Incluir todas las empresas activas (también RDS). "
                "Por defecto usa PROVISION_GLOBAL_SOLO_BD_LOCAL del settings."
            ),
        )

    def handle(self, *args, **options):
        email = (options.get("email") or "").strip()
        if not email:
            raise CommandError("Debe indicar --email")

        solo_bd_local = not options.get("todas_empresas") and getattr(
            settings, "PROVISION_GLOBAL_SOLO_BD_LOCAL", False
        )

        try:
            plantilla, resultados, empresas = habilitar_acceso_global(
                email=email,
                password=(options.get("password") or "").strip() or None,
                name=(options.get("name") or "").strip() or None,
                first_name=(options.get("first_name") or "").strip(),
                last_name=(options.get("last_name") or "").strip(),
                solo_bd_local=solo_bd_local,
            )
        except ValueError as exc:
            raise CommandError(str(exc)) from exc

        creados = sum(1 for r in resultados if r.created)
        omitidos = sum(1 for r in resultados if r.skipped)
        errores = [r for r in resultados if r.error and not r.skipped]
        empresa_ids = [int(e.id) for e in empresas]

        self.stdout.write(
            self.style.SUCCESS(
                f"Usuario global habilitado: id={plantilla.id} email={plantilla.email}"
            )
        )
        if solo_bd_local:
            self.stdout.write(
                "Modo: solo BDs locales alcanzables "
                f"({len(empresa_ids)} empresas: {', '.join(map(str, empresa_ids)) or 'ninguna'})"
            )
        else:
            self.stdout.write("Modo: todas las empresas activas con bd_schema")
        self.stdout.write(
            f"Empresas procesadas: {len(resultados)} | "
            f"creadas: {creados} | omitidas: {omitidos} | errores: {len(errores)}"
        )
        for resultado in errores[:10]:
            self.stdout.write(
                self.style.WARNING(
                    f"  empresa {resultado.empresa_id}: {resultado.error}"
                )
            )
