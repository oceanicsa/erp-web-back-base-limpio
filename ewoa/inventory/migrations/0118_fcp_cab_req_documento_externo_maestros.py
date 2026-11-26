"""FCP: documento externo requerido (alineado con simplificación compra)."""

from django.db import migrations


def alinear_fcp_documento_externo(apps, schema_editor):
    TipoDocumento = apps.get_model("inventory", "TipoDocumento")
    qs = TipoDocumento.objects.using(schema_editor.connection.alias)
    qs.filter(codigo="FCP", cab_req_documento_externo=0).update(
        cab_req_documento_externo=1
    )
    qs.filter(codigo="NCP", es_documento_electronico=True).update(
        es_documento_electronico=False
    )


class Migration(migrations.Migration):

    dependencies = [
        ("inventory", "0117_importar_movimientos_facturacion_job"),
    ]

    operations = [
        migrations.RunPython(
            alinear_fcp_documento_externo,
            migrations.RunPython.noop,
        ),
    ]
