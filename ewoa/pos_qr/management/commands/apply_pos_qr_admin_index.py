"""
Crea pos_qr_table_token_index en la BD admin (default) sin ejecutar migrate pos_qr completo.
Útil cuando migrate --database=default falla por migraciones ajenas (ej. common.0009).

  python manage.py apply_pos_qr_admin_index
  python manage.py apply_pos_qr_admin_index --database=default

Nota: pos_qr_pasarela_wompi_webhook_index lo migra admin-back
(core.0060_pasarela_wompi_webhook_index), no este comando.
"""

from django.core.management.base import BaseCommand
from django.db import connections
from django.db.migrations.recorder import MigrationRecorder


class Command(BaseCommand):
    help = "Crea la tabla pos_qr_table_token_index en la BD admin y registra pos_qr.0001_initial."

    def add_arguments(self, parser):
        parser.add_argument(
            "--database",
            default="default",
            help="Alias de BD admin (por defecto: default)",
        )

    def handle(self, *args, **options):
        db_alias = options["database"]
        connection = connections[db_alias]

        create_table = """
        CREATE TABLE IF NOT EXISTS pos_qr_table_token_index (
            id serial PRIMARY KEY,
            mesa_id bigint NOT NULL CHECK (mesa_id >= 0),
            token varchar(64) NOT NULL UNIQUE,
            is_active boolean NOT NULL DEFAULT true,
            created_at timestamptz NOT NULL DEFAULT now(),
            regenerated_at timestamptz NULL,
            empresa_id integer NOT NULL
                REFERENCES core_suscriptorempresa(id) ON DELETE CASCADE,
            CONSTRAINT pos_qr_token_index_empresa_mesa_unique
                UNIQUE (empresa_id, mesa_id)
        )
        """
        create_index = """
        CREATE INDEX IF NOT EXISTS pos_qr_tabl_is_acti_2_idx
            ON pos_qr_table_token_index (is_active)
        """

        with connection.cursor() as cursor:
            cursor.execute(create_table)
            cursor.execute(create_index)

        recorder = MigrationRecorder(connection)
        if ("pos_qr", "0001_initial") not in recorder.applied_migrations():
            recorder.record_applied("pos_qr", "0001_initial")

        self.stdout.write(
            self.style.SUCCESS(
                f"pos_qr_table_token_index listo en {db_alias} "
                f"(DB: {connection.settings_dict.get('NAME')})"
            )
        )
