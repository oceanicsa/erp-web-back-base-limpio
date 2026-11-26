"""
Helpers pytest — contabilización IA inventario.
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from uuid import uuid4

from ewoa.common.models.periodo import EstadoPeriodoChoices, Periodo
from ewoa.common.tests.factories import TerceroFactory
from ewoa.contabilidad.models.activo_fijo import ActivoFijo
from ewoa.contabilidad.models.activo_fijo_documento import ActivoFijoDocumento
from ewoa.contabilidad.models.contabilidad_metodo_ia import (
    ContabilidadMetodoIa,
    MetodoContabilizacionChoices,
)
from ewoa.contabilidad.models.tipo_comprobante import (
    ClaseDocumentoComprobanteChoices,
    TipoComprobante,
)
from ewoa.contabilidad.tests.contabilidad_puente_helpers import (
    cuenta_detalle_contabilidad,
    parametrizar_tipo_inventario_contabilidad,
    producto_servicio_sin_inventario,
)
from ewoa.contabilidad.tests.factories import (
    FormaPagoCuentaContableFactory,
    ReglaDepreciacionActivoFijoFactory,
    TipoActivoFijoCuentaContableFactory,
    TipoComprobanteConsecutivoFactory,
)
from ewoa.core.tests.factories import TipoDeInventarioFactory
from ewoa.inventory.constants.tipo_documento_constants import TipoDocumentoConstants
from ewoa.inventory.models.tipo_documento import CabReqFormaPagoChoices
from ewoa.inventory.models.tipo_inventario import TipoInventarioClasificacionChoices
from ewoa.inventory.tests.factories import (
    BodegaFactory,
    CentroDeCostoFactory,
    DianTarifaIvaFactory,
    DocumentoFactory,
    DocumentoItemFactory,
    FormaDePagoFactory,
    ProductoFactory,
    TipoDocumentoFactory,
)
from ewoa.users.tests.factories import UserFactory


def admin_config_ia_mock(
    *,
    operacion: str = "compra_inventario",
    prefijos_debito: str = "61,51,14",
    prefijos_credito: str = "22,23,13",
) -> dict:
    return {
        "openrouter_api_key": "sk-test-contabilidad-ia",
        "modelo": "test/contabilidad-ia",
        "temperatura": 0,
        "timeout_segundos": 30,
        "top_k_cuentas": 50,
        "reintentos": 0,
        "prompt": {"contenido": "Eres asistente contable. Responde solo JSON."},
        "mapa_contexto": [
            {
                "operacion": "compra_inventario",
                "prefijos_debito": (
                    prefijos_debito if operacion == "compra_inventario" else "61,51,14"
                ),
                "prefijos_credito": (
                    prefijos_credito if operacion == "compra_inventario" else "22,23,13"
                ),
                "cuenta_comodin": "",
            },
            {
                "operacion": "recaudo_cartera",
                "prefijos_debito": "11,13,53,41",
                "prefijos_credito": "13,28,41",
                "cuenta_comodin": "",
            },
            {
                "operacion": "nota_credito_cartera",
                "prefijos_debito": "41,53",
                "prefijos_credito": "13",
                "cuenta_comodin": "",
            },
            {
                "operacion": "nota_debito_cartera",
                "prefijos_debito": "13",
                "prefijos_credito": "41,42",
                "cuenta_comodin": "",
            },
            {
                "operacion": "venta",
                "prefijos_debito": "13,61,14",
                "prefijos_credito": "41",
                "cuenta_comodin": "419595",
            },
            {
                "operacion": "gasto_servicio",
                "prefijos_debito": (
                    prefijos_debito if operacion == "gasto_servicio" else "51,52"
                ),
                "prefijos_credito": (
                    prefijos_credito if operacion == "gasto_servicio" else "22,23"
                ),
                "cuenta_comodin": "",
            },
            {
                "operacion": "compra_activo",
                "prefijos_debito": "15,24",
                "prefijos_credito": "22,23",
                "cuenta_comodin": "",
            },
        ],
    }


def configurar_metodo_ia(*, umbral: int = 80) -> ContabilidadMetodoIa:
    cfg = ContabilidadMetodoIa.obtener_o_crear()
    cfg.metodo = MetodoContabilizacionChoices.IA
    cfg.umbral = umbral
    cfg.instrucciones = "Pruebas automatizadas IA."
    cfg.save(update_fields=["metodo", "umbral", "instrucciones", "updated_at"])
    return cfg


def setup_fc_compra_servicio():
    """FC compra, ítem servicio sin IVA, motor y FP parametrizados.

    Devuelve doc, tipo_comprobante, cuenta_proceso (contrapartida IA esperada).
    """
    uid = uuid4().hex[:4]
    Periodo.objects.get_or_create(
        anio=2026,
        mes=6,
        defaults={"estado": EstadoPeriodoChoices.ABIERTO},
    )
    bodega = BodegaFactory(
        activo=True,
        prefijo=f"C{uid}"[:5],
        descripcion=f"Bodega IA compra {uid}",
    )
    tipo_doc = TipoDocumentoFactory(
        clase_documento=TipoDocumentoConstants.CLASE_FACTURA_COMPRA,
        cab_req_forma_pago=CabReqFormaPagoChoices.SI_UNICO,
        activo=True,
    )
    tipo_ctb = TipoComprobante.objects.create(
        codigo=f"IA{uid}",
        descripcion=f"FC compra IA {uid}",
        clase_documento=ClaseDocumentoComprobanteChoices.ORIGEN_INVENTARIOS,
        tipo_de_documento=tipo_doc,
        activo=True,
    )
    TipoComprobanteConsecutivoFactory(tipo_comprobante=tipo_ctb, bodega=bodega)
    tipo_inv = TipoDeInventarioFactory(
        activo=True,
        es_servicio=True,
        controla_inventario=False,
        descripcion=f"Servicio compra IA {uid}",
    )
    producto, tarifa_iva = producto_servicio_sin_inventario(
        tipo_inventario=tipo_inv,
        codigo=f"P{uid}",
    )
    regla_ti, cuenta_proceso = parametrizar_tipo_inventario_contabilidad(
        tipo_inventario=producto.tipo_inventario,
        clase_documento=TipoDocumentoConstants.CLASE_FACTURA_COMPRA,
        tarifa_iva=tarifa_iva,
    )
    forma = FormaDePagoFactory(activo=True)
    cuenta_fp = cuenta_detalle_contabilidad(cuenta_contable=f"2205{uid}")
    FormaPagoCuentaContableFactory(
        forma_pago=forma,
        clase_documento=TipoDocumentoConstants.CLASE_FACTURA_COMPRA,
        cuenta_contable=cuenta_fp,
    )
    user = UserFactory(is_superuser=True)
    tercero = TerceroFactory(activo=True)
    total = Decimal("1000")
    doc = DocumentoFactory(
        tipo_de_documento=tipo_doc,
        forma_de_pago=forma,
        prefijo=bodega.prefijo,
        fecha=date(2026, 6, 15),
        tercero=tercero,
        tot_gran_total=total,
        usuario=user,
        anulado=False,
    )
    DocumentoItemFactory(
        documento=doc,
        numero_item=1,
        bodega=bodega,
        producto=producto,
        centro_costo=CentroDeCostoFactory(activo=True),
        tercero=tercero,
        cantidad=1,
        costo_unitario=0,
        precio_unitario=1000.0,
        tot_base=total,
        tot_valor_iva=Decimal("0"),
        impuesto_iva=tarifa_iva,
        tot_gran_total=total,
    )
    return {
        "doc": doc,
        "tipo_comprobante": tipo_ctb,
        "cuenta_proceso": cuenta_proceso,
        "cuenta_fp": cuenta_fp,
        "user": user,
        "total": total,
        "regla_ti": regla_ti,
        "bodega": bodega,
    }


def setup_fc_compra_producto_y_af():
    """
    FC con ítem servicio + línea activo fijo (paridad motor parametrización).
    """
    base = setup_fc_compra_servicio()
    doc = base["doc"]
    bodega = base["bodega"]
    uid = uuid4().hex[:4]
    tipo_af = ReglaDepreciacionActivoFijoFactory(
        codigo=f"MX{uid}"[:8],
        descripcion=f"Mixto AF {uid}",
        activo=True,
    )
    cuenta_activo_af = cuenta_detalle_contabilidad(cuenta_contable=f"1524{uid}")
    cuenta_iva_af = cuenta_detalle_contabilidad(cuenta_contable=f"2408{uid}")
    TipoActivoFijoCuentaContableFactory(
        tipo_activo_fijo=tipo_af,
        cuenta_contable_activo=cuenta_activo_af,
        cuenta_contable_iva=cuenta_iva_af,
    )
    activo = ActivoFijo.objects.create(
        codigo=f"AF{uid}",
        descripcion=f"Equipo mixto {uid}",
        regla_depreciacion=tipo_af,
        vida_util=60,
        activo=True,
        created_by=base["user"],
        updated_by=base["user"],
    )
    af_base = Decimal("500000")
    af_iva = Decimal("95000")
    af_total = af_base + af_iva
    ActivoFijoDocumento.objects.create(
        documento=doc,
        activo_fijo=activo,
        bodega=bodega,
        cantidad=Decimal("1"),
        valor_unitario=af_base,
        porcentaje_iva=Decimal("19"),
        valor_iva=af_iva,
        descuento_porcentaje=Decimal("0"),
        descuento_valor=Decimal("0"),
        descuento_total=Decimal("0"),
        valor_total=af_total,
    )
    doc.tot_gran_total = base["total"] + af_total
    doc.tot_valor_iva = af_iva
    doc.save(update_fields=["tot_gran_total", "tot_valor_iva"])
    return {
        **base,
        "total": doc.tot_gran_total,
        "af_base": af_base,
        "af_iva": af_iva,
        "cuenta_iva_af": cuenta_iva_af,
    }


def setup_fv_mercancia_con_costo():  # pylint: disable=too-many-locals
    """
    FV mercancía con costo en ítem (inventario + costo de ventas en motor).
    """
    uid = uuid4().hex[:4]
    Periodo.objects.get_or_create(
        anio=2026,
        mes=6,
        defaults={"estado": EstadoPeriodoChoices.ABIERTO},
    )
    bodega = BodegaFactory(activo=True, prefijo=f"V{uid}"[:5])
    tipo_doc = TipoDocumentoFactory(
        clase_documento=TipoDocumentoConstants.CLASE_FACTURA_VENTA,
        cab_req_forma_pago=CabReqFormaPagoChoices.SI_UNICO,
        activo=True,
    )
    tipo_inv = TipoDeInventarioFactory(
        activo=True,
        es_servicio=False,
        controla_inventario=True,
        tipo_inventario=TipoInventarioClasificacionChoices.MERCANCIA,
        descripcion=f"Merc IA {uid}",
    )
    tarifa_iva = DianTarifaIvaFactory(
        porcentaje=Decimal("0"),
        exento=True,
        excluido=False,
        activo=True,
    )
    producto = ProductoFactory(
        activo=True,
        tipo_inventario=tipo_inv,
        tarifa_iva=tarifa_iva,
        codigo=f"MV{uid}",
    )
    cuenta_proceso = cuenta_detalle_contabilidad(cuenta_contable="419595")
    cuenta_puente = cuenta_detalle_contabilidad(cuenta_contable=f"4175{uid}")
    cuenta_inventario = cuenta_detalle_contabilidad(cuenta_contable=f"1400{uid}")
    cuenta_costo = cuenta_detalle_contabilidad(cuenta_contable=f"6100{uid}")
    parametrizar_tipo_inventario_contabilidad(
        tipo_inventario=tipo_inv,
        clase_documento=TipoDocumentoConstants.CLASE_FACTURA_VENTA,
        tarifa_iva=tarifa_iva,
        cuenta_proceso=cuenta_proceso,
        cuenta_devoluciones_descuentos=cuenta_puente,
        cuenta_inventario=cuenta_inventario,
        cuenta_costo=cuenta_costo,
    )
    forma = FormaDePagoFactory(activo=True)
    cuenta_fp = cuenta_detalle_contabilidad(cuenta_contable=f"1305{uid}")
    FormaPagoCuentaContableFactory(
        forma_pago=forma,
        clase_documento=TipoDocumentoConstants.CLASE_FACTURA_VENTA,
        cuenta_contable=cuenta_fp,
    )
    user = UserFactory(is_superuser=True)
    tercero = TerceroFactory(activo=True)
    base = Decimal("1000")
    costo_u = Decimal("400")
    cantidad = Decimal("2")
    doc = DocumentoFactory(
        tipo_de_documento=tipo_doc,
        forma_de_pago=forma,
        prefijo=bodega.prefijo,
        fecha=date(2026, 6, 15),
        tercero=tercero,
        tot_gran_total=base,
        usuario=user,
        anulado=False,
    )
    DocumentoItemFactory(
        documento=doc,
        numero_item=1,
        bodega=bodega,
        producto=producto,
        centro_costo=CentroDeCostoFactory(activo=True),
        tercero=tercero,
        cantidad=cantidad,
        costo_unitario=float(costo_u),
        precio_unitario=float(base),
        tot_base=base,
        tot_valor_iva=Decimal("0"),
        impuesto_iva=tarifa_iva,
        tot_gran_total=base,
        ibua_valor=Decimal("0"),
        icui_valor=Decimal("0"),
        licor_valor=Decimal("0"),
        cigarrillo_valor=Decimal("0"),
        tot_valor_inc=Decimal("0"),
    )
    costo_total = costo_u * cantidad
    return {
        "doc": doc,
        "cuenta_proceso": cuenta_proceso,
        "cuenta_inventario": cuenta_inventario,
        "cuenta_costo": cuenta_costo,
        "cuenta_fp": cuenta_fp,
        "base": base,
        "costo_total": costo_total,
    }
