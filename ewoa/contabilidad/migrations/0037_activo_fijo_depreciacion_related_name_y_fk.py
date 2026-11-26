"""Alinea ActivoFijoDepreciacion con el catálogo unificado ctm_tipo_activo_fijo.

1. related_name distinto al maestro ActivoFijo (evita fields.E304/E305).
2. FK de depreciación → ``ctm_tipo_activo_fijo`` (post-rename 0025/0035).
3. Elimina tabla huérfana ``ctp_regla_depreciacion_activo_fijo`` si quedó vacía.
"""

from __future__ import annotations

import django.db.models.deletion
from django.db import migrations, models

TABLA_DEPRECIACION = "ctp_activo_fijo_depreciacion"
TABLA_REGLA_LEGACY = "ctp_regla_depreciacion_activo_fijo"
TABLA_TIPO = "ctm_tipo_activo_fijo"
COLUMNA_FK = "regla_depreciacion_id"


def _repoint_fk_depreciacion(apps, schema_editor):
    connection = schema_editor.connection
    if connection.vendor != "postgresql":
        return

    tables = set(connection.introspection.table_names())
    if TABLA_DEPRECIACION not in tables or TABLA_TIPO not in tables:
        return

    with connection.cursor() as cursor:
        cursor.execute(
            """
            SELECT tc.constraint_name, ccu.table_name AS foreign_table
            FROM information_schema.table_constraints AS tc
            JOIN information_schema.key_column_usage AS kcu
              ON tc.constraint_name = kcu.constraint_name
             AND tc.table_schema = kcu.table_schema
            JOIN information_schema.constraint_column_usage AS ccu
              ON ccu.constraint_name = tc.constraint_name
             AND ccu.table_schema = tc.table_schema
            WHERE tc.constraint_type = 'FOREIGN KEY'
              AND tc.table_schema = current_schema()
              AND tc.table_name = %s
              AND kcu.column_name = %s
            """,
            [TABLA_DEPRECIACION, COLUMNA_FK],
        )
        rows = cursor.fetchall()
        for constraint_name, foreign_table in rows:
            if foreign_table == TABLA_TIPO:
                continue
            cursor.execute(
                f'ALTER TABLE "{TABLA_DEPRECIACION}" '
                f'DROP CONSTRAINT IF EXISTS "{constraint_name}"'
            )

        cursor.execute(
            """
            SELECT 1
            FROM information_schema.table_constraints AS tc
            JOIN information_schema.key_column_usage AS kcu
              ON tc.constraint_name = kcu.constraint_name
             AND tc.table_schema = kcu.table_schema
            JOIN information_schema.constraint_column_usage AS ccu
              ON ccu.constraint_name = tc.constraint_name
             AND ccu.table_schema = tc.table_schema
            WHERE tc.constraint_type = 'FOREIGN KEY'
              AND tc.table_schema = current_schema()
              AND tc.table_name = %s
              AND kcu.column_name = %s
              AND ccu.table_name = %s
            """,
            [TABLA_DEPRECIACION, COLUMNA_FK, TABLA_TIPO],
        )
        if cursor.fetchone() is None:
            cursor.execute(
                f'''
                ALTER TABLE "{TABLA_DEPRECIACION}"
                  ADD CONSTRAINT
                    "ctp_activo_fijo_depr_regla_depreciacion_i_fk_ctm_tipo"
                  FOREIGN KEY ("{COLUMNA_FK}")
                  REFERENCES "{TABLA_TIPO}" ("id")
                  DEFERRABLE INITIALLY DEFERRED
                '''
            )

        if TABLA_REGLA_LEGACY in tables:
            cursor.execute(f'SELECT COUNT(*) FROM "{TABLA_REGLA_LEGACY}"')
            (count,) = cursor.fetchone()
            if count == 0:
                cursor.execute(f'DROP TABLE IF EXISTS "{TABLA_REGLA_LEGACY}" CASCADE')


def _noop_reverse(apps, schema_editor):
    pass


class Migration(migrations.Migration):

    dependencies = [
        ("contabilidad", "0036_merge_activos_fijos_puente_indicadores"),
    ]

    operations = [
        migrations.AlterField(
            model_name="activofijodepreciacion",
            name="regla_depreciacion",
            field=models.ForeignKey(
                on_delete=django.db.models.deletion.PROTECT,
                related_name="activos_fijos_depreciacion",
                to="contabilidad.regladepreciacionactivofijo",
                verbose_name="tipo de activo",
            ),
        ),
        migrations.RunPython(_repoint_fk_depreciacion, _noop_reverse),
    ]
