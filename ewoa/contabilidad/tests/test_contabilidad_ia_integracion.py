"""
Integración contabilización IA — preparar, proponer (mock OpenRouter) y contabilizar.
"""

# pylint: disable=redefined-outer-name,too-many-locals

from __future__ import annotations

from decimal import Decimal
from unittest.mock import patch
from uuid import uuid4

import pytest
from django.core.management import call_command

from ewoa.contabilidad.models.contabilidad_ia_auditoria import ContabilidadIaAuditoria
from ewoa.contabilidad.models.contabilidad_ia_por_revisar import (
    ContabilidadIaPorRevisar,
)
from ewoa.contabilidad.models.documento_ct import DocumentoCt
from ewoa.contabilidad.models.documento_ct_item import DebitoCreditoChoices
from ewoa.contabilidad.services.contabilidad_ia_contabilizar_inventario_service import (  # noqa: E501
    ContabilidadIaContabilizarInventarioService,
)
from ewoa.contabilidad.services.contabilidad_ia_contexto_inventario import (
    cargar_cuentas_lineas,
    construir_contexto_json,
    generar_lineas_fijas,
    preparar_paquete_ia,
)
from ewoa.contabilidad.services.contabilidad_ia_cuentas_candidatas import (
    listar_cuentas_candidatas,
)
from ewoa.contabilidad.services.contabilidad_ia_gasto import validar_gastos_ia
from ewoa.contabilidad.services.contabilidad_ia_inventario_proponer import (
    ContabilidadIaInventarioProponerService,
)
from ewoa.contabilidad.services.contabilidad_ia_motor_lineas_fijas import (
    generar_lineas_fijas_ia_desde_contexto,
)
from ewoa.contabilidad.services.motor_reglas_contables.contexto_motor_inventario import (  # noqa: E501
    preparar_contexto,
)
from ewoa.contabilidad.tests.contabilidad_ia_test_helpers import (
    admin_config_ia_mock,
    configurar_metodo_ia,
    setup_fc_compra_producto_y_af,
    setup_fc_compra_servicio,
    setup_fv_mercancia_con_costo,
)
from ewoa.contabilidad.tests.contabilidad_puente_helpers import (
    cuenta_detalle_contabilidad,
)
from ewoa.contabilidad.tests.test_motor_activo_fijo_reglas_v1 import (
    _fc_solo_activo_fijo,
)
from ewoa.contabilidad.tests.test_motor_gasto_reglas_v1 import _fc_gasto, _gasto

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
    "ewoa.contabilidad.services.contabilidad_ia_contabilizar_inventario_service."
    "ContabilidadIaCupoService.assert_puede_contabilizar"
)
PATCH_CUPO_REG = (
    "ewoa.contabilidad.services.contabilidad_ia_contabilizar_inventario_service."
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


def _respuesta_llm_cuadrada(cuenta_debito: str, valor: int) -> dict:
    return {
        "confianza_global": 0.92,
        "pregunta_al_contador": None,
        "lineas": [
            {
                "cuenta": cuenta_debito,
                "naturaleza": "D",
                "valor": valor,
                "origen": "ia",
                "razon": "contrapartida compra servicio",
            },
        ],
    }


@patch(PATCH_COMPLETAR)
@patch(PATCH_CONFIG)
def test_proponer_fc_compra_servicio_mock_openrouter(mock_cfg, mock_llm):
    data = setup_fc_compra_servicio()
    doc = data["doc"]
    cuenta = data["cuenta_proceso"].cuenta_contable
    cfg = configurar_metodo_ia()
    mock_cfg.return_value = admin_config_ia_mock()
    mock_llm.return_value = (
        _respuesta_llm_cuadrada(cuenta, int(data["total"])),
        {"entrada": 100, "salida": 50},
    )

    propuesta = ContabilidadIaInventarioProponerService.proponer(doc, cfg)

    assert propuesta["_operacion"] == "compra_inventario"
    assert propuesta.get("confianza_global") == 0.92
    lineas = propuesta.get("_lineas_propuesta") or []
    assert len(lineas) >= 2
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
    assert debitos == creditos
    mock_llm.assert_called()


def test_preparar_paquete_y_fijas_fc_compra_servicio():
    data = setup_fc_compra_servicio()
    ctx, operacion = preparar_paquete_ia(data["doc"])
    assert operacion == "compra_inventario"
    fijas = generar_lineas_fijas_ia_desde_contexto(ctx)
    assert fijas
    contexto = construir_contexto_json(data["doc"], ctx, operacion)
    assert contexto["operacion"] == "compra_inventario"
    assert len(contexto["items"]) == 1
    assert contexto["items"][0]["tipo_item"] in {"servicio", "producto"}


def test_fc_mixta_producto_af_incluye_iva_af_en_fijas_y_contexto():
    data = setup_fc_compra_producto_y_af()
    ctx, operacion = preparar_paquete_ia(data["doc"])
    assert operacion == "compra_inventario"
    contexto = construir_contexto_json(data["doc"], ctx, operacion)
    tipos_item = {item["tipo_item"] for item in contexto["items"]}
    assert len(contexto["items"]) == 2
    assert "activo_fijo" in tipos_item
    fijas = generar_lineas_fijas_ia_desde_contexto(ctx)
    subcapas_af = {
        (ln.regla_motor or {}).get("subcapa")
        for ln in fijas
        if (ln.regla_motor or {}).get("capa") == "activo_fijo"
    }
    assert "iva_af" in subcapas_af
    assert "activo_fijo" not in subcapas_af
    assert any(ln.cuenta_contable_id == data["cuenta_iva_af"].id for ln in fijas)


def test_fv_mercancia_contexto_requiere_costo_y_fijas_sin_inventario():
    data = setup_fv_mercancia_con_costo()
    ctx, operacion = preparar_paquete_ia(data["doc"])
    assert operacion == "venta"
    contexto = construir_contexto_json(data["doc"], ctx, operacion)
    assert contexto["requiere_costo"] is True
    assert len(contexto["items"]) == 1
    assert contexto["items"][0]["requiere_costo"] is True
    assert contexto["items"][0]["valor_costo"] == int(data["costo_total"])
    fijas = generar_lineas_fijas_ia_desde_contexto(ctx)
    subcapas = {
        (ln.regla_motor or {}).get("subcapa")
        for ln in fijas
        if (ln.regla_motor or {}).get("capa") == "tipo_inventario"
    }
    assert "inventario" not in subcapas
    assert "costo" not in subcapas
    assert "base" not in subcapas


@patch(PATCH_COMPLETAR)
@patch(PATCH_CONFIG)
def test_proponer_fv_mercancia_mock_openrouter(mock_cfg, mock_llm):
    data = setup_fv_mercancia_con_costo()
    doc = data["doc"]
    cfg = configurar_metodo_ia()
    mock_cfg.return_value = admin_config_ia_mock()
    base = int(data["base"])
    costo = int(data["costo_total"])
    mock_llm.return_value = (
        {
            "confianza_global": 0.93,
            "lineas": [
                {
                    "cuenta": data["cuenta_proceso"].cuenta_contable,
                    "naturaleza": "C",
                    "valor": base,
                    "origen": "ia",
                },
                {
                    "cuenta": data["cuenta_costo"].cuenta_contable,
                    "naturaleza": "D",
                    "valor": costo,
                    "origen": "ia",
                },
                {
                    "cuenta": data["cuenta_inventario"].cuenta_contable,
                    "naturaleza": "C",
                    "valor": costo,
                    "origen": "ia",
                },
            ],
        },
        {"entrada": 1, "salida": 1},
    )
    propuesta = ContabilidadIaInventarioProponerService.proponer(doc, cfg)
    assert propuesta["_operacion"] == "venta"
    lineas = propuesta.get("_lineas_propuesta") or []
    ids = {ln.cuenta_contable_id for ln in lineas}
    assert data["cuenta_costo"].id in ids
    assert data["cuenta_inventario"].id in ids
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
    assert debitos == creditos


def test_gasto_ia_preparar_sin_cuenta_gasto():
    gasto = _gasto()
    doc, _ = _fc_gasto(
        total=Decimal("50000"),
        lineas=[{"gasto": gasto, "valor_base": Decimal("50000")}],
        con_fp=True,
    )
    ctx = preparar_contexto(doc, ia_gasto=True)
    assert ctx.es_modo_gasto
    assert len(ctx.params_gastos) == 1
    assert ctx.params_gastos[0].registro.cuenta_contable_gasto_id is None
    validar_gastos_ia(ctx)
    fijas = generar_lineas_fijas_ia_desde_contexto(ctx)
    assert fijas
    subcapas = {(ln.regla_motor or {}).get("subcapa") for ln in fijas if ln.regla_motor}
    assert "base" not in subcapas


def test_af_ia_preparar_sin_cuenta_activo_sin_iva():
    data = _fc_solo_activo_fijo(con_param=False, con_iva=False)
    doc = data["doc"]
    ctx, operacion = preparar_paquete_ia(doc)
    assert operacion == "compra_activo"
    contexto = construir_contexto_json(doc, ctx, operacion)
    assert contexto["items"][0]["tipo_item"] == "activo_fijo"
    fijas = generar_lineas_fijas_ia_desde_contexto(ctx)
    caps = {(ln.regla_motor or {}).get("subcapa") for ln in fijas}
    assert "activo_fijo" not in caps or caps <= {"iva_af", None}


def test_listar_candidatas_incluye_cuenta_fija():
    data = setup_fc_compra_servicio()
    ctx, operacion = preparar_paquete_ia(data["doc"])
    fijas = generar_lineas_fijas(data["doc"], ctx)
    codigos_fijas = {c.cuenta_contable for c in cargar_cuentas_lineas(fijas).values()}
    candidatas, _ = listar_cuentas_candidatas(
        operacion=operacion,
        mapa_contexto=admin_config_ia_mock()["mapa_contexto"],
        top_k=40,
        codigos_fijas=codigos_fijas,
    )
    codigos = {c["codigo"] for c in candidatas}
    assert data["cuenta_fp"].cuenta_contable in codigos


@patch(PATCH_CUPO_REG)
@patch(PATCH_CUPO_ASSERT)
@patch(PATCH_COMPLETAR)
@patch(PATCH_CONFIG)
def test_contabilizar_ia_crea_documento_ct(
    mock_cfg,
    mock_llm,
    _cupo_ok,
    _cupo_reg,
    tenant_db_default,
):
    data = setup_fc_compra_servicio()
    doc = data["doc"]
    tipo_ctb = data["tipo_comprobante"]
    cuenta = data["cuenta_proceso"].cuenta_contable
    configurar_metodo_ia(umbral=80)
    mock_cfg.return_value = admin_config_ia_mock()
    mock_llm.return_value = (
        _respuesta_llm_cuadrada(cuenta, int(data["total"])),
        {"entrada": 10, "salida": 5},
    )

    resultado = ContabilidadIaContabilizarInventarioService.contabilizar(
        doc,
        tipo_comprobante=tipo_ctb,
    )

    assert resultado["procesado"] is True
    assert DocumentoCt.objects.filter(pk=resultado["documento_ct_id"]).exists()
    assert ContabilidadIaAuditoria.objects.filter(
        documento_inv_id=doc.pk,
        exito=True,
    ).exists()
    assert not ContabilidadIaPorRevisar.objects.filter(
        documento_id=doc.pk,
        resuelto=False,
    ).exists()


@patch(PATCH_CUPO_REG)
@patch(PATCH_CUPO_ASSERT)
@patch(PATCH_COMPLETAR)
@patch(PATCH_CONFIG)
def test_contabilizar_ia_baja_confianza_por_revisar(
    mock_cfg,
    mock_llm,
    _cupo_ok,
    _cupo_reg,
    tenant_db_default,
):
    data = setup_fc_compra_servicio()
    doc = data["doc"]
    tipo_ctb = data["tipo_comprobante"]
    cuenta = data["cuenta_proceso"].cuenta_contable
    configurar_metodo_ia(umbral=95)
    mock_cfg.return_value = admin_config_ia_mock()
    baja = _respuesta_llm_cuadrada(cuenta, int(data["total"]))
    baja["confianza_global"] = 0.5
    mock_llm.return_value = (baja, {"entrada": 1, "salida": 1})

    resultado = ContabilidadIaContabilizarInventarioService.contabilizar(
        doc,
        tipo_comprobante=tipo_ctb,
    )

    assert resultado["procesado"] is False
    assert resultado["por_revisar"] is True
    assert not DocumentoCt.objects.filter(documento_inv_origen_id=doc.pk).exists()
    assert ContabilidadIaPorRevisar.objects.filter(
        documento_id=doc.pk,
        resuelto=False,
    ).exists()


@patch(PATCH_CUPO_REG)
@patch(PATCH_CUPO_ASSERT)
@patch(PATCH_COMPLETAR)
@patch(PATCH_CONFIG)
def test_contabilizar_ia_llm_invalido_por_revisar_descuadrado(
    mock_cfg,
    mock_llm,
    _cupo_ok,
    _cupo_reg,
    tenant_db_default,
):
    data = setup_fc_compra_servicio()
    doc = data["doc"]
    tipo_ctb = data["tipo_comprobante"]
    configurar_metodo_ia()
    mock_cfg.return_value = admin_config_ia_mock()
    mock_llm.return_value = (
        {
            "confianza_global": 0.99,
            "lineas": [
                {
                    "cuenta": "999999999",
                    "naturaleza": "D",
                    "valor": int(data["total"]),
                    "origen": "ia",
                },
            ],
        },
        {"entrada": 1, "salida": 1},
    )

    resultado = ContabilidadIaContabilizarInventarioService.contabilizar(
        doc,
        tipo_comprobante=tipo_ctb,
    )

    assert resultado["procesado"] is False
    assert resultado["por_revisar"] is True


@patch(PATCH_COMPLETAR)
@patch(PATCH_CONFIG)
def test_proponer_gasto_mock_openrouter(mock_cfg, mock_llm):
    gasto = _gasto()
    total = Decimal("100000")
    doc, _ = _fc_gasto(
        total=total,
        lineas=[{"gasto": gasto, "valor_base": total}],
        con_fp=True,
    )
    cuenta_gasto_ia = cuenta_detalle_contabilidad(
        cuenta_contable=f"5195{uuid4().hex[:4]}"
    )
    cfg = configurar_metodo_ia()
    mock_cfg.return_value = admin_config_ia_mock(operacion="gasto_servicio")
    mock_llm.return_value = (
        _respuesta_llm_cuadrada(cuenta_gasto_ia.cuenta_contable, int(total)),
        {"entrada": 1, "salida": 1},
    )
    propuesta = ContabilidadIaInventarioProponerService.proponer(doc, cfg)
    assert propuesta["_operacion"] == "gasto_servicio"
