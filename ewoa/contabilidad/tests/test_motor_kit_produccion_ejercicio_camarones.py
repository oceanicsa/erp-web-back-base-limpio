"""
Excel flujo_costeo: compra → producción → venta kit (camarones / bolsa / ceviche).

Casos: doc. producción (E/S movimiento) + FV ceviche con sub-kit.
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from unittest.mock import patch
from uuid import uuid4

import pytest
from django.contrib.auth.models import Permission
from django.core.management import call_command

from ewoa.common.models.periodo import EstadoPeriodoChoices, Periodo
from ewoa.common.tests.factories import TerceroFactory
from ewoa.contabilidad.constants.eventos_contabilidad import (
    EVENT_CONTABILIZAR_DOCUMENTO,
    ORIGEN_INVENTORY,
)
from ewoa.contabilidad.models.documento_ct import DocumentoCt
from ewoa.contabilidad.models.documento_ct_item import DebitoCreditoChoices
from ewoa.contabilidad.models.tipo_comprobante import (
    ClaseDocumentoComprobanteChoices,
    TipoComprobante,
)
from ewoa.contabilidad.services.contabilizar_documento_service import (
    ContabilizarDocumentoService,
)
from ewoa.contabilidad.services.motor_reglas_contables.contexto_motor_inventario import (
    preparar_contexto,
)
from ewoa.contabilidad.services.motor_reglas_contables.inventario_v1 import (
    MotorReglasInventarioV1,
)
from ewoa.contabilidad.services.motor_reglas_contables.tipo_inventario_reglas_v1 import (
    generar_lineas_tipo_inventario_desde_contexto,
    preparar_tipo_inventario,
)
from ewoa.contabilidad.tests.contabilidad_puente_helpers import (
    cuenta_detalle_contabilidad,
    parametrizar_conceptos_venta_contabilidad,
    parametrizar_tipo_inventario_contabilidad,
    tarifa_iva_sin_impuesto,
)
from ewoa.contabilidad.tests.factories import (
    FormaPagoCuentaContableFactory,
    TipoComprobanteConsecutivoFactory,
)
from ewoa.contabilidad.tests.test_motor_tipo_inventario_notas_nc_nd import _lineas_capa
from ewoa.core.models.evento_cola import EstadoEventoColaChoices, EventoCola
from ewoa.core.queue import EventEnvelope
from ewoa.core.queue.constants import DOMINIO_CONTABILIDAD
from ewoa.core.tests.factories import TipoDeInventarioFactory
from ewoa.inventory.constants.tipo_documento_constants import TipoDocumentoConstants
from ewoa.inventory.models.documentos import (
    EstadoInterfazContabilidadChoices,
    OrigenChoices,
)
from ewoa.inventory.models.tipo_documento import (
    CabReqFormaPagoChoices,
    ModoInterfazContabilidadChoices,
)
from ewoa.inventory.services.documento_kit_services import DocumentoKitService
from ewoa.inventory.tests.factories import (
    BodegaFactory,
    CentroDeCostoFactory,
    DocumentoFactory,
    DocumentoItemFactory,
    FormaDePagoFactory,
    KitComponenteFactory,
    ProductoFactory,
    TipoDocumentoFactory,
)
from ewoa.users.tests.factories import UserFactory

PATCH_TENANT_DB = (
    "ewoa.contabilidad.services.contabilizar_documento_service.get_company_db_name"
)
FC = TipoDocumentoConstants.CLASE_FACTURA_COMPRA
FV = TipoDocumentoConstants.CLASE_FACTURA_VENTA


@pytest.fixture(autouse=True)
def _instalar_trigger_saldos_contables(db):
    call_command("instalar_trigger_saldos_contables", verbosity=0)


def _user_contabilidad(bodega):
    user = UserFactory(is_superuser=True, bodega=bodega)
    for codename in (
        "add_documentoct",
        "change_documentoct",
        "add_documentoctitem",
        "change_documentoctitem",
    ):
        perm = Permission.objects.get(
            codename=codename,
            content_type__app_label="contabilidad",
        )
        user.user_permissions.add(perm)
    return user


def _parametrizar_mp_y_semielaborado(tarifa, c_mp, c_sem):
    tipo_mp = TipoDeInventarioFactory(
        activo=True,
        es_servicio=False,
        controla_inventario=True,
        descripcion=f"MP {uuid4().hex[:4]}",
    )
    tipo_sem = TipoDeInventarioFactory(
        activo=True,
        es_servicio=False,
        controla_inventario=True,
        descripcion=f"Sem {uuid4().hex[:4]}",
    )
    parametrizar_tipo_inventario_contabilidad(
        tipo_inventario=tipo_mp,
        clase_documento=FC,
        tarifa_iva=tarifa,
        cuenta_inventario=c_mp,
    )
    parametrizar_tipo_inventario_contabilidad(
        tipo_inventario=tipo_sem,
        clase_documento=FC,
        tarifa_iva=tarifa,
        cuenta_inventario=c_sem,
    )
    return tipo_mp, tipo_sem


def _documento_produccion_bolsa_excel():
    """Paso 2 Excel: 5 bolsas × 18.000; CONK 600 g × 150 MP."""
    Periodo.objects.get_or_create(
        anio=2026,
        mes=4,
        defaults={"estado": EstadoPeriodoChoices.ABIERTO},
    )
    suf = uuid4().hex[:4]
    bodega = BodegaFactory(activo=True, prefijo=f"P{suf}"[:5])
    user = _user_contabilidad(bodega)
    tarifa = tarifa_iva_sin_impuesto()
    c_mp = cuenta_detalle_contabilidad(cuenta_contable=f"1405{suf}")
    c_sem = cuenta_detalle_contabilidad(cuenta_contable=f"1430{suf}")
    tipo_mp, tipo_sem = _parametrizar_mp_y_semielaborado(tarifa, c_mp, c_sem)

    tipo_conk = TipoDocumentoFactory(
        codigo=f"AJ{suf}"[:5],
        naturaleza=TipoDocumentoConstants.NATURALEZA_SALIDA,
        clase_documento=TipoDocumentoConstants.CLASE_MOVIMIENTO,
        afecta_inventario=True,
        requiere_cantidad=True,
        cab_req_forma_pago=CabReqFormaPagoChoices.NO,
        activo=True,
    )
    tipo_prod = TipoDocumentoFactory(
        codigo=f"PR{suf}"[:5],
        descripcion="Producción test",
        naturaleza=TipoDocumentoConstants.NATURALEZA_ENTRADA,
        clase_documento=TipoDocumentoConstants.CLASE_MOVIMIENTO,
        kit_generar_consumo=True,
        kit_tipo_documento=tipo_conk,
        afecta_inventario=True,
        requiere_cantidad=True,
        cab_req_forma_pago=CabReqFormaPagoChoices.NO,
        modo_interfaz_contabilidad=ModoInterfazContabilidadChoices.INTERFAZ_CONTABILIDAD,
        es_documento_electronico=False,
        activo=True,
    )

    camarones = ProductoFactory(
        es_kit=False,
        tipo_inventario=tipo_mp,
        tarifa_iva=tarifa,
        costo_ultimo=Decimal("150"),
    )
    bolsa = ProductoFactory(
        es_kit=True,
        tipo_inventario=tipo_sem,
        tarifa_iva=tarifa,
        costo_ultimo=Decimal("18000"),
    )
    KitComponenteFactory(
        producto_kit=bolsa,
        producto_componente=camarones,
        cantidad=Decimal("120"),
    )

    total = Decimal("90000")
    doc = DocumentoFactory(
        tipo_de_documento=tipo_prod,
        prefijo=bodega.prefijo,
        fecha=date(2026, 4, 15),
        usuario=user,
        forma_de_pago=None,
        tot_gran_total=total,
        estado_edicion=1,
        anulado=False,
    )
    item = DocumentoItemFactory(
        documento=doc,
        numero_item=1,
        bodega=bodega,
        producto=bolsa,
        centro_costo=CentroDeCostoFactory(activo=True),
        cantidad=Decimal("5"),
        costo_unitario=float(Decimal("18000")),
        precio_unitario=0,
        tot_base=total,
        tot_gran_total=total,
        impuesto_iva=tarifa,
    )
    DocumentoKitService.procesar_consumo_kit_al_adicionar_item(item, user)
    doc.refresh_from_db()
    assert doc.documento_consumo_kit_id is not None
    return user, doc, c_mp, c_sem


def _documento_fv_ceviche_excel():
    """Paso 3 Excel: ceviche descarga bolsa (sub-kit), no camarones."""
    Periodo.objects.get_or_create(
        anio=2026,
        mes=5,
        defaults={"estado": EstadoPeriodoChoices.ABIERTO},
    )
    suf = uuid4().hex[:4]
    bodega = BodegaFactory(activo=True, prefijo=f"C{suf}"[:5])
    user = _user_contabilidad(bodega)
    tarifa = tarifa_iva_sin_impuesto()
    tipo_merc = TipoDeInventarioFactory(
        activo=True,
        es_servicio=False,
        controla_inventario=True,
    )
    c_inv = cuenta_detalle_contabilidad(cuenta_contable=f"1430{suf}")
    c_costo = cuenta_detalle_contabilidad(cuenta_contable=f"6135{suf}")
    c_fp = cuenta_detalle_contabilidad(cuenta_contable=f"1105{suf}")
    parametrizar_tipo_inventario_contabilidad(
        tipo_inventario=tipo_merc,
        clase_documento=FV,
        tarifa_iva=tarifa,
        cuenta_inventario=c_inv,
        cuenta_costo=c_costo,
    )
    parametrizar_conceptos_venta_contabilidad()
    forma = FormaDePagoFactory(activo=True)
    FormaPagoCuentaContableFactory(
        forma_pago=forma,
        clase_documento=FV,
        cuenta_contable=c_fp,
    )

    tipo_conk = TipoDocumentoFactory(
        codigo=f"CK{suf}"[:5],
        naturaleza=TipoDocumentoConstants.NATURALEZA_SALIDA,
        clase_documento=TipoDocumentoConstants.CLASE_MOVIMIENTO,
        afecta_inventario=True,
        requiere_cantidad=True,
        activo=True,
    )
    tipo_fv = TipoDocumentoFactory(
        naturaleza=TipoDocumentoConstants.NATURALEZA_SALIDA,
        clase_documento=FV,
        cab_req_forma_pago=CabReqFormaPagoChoices.SI_UNICO,
        kit_generar_consumo=True,
        kit_tipo_documento=tipo_conk,
        modo_interfaz_contabilidad=ModoInterfazContabilidadChoices.INTERFAZ_CONTABILIDAD,
        es_documento_electronico=False,
        activo=True,
    )

    camarones = ProductoFactory(
        es_kit=False,
        tipo_inventario=tipo_merc,
        tarifa_iva=tarifa,
        costo_ultimo=Decimal("150"),
    )
    bolsa = ProductoFactory(
        es_kit=True,
        tipo_inventario=tipo_merc,
        tarifa_iva=tarifa,
        costo_ultimo=Decimal("18000"),
    )
    KitComponenteFactory(
        producto_kit=bolsa,
        producto_componente=camarones,
        cantidad=Decimal("120"),
    )
    ceviche = ProductoFactory(
        es_kit=True,
        tipo_inventario=tipo_merc,
        tarifa_iva=tarifa,
        costo_ultimo=Decimal("18000"),
        maneja_existencias=False,
    )
    KitComponenteFactory(
        producto_kit=ceviche,
        producto_componente=bolsa,
        cantidad=Decimal("1"),
    )

    tercero = TerceroFactory(activo=True)
    # Costeo paso 3 Excel (18.000); ingreso 35.000 es paso 4 (otra capa).
    base = Decimal("18000")
    doc = DocumentoFactory(
        tipo_de_documento=tipo_fv,
        prefijo=bodega.prefijo,
        fecha=date(2026, 5, 15),
        usuario=user,
        forma_de_pago=forma,
        tercero=tercero,
        tot_gran_total=base,
        estado_edicion=1,
        estado_interfaz_contabilidad=EstadoInterfazContabilidadChoices.EN_PROCESO,
        anulado=False,
    )
    item = DocumentoItemFactory(
        documento=doc,
        numero_item=1,
        bodega=bodega,
        producto=ceviche,
        centro_costo=CentroDeCostoFactory(activo=True),
        tercero=tercero,
        cantidad=Decimal("1"),
        costo_unitario=float(Decimal("18000")),
        precio_unitario=float(base),
        tot_base=base,
        tot_valor_iva=Decimal("0"),
        impuesto_iva=tarifa,
        tot_gran_total=base,
    )
    DocumentoKitService.procesar_consumo_kit_al_adicionar_item(item, user)
    doc.refresh_from_db()
    conk = doc.documento_consumo_kit
    assert conk is not None
    explosiones = list(
        conk.documentos_items.filter(origen_movimiento=OrigenChoices.EXPLOSION_KIT)
    )
    assert len(explosiones) == 1
    assert explosiones[0].producto_id == bolsa.id
    return user, doc, c_costo, c_inv


@pytest.mark.contabilidad_puente
@pytest.mark.django_db
def test_motor_produccion_excel_db_semielaborado_cr_materia_prima():
    _user, doc, c_mp, c_sem = _documento_produccion_bolsa_excel()
    lineas = MotorReglasInventarioV1.generar_lineas(doc)
    inv = _lineas_capa(lineas, "inventario")
    assert len(inv) == 2
    deb_sem = [l for l in inv if l.cuenta_contable_id == c_sem.id]
    cr_mp = [l for l in inv if l.cuenta_contable_id == c_mp.id]
    assert sum(l.valor_movimiento for l in deb_sem) == Decimal("90000.00")
    assert sum(l.valor_movimiento for l in cr_mp) == Decimal("90000.00")
    assert deb_sem[0].debito_credito == DebitoCreditoChoices.DEBITO
    assert cr_mp[0].debito_credito == DebitoCreditoChoices.CREDITO


@pytest.mark.contabilidad_puente
@pytest.mark.django_db
def test_motor_fv_ceviche_excel_costo_bolsa_18000():
    _user, doc, c_costo, c_inv = _documento_fv_ceviche_excel()
    ctx = preparar_contexto(doc)
    ctx.params_items = preparar_tipo_inventario(ctx)
    lineas = generar_lineas_tipo_inventario_desde_contexto(ctx)
    costo = _lineas_capa(lineas, "costo")
    inv = _lineas_capa(lineas, "inventario")
    assert len(costo) == 1
    assert len(inv) == 1
    assert costo[0].valor_movimiento == Decimal("18000.00")
    assert costo[0].cuenta_contable_id == c_costo.id
    assert inv[0].valor_movimiento == Decimal("18000.00")
    assert inv[0].cuenta_contable_id == c_inv.id


@pytest.mark.contabilidad_puente
@pytest.mark.django_db
def test_contabilizar_e2e_produccion_persiste_traslado_inventario():
    user, doc, c_mp, c_sem = _documento_produccion_bolsa_excel()
    suf = uuid4().hex[:4]
    tipo_ctb = TipoComprobante.objects.create(
        codigo=f"M{suf}",
        descripcion="Producción",
        clase_documento=ClaseDocumentoComprobanteChoices.ORIGEN_INVENTARIOS,
        tipo_de_documento=doc.tipo_de_documento,
        activo=True,
    )
    TipoComprobanteConsecutivoFactory(
        tipo_comprobante=tipo_ctb,
        bodega=user.bodega,
    )
    correlation = f"inv-doc-{doc.id}-cerrar"
    doc.estado_interfaz_contabilidad = (
        EstadoInterfazContabilidadChoices.EN_PROCESO
    )
    doc.save(update_fields=["estado_interfaz_contabilidad"])

    with patch(PATCH_TENANT_DB, return_value="default"):
        EventoCola.objects.create(
            dominio=DOMINIO_CONTABILIDAD,
            event_type=EVENT_CONTABILIZAR_DOCUMENTO,
            tenant_id=1,
            correlation_id=correlation,
            stream="erp_events:contabilidad",
            payload={
                "origen": ORIGEN_INVENTORY,
                "documento_id": doc.id,
                "momento": "cerrar",
            },
            origen=ORIGEN_INVENTORY,
            referencia_id=doc.id,
            estado=EstadoEventoColaChoices.PUBLICADO,
        )
        envelope = EventEnvelope.create(
            EVENT_CONTABILIZAR_DOCUMENTO,
            tenant_id=1,
            payload={
                "origen": ORIGEN_INVENTORY,
                "documento_id": doc.id,
                "momento": "cerrar",
            },
            correlation_id=correlation,
        )
        with patch(
            "ewoa.contabilidad.services.contabilizar_documento_service."
            "ContabilizarDocumentoService._notificar_exito_si_aplica"
        ):
            resultado = ContabilizarDocumentoService.procesar_envelope(envelope)

    assert resultado["procesado"] is True
    documento_ct = DocumentoCt.objects.get(documento_inv_origen_id=doc.id)
    lineas_mp = documento_ct.items.filter(cuenta_contable_id=c_mp.id)
    lineas_sem = documento_ct.items.filter(cuenta_contable_id=c_sem.id)
    assert lineas_sem.count() == 1
    assert lineas_mp.count() == 1
    assert lineas_sem.first().valor_movimiento == Decimal("90000.000000")
    assert lineas_mp.first().valor_movimiento == Decimal("90000.000000")
