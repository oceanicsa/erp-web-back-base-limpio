"""Separado: descuento en línea opcional (no exigir valor > 0 en POS)."""

from django.db import migrations
from django.utils import timezone


def fix_sep_det_descuento(apps, schema_editor):
    TipoDocumento = apps.get_model("inventory", "TipoDocumento")
    db = schema_editor.connection.alias
    TipoDocumento.objects.using(db).filter(clase_documento=22).update(
        det_req_descuento_porcentaje=2,
        det_req_descuento_dinero=0,
        updated_at=timezone.now(),
    )


class Migration(migrations.Migration):

    dependencies = [
        ("inventory", "0142_ensure_tipo_documento_sep"),
    ]

    operations = [
        migrations.RunPython(fix_sep_det_descuento, migrations.RunPython.noop),
    ]
