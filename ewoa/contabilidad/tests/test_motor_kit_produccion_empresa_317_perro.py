"""
Réplica doc. producción empresa 317 (PRO 01-6, id 1101).

Perro caliente (kit) + AJS con Gaseosa, PAN, Salchicha — mismos importes de costo.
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
from ewoa.contabilidad.services.motor_reglas_contables.inventario_v1 import (
    MotorReglasInventarioV1,
)
from ewoa.contabilidad.tests.contabilidad_puente_helpers import (
    cuenta_detalle_contabilidad,
    parametrizar_tipo_inventario_contabilidad,
    tarifa_iva_sin_impuesto,
)
from ewoa.contabilidad.tests.factories import TipoComprobanteConsecutivoFactory
from ewoa.contabilidad.tests.test_motor_tipo_inventario_notas_nc_nd import _lineas_capa
from ewoa.core.models.evento_cola import EstadoEventoColaChoices, EventoCola
from ewoa.core.queue import EventEnvelope
from ewoa.core.queue.constants import DOMINIO_CONTABILIDAD
from ewoa.core.tests.factories import TipoDeInventarioFactory
from ewoa.inventory.constants.tipo_documento_constants import TipoDocumentoConstants
from ewoa.inventory.models.documentos import (
    DocumentoItem,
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
    KitComponenteFactory,
    ProductoFactory,
    TipoDocumentoFactory,
)
from ewoa.users.tests.factories import UserFactory

PATCH_TENANT_DB = (
    "ewoa.contabilidad.services.contabilizar_documento_service.get_company_db_name"
)

# Costos netos RDS doc 1101/1102 (sin IVA en capa inventario).
COSTO_GASEOSA = Decimal("1500")
COSTO_PAN = Decimal("1000")
COSTO_SALCHICHA = Decimal("2000")
COSTO_PERRO_KIT = COSTO_GASEOSA + COSTO_PAN + COSTO_SALCHICHA
FC = TipoDocumentoConstants.CLASE_FACTURA_COMPRA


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


def _documento_pro_317_perro():
    """Config PRO empresa 317: clase 10, Entrada, consumo AJS, sin forma de pago."""
    Periodo.objects.get_or_create(
        anio=2026,
        mes=9,
        defaults={"estado": EstadoPeriodoChoices.ABIERTO},
    )
    suf = uuid4().hex[:4]
    bodega = BodegaFactory(activo=True, prefijo="01")
    user = _user_contabilidad(bodega)
    tarifa = tarifa_iva_sin_impuesto()
    tipo_inv = TipoDeInventarioFactory(
        activo=True,
        es_servicio=False,
        controla_inventario=True,
        descripcion=f"Merc 317 {suf}",
    )
    c_inv = cuenta_detalle_contabilidad(cuenta_contable=f"1405{suf}")
    parametrizar_tipo_inventario_contabilidad(
        tipo_inventario=tipo_inv,
        clase_documento=FC,
        tarifa_iva=tarifa,
        cuenta_inventario=c_inv,
    )

    tipo_ajs = TipoDocumentoFactory(
        codigo=f"AJ{suf}"[:5],
        descripcion="Ajuste Salida Inventarios",
        naturaleza=TipoDocumentoConstants.NATURALEZA_SALIDA,
        clase_documento=TipoDocumentoConstants.CLASE_MOVIMIENTO,
        afecta_inventario=True,
        requiere_cantidad=True,
        cab_req_forma_pago=CabReqFormaPagoChoices.NO,
        modo_interfaz_contabilidad=ModoInterfazContabilidadChoices.INTERFAZ_CONTABILIDAD,
        activo=True,
    )
    tipo_pro = TipoDocumentoFactory(
        codigo=f"P3{suf}"[:5],
        descripcion="PRODUCCIÓN",
        naturaleza=TipoDocumentoConstants.NATURALEZA_ENTRADA,
        clase_documento=TipoDocumentoConstants.CLASE_MOVIMIENTO,
        afecta_inventario=True,
        requiere_cantidad=True,
        toma_costo_promedio=True,
        control_precio_venta=False,
        kit_generar_consumo=True,
        kit_tipo_documento=tipo_ajs,
        cab_req_forma_pago=CabReqFormaPagoChoices.NO,
        modo_interfaz_contabilidad=ModoInterfazContabilidadChoices.INTERFAZ_CONTABILIDAD,
        es_documento_electronico=False,
        activo=True,
    )

    gaseosa = ProductoFactory(
        es_kit=False,
        codigo="36",
        tipo_inventario=tipo_inv,
        tarifa_iva=tarifa,
        costo_ultimo=COSTO_GASEOSA,
    )
    pan = ProductoFactory(
        es_kit=False,
        codigo="34",
        tipo_inventario=tipo_inv,
        tarifa_iva=tarifa,
        costo_ultimo=COSTO_PAN,
    )
    salchicha = ProductoFactory(
        es_kit=False,
        codigo="33",
        tipo_inventario=tipo_inv,
        tarifa_iva=tarifa,
        costo_ultimo=COSTO_SALCHICHA,
    )
    perro = ProductoFactory(
        es_kit=True,
        codigo="35",
        tipo_inventario=tipo_inv,
        tarifa_iva=tarifa,
        costo_ultimo=COSTO_PERRO_KIT,
    )
    KitComponenteFactory(
        producto_kit=perro, producto_componente=gaseosa, cantidad=Decimal("1")
    )
    KitComponenteFactory(
        producto_kit=perro, producto_componente=pan, cantidad=Decimal("1")
    )
    KitComponenteFactory(
        producto_kit=perro, producto_componente=salchicha, cantidad=Decimal("1")
    )

    doc = DocumentoFactory(
        tipo_de_documento=tipo_pro,
        prefijo="01",
        numero_documento=6,
        fecha=date(2026, 9, 28),
        usuario=user,
        forma_de_pago=None,
        tot_gran_total=COSTO_PERRO_KIT,
        estado_edicion=0,
        anulado=False,
    )
    item = DocumentoItemFactory(
        documento=doc,
        numero_item=1,
        bodega=bodega,
        producto=perro,
        centro_costo=CentroDeCostoFactory(activo=True),
        cantidad=Decimal("1"),
        costo_unitario=float(COSTO_PERRO_KIT),
        precio_unitario=0,
        tot_base=COSTO_PERRO_KIT,
        tot_gran_total=COSTO_PERRO_KIT,
        impuesto_iva=tarifa,
    )
    DocumentoKitService.procesar_consumo_kit_al_adicionar_item(item, user)
    doc.refresh_from_db()
    return user, doc, c_inv, (gaseosa, pan, salchicha)


@pytest.mark.contabilidad_puente
@pytest.mark.django_db
def test_pro_317_conk_tres_componentes_explosion():
    _user, doc, _c, componentes = _documento_pro_317_perro()
    conk = doc.documento_consumo_kit
    assert conk is not None
    items = DocumentoItem.objects.filter(
        documento=conk,
        origen_movimiento=OrigenChoices.EXPLOSION_KIT,
    )
    assert items.count() == 3
    ids = {it.producto_id for it in items}
    assert ids == {p.id for p in componentes}


@pytest.mark.contabilidad_puente
@pytest.mark.django_db
def test_motor_pro_317_inventario_cuadrado_4500():
    _user, doc, c_inv, _componentes = _documento_pro_317_perro()
    lineas = MotorReglasInventarioV1.generar_lineas(doc)
    inv = _lineas_capa(lineas, "inventario")
    deb = sum(
        l.valor_movimiento
        for l in inv
        if l.debito_credito == DebitoCreditoChoices.DEBITO
    )
    cr = sum(
        l.valor_movimiento
        for l in inv
        if l.debito_credito == DebitoCreditoChoices.CREDITO
    )
    assert deb == COSTO_PERRO_KIT
    assert cr == COSTO_PERRO_KIT
    assert all(l.cuenta_contable_id == c_inv.id for l in inv)


@pytest.mark.contabilidad_puente
@pytest.mark.django_db
def test_contabilizar_e2e_pro_317_persiste_documento_ct():
    user, doc, c_inv, _componentes = _documento_pro_317_perro()
    suf = uuid4().hex[:4]
    tipo_ctb = TipoComprobante.objects.create(
        codigo=f"PR{suf}",
        descripcion="Producción 317",
        clase_documento=ClaseDocumentoComprobanteChoices.ORIGEN_INVENTARIOS,
        tipo_de_documento=doc.tipo_de_documento,
        activo=True,
    )
    TipoComprobanteConsecutivoFactory(
        tipo_comprobante=tipo_ctb,
        bodega=user.bodega,
    )
    doc.estado_edicion = 1
    doc.estado_interfaz_contabilidad = (
        EstadoInterfazContabilidadChoices.EN_PROCESO
    )
    doc.save(update_fields=["estado_edicion", "estado_interfaz_contabilidad"])

    correlation = f"inv-doc-{doc.id}-cerrar"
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
    debitos = sum(
        i.valor_movimiento
        for i in documento_ct.items.all()
        if i.debito_credito == DebitoCreditoChoices.DEBITO
    )
    creditos = sum(
        i.valor_movimiento
        for i in documento_ct.items.all()
        if i.debito_credito == DebitoCreditoChoices.CREDITO
    )
    assert debitos == creditos == COSTO_PERRO_KIT
