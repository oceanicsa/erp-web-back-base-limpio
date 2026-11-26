"""Crea facturacion_qr_public_token_index en BD admin (default).

python manage.py apply_facturacion_qr_admin_index
"""

from django.core.management.base import BaseCommand
from django.db import connections
from django.db.migrations.recorder import MigrationRecorder

from ewoa.facturacion_qr.services.facturacion_qr_admin_index_db import (
    ensure_facturacion_qr_public_token_index_table,
)


class Command(BaseCommand):
    help = "Crea el índice global token→empresa en BD admin."

    def add_arguments(self, parser):
        parser.add_argument(
            "--database",
            default="default",
            help="Alias BD admin",
        )

    def handle(self, *args, **options):
        db_alias = options["database"]
        ensure_facturacion_qr_public_token_index_table(db_alias)
        connection = connections[db_alias]
        recorder = MigrationRecorder(connection)
        if ("facturacion_qr", "0001_initial") not in recorder.applied_migrations():
            recorder.record_applied("facturacion_qr", "0001_initial")
        self.stdout.write(
            self.style.SUCCESS(f"facturacion_qr_public_token_index OK en {db_alias}")
        )
