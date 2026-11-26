# Repara BDs tenant con 0008/0009 en django_migrations pero sin columnas DDL.

from django.db import migrations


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


def _agregar_columnas_programacion_si_faltan(apps, schema_editor):
    if schema_editor.connection.vendor != "postgresql":
        return
    with schema_editor.connection.cursor() as cursor:
        if not _tabla_integracion_conexion_existe(cursor):
            return
        cursor.execute(
            """
            ALTER TABLE integracion_conexion
            ADD COLUMN IF NOT EXISTS programacion_habilitada boolean
                NOT NULL DEFAULT false;
            ALTER TABLE integracion_conexion
            ADD COLUMN IF NOT EXISTS programacion_hora time NULL;
            ALTER TABLE integracion_conexion
            ADD COLUMN IF NOT EXISTS programacion_cada_dias smallint
                NOT NULL DEFAULT 1;
            ALTER TABLE integracion_conexion
            ADD COLUMN IF NOT EXISTS programacion_ultima_ejecucion date NULL;
            ALTER TABLE integracion_conexion
            ADD COLUMN IF NOT EXISTS programacion_frecuencia varchar(16)
                NOT NULL DEFAULT 'diario';
            ALTER TABLE integracion_conexion
            ADD COLUMN IF NOT EXISTS programacion_dias_semana jsonb
                NOT NULL DEFAULT '[1, 2, 3, 4, 5, 6, 0]'::jsonb;
            ALTER TABLE integracion_conexion
            ADD COLUMN IF NOT EXISTS programacion_zona_horaria varchar(64)
                NOT NULL DEFAULT 'America/Bogota';
            ALTER TABLE integracion_conexion
            ADD COLUMN IF NOT EXISTS envio_alcance varchar(16)
                NOT NULL DEFAULT 'cambios';
            """
        )


class Migration(migrations.Migration):

    dependencies = [
        ("integraciones", "0009_conexion_programacion_ampliada"),
    ]

    operations = [
        migrations.RunPython(
            _agregar_columnas_programacion_si_faltan,
            migrations.RunPython.noop,
        ),
    ]
