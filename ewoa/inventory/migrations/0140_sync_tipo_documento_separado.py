"""Sincroniza parámetros del maestro SEP (clase Separado) con definición Tomás."""

from django.db import migrations
from django.utils import timezone


def sync_tipo_separado(apps, schema_editor):
    TipoDocumento = apps.get_model("inventory", "TipoDocumento")
    qs = TipoDocumento.objects.using(schema_editor.connection.alias).filter(
        clase_documento=22,
    )
    qs.update(
        afecta_inventario=False,
        compromete_inventario=True,
        toma_costo_promedio=False,
        control_precio_venta=True,
        cab_req_forma_pago=2,
        cab_req_tercero=1,
        cab_req_vendedor=1,
        cab_req_observacion=1,
        det_req_tarifa_iva=1,
        det_req_descuento_porcentaje=2,
        det_req_descuento_dinero=0,
        modo_interfaz_contabilidad=0,
        updated_at=timezone.now(),
    )


class Migration(migrations.Migration):

    dependencies = [
        ("inventory", "0139_alter_facturacionmasivaejecucion_permitir_repetir_periodo"),
    ]

    operations = [
        migrations.RunPython(sync_tipo_separado, migrations.RunPython.noop),
    ]
