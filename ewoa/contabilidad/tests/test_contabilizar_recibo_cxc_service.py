"""
Pruebas HU-CTB-002 F4 — consumidor y contabilización automática CxC.
"""

# pylint: disable=redefined-outer-name

from __future__ import annotations

from datetime import date
from decimal import Decimal
from unittest.mock import patch
from uuid import uuid4

import pytest
from django.contrib.auth.models import Permission
from django.core.management import call_command

from ewoa.common.models.periodo import EstadoPeriodoChoices
from ewoa.common.tests.factories import PeriodoFactory, TerceroFactory
from ewoa.contabilidad.constants.eventos_contabilidad import (
    EVENT_CONTABILIZAR_DOCUMENTO,
    ORIGEN_CXC,
)
from ewoa.contabilidad.models.documento_ct import DocumentoCt
from ewoa.contabilidad.models.documento_ct_item import DebitoCreditoChoices
from ewoa.contabilidad.models.plan_de_cuentas import TipoCuentaChoices
from ewoa.contabilidad.models.tipo_comprobante import (
    ClaseDocumentoComprobanteChoices,
    TipoComprobante,
)
from ewoa.contabilidad.services.contabilizar_documento_service import (
    ContabilizarDocumentoService,
)
from ewoa.contabilidad.services.motor_reglas_contables.cxc_v1 import MotorReglasCxcV1
from ewoa.contabilidad.services.resolver_pct_ica import obtener_o_crear_config_empresa
from ewoa.contabilidad.tests.contabilidad_puente_helpers import (
    parametrizar_conceptos_venta_contabilidad,
    parametrizar_tipo_inventario_contabilidad,
    producto_servicio_sin_inventario,
)
from ewoa.contabilidad.tests.factories import (
    FormaPagoCuentaContableFactory,
    PlanDeCuentasFactory,
    TipoComprobanteConsecutivoFactory,
    TipoInventarioRetencionCuentaContableFactory,
)
from ewoa.core.models.evento_cola import EstadoEventoColaChoices, EventoCola
from ewoa.core.queue import EventEnvelope
from ewoa.core.queue.constants import DOMINIO_CONTABILIDAD
from ewoa.core.tests.factories import TipoDeInventarioFactory
from ewoa.cxc.models import (
    DocumentoCxc,
    ReciboCaja,
    ReciboCuentaBancaria,
    ReciboFacturaPagada,
)
from ewoa.cxc.models.recibo import EstadoInterfazContabilidadChoices
from ewoa.inventory.constants.tipo_documento_constants import TipoDocumentoConstants
from ewoa.inventory.models.tipo_documento import CabReqFormaPagoChoices
from ewoa.inventory.tests.factories import (
    BodegaFactory,
    DocumentoFactory,
    DocumentoItemFactory,
    FormaDePagoFactory,
    GrupoFactory,
    TipoDocumentoFactory,
)
from ewoa.users.tests.factories import UserFactory

PATCH_TENANT_DB = (
    "ewoa.contabilidad.services.contabilizar_documento_service.get_company_db_name"
)


@pytest.fixture(autouse=True)
def _instalar_trigger_saldos_contables(db):
    call_command("instalar_trigger_saldos_contables", verbosity=0)


@pytest.fixture
def tenant_db_default():
    with patch(PATCH_TENANT_DB, return_value="default"):
        yield


def _cuenta_detalle(**kwargs):
    suffix = kwargs.pop("suffix", uuid4().hex[:4])
    defaults = {
        "tipo_cuenta": TipoCuentaChoices.DETALLE,
        "cuenta_contable": f"1105{suffix}",
        "activo": True,
    }
    defaults.update(kwargs)
    return PlanDeCuentasFactory(**defaults)


def _user_contabilidad() -> object:
    user = UserFactory(is_superuser=True)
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


def _setup_recibo_contabilizable(user):
    PeriodoFactory(anio=2026, mes=6, estado=EstadoPeriodoChoices.ABIERTO)
    forma = FormaDePagoFactory(activo=True)
    forma_cobro = FormaDePagoFactory(activo=True)
    bodega = BodegaFactory(activo=True, prefijo="RC")
    tercero = TerceroFactory(activo=True)
    tipo_doc = TipoDocumentoFactory(
        clase_documento=TipoDocumentoConstants.CLASE_FACTURA_VENTA,
        cab_req_forma_pago=CabReqFormaPagoChoices.SI_UNICO,
        activo=True,
    )
    tipo_ctb = TipoComprobante.objects.create(
        codigo="RC01",
        descripcion="Recibo caja auto",
        clase_documento=ClaseDocumentoComprobanteChoices.NOTAS_BANCARIAS,
        cxc_recibo_de_caja=True,
        activo=True,
    )
    TipoComprobanteConsecutivoFactory(tipo_comprobante=tipo_ctb, bodega=bodega)
    cuenta_banco = _cuenta_detalle(cuenta_contable=f"1110{uuid4().hex[:4]}")
    cuenta_cartera = _cuenta_detalle(cuenta_contable=f"1305{uuid4().hex[:4]}")
    FormaPagoCuentaContableFactory(
        forma_pago=forma_cobro,
        clase_documento=TipoDocumentoConstants.CLASE_FACTURA_VENTA,
        cuenta_contable=cuenta_banco,
    )
    FormaPagoCuentaContableFactory(
        forma_pago=forma,
        clase_documento=TipoDocumentoConstants.CLASE_FACTURA_VENTA,
        cuenta_contable=cuenta_cartera,
    )
    documento = DocumentoFactory(
        tipo_de_documento=tipo_doc,
        forma_de_pago=forma,
        tercero=tercero,
        fecha=date(2026, 6, 10),
        prefijo="FV",
        numero_documento=50,
        tot_gran_total=Decimal("500"),
        anulado=False,
    )
    DocumentoCxc.objects.create(
        documento=documento,
        forma_de_pago=forma,
        fecha_vencimiento=date(2026, 6, 30),
        valor_factura=Decimal("500"),
        saldo=Decimal("500"),
    )
    recibo = ReciboCaja.objects.create(
        bodega=bodega,
        tipo_documento_recibo="recibo",
        numero_recibo=1,
        fecha=date(2026, 6, 15),
        tercero=tercero,
        descripcion="Pago cartera",
        usuario=user,
        estado_interfaz_contabilidad=EstadoInterfazContabilidadChoices.EN_PROCESO,
    )
    ReciboCuentaBancaria.objects.create(
        recibo_caja=recibo,
        forma_pago=forma_cobro,
        valor_recibido=Decimal("500"),
    )
    ReciboFacturaPagada.objects.create(
        recibo_caja=recibo,
        documento=documento,
        valor_pagado=Decimal("500"),
    )
    return recibo, tipo_ctb


@pytest.mark.contabilidad_puente
@pytest.mark.django_db
def _recibo_con_factura_item(  # pylint: disable=too-many-arguments,too-many-locals
    user,
    *,
    valor_pagado: Decimal,
    valor_recibido: Decimal,
    valor_descuento: Decimal = Decimal("0"),
    valor_retefuente: Decimal = Decimal("0"),
    valor_reteica: Decimal = Decimal("0"),
    valor_excedente: Decimal = Decimal("0"),
    ajuste_cabecera: Decimal = Decimal("0"),
    valor_anticipo_aplicado: Decimal = Decimal("0"),
    tipo_documento_recibo: str = "recibo",
    con_tesoreria: bool = True,
):
    """
    Recibo CxC con ítem en factura (param TI + opcional retenciones).
    """
    PeriodoFactory(anio=2026, mes=6, estado=EstadoPeriodoChoices.ABIERTO)
    forma = FormaDePagoFactory(activo=True)
    forma_cobro = FormaDePagoFactory(activo=True)
    bodega = BodegaFactory(activo=True, prefijo="RC")
    tercero = TerceroFactory(activo=True, es_declarante=True)
    tipo_doc = TipoDocumentoFactory(
        clase_documento=TipoDocumentoConstants.CLASE_FACTURA_VENTA,
        cab_req_forma_pago=CabReqFormaPagoChoices.SI_UNICO,
        activo=True,
    )
    tipo_inv = TipoDeInventarioFactory(activo=True, es_servicio=True)
    producto, tarifa_iva = producto_servicio_sin_inventario(
        tipo_inventario=tipo_inv,
    )
    grupo = GrupoFactory()
    producto.grupo = grupo
    producto.save(update_fields=["grupo"])
    cuenta_cartera = _cuenta_detalle(cuenta_contable=f"1305{uuid4().hex[:4]}")
    cuenta_dev = _cuenta_detalle(cuenta_contable=f"4175{uuid4().hex[:4]}")
    cuenta_ing = _cuenta_detalle(cuenta_contable=f"4135{uuid4().hex[:4]}")
    cuenta_desc = _cuenta_detalle(cuenta_contable=f"5305{uuid4().hex[:4]}")
    parametrizar_tipo_inventario_contabilidad(
        tipo_inventario=tipo_inv,
        clase_documento=TipoDocumentoConstants.CLASE_FACTURA_VENTA,
        tarifa_iva=tarifa_iva,
        cuenta_proceso=cuenta_ing,
        cuenta_devoluciones_descuentos=cuenta_dev,
        cuenta_descuentos=cuenta_desc,
    )
    cuenta_rf = _cuenta_detalle(cuenta_contable=f"1355{uuid4().hex[:4]}")
    cuenta_ri = _cuenta_detalle(cuenta_contable=f"1358{uuid4().hex[:4]}")
    TipoInventarioRetencionCuentaContableFactory(
        grupo=grupo,
        clase_documento=TipoDocumentoConstants.CLASE_FACTURA_VENTA,
        cuenta_retefuente_declarante=cuenta_rf,
        cuenta_retefuente_no_declarante=cuenta_rf,
    )
    cfg_ri = obtener_o_crear_config_empresa()
    cfg_ri.cuenta_reteica_fv = cuenta_ri
    cfg_ri.save(update_fields=["cuenta_reteica_fv", "updated_at"])
    cuenta_banco = _cuenta_detalle(cuenta_contable=f"1120{uuid4().hex[:4]}")
    FormaPagoCuentaContableFactory(
        forma_pago=forma_cobro,
        clase_documento=TipoDocumentoConstants.CLASE_FACTURA_VENTA,
        cuenta_contable=cuenta_banco,
    )
    FormaPagoCuentaContableFactory(
        forma_pago=forma,
        clase_documento=TipoDocumentoConstants.CLASE_FACTURA_VENTA,
        cuenta_contable=cuenta_cartera,
    )
    documento = DocumentoFactory(
        tipo_de_documento=tipo_doc,
        forma_de_pago=forma,
        tercero=tercero,
        fecha=date(2026, 6, 10),
        prefijo="FV",
        numero_documento=5501,
        tot_gran_total=valor_pagado,
        anulado=False,
    )
    DocumentoItemFactory(
        documento=documento,
        producto=producto,
        bodega=bodega,
        cantidad=Decimal("1"),
        tot_base=valor_pagado,
        tot_gran_total=valor_pagado,
    )
    DocumentoCxc.objects.create(
        documento=documento,
        forma_de_pago=forma,
        fecha_vencimiento=date(2026, 6, 30),
        valor_factura=valor_pagado,
        saldo=valor_pagado,
    )
    recibo = ReciboCaja.objects.create(
        bodega=bodega,
        tipo_documento_recibo=tipo_documento_recibo,
        numero_recibo=2,
        fecha=date(2026, 6, 15),
        tercero=tercero,
        descripcion="Pago con conceptos",
        usuario=user,
        valor_excedente=valor_excedente,
        ajuste_al_peso=ajuste_cabecera,
        valor_anticipo_aplicado=valor_anticipo_aplicado,
        estado_interfaz_contabilidad=EstadoInterfazContabilidadChoices.EN_PROCESO,
    )
    if con_tesoreria and valor_recibido > 0:
        ReciboCuentaBancaria.objects.create(
            recibo_caja=recibo,
            forma_pago=forma_cobro,
            valor_recibido=valor_recibido,
        )
    ReciboFacturaPagada.objects.create(
        recibo_caja=recibo,
        documento=documento,
        valor_pagado=valor_pagado,
        valor_descuento=valor_descuento,
        valor_retefuente=valor_retefuente,
        valor_reteica=valor_reteica,
    )
    return {
        "recibo": recibo,
        "cuenta_banco": cuenta_banco,
        "cuenta_cartera": cuenta_cartera,
        "cuenta_dev": cuenta_dev,
        "cuenta_ing": cuenta_ing,
        "cuenta_desc": cuenta_desc,
        "cuenta_rf": cuenta_rf,
        "cuenta_ri": cuenta_ri,
    }


@pytest.mark.contabilidad_puente
@pytest.mark.django_db
class TestMotorReglasCxcV1:
    def test_genera_lineas_cuadradas_recibo_pago_factura(self, tenant_db_default):
        user = _user_contabilidad()
        recibo, _ = _setup_recibo_contabilizable(user)
        lineas = MotorReglasCxcV1.generar_lineas(recibo)
        assert len(lineas) == 2
        debitos = sum(
            ln.valor_movimiento
            for ln in lineas
            if ln.debito_credito == DebitoCreditoChoices.DEBITO
        )
        creditos = sum(
            ln.valor_movimiento
            for ln in lineas
            if ln.debito_credito == DebitoCreditoChoices.CREDITO
        )
        assert debitos == creditos == Decimal("500")

    def test_genera_lineas_cuadradas_recibo_mixto_saldo_inicial(
        self, tenant_db_default
    ):
        """
        SICXC omitido en cartera; tesorería reducida (LineaAsientoPropuesta frozen).
        """
        user = _user_contabilidad()
        recibo, _ = _setup_recibo_contabilizable(user)
        tercero = recibo.tercero
        forma = (
            recibo.facturas_pagadas.select_related("documento")
            .first()
            .documento.forma_de_pago
        )
        tipo_sicxc = TipoDocumentoFactory(
            clase_documento=TipoDocumentoConstants.CLASE_SALDO_INICIAL_CXC,
            codigo=TipoDocumentoConstants.CODIGO_TIPO_SALDO_INICIAL_CXC,
            activo=True,
        )
        doc_sicxc = DocumentoFactory(
            tipo_de_documento=tipo_sicxc,
            forma_de_pago=forma,
            tercero=tercero,
            fecha=date(2026, 6, 10),
            prefijo="SI",
            numero_documento=77,
            anulado=False,
        )
        DocumentoCxc.objects.create(
            documento=doc_sicxc,
            forma_de_pago=forma,
            fecha_vencimiento=date(2026, 6, 30),
            valor_factura=Decimal("200"),
            saldo=Decimal("200"),
        )
        ReciboFacturaPagada.objects.create(
            recibo_caja=recibo,
            documento=doc_sicxc,
            valor_pagado=Decimal("200"),
        )
        mov = recibo.cuentas_bancarias.first()
        mov.valor_recibido = Decimal(mov.valor_recibido or 0) + Decimal("200")
        mov.save(update_fields=["valor_recibido"])

        lineas = MotorReglasCxcV1.generar_lineas(recibo)
        tesoreria = [
            ln
            for ln in lineas
            if ln.observaciones == "Tesorería recibo CxC" and ln.valor_movimiento > 0
        ]
        assert len(tesoreria) == 1
        assert tesoreria[0].valor_movimiento == Decimal("500")
        debitos = sum(
            ln.valor_movimiento
            for ln in lineas
            if ln.debito_credito == DebitoCreditoChoices.DEBITO
            and ln.valor_movimiento > 0
        )
        creditos = sum(
            ln.valor_movimiento
            for ln in lineas
            if ln.debito_credito == DebitoCreditoChoices.CREDITO
        )
        assert debitos == creditos == Decimal("500")

    def test_recibo_caso_hu_descuento(self, tenant_db_default):
        user = _user_contabilidad()
        data = _recibo_con_factura_item(
            user,
            valor_pagado=Decimal("1000000"),
            valor_recibido=Decimal("900000"),
            valor_descuento=Decimal("100000"),
        )
        lineas = MotorReglasCxcV1.generar_lineas(data["recibo"])
        cuentas = {ln.cuenta_contable_id for ln in lineas}
        assert data["cuenta_banco"].id in cuentas
        assert data["cuenta_cartera"].id in cuentas
        assert data["cuenta_desc"].id in cuentas
        debitos = sum(
            ln.valor_movimiento
            for ln in lineas
            if ln.debito_credito == DebitoCreditoChoices.DEBITO
        )
        creditos = sum(
            ln.valor_movimiento
            for ln in lineas
            if ln.debito_credito == DebitoCreditoChoices.CREDITO
        )
        assert debitos == creditos == Decimal("1000000")

    def test_recibo_caso_hu_retefuente_reteica(self, tenant_db_default):
        user = _user_contabilidad()
        data = _recibo_con_factura_item(
            user,
            valor_pagado=Decimal("1000000"),
            valor_recibido=Decimal("965340"),
            valor_retefuente=Decimal("25000"),
            valor_reteica=Decimal("9660"),
        )
        lineas = MotorReglasCxcV1.generar_lineas(data["recibo"])
        cuentas = {ln.cuenta_contable_id for ln in lineas}
        assert data["cuenta_rf"].id in cuentas
        assert data["cuenta_ri"].id in cuentas
        debitos = sum(
            ln.valor_movimiento
            for ln in lineas
            if ln.debito_credito == DebitoCreditoChoices.DEBITO
        )
        creditos = sum(
            ln.valor_movimiento
            for ln in lineas
            if ln.debito_credito == DebitoCreditoChoices.CREDITO
        )
        assert debitos == creditos == Decimal("1000000")

    def test_recibo_ajuste_falta_tesoreria_debita_ajuste(self, tenant_db_default):
        """
        Caja menor que valor aplicado a factura (caso H-012 / falta).
        """
        user = _user_contabilidad()
        conceptos = parametrizar_conceptos_venta_contabilidad()
        data = _recibo_con_factura_item(
            user,
            valor_pagado=Decimal("60001"),
            valor_recibido=Decimal("59501"),
            ajuste_cabecera=Decimal("500"),
        )
        recibo = data["recibo"]
        det = recibo.facturas_pagadas.first()
        det.ajuste_al_peso = Decimal("500")
        det.save(update_fields=["ajuste_al_peso", "updated_at"])
        lineas = MotorReglasCxcV1.generar_lineas(recibo)
        ajuste_lineas = [
            ln
            for ln in lineas
            if ln.cuenta_contable_id == conceptos.cuenta_ajuste_al_peso_id
        ]
        assert len(ajuste_lineas) == 1
        assert ajuste_lineas[0].debito_credito == DebitoCreditoChoices.DEBITO
        debitos = sum(
            ln.valor_movimiento
            for ln in lineas
            if ln.debito_credito == DebitoCreditoChoices.DEBITO
        )
        creditos = sum(
            ln.valor_movimiento
            for ln in lineas
            if ln.debito_credito == DebitoCreditoChoices.CREDITO
        )
        assert debitos == creditos == Decimal("60001")

    def test_recibo_caso_hu_ajuste_al_peso_excedente(self, tenant_db_default):
        user = _user_contabilidad()
        conceptos = parametrizar_conceptos_venta_contabilidad()
        data = _recibo_con_factura_item(
            user,
            valor_pagado=Decimal("1000000"),
            valor_recibido=Decimal("1000500"),
            ajuste_cabecera=Decimal("500"),
        )
        lineas = MotorReglasCxcV1.generar_lineas(data["recibo"])
        assert conceptos.cuenta_ajuste_al_peso_id in {
            ln.cuenta_contable_id for ln in lineas
        }
        debitos = sum(
            ln.valor_movimiento
            for ln in lineas
            if ln.debito_credito == DebitoCreditoChoices.DEBITO
        )
        creditos = sum(
            ln.valor_movimiento
            for ln in lineas
            if ln.debito_credito == DebitoCreditoChoices.CREDITO
        )
        assert debitos == creditos == Decimal("1000500")

    def test_recibo_ajuste_cabecera_y_linea_no_duplica(self, tenant_db_default):
        """
        Como al crear recibo por API: ajuste en cabecera y en detalle.
        """
        user = _user_contabilidad()
        parametrizar_conceptos_venta_contabilidad()
        data = _recibo_con_factura_item(
            user,
            valor_pagado=Decimal("1000000"),
            valor_recibido=Decimal("1000500"),
            ajuste_cabecera=Decimal("500"),
        )
        recibo = data["recibo"]
        det = recibo.facturas_pagadas.first()
        det.ajuste_al_peso = Decimal("500")
        det.save(update_fields=["ajuste_al_peso", "updated_at"])
        lineas = MotorReglasCxcV1.generar_lineas(recibo)
        debitos = sum(
            ln.valor_movimiento
            for ln in lineas
            if ln.debito_credito == DebitoCreditoChoices.DEBITO
        )
        creditos = sum(
            ln.valor_movimiento
            for ln in lineas
            if ln.debito_credito == DebitoCreditoChoices.CREDITO
        )
        assert debitos == creditos == Decimal("1000500")

    def test_recibo_caso_hu_anticipo_excedente(self, tenant_db_default):
        user = _user_contabilidad()
        conceptos = parametrizar_conceptos_venta_contabilidad()
        data = _recibo_con_factura_item(
            user,
            valor_pagado=Decimal("1000000"),
            valor_recibido=Decimal("1005000"),
            valor_excedente=Decimal("5000"),
        )
        lineas = MotorReglasCxcV1.generar_lineas(data["recibo"])
        assert conceptos.cuenta_anticipo_cliente_id in {
            ln.cuenta_contable_id for ln in lineas
        }
        debitos = sum(
            ln.valor_movimiento
            for ln in lineas
            if ln.debito_credito == DebitoCreditoChoices.DEBITO
        )
        creditos = sum(
            ln.valor_movimiento
            for ln in lineas
            if ln.debito_credito == DebitoCreditoChoices.CREDITO
        )
        assert debitos == creditos == Decimal("1005000")

    def test_nota_credito_sin_tesoreria_devoluciones_cartera(self, tenant_db_default):
        user = _user_contabilidad()
        data = _recibo_con_factura_item(
            user,
            valor_pagado=Decimal("500000"),
            valor_recibido=Decimal("0"),
            tipo_documento_recibo="nota_credito",
            con_tesoreria=False,
        )
        lineas = MotorReglasCxcV1.generar_lineas(data["recibo"])
        por_cuenta = {
            (ln.cuenta_contable_id, ln.debito_credito): ln.valor_movimiento
            for ln in lineas
        }
        assert por_cuenta[(data["cuenta_dev"].id, DebitoCreditoChoices.DEBITO)] == (
            Decimal("500000")
        )
        assert por_cuenta[
            (data["cuenta_cartera"].id, DebitoCreditoChoices.CREDITO)
        ] == (Decimal("500000"))

    def test_nota_debito_sin_tesoreria_cartera_ingreso(self, tenant_db_default):
        user = _user_contabilidad()
        data = _recibo_con_factura_item(
            user,
            valor_pagado=Decimal("500000"),
            valor_recibido=Decimal("0"),
            tipo_documento_recibo="nota_debito",
            con_tesoreria=False,
        )
        lineas = MotorReglasCxcV1.generar_lineas(data["recibo"])
        por_cuenta = {
            (ln.cuenta_contable_id, ln.debito_credito): ln.valor_movimiento
            for ln in lineas
        }
        assert por_cuenta[(data["cuenta_cartera"].id, DebitoCreditoChoices.DEBITO)] == (
            Decimal("500000")
        )
        assert por_cuenta[(data["cuenta_ing"].id, DebitoCreditoChoices.CREDITO)] == (
            Decimal("500000")
        )

    def test_recibo_anticipo_aplicado_mas_efectivo(self, tenant_db_default):
        user = _user_contabilidad()
        conceptos = parametrizar_conceptos_venta_contabilidad()
        data = _recibo_con_factura_item(
            user,
            valor_pagado=Decimal("1000000"),
            valor_recibido=Decimal("700000"),
            valor_anticipo_aplicado=Decimal("300000"),
        )
        lineas = MotorReglasCxcV1.generar_lineas(data["recibo"])
        assert conceptos.cuenta_anticipo_cliente_id in {
            ln.cuenta_contable_id for ln in lineas
        }
        anticipo_debito = sum(
            ln.valor_movimiento
            for ln in lineas
            if ln.cuenta_contable_id == conceptos.cuenta_anticipo_cliente_id
            and ln.debito_credito == DebitoCreditoChoices.DEBITO
        )
        assert anticipo_debito == Decimal("300000")
        debitos = sum(
            ln.valor_movimiento
            for ln in lineas
            if ln.debito_credito == DebitoCreditoChoices.DEBITO
        )
        creditos = sum(
            ln.valor_movimiento
            for ln in lineas
            if ln.debito_credito == DebitoCreditoChoices.CREDITO
        )
        assert debitos == creditos == Decimal("1000000")


@pytest.mark.contabilidad_puente
@pytest.mark.django_db
class TestContabilizarReciboCxcService:
    def test_procesar_envelope_crea_documento_ct(self, tenant_db_default):
        user = _user_contabilidad()
        recibo, _ = _setup_recibo_contabilizable(user)
        correlation = f"cxc-recibo-{recibo.id}"
        EventoCola.objects.create(
            dominio=DOMINIO_CONTABILIDAD,
            event_type=EVENT_CONTABILIZAR_DOCUMENTO,
            tenant_id=1,
            correlation_id=correlation,
            stream="erp_events:contabilidad",
            payload={
                "origen": ORIGEN_CXC,
                "documento_id": recibo.id,
                "tipo_documento_recibo": "recibo",
            },
            origen=ORIGEN_CXC,
            referencia_id=recibo.id,
            estado=EstadoEventoColaChoices.PUBLICADO,
        )
        envelope = EventEnvelope.create(
            EVENT_CONTABILIZAR_DOCUMENTO,
            tenant_id=1,
            payload={
                "origen": ORIGEN_CXC,
                "documento_id": recibo.id,
                "tipo_documento_recibo": "recibo",
            },
            correlation_id=correlation,
        )

        resultado = ContabilizarDocumentoService.procesar_envelope(envelope)

        assert resultado["procesado"] is True
        recibo.refresh_from_db()
        assert (
            recibo.estado_interfaz_contabilidad
            == EstadoInterfazContabilidadChoices.INTERFAZADO
        )
        documento_ct = DocumentoCt.objects.get(recibo_origen_id=recibo.id)
        assert documento_ct.prefijo == recibo.bodega.prefijo
        assert documento_ct.numero_documento == recibo.numero_recibo
        assert documento_ct.anio == recibo.fecha.year
        assert documento_ct.mes == recibo.fecha.month
        assert documento_ct.dia == recibo.fecha.day
        assert documento_ct.anulado is False
        assert documento_ct.items.count() == 2
        assert documento_ct.total_debitos == documento_ct.total_creditos

        evento = EventoCola.objects.get(correlation_id=correlation)
        assert evento.estado == EstadoEventoColaChoices.COMPLETADO

    def test_idempotente_no_duplica_asiento(self, tenant_db_default):
        user = _user_contabilidad()
        recibo, _ = _setup_recibo_contabilizable(user)
        envelope = EventEnvelope.create(
            EVENT_CONTABILIZAR_DOCUMENTO,
            tenant_id=1,
            payload={
                "origen": ORIGEN_CXC,
                "documento_id": recibo.id,
                "tipo_documento_recibo": "recibo",
            },
            correlation_id=f"cxc-recibo-{recibo.id}-dup",
        )
        ContabilizarDocumentoService.procesar_envelope(envelope)
        ContabilizarDocumentoService.procesar_envelope(envelope)
        assert DocumentoCt.objects.filter(recibo_origen_id=recibo.id).count() == 1
