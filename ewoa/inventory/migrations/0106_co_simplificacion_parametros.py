"""Cotización (CO): alinear parámetros fijos de simplificación en tenants existentes."""

from django.db import migrations


def alinear_co_simplificacion_parametros(apps, schema_editor):
    TipoDocumento = apps.get_model("inventory", "TipoDocumento")
    TipoDocumento.objects.using(schema_editor.connection.alias).filter(
        codigo="CO",
        clase_documento=15,
    ).update(
        afecta_inventario=False,
        toma_costo_promedio=True,
        control_precio_venta=True,
        es_documento_electronico=False,
        cab_req_observacion=1,
    )


class Migration(migrations.Migration):

    dependencies = [
        ("inventory", "0105_fcp_ndp_no_electronico"),
    ]

    operations = [
        migrations.RunPython(
            alinear_co_simplificacion_parametros,
            migrations.RunPython.noop,
        ),
    ]
