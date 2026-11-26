"""Renombra tabla de reglas depreciación a ``ctm_tipo_activo_fijo``."""

from django.db import migrations

TABLA_REGLA_TMP = "ctp_regla_depreciacion_activo_fijo"
TABLA_FINAL = "ctm_tipo_activo_fijo"


def _rename_regla_to_ctm_tipo(apps, schema_editor):
    connection = schema_editor.connection
    tables = set(connection.introspection.table_names())

    if TABLA_FINAL in tables and TABLA_REGLA_TMP not in tables:
        # Ya está con el nombre final (p.ej. reintento o tenant ya alineado).
        return

    if TABLA_REGLA_TMP not in tables:
        return

    if TABLA_FINAL in tables:
        # Evitar choque: conservar catálogo en nombre final, soltar tmp vacío.
        with connection.cursor() as cursor:
            cursor.execute(f'DROP TABLE IF EXISTS "{TABLA_REGLA_TMP}" CASCADE')
        return

    with connection.cursor() as cursor:
        cursor.execute(f'ALTER TABLE "{TABLA_REGLA_TMP}" RENAME TO "{TABLA_FINAL}"')


def _noop_reverse(apps, schema_editor):
    pass


class Migration(migrations.Migration):
    dependencies = [
        ("contabilidad", "0034_unificar_activo_fijo_con_regla_depreciacion"),
    ]

    operations = [
        migrations.SeparateDatabaseAndState(
            state_operations=[
                migrations.AlterModelTable(
                    name="regladepreciacionactivofijo",
                    table=TABLA_FINAL,
                ),
            ],
            database_operations=[
                migrations.RunPython(_rename_regla_to_ctm_tipo, _noop_reverse),
            ],
        ),
        migrations.AlterModelOptions(
            name="regladepreciacionactivofijo",
            options={
                "ordering": ["orden", "codigo"],
                "permissions": [
                    (
                        "regladepreciacionactivofijo_export",
                        "Exportar tipos de activo",
                    ),
                    (
                        "regladepreciacionactivofijo_print",
                        "Imprimir tipos de activo",
                    ),
                ],
                "verbose_name": "tipo de activo fijo",
                "verbose_name_plural": "tipos de activo fijo",
            },
        ),
    ]
