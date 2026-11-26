"""FCP y NDP no son documento electrónico en tenants existentes."""

from django.db import migrations


def quitar_electronico_fcp_ndp(apps, schema_editor):
    TipoDocumento = apps.get_model("inventory", "TipoDocumento")
    TipoDocumento.objects.using(schema_editor.connection.alias).filter(
        codigo__in=["FCP", "NDP"]
    ).update(es_documento_electronico=False)


class Migration(migrations.Migration):

    dependencies = [
        ("inventory", "0104_documento_correo_message_id_unique"),
    ]

    operations = [
        migrations.RunPython(
            quitar_electronico_fcp_ndp,
            migrations.RunPython.noop,
        ),
    ]
