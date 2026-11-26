# Campo cursor para pull incremental (spec pasarela)

from django.db import migrations, models


def _tabla_integracion_conexion_existe(cursor) -> bool:
    cursor.execute(
        """
        SELECT EXISTS (
            SELECT 1
            FROM information_schema.tables
            WHERE table_schema = current_schema()
              AND table_name = 'integracion_conexion'
        )
        """
    )
    return bool(cursor.fetchone()[0])


def _agregar_cursor_si_falta(apps, schema_editor):
    """
    Solo en BDs tenant que ya tienen ``integracion_conexion``.
    En catálogo u otras BDs sin esa tabla, no hace nada (migrate_empresa).
    """
    if schema_editor.connection.vendor != "postgresql":
        return
    with schema_editor.connection.cursor() as cursor:
        if not _tabla_integracion_conexion_existe(cursor):
            return
        cursor.execute(
            """
            ALTER TABLE integracion_conexion
            ADD COLUMN IF NOT EXISTS cursor jsonb NOT NULL DEFAULT '{}'
            """
        )


class Migration(migrations.Migration):

    dependencies = [
        (
            "integraciones",
            "0004_rename_integracion_con_modo_idx_integracion_modo_0cce3e_idx_and_more",
        ),
    ]

    operations = [
        migrations.SeparateDatabaseAndState(
            state_operations=[
                migrations.AddField(
                    model_name="integracionconexion",
                    name="cursor",
                    field=models.JSONField(blank=True, default=dict),
                ),
            ],
            database_operations=[
                migrations.RunPython(
                    _agregar_cursor_si_falta,
                    migrations.RunPython.noop,
                ),
            ],
        ),
    ]
