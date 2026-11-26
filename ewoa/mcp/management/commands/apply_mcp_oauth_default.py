"""
Aplica migraciones OAuth MCP en la BD admin (default).

Útil cuando el historial de migraciones de default está inconsistente y
``migrate`` completo falla por apps ajenas a MCP.

  python manage.py apply_mcp_oauth_default
  python manage.py apply_mcp_oauth_default --database=default
"""

from django.core.management import call_command
from django.core.management.base import BaseCommand, CommandError
from django.db import connections, transaction


class Command(BaseCommand):
    help = "Ejecuta migrate mcp en la base admin (default) dentro de una transacción."

    def add_arguments(self, parser):
        parser.add_argument(
            "--database",
            default="default",
            help="Alias de BD admin (por defecto: default)",
        )

    def handle(self, *args, **options):
        db_alias = options["database"]
        connection = connections[db_alias]

        try:
            with transaction.atomic(using=db_alias):
                call_command(
                    "migrate",
                    "mcp",
                    database=db_alias,
                    verbosity=max(options.get("verbosity", 1), 0),
                )
        except Exception as error:
            raise CommandError(
                f"No se pudieron aplicar migraciones MCP en {db_alias}: {error}"
            ) from error

        self.stdout.write(
            self.style.SUCCESS(
                f"Migraciones OAuth MCP aplicadas en {db_alias} "
                f"(DB: {connection.settings_dict.get('NAME')})"
            )
        )
