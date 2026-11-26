"""
Integración contabilización IA — recibos CxC (motor cartera + validación LLM).
"""

# pylint: disable=redefined-outer-name,protected-access

from __future__ import annotations

from decimal import Decimal
from unittest.mock import patch
from uuid import uuid4

import pytest
from django.core.management import call_command

from ewoa.contabilidad.constants.eventos_contabilidad import (
    EVENT_CONTABILIZAR_DOCUMENTO,
    ORIGEN_CXC,
)
from ewoa.contabilidad.errors.errores_contabilizar_documento import (
    ContabilizarDocumentoReglaError,
)
from ewoa.contabilidad.models.contabilidad_ia_auditoria import ContabilidadIaAuditoria
from ewoa.contabilidad.models.contabilidad_ia_por_revisar import (
    ContabilidadIaPorRevisar,
)
from ewoa.contabilidad.models.documento_ct import DocumentoCt
from ewoa.contabilidad.models.tipo_comprobante import (
    ClaseDocumentoComprobanteChoices,
    TipoComprobante,
)
from ewoa.contabilidad.services.contabilidad_ia_contabilizar_cxc_service import (
    ContabilidadIaContabilizarCxcService,
)
from ewoa.contabilidad.services.contabilidad_ia_contexto_cxc import (
    construir_contexto_json_cxc,
    preparar_paquete_ia_cxc,
)
from ewoa.contabilidad.services.contabilidad_ia_cxc_proponer import (
    ContabilidadIaCxcProponerService,
)
from ewoa.contabilidad.services.contabilidad_ia_operacion_cxc import (
    resolver_operacion_contabilidad_ia_cxc,
)
from ewoa.contabilidad.services.contabilizar_documento_service import (
    ContabilizarDocumentoService,
)
from ewoa.contabilidad.tests.contabilidad_ia_test_helpers import (
    admin_config_ia_mock,
    configurar_metodo_ia,
)
from ewoa.contabilidad.tests.contabilidad_puente_helpers import (
    parametrizar_conceptos_venta_contabilidad,
)
from ewoa.contabilidad.tests.factories import TipoComprobanteConsecutivoFactory
from ewoa.contabilidad.tests.test_contabilizar_recibo_cxc_service import (
    _recibo_con_factura_item,
    _setup_recibo_contabilizable,
    _user_contabilidad,
)
from ewoa.core.queue import EventEnvelope
from ewoa.cxc.models.recibo import EstadoInterfazContabilidadChoices

pytestmark = [pytest.mark.django_db, pytest.mark.contabilidad_puente]

PATCH_CONFIG = (
    "ewoa.contabilidad.services.contabilidad_ia_openrouter_client."
    "ContabilidadIaOpenRouterClient._config"
)
PATCH_COMPLETAR = (
    "ewoa.contabilidad.services.contabilidad_ia_openrouter_client."
    "ContabilidadIaOpenRouterClient.completar_json"
)
PATCH_CUPO_ASSERT = (
    "ewoa.contabilidad.services.contabilidad_ia_contabilizar_cxc_service."
    "ContabilidadIaCupoService.assert_puede_contabilizar"
)
PATCH_CUPO_REG = (
    "ewoa.contabilidad.services.contabilidad_ia_contabilizar_cxc_service."
    "ContabilidadIaCupoService.registrar_movimiento"
)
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


def _respuesta_llm_cartera_fijas() -> dict:
    return {
        "confianza_global": 0.95,
        "pregunta_al_contador": None,
        "lineas": [],
    }


def _vincular_tipo_comprobante_cxc(recibo) -> TipoComprobante:
    tipo_ctb = TipoComprobante.objects.create(
        codigo=f"RC{uuid4().hex[:4]}",
        descripcion="Recibo IA",
        clase_documento=ClaseDocumentoComprobanteChoices.NOTAS_BANCARIAS,
        cxc_recibo_de_caja=True,
        activo=True,
    )
    TipoComprobanteConsecutivoFactory(tipo_comprobante=tipo_ctb, bodega=recibo.bodega)
    return tipo_ctb


class TestOperacionContextoIaCxc:
    def test_resolver_operacion_recaudo(self, tenant_db_default):
        user = _user_contabilidad()
        data = _recibo_con_factura_item(
            user,
            valor_pagado=Decimal("100"),
            valor_recibido=Decimal("100"),
        )
        assert (
            resolver_operacion_contabilidad_ia_cxc(data["recibo"]) == "recaudo_cartera"
        )

    def test_resolver_operacion_nota_credito(self, tenant_db_default):
        user = _user_contabilidad()
        data = _recibo_con_factura_item(
            user,
            valor_pagado=Decimal("100"),
            valor_recibido=Decimal("0"),
            tipo_documento_recibo="nota_credito",
            con_tesoreria=False,
        )
        assert (
            resolver_operacion_contabilidad_ia_cxc(data["recibo"])
            == "nota_credito_cartera"
        )

    def test_resolver_operacion_nota_debito(self, tenant_db_default):
        user = _user_contabilidad()
        data = _recibo_con_factura_item(
            user,
            valor_pagado=Decimal("100"),
            valor_recibido=Decimal("0"),
            tipo_documento_recibo="nota_debito",
            con_tesoreria=False,
        )
        assert (
            resolver_operacion_contabilidad_ia_cxc(data["recibo"])
            == "nota_debito_cartera"
        )

    def test_contexto_incluye_facturas_y_cobros(self, tenant_db_default):
        user = _user_contabilidad()
        data = _recibo_con_factura_item(
            user,
            valor_pagado=Decimal("250000"),
            valor_recibido=Decimal("250000"),
        )
        recibo = data["recibo"]
        _, operacion = preparar_paquete_ia_cxc(recibo)
        ctx = construir_contexto_json_cxc(recibo, operacion)
        assert ctx["operacion"] == "recaudo_cartera"
        assert len(ctx["facturas_pagadas"]) == 1
        assert len(ctx["cobros"]) == 1


@patch(PATCH_CUPO_REG)
@patch(PATCH_CUPO_ASSERT)
@patch(PATCH_COMPLETAR)
@patch(PATCH_CONFIG)
class TestContabilidadIaCxcCasosHu:
    @pytest.mark.parametrize(
        "kwargs",
        [
            {"valor_pagado": Decimal("1000000"), "valor_recibido": Decimal("1000000")},
            {
                "valor_pagado": Decimal("1000000"),
                "valor_recibido": Decimal("970000"),
                "valor_descuento": Decimal("30000"),
            },
            {
                "valor_pagado": Decimal("1000000"),
                "valor_recibido": Decimal("965340"),
                "valor_retefuente": Decimal("25000"),
                "valor_reteica": Decimal("9660"),
            },
            {
                "valor_pagado": Decimal("1000000"),
                "valor_recibido": Decimal("1000500"),
                "ajuste_cabecera": Decimal("500"),
            },
            {
                "valor_pagado": Decimal("1000000"),
                "valor_recibido": Decimal("1005000"),
                "valor_excedente": Decimal("5000"),
            },
            {
                "valor_pagado": Decimal("1000000"),
                "valor_recibido": Decimal("700000"),
                "valor_anticipo_aplicado": Decimal("300000"),
            },
            {
                "valor_pagado": Decimal("500000"),
                "valor_recibido": Decimal("0"),
                "tipo_documento_recibo": "nota_credito",
                "con_tesoreria": False,
            },
            {
                "valor_pagado": Decimal("500000"),
                "valor_recibido": Decimal("0"),
                "tipo_documento_recibo": "nota_debito",
                "con_tesoreria": False,
            },
        ],
    )
    def test_contabilizar_ia_crea_documento_ct(
        self,
        mock_cfg,
        mock_llm,
        _mock_cupo,
        _mock_reg,
        tenant_db_default,
        kwargs,
    ):
        user = _user_contabilidad()
        if (
            kwargs.get("ajuste_cabecera")
            or kwargs.get("valor_excedente")
            or kwargs.get("valor_anticipo_aplicado")
        ):
            parametrizar_conceptos_venta_contabilidad()
        data = _recibo_con_factura_item(user, **kwargs)
        recibo = data["recibo"]
        tipo_ctb = _vincular_tipo_comprobante_cxc(recibo)
        configurar_metodo_ia()
        mock_cfg.return_value = admin_config_ia_mock(operacion="recaudo_cartera")
        mock_llm.return_value = (
            _respuesta_llm_cartera_fijas(),
            {"entrada": 1, "salida": 1},
        )

        resultado = ContabilidadIaContabilizarCxcService.contabilizar(
            recibo,
            None,
            tipo_comprobante=tipo_ctb,
        )

        assert resultado["procesado"] is True
        documento_ct = DocumentoCt.objects.get(recibo_origen_id=recibo.pk)
        assert documento_ct.total_debitos == documento_ct.total_creditos
        recibo.refresh_from_db()
        assert (
            recibo.estado_interfaz_contabilidad
            == EstadoInterfazContabilidadChoices.INTERFAZADO
        )
        assert ContabilidadIaAuditoria.objects.filter(
            documento_inv_id=recibo.pk
        ).exists()
        mock_llm.assert_called()


@patch(PATCH_CUPO_REG)
@patch(PATCH_CUPO_ASSERT)
@patch(PATCH_COMPLETAR)
@patch(PATCH_CONFIG)
def test_procesar_envelope_cxc_con_metodo_ia(
    mock_cfg,
    mock_llm,
    _mock_cupo,
    _mock_reg,
    tenant_db_default,
):
    configurar_metodo_ia()
    user = _user_contabilidad()
    recibo, _ = _setup_recibo_contabilizable(user)
    mock_cfg.return_value = admin_config_ia_mock(operacion="recaudo_cartera")
    mock_llm.return_value = (
        _respuesta_llm_cartera_fijas(),
        {"entrada": 1, "salida": 1},
    )

    envelope = EventEnvelope.create(
        EVENT_CONTABILIZAR_DOCUMENTO,
        tenant_id=1,
        payload={
            "origen": ORIGEN_CXC,
            "documento_id": recibo.id,
            "tipo_documento_recibo": "recibo",
        },
        correlation_id=f"cxc-ia-{recibo.id}",
    )
    resultado = ContabilizarDocumentoService.procesar_envelope(envelope)

    assert resultado["procesado"] is True
    assert DocumentoCt.objects.filter(recibo_origen_id=recibo.pk).exists()


@patch(PATCH_COMPLETAR)
@patch(PATCH_CONFIG)
def test_proponer_operacion_no_soportada_ctbia_012(
    mock_cfg, mock_llm, tenant_db_default
):
    user = _user_contabilidad()
    data = _recibo_con_factura_item(
        user,
        valor_pagado=Decimal("100"),
        valor_recibido=Decimal("100"),
    )
    recibo = data["recibo"]
    cfg = configurar_metodo_ia()
    mock_cfg.return_value = admin_config_ia_mock()

    with patch(
        "ewoa.contabilidad.services.contabilidad_ia_contexto_cxc."
        "resolver_operacion_contabilidad_ia_cxc",
        return_value="otro",
    ):
        with pytest.raises(ContabilizarDocumentoReglaError) as exc_info:
            ContabilidadIaCxcProponerService.proponer(recibo, cfg)
        assert exc_info.value.code == "CTBIA_012"


@patch(PATCH_CUPO_REG)
@patch(PATCH_CUPO_ASSERT)
@patch(PATCH_COMPLETAR)
@patch(PATCH_CONFIG)
def test_bajo_umbral_envia_por_revisar(
    mock_cfg,
    mock_llm,
    _mock_cupo,
    _mock_reg,
    tenant_db_default,
):
    user = _user_contabilidad()
    data = _recibo_con_factura_item(
        user,
        valor_pagado=Decimal("100"),
        valor_recibido=Decimal("100"),
    )
    recibo = data["recibo"]
    tipo_ctb = _vincular_tipo_comprobante_cxc(recibo)
    configurar_metodo_ia(umbral=99)
    mock_cfg.return_value = admin_config_ia_mock()
    mock_llm.return_value = (
        {"confianza_global": 0.5, "lineas": [], "pregunta_al_contador": "Revisar"},
        {"entrada": 1, "salida": 1},
    )

    resultado = ContabilidadIaContabilizarCxcService.contabilizar(
        recibo,
        None,
        tipo_comprobante=tipo_ctb,
    )

    assert resultado.get("por_revisar") is True
    assert ContabilidadIaPorRevisar.objects.filter(
        origen="cxc",
        documento_id=recibo.pk,
        resuelto=False,
    ).exists()
