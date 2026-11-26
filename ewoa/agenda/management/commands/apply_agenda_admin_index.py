"""Fallback ops: crea agenda_public_token_index en catálogo si falta.

Lo normal es ``migrate`` admin (core.0109) o ``migrate_empresa`` (hook al final).
"""

from django.core.management.base import BaseCommand
from django.db import connections
from django.db.migrations.recorder import MigrationRecorder

from ewoa.agenda.services.agenda_admin_index_db import (
    ensure_agenda_public_token_index_table,
)


class Command(BaseCommand):
    help = "Crea el índice global token→empresa de agenda en catálogo admin."

    def add_arguments(self, parser):
        parser.add_argument(
            "--database",
            default="default",
            help="Alias BD catálogo",
        )

    def handle(self, *args, **options):
        db_alias = options["database"]
        ensure_agenda_public_token_index_table(db_alias)
        connection = connections[db_alias]
        recorder = MigrationRecorder(connection)
        applied = recorder.applied_migrations()
        if ("agenda", "0001_initial") not in applied:
            recorder.record_applied("agenda", "0001_initial")
        self.stdout.write(
            self.style.SUCCESS(
                f"agenda_public_token_index OK en {db_alias} "
                f"(DB: {connection.settings_dict.get('NAME')})"
            )
        )
