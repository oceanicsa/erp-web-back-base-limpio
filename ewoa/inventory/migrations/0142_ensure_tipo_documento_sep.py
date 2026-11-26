"""Crea el maestro SEP (Separado POS) en tenants que aún no lo tengan."""

from django.db import migrations
from django.utils import timezone


def _defaults_sep():
    return {
        "uuid": "8c1a045d-4a0e-4de6-9490-cc2cb9f2f001",
        "descripcion": "Separado POS",
        "naturaleza": "S",
        "activo": True,
        "clase_documento": 22,
        "afecta_inventario": False,
        "compromete_inventario": True,
        "requiere_cantidad": True,
        "toma_costo_promedio": False,
        "control_precio_venta": True,
        "es_documento_electronico": False,
        "kit_generar_consumo": False,
        "cab_req_forma_pago": 2,
        "cab_req_tercero": 1,
        "cab_req_dir_despacho": 0,
        "cab_req_patron_contable": 0,
        "cab_req_documento_externo": 0,
        "cab_req_vendedor": 1,
        "cab_req_inc_bolsa": 0,
        "inc_bolsa_cantidad_sugerir": 0,
        "cab_req_flete": 0,
        "cab_req_domicilio": 0,
        "cab_req_orden_de_compra": 0,
        "cab_req_contrato": 0,
        "cab_req_observacion": 1,
        "det_req_tarifa_iva": 1,
        "det_req_tarifa_impoconsumo": 0,
        "det_req_descuento_porcentaje": 2,
        "det_req_descuento_dinero": 0,
        "det_req_vendedor": 0,
        "det_req_centro_de_costo": 0,
        "det_req_tercero01": 0,
        "det_req_observacion": 0,
        "cab_req_operador_crediticio": 0,
        "modo_interfaz_cxc": 0,
        "modo_interfaz_cxp": 0,
        "modo_interfaz_contabilidad": 0,
        "mostrar_tipo_operacion_dian_en_movimiento": False,
    }


def ensure_tipo_documento_sep(apps, schema_editor):
    TipoDocumento = apps.get_model("inventory", "TipoDocumento")
    db = schema_editor.connection.alias
    now = timezone.now()
    defaults = _defaults_sep()
    TipoDocumento.objects.using(db).update_or_create(
        codigo="SEP",
        defaults={**defaults, "updated_at": now},
    )
    TipoDocumento.objects.using(db).filter(clase_documento=22).update(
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
        updated_at=now,
    )


class Migration(migrations.Migration):

    dependencies = [
        ("inventory", "0141_merge_20261110_1509"),
    ]

    operations = [
        migrations.RunPython(ensure_tipo_documento_sep, migrations.RunPython.noop),
    ]
