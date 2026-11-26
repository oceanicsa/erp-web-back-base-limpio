"""Ejecuta makemigrations SIN comprobar el historial de migraciones en la BD default.

La BD default puede ser otra base (no la del ERP). Este comando genera los archivos de
migración sin conectar/validar el historial en default, para que puedas crear o hacer
merge de migraciones aunque default no tenga el ERP.

Uso (igual que makemigrations):     python manage.py makemigrations_erp     python
manage.py makemigrations_erp inventory --merge --noinput     python manage.py
makemigrations_erp --empty myapp --name mi_migracion
"""

from django.core.management import call_command
from django.core.management.base import BaseCommand
from django.db.migrations.loader import MigrationLoader


class Command(BaseCommand):
    help = (
        "Makemigrations sin comprobar historial en default. "
        "Pasa los mismos argumentos que makemigrations (app_label, --merge, etc.)."
    )

    def add_arguments(self, parser):
        parser.add_argument(
            "args",
            metavar="app_label",
            nargs="*",
            help="Nombre de la app. Si no se pasa, se procesan todas.",
        )
        parser.add_argument(
            "--dry-run",
            action="store_true",
            help="Muestra qué migraciones se crearían sin escribirlas.",
        )
        parser.add_argument(
            "--merge",
            action="store_true",
            help="Resuelve conflictos de migraciones (múltiples hojas).",
        )
        parser.add_argument(
            "--empty",
            action="store_true",
            help="Crea una migración vacía.",
        )
        parser.add_argument(
            "--noinput",
            "--no-input",
            action="store_true",
            dest="no_input",
            help="No pedir confirmación.",
        )
        parser.add_argument(
            "-n",
            "--name",
            dest="name",
            help="Nombre de la migración.",
        )
        parser.add_argument(
            "--check",
            action="store_true",
            help=(
                "Finaliza con código de salida distinto de 0 "
                "si hay cambios pendientes."
            ),
        )

    def handle(self, *args, **options):
        # Desactivar la comprobación de historial en default
        original_check = MigrationLoader.check_consistent_history

        def skip_check(loader, connection):
            # El comando ERP no valida el historial de migraciones en default.
            return None

        MigrationLoader.check_consistent_history = skip_check
        try:
            call_command(
                "makemigrations",
                *args,
                dry_run=options.get("dry_run", False),
                merge=options.get("merge", False),
                empty=options.get("empty", False),
                interactive=not options.get("no_input", False),
                name=options.get("name"),
                check=options.get("check", False),
                verbosity=options.get("verbosity", 1),
            )
        finally:
            MigrationLoader.check_consistent_history = original_check
