"""Mensajes CTBEVT_028 — centro de costo faltante."""

from __future__ import annotations

import pytest

from ewoa.common.tests.factories import CentroDeCostoFactory
from ewoa.contabilidad.errors.errores_contabilizar_documento import (
    ContabilizarDocumentoReglaError,
)
from ewoa.contabilidad.models.plan_de_cuentas import TipoCuentaChoices
from ewoa.contabilidad.services.motor_reglas_contables.forma_pago_reglas_v1 import (
    LineaAsientoPropuesta,
)
from ewoa.contabilidad.services.motor_reglas_contables.mensajes_motor_contable import (
    centro_costo_id_para_cuenta_desde_bodega,
    centro_costo_id_para_cuenta_desde_bodega_usuario,
    error_centro_costo_desde_linea_asiento,
    validar_centro_costo_requerido,
)
from ewoa.contabilidad.tests.factories import PlanDeCuentasFactory
from ewoa.inventory.tests.factories import (
    BodegaFactory,
    DocumentoFactory,
    DocumentoItemFactory,
)
from ewoa.users.tests.factories import UserFactory


@pytest.mark.django_db
def test_centro_costo_para_cuenta_desde_bodega_ok():
    centro = CentroDeCostoFactory(activo=True)
    bodega = BodegaFactory(centro_costo=centro)
    cuenta = PlanDeCuentasFactory(
        tipo_cuenta=TipoCuentaChoices.DETALLE,
        requiere_centro_costo=True,
        activo=True,
    )

    cc_id = centro_costo_id_para_cuenta_desde_bodega(
        bodega=bodega,
        cuenta=cuenta,
        contexto="En FC TEST-1, la línea de activo fijo AF-1",
    )

    assert cc_id == centro.id


@pytest.mark.django_db
def test_centro_costo_para_cuenta_desde_bodega_sin_centro():
    bodega = BodegaFactory(centro_costo=None)
    cuenta = PlanDeCuentasFactory(
        cuenta_contable="61350104",
        tipo_cuenta=TipoCuentaChoices.DETALLE,
        requiere_centro_costo=True,
        activo=True,
    )

    with pytest.raises(ContabilizarDocumentoReglaError) as exc:
        centro_costo_id_para_cuenta_desde_bodega(
            bodega=bodega,
            cuenta=cuenta,
            contexto="En FC TEST-1, la línea de activo fijo AF-1",
        )

    assert exc.value.code == "CTBEVT_028"
    assert "61350104" in exc.value.message
    assert "no tiene centro de costo" in exc.value.message


@pytest.mark.django_db
def test_centro_costo_desde_bodega_usuario_sin_bodega():
    usuario = UserFactory(bodega=None)
    documento = DocumentoFactory(usuario=usuario)
    cuenta = PlanDeCuentasFactory(
        cuenta_contable="61350103",
        tipo_cuenta=TipoCuentaChoices.DETALLE,
        requiere_centro_costo=True,
        activo=True,
    )

    with pytest.raises(ContabilizarDocumentoReglaError) as exc:
        centro_costo_id_para_cuenta_desde_bodega_usuario(
            documento=documento,
            cuenta=cuenta,
            contexto="En FV TEST-1, la línea 1",
        )

    assert exc.value.code == "CTBEVT_028"
    assert "61350103" in exc.value.message
    assert "no tiene bodega asignada" in exc.value.message
    assert "asiento" not in exc.value.message.lower()


@pytest.mark.django_db
def test_centro_costo_desde_bodega_sin_centro_en_bodega():
    bodega = BodegaFactory(centro_costo=None)
    usuario = UserFactory(bodega=bodega)
    documento = DocumentoFactory(usuario=usuario)
    cuenta = PlanDeCuentasFactory(
        cuenta_contable="61350103",
        tipo_cuenta=TipoCuentaChoices.DETALLE,
        requiere_centro_costo=True,
        activo=True,
    )

    with pytest.raises(ContabilizarDocumentoReglaError) as exc:
        centro_costo_id_para_cuenta_desde_bodega_usuario(
            documento=documento,
            cuenta=cuenta,
            contexto="En FV TEST-1, la línea 1",
        )

    assert exc.value.code == "CTBEVT_028"
    assert "no tiene centro de costo" in exc.value.message
    assert "Inventario → Bodegas" in exc.value.message


@pytest.mark.django_db
def test_centro_costo_desde_bodega_usuario_ok():
    centro = CentroDeCostoFactory(activo=True)
    bodega = BodegaFactory(centro_costo=centro)
    usuario = UserFactory(bodega=bodega)
    documento = DocumentoFactory(usuario=usuario)
    cuenta = PlanDeCuentasFactory(
        tipo_cuenta=TipoCuentaChoices.DETALLE,
        requiere_centro_costo=True,
        activo=True,
    )

    cc_id = centro_costo_id_para_cuenta_desde_bodega_usuario(
        documento=documento,
        cuenta=cuenta,
        contexto="En FV TEST-1, la línea 1",
    )

    assert cc_id == centro.id


@pytest.mark.django_db
def test_error_desde_linea_asiento_con_item_identifica_bodega():
    bodega = BodegaFactory(centro_costo=None)
    usuario = UserFactory(bodega=bodega)
    documento = DocumentoFactory(usuario=usuario)
    item = DocumentoItemFactory(
        documento=documento,
        numero_item=1,
        centro_costo=None,
    )
    cuenta = PlanDeCuentasFactory(
        cuenta_contable="41350103",
        tipo_cuenta=TipoCuentaChoices.DETALLE,
        requiere_centro_costo=True,
        activo=True,
    )
    linea = LineaAsientoPropuesta(
        cuenta_contable_id=cuenta.id,
        valor_movimiento=100,
        debito_credito="C",
        documento_item_id=item.id,
        observaciones=f"TI base | item={item.pk}",
    )

    exc = error_centro_costo_desde_linea_asiento(linea, documento=documento)

    assert exc.code == "CTBEVT_028"
    assert "línea 1" in exc.message
    assert "venta o ingreso" in exc.message
    assert "41350103" in exc.message
    assert "no tiene centro de costo" in exc.message
    assert "Inventario → Bodegas" in exc.message


@pytest.mark.django_db
def test_validar_centro_costo_generico_sin_cc():
    cuenta = PlanDeCuentasFactory(
        cuenta_contable="61350103",
        tipo_cuenta=TipoCuentaChoices.DETALLE,
        requiere_centro_costo=True,
        activo=True,
    )

    with pytest.raises(ContabilizarDocumentoReglaError) as exc:
        validar_centro_costo_requerido(
            cuenta=cuenta,
            centro_costo_id=None,
            contexto="En FV TEST-1, la línea 2 — producto de prueba",
            solucion="Revise la bodega del usuario.",
        )

    assert exc.value.code == "CTBEVT_028"
    assert "61350103" in exc.value.message
    assert "bodega del usuario" in exc.value.message
    assert "asiento" not in exc.value.message.lower()


@pytest.mark.django_db
def test_validar_centro_costo_no_lanza_si_tiene_cc():
    cuenta = PlanDeCuentasFactory(
        tipo_cuenta=TipoCuentaChoices.DETALLE,
        requiere_centro_costo=True,
        activo=True,
    )
    centro = CentroDeCostoFactory(activo=True)

    validar_centro_costo_requerido(
        cuenta=cuenta,
        centro_costo_id=centro.id,
        contexto="En FV A-1, la línea 1",
        solucion="Asigne centro de costo.",
    )
