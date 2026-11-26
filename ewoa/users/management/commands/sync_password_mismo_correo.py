"""
Sincroniza la contraseña en todas las cuentas ERP con el mismo correo base.

Uso:
    python manage.py sync_password_mismo_correo --email=tpineda@oceanicsa.com --password='MiClave123'
"""

from django.core.management.base import BaseCommand, CommandError

from ewoa.users.services.password_sync_service import sincronizar_password_mismo_correo


class Command(BaseCommand):
    help = (
        "Establece la misma contraseña en todas las cuentas (multi-empresa) "
        "asociadas a un correo base y sincroniza cada una a su BD tenant."
    )

    def add_arguments(self, parser):
        parser.add_argument(
            "--email",
            required=True,
            help="Correo base del usuario (con o sin prefijo de empresa).",
        )
        parser.add_argument(
            "--password",
            required=True,
            help="Contraseña en claro a aplicar en todas las cuentas.",
        )

    def handle(self, *args, **options):
        email = (options.get("email") or "").strip()
        password = options.get("password") or ""
        if not password:
            raise CommandError("Debe indicar --password.")

        try:
            result = sincronizar_password_mismo_correo(email, password)
        except ValueError as exc:
            raise CommandError(str(exc)) from exc

        self.stdout.write(
            self.style.SUCCESS(
                f"Contraseña sincronizada para {result['email_base']} "
                f"({result['cuentas_actualizadas_por_hash']} cuenta(s), "
                f"empresas: {', '.join(str(e) for e in result['empresa_ids'])})"
            )
        )
