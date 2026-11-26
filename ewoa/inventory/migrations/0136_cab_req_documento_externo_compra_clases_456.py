"""FC/NC/ND compra y DS: documento externo requerido en datos viejos."""

from django.db import migrations
from django.utils import timezone


def _documento_externo_requerido_clases_compra(apps, schema_editor):
    TipoDocumento = apps.get_model("inventory", "TipoDocumento")
    TipoDocumento.objects.using(schema_editor.connection.alias).filter(
        clase_documento__in=(4, 5, 6, 7),
        cab_req_documento_externo=0,
    ).update(cab_req_documento_externo=1, updated_at=timezone.now())


class Migration(migrations.Migration):

    dependencies = [
        ("inventory", "0135_activar_modo_interfaz_contabilidad_todos_tipos"),
    ]

    operations = [
        migrations.RunPython(
            _documento_externo_requerido_clases_compra,
            reverse_code=migrations.RunPython.noop,
        ),
    ]
