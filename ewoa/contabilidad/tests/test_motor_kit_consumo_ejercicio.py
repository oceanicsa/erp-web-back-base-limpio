"""FV con kit + CONK: costo/inventario por componentes (explosión), ingreso por línea kit."""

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
from ewoa.contabilidad.services.motor_reglas_contables.inventario_v1 import (
    MotorReglasInventarioV1,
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


@pytest.fixture(autouse=True)
def _instalar_trigger_saldos_contables(db):
    call_command("instalar_trigger_saldos_contables", verbosity=0)


def _user_contabilidad(bodega) -> object:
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


def _documento_fv_kit_con_conk():
    """FV con kit, CONK con dos componentes; retorna (user, doc, c_costo, c_inv)."""
    Periodo.objects.get_or_create(
        anio=2026,
        mes=3,
        defaults={"estado": EstadoPeriodoChoices.ABIERTO},
    )
    suf = uuid4().hex[:4]
    bodega = BodegaFactory(activo=True, prefijo=f"K{suf}"[:5])
    user = _user_contabilidad(bodega)
    tarifa = tarifa_iva_sin_impuesto()
    tipo_merc = TipoDeInventarioFactory(
        activo=True,
        es_servicio=False,
        controla_inventario=True,
        descripcion=f"Merc kit {suf}",
    )
    c_inv = cuenta_detalle_contabilidad(cuenta_contable=f"14{suf}")
    c_costo = cuenta_detalle_contabilidad(cuenta_contable=f"61{suf}")
    c_fp = cuenta_detalle_contabilidad(cuenta_contable=f"11{suf}")
    parametrizar_tipo_inventario_contabilidad(
        tipo_inventario=tipo_merc,
        clase_documento=TipoDocumentoConstants.CLASE_FACTURA_VENTA,
        tarifa_iva=tarifa,
        cuenta_inventario=c_inv,
        cuenta_costo=c_costo,
    )
    parametrizar_conceptos_venta_contabilidad()
    forma = FormaDePagoFactory(activo=True)
    FormaPagoCuentaContableFactory(
        forma_pago=forma,
        clase_documento=TipoDocumentoConstants.CLASE_FACTURA_VENTA,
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
        clase_documento=TipoDocumentoConstants.CLASE_FACTURA_VENTA,
        cab_req_forma_pago=CabReqFormaPagoChoices.SI_UNICO,
        kit_generar_consumo=True,
        kit_tipo_documento=tipo_conk,
        modo_interfaz_contabilidad=ModoInterfazContabilidadChoices.INTERFAZ_CONTABILIDAD,
        es_documento_electronico=False,
        activo=True,
    )
    tipo_ctb = TipoComprobante.objects.create(
        codigo=f"T{suf}",
        descripcion="FV kit",
        clase_documento=ClaseDocumentoComprobanteChoices.ORIGEN_INVENTARIOS,
        tipo_de_documento=tipo_fv,
        activo=True,
    )
    TipoComprobanteConsecutivoFactory(tipo_comprobante=tipo_ctb, bodega=bodega)

    pan = ProductoFactory(
        es_kit=False,
        tipo_inventario=tipo_merc,
        tarifa_iva=tarifa,
        costo_ultimo=Decimal("3000"),
        codigo=f"P{suf}",
    )
    salchicha = ProductoFactory(
        es_kit=False,
        tipo_inventario=tipo_merc,
        tarifa_iva=tarifa,
        costo_ultimo=Decimal("7000"),
        codigo=f"S{suf}",
    )
    kit = ProductoFactory(
        es_kit=True,
        tipo_inventario=tipo_merc,
        tarifa_iva=tarifa,
        costo_ultimo=Decimal("50000"),
        codigo=f"K{suf}",
    )
    KitComponenteFactory(
        producto_kit=kit, producto_componente=pan, cantidad=Decimal("1")
    )
    KitComponenteFactory(
        producto_kit=kit, producto_componente=salchicha, cantidad=Decimal("1")
    )

    tercero = TerceroFactory(activo=True)
    base = Decimal("50000")
    doc = DocumentoFactory(
        tipo_de_documento=tipo_fv,
        prefijo=bodega.prefijo,
        fecha=date(2026, 3, 15),
        usuario=user,
        forma_de_pago=forma,
        tercero=tercero,
        tot_gran_total=base,
        estado_edicion=1,
        estado_interfaz_contabilidad=EstadoInterfazContabilidadChoices.EN_PROCESO,
        anulado=False,
    )
    item_kit = DocumentoItemFactory(
        documento=doc,
        numero_item=1,
        bodega=bodega,
        producto=kit,
        centro_costo=CentroDeCostoFactory(activo=True),
        tercero=tercero,
        cantidad=Decimal("1"),
        costo_unitario=float(Decimal("50000")),
        precio_unitario=float(base),
        tot_base=base,
        tot_valor_iva=Decimal("0"),
        impuesto_iva=tarifa,
        tot_gran_total=base,
        ibua_valor=Decimal("0"),
        icui_valor=Decimal("0"),
        licor_valor=Decimal("0"),
        cigarrillo_valor=Decimal("0"),
        tot_valor_inc=Decimal("0"),
    )
    DocumentoKitService.procesar_consumo_kit_al_adicionar_item(item_kit, user)
    doc.refresh_from_db()
    assert doc.documento_consumo_kit_id is not None
    conk_items = list(
        doc.documento_consumo_kit.documentos_items.filter(
            origen_movimiento=OrigenChoices.EXPLOSION_KIT
        )
    )
    assert len(conk_items) == 2
    return user, doc, c_costo, c_inv


@pytest.mark.contabilidad_puente
@pytest.mark.django_db
def test_motor_fv_kit_costo_por_componentes_conk_no_por_linea_kit():
    _user, doc, c_costo, c_inv = _documento_fv_kit_con_conk()

    lineas = MotorReglasInventarioV1.generar_lineas(doc)
    costo = _lineas_capa(lineas, "costo")
    inv = _lineas_capa(lineas, "inventario")

    assert len(costo) == 2
    assert sorted(c.valor_movimiento for c in costo) == [
        Decimal("3000.00"),
        Decimal("7000.00"),
    ]
    assert all(c.cuenta_contable_id == c_costo.id for c in costo)
    assert sum(c.valor_movimiento for c in costo) == Decimal("10000.00")
    assert len(inv) == 2
    assert sum(i.valor_movimiento for i in inv) == Decimal("10000.00")
    assert all(i.cuenta_contable_id == c_inv.id for i in inv)


@pytest.mark.contabilidad_puente
@pytest.mark.django_db
def test_contabilizar_e2e_fv_kit_persiste_costo_componentes_en_documento_ct():
    _user, doc, c_costo, _c_inv = _documento_fv_kit_con_conk()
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
    doc.refresh_from_db()
    assert (
        doc.estado_interfaz_contabilidad
        == EstadoInterfazContabilidadChoices.INTERFAZADO
    )
    documento_ct = DocumentoCt.objects.get(documento_inv_origen_id=doc.id)
    lineas_costo = documento_ct.items.filter(cuenta_contable_id=c_costo.id)
    assert lineas_costo.count() == 2
    valores = sorted(lineas_costo.values_list("valor_movimiento", flat=True))
    assert valores == [Decimal("3000.000000"), Decimal("7000.000000")]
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
    assert debitos == creditos
