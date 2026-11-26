"""Instala funciones SQL de verificación de saldos contables en la BD tenant."""

from pathlib import Path

from django.db import migrations


def _instalar_funciones_verificacion_saldos(apps, schema_editor):
    sql_path = (
        Path(__file__).resolve().parents[1]
        / "utils_scripts_db"
        / "procedures"
        / "procedimiento_verificacion_saldos_contables.sql"
    )
    sql_script = sql_path.read_text(encoding="utf-8")
    with schema_editor.connection.cursor() as cursor:
        cursor.execute(sql_script)


class Migration(migrations.Migration):

    dependencies = [
        ("contabilidad", "0019_tmp_saldo_contabilidad_verificacion_tercero_cc"),
    ]

    operations = [
        migrations.RunPython(
            _instalar_funciones_verificacion_saldos,
            migrations.RunPython.noop,
        ),
    ]
