"""Crea o actualiza el administrador local (superuser + grupo Administrador)."""

from django.core.management.base import BaseCommand, CommandError

from ewoa.core.services.on_prem_admin_service import (
    admin_credentials_from_env,
    ensure_on_prem_administrator,
)


class Command(BaseCommand):
    help = (
        "Administrador on-prem: is_superuser, is_staff, todos los permisos vía "
        "grupo Administrador. Requiere bootstrap_on_prem."
    )

    def add_arguments(self, parser):
        parser.add_argument("--email", default="", help="Correo (o ON_PREM_ADMIN_EMAIL).")
        parser.add_argument(
            "--password",
            default="",
            help="Clave (o ON_PREM_ADMIN_PASSWORD; no dejar en historial).",
        )
        parser.add_argument("--username", default="", help="Username Django opcional.")
        parser.add_argument("--nombre", default="Administrador", help="Nombre visible.")
        parser.add_argument("--empresa-id", type=int, default=None)

    def handle(self, *args, **options):
        email = (options["email"] or "").strip()
        password = (options["password"] or "").strip()
        if not email or not password:
            env_email, env_pass = admin_credentials_from_env()
            email = email or env_email
            password = password or env_pass
        if not email or not password:
            raise CommandError(
                "Indique --email y --password o variables "
                "ON_PREM_ADMIN_EMAIL / ON_PREM_ADMIN_PASSWORD."
            )

        try:
            user = ensure_on_prem_administrator(
                email=email,
                password=password,
                username=options["username"] or None,
                nombre=options["nombre"],
                empresa_id=options["empresa_id"],
            )
        except ValueError as exc:
            raise CommandError(str(exc)) from exc

        self.stdout.write(
            self.style.SUCCESS(
                f"Administrador listo: id={user.id} email={user.email} "
                f"empresa_id={user.empresa_id}"
            )
        )