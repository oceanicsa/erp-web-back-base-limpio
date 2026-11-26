"""Reabre declaraciones de borrador de impuestos en estado definitivo legacy."""

from django.db import migrations


def reabrir_definitivos_legacy(apps, schema_editor):
    connection = schema_editor.connection
    BorradorImpuestoDeclaracion = apps.get_model(
        "contabilidad", "BorradorImpuestoDeclaracion"
    )
    tabla = BorradorImpuestoDeclaracion._meta.db_table
    if tabla not in connection.introspection.table_names():
        return

    BorradorImpuestoDeclaracion.objects.using(connection.alias).filter(
        estado=2
    ).update(
        estado=1,
        marcado_definitivo_en=None,
        marcado_definitivo_por_id=None,
    )


class Migration(migrations.Migration):

    dependencies = [
        ("contabilidad", "0070_erp_pyme_tipo_codigo_oceanic"),
    ]

    operations = [
        migrations.RunPython(
            reabrir_definitivos_legacy,
            migrations.RunPython.noop,
        ),
    ]
