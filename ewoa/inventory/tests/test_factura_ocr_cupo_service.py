"""Tests ampliados del cupo OCR compartido."""

from unittest.mock import patch

import pytest

from ewoa.cxc.errors.errores_extracto_bancario import (
    ExtractoBancarioLimiteEjecucionesError,
)
from ewoa.ia.models.auditoria import IaActionType, IaCanal, IaConsultaAuditoria
from ewoa.inventory.services.factura_ocr_cupo_service import (
    ACTION_TYPES_CUPO_OCR,
    FacturaOcrCupoService,
)


@pytest.mark.django_db
def test_action_types_cupo_incluye_factura_y_extracto():
    assert IaActionType.LECTURA_FACTURA in ACTION_TYPES_CUPO_OCR
    assert IaActionType.LECTURA_EXTRACTO in ACTION_TYPES_CUPO_OCR


@pytest.mark.django_db
def test_consumo_mes_suma_ambos_tipos():
    IaConsultaAuditoria.objects.create(
        canal=IaCanal.ERP,
        action_type=IaActionType.LECTURA_FACTURA,
        pregunta="test factura",
        error_message="",
        metadata={"counts_for_quota": True},
    )
    IaConsultaAuditoria.objects.create(
        canal=IaCanal.ERP,
        action_type=IaActionType.LECTURA_EXTRACTO,
        pregunta="test extracto",
        error_message="",
        metadata={"counts_for_quota": True},
    )
    assert FacturaOcrCupoService.consumo_mes("default") == 2


@pytest.mark.django_db
def test_consumo_no_cuenta_errores_ni_otros_tipos():
    IaConsultaAuditoria.objects.create(
        canal=IaCanal.ERP,
        action_type=IaActionType.LECTURA_FACTURA,
        pregunta="fallo",
        error_message="timeout",
        metadata={"counts_for_quota": True},
    )
    IaConsultaAuditoria.objects.create(
        canal=IaCanal.ERP,
        action_type=IaActionType.CHAT,
        pregunta="chat",
        error_message="",
        metadata={"counts_for_quota": True},
    )
    IaConsultaAuditoria.objects.create(
        canal=IaCanal.ERP,
        action_type=IaActionType.LECTURA_FACTURA,
        pregunta="ok",
        error_message="",
        metadata={"counts_for_quota": False},
    )
    assert FacturaOcrCupoService.consumo_mes("default") == 0


@pytest.mark.django_db
def test_estado_cupo_calcula_disponible():
    with patch.object(
        FacturaOcrCupoService,
        "resolver_limite_mensual",
        return_value=10,
    ):
        with patch.object(FacturaOcrCupoService, "consumo_mes", return_value=4):
            estado = FacturaOcrCupoService.estado_cupo(None, db_alias="default")
    assert estado == {"limite": 10, "consumo": 4, "disponible": 6}


@pytest.mark.django_db
def test_verificar_disponible_lanza_429_cuando_agotado():
    with patch.object(
        FacturaOcrCupoService,
        "resolver_limite_mensual",
        return_value=5,
    ):
        with patch.object(FacturaOcrCupoService, "consumo_mes", return_value=5):
            with pytest.raises(ExtractoBancarioLimiteEjecucionesError) as exc:
                FacturaOcrCupoService.verificar_disponible(None, db_alias="default")
    assert exc.value.status_code == 429
    assert "factura_ocr_limite_mensual" in exc.value.detail["errors"][0]["field"]


@pytest.mark.django_db
def test_verificar_disponible_ok_cuando_hay_cupo():
    with patch.object(
        FacturaOcrCupoService,
        "resolver_limite_mensual",
        return_value=10,
    ):
        with patch.object(FacturaOcrCupoService, "consumo_mes", return_value=9):
            FacturaOcrCupoService.verificar_disponible(None, db_alias="default")


@pytest.mark.django_db
def test_registrar_extracto_bancario_crea_auditoria():
    FacturaOcrCupoService.registrar_extracto_bancario(
        None,
        "default",
        nombre_archivo="ext.xlsx",
        tipo_archivo="xlsx",
        total_creditos=3,
        uso_vision=False,
    )
    audit = IaConsultaAuditoria.objects.get(action_type=IaActionType.LECTURA_EXTRACTO)
    assert audit.metadata["total_creditos"] == 3
    assert audit.metadata["uso_vision"] is False


@pytest.mark.django_db
def test_registrar_lectura_factura_crea_auditoria():
    FacturaOcrCupoService.registrar_lectura_factura(
        None,
        "default",
        nombre_archivo="fc.pdf",
        total_items=5,
    )
    audit = IaConsultaAuditoria.objects.get(action_type=IaActionType.LECTURA_FACTURA)
    assert audit.metadata["total_items"] == 5


@pytest.mark.django_db
def test_resolver_limite_delega_admin(monkeypatch):
    monkeypatch.setattr(
        "ewoa.inventory.services.factura_ocr_cupo_service.FacturaOcrAdminConfigService.resolver_limite_mensual",
        lambda _u: 25,
    )
    assert FacturaOcrCupoService.resolver_limite_mensual(object()) == 25
