# UUID para sincronización catálogo admin → tenant

import uuid

from django.db import migrations, models

_FINAL_UUID = dict(
    db_index=True,
    default=uuid.uuid4,
    editable=False,
    unique=True,
)


def _add_uuid_column_and_backfill(apps, schema_editor):
    connection = schema_editor.connection
    if connection.vendor != "postgresql":
        return

    qn = connection.ops.quote_name
    table = qn("ttp_dian_tipo_rechazo_evento")
    col = qn("uuid")

    with connection.cursor() as cursor:
        cursor.execute(
            """
            SELECT EXISTS (
                SELECT 1 FROM information_schema.tables
                WHERE table_schema = current_schema()
                  AND table_name = 'ttp_dian_tipo_rechazo_evento'
            )
            """
        )
        if not cursor.fetchone()[0]:
            return

        cursor.execute(
            """
            SELECT EXISTS (
                SELECT 1 FROM information_schema.columns
                WHERE table_schema = current_schema()
                  AND table_name = 'ttp_dian_tipo_rechazo_evento'
                  AND column_name = 'uuid'
            )
            """
        )
        if not cursor.fetchone()[0]:
            cursor.execute(f"ALTER TABLE {table} ADD COLUMN {col} uuid NULL")

        cursor.execute(
            f"UPDATE {table} SET {col} = gen_random_uuid() WHERE {col} IS NULL"
        )
        cursor.execute(f"ALTER TABLE {table} ALTER COLUMN {col} SET NOT NULL")
        cursor.execute(
            """
            CREATE UNIQUE INDEX IF NOT EXISTS
            ttp_dian_tipo_rechazo_evento_uuid_key
            ON ttp_dian_tipo_rechazo_evento (uuid)
            """
        )
        cursor.execute(
            """
            CREATE INDEX IF NOT EXISTS
            ttp_dian_tipo_rechazo_evento_uuid_idx
            ON ttp_dian_tipo_rechazo_evento (uuid)
            """
        )


def _drop_uuid_column(apps, schema_editor):
    connection = schema_editor.connection
    if connection.vendor != "postgresql":
        return

    qn = connection.ops.quote_name
    table = qn("ttp_dian_tipo_rechazo_evento")
    col = qn("uuid")

    with connection.cursor() as cursor:
        cursor.execute(
            "DROP INDEX IF EXISTS ttp_dian_tipo_rechazo_evento_uuid_key"
        )
        cursor.execute(
            "DROP INDEX IF EXISTS ttp_dian_tipo_rechazo_evento_uuid_idx"
        )
        cursor.execute(f"ALTER TABLE {table} DROP COLUMN IF EXISTS {col}")


class Migration(migrations.Migration):

    dependencies = [
        ("inventory", "0064_tipodeinventario_clasificacion"),
    ]

    operations = [
        migrations.SeparateDatabaseAndState(
            state_operations=[
                migrations.AddField(
                    model_name="diantiporechazoevento",
                    name="uuid",
                    field=models.UUIDField(
                        db_index=True, editable=False, null=True
                    ),
                ),
                migrations.AlterField(
                    model_name="diantiporechazoevento",
                    name="uuid",
                    field=models.UUIDField(**_FINAL_UUID),
                ),
            ],
            database_operations=[
                migrations.RunPython(
                    _add_uuid_column_and_backfill,
                    _drop_uuid_column,
                ),
            ],
        ),
    ]
