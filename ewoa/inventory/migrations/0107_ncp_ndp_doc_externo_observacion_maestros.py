"""NCP/NDP: documento externo requerido; CONK/REM: observación siempre solicitada."""

from django.db import migrations


def alinear_maestros_simplificacion(apps, schema_editor):
    TipoDocumento = apps.get_model("inventory", "TipoDocumento")
    qs = TipoDocumento.objects.using(schema_editor.connection.alias)
    qs.filter(codigo__in=["NCP", "NDP"]).update(cab_req_documento_externo=1)
    qs.filter(codigo__in=["CONK", "REM"], cab_req_observacion=0).update(
        cab_req_observacion=1
    )


class Migration(migrations.Migration):

    dependencies = [
        ("inventory", "0106_co_simplificacion_parametros"),
    ]

    operations = [
        migrations.RunPython(
            alinear_maestros_simplificacion,
            migrations.RunPython.noop,
        ),
    ]
