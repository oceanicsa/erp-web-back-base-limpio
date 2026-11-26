"""Detalle: descuentos en requerido (1) pasan a opcional (2)."""

from django.db import migrations
from django.utils import timezone


def fix_det_descuentos_opcional(apps, schema_editor):
    TipoDocumento = apps.get_model("inventory", "TipoDocumento")
    db = schema_editor.connection.alias
    now = timezone.now()
    qs_pct = TipoDocumento.objects.using(db).filter(det_req_descuento_porcentaje=1)
    qs_val = TipoDocumento.objects.using(db).filter(det_req_descuento_dinero=1)
    qs_pct.update(det_req_descuento_porcentaje=2, updated_at=now)
    qs_val.update(det_req_descuento_dinero=2, updated_at=now)


class Migration(migrations.Migration):

    dependencies = [
        ("inventory", "0144_reseed_menu_facturacion_flags"),
    ]

    operations = [
        migrations.RunPython(fix_det_descuentos_opcional, migrations.RunPython.noop),
    ]
