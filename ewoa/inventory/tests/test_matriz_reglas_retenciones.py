# -*- coding: utf-8 -*-
"""Matriz de reglas del mapa base (HUs 697–701).

Cubre gates y cálculos principales de:
- rf.declarante.fc / rf.no_declarante.fc
- rf.declarante.fv / rf.no_declarante.fv
- ri.municipal
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal

import pytest

from ewoa.common.models.tercero import NaturalezaJuridica
from ewoa.common.tests.factories import CiudadFactory
from ewoa.contabilidad.tests.factories import (
    ConceptoRetencionFactory,
    TipoInventarioRetencionCuentaContableFactory,
    asegurar_uvt,
)
from ewoa.inventory.constants.tipo_documento_constants import TipoDocumentoConstants
from ewoa.inventory.services.retenciones.contratos import (
    CalidadTercero,
    CalidadTerceroDetalle,
    ClaseOperacion,
    ContextoRetencion,
    EmpresaConfigRetencion,
    ItemContextoRetencion,
    TipoItemRetencion,
)
from ewoa.inventory.services.retenciones.registro_reglas import limpiar_registro
from ewoa.inventory.services.retenciones.reglas import (
    ReglaReteFuenteDeclaranteFC,
    ReglaReteFuenteDeclaranteFV,
    ReglaReteFuenteNoDeclaranteFC,
    ReglaReteFuenteNoDeclaranteFV,
    ReglaReteICA,
)
from ewoa.inventory.tests.factories import GrupoFactory


@pytest.fixture(autouse=True)
def _reset_reglas():
    limpiar_registro()
    yield
    limpiar_registro()


@pytest.fixture
def uvt_2026():
    return asegurar_uvt(2026, Decimal("52374"))


def _calidad(
    *,
    declarante: bool,
    naturaleza=NaturalezaJuridica.NATURAL,
    autorretenedor: bool = False,
    agente_venta: bool = False,
    regimen_simple: bool = False,
    ciudad_id=None,
):
    return CalidadTerceroDetalle(
        es_declarante=declarante,
        naturaleza_juridica=naturaleza,
        autorretenedor_en_compra=autorretenedor,
        agente_retenedor_en_venta=agente_venta,
        regimen_simple_o47=regimen_simple,
        calidad=(
            CalidadTercero.DECLARANTE if declarante else CalidadTercero.NO_DECLARANTE
        ),
        ciudad_id=ciudad_id,
    )


def _empresa(
    *,
    tipo="juridica",
    agente=True,
    exenta=False,
    simple=False,
    practicar_simple=False,
    ciudad_id=None,
):
    return EmpresaConfigRetencion(
        tipo_persona=tipo,
        es_agente_retenedor=agente,
        es_exenta_retencion=exenta,
        es_regimen_simple=simple,
        practicar_retencion_regimen_simple=practicar_simple,
        ciudad_id=ciudad_id,
    )


def _ctx(
    *,
    clase: ClaseOperacion,
    calidad: CalidadTerceroDetalle,
    empresa: EmpresaConfigRetencion,
    items=None,
    base=Decimal("1000000"),
    meta=None,
):
    items = list(items or [])
    clase_doc = {
        ClaseOperacion.FACTURA_COMPRA: TipoDocumentoConstants.CLASE_FACTURA_COMPRA,
        ClaseOperacion.FACTURA_VENTA: TipoDocumentoConstants.CLASE_FACTURA_VENTA,
        ClaseOperacion.DOC_SOPORTE: TipoDocumentoConstants.CLASE_DOC_SOPORTE,
    }[clase]
    return ContextoRetencion(
        documento_id=1,
        fecha_documento=date(2026, 3, 15),
        anio_documento=2026,
        clase_documento=clase_doc,
        clase_operacion=clase,
        tercero_id=1,
        calidad_tercero=calidad,
        tipo_operacion=None,
        items=items,
        empresa_config=empresa,
        base_documento_sin_iva=base,
        meta=meta or {},
    )


def _item_producto(grupo_id: int, base: Decimal = Decimal("1000000")):
    return ItemContextoRetencion(
        origen="producto",
        tipo_item=TipoItemRetencion.PRODUCTO,
        referencia_id=1,
        base_sin_iva=base,
        grupo_id=grupo_id,
    )


@pytest.mark.django_db
@pytest.mark.unit
class TestGatesDeclaranteFC:
    """
    HU 697 — rf.declarante.fc.
    """

    def test_aplica_fc_declarante_juridica_agente(self):
        ctx = _ctx(
            clase=ClaseOperacion.FACTURA_COMPRA,
            calidad=_calidad(declarante=True),
            empresa=_empresa(),
        )
        assert ReglaReteFuenteDeclaranteFC().aplica(ctx) is True

    def test_aplica_doc_soporte(self):
        ctx = _ctx(
            clase=ClaseOperacion.DOC_SOPORTE,
            calidad=_calidad(declarante=True),
            empresa=_empresa(),
        )
        assert ReglaReteFuenteDeclaranteFC().aplica(ctx) is True

    def test_no_aplica_empresa_natural(self):
        ctx = _ctx(
            clase=ClaseOperacion.FACTURA_COMPRA,
            calidad=_calidad(declarante=True),
            empresa=_empresa(tipo="natural"),
        )
        assert ReglaReteFuenteDeclaranteFC().aplica(ctx) is False
        assert "jurídica" in ReglaReteFuenteDeclaranteFC().motivo_no_aplica(ctx).lower()

    def test_no_aplica_sin_agente_retenedor(self):
        ctx = _ctx(
            clase=ClaseOperacion.FACTURA_COMPRA,
            calidad=_calidad(declarante=True),
            empresa=_empresa(agente=False),
        )
        assert ReglaReteFuenteDeclaranteFC().aplica(ctx) is False
        assert "agente" in ReglaReteFuenteDeclaranteFC().motivo_no_aplica(ctx).lower()

    def test_no_aplica_autorretenedor(self):
        ctx = _ctx(
            clase=ClaseOperacion.FACTURA_COMPRA,
            calidad=_calidad(declarante=True, autorretenedor=True),
            empresa=_empresa(),
        )
        assert ReglaReteFuenteDeclaranteFC().aplica(ctx) is False

    def test_no_aplica_empresa_simple(self):
        ctx = _ctx(
            clase=ClaseOperacion.FACTURA_COMPRA,
            calidad=_calidad(declarante=True),
            empresa=_empresa(simple=True),
        )
        assert ReglaReteFuenteDeclaranteFC().aplica(ctx) is False

    def test_no_aplica_tercero_simple_sin_flag(self):
        ctx = _ctx(
            clase=ClaseOperacion.FACTURA_COMPRA,
            calidad=_calidad(declarante=True, regimen_simple=True),
            empresa=_empresa(practicar_simple=False),
        )
        assert ReglaReteFuenteDeclaranteFC().aplica(ctx) is False

    def test_aplica_tercero_simple_si_empresa_permite(self):
        ctx = _ctx(
            clase=ClaseOperacion.FACTURA_COMPRA,
            calidad=_calidad(declarante=True, regimen_simple=True),
            empresa=_empresa(practicar_simple=True),
        )
        assert ReglaReteFuenteDeclaranteFC().aplica(ctx) is True

    def test_calculo_producto_grupo(self, uvt_2026):
        grupo = GrupoFactory()
        concepto = ConceptoRetencionFactory(
            anio=2026,
            valor_base_uvt=Decimal("0"),
            pct_declarante=Decimal("2.5"),
            pct_no_declarante=Decimal("3.5"),
        )
        TipoInventarioRetencionCuentaContableFactory(
            grupo=grupo,
            concepto_retencion=concepto,
            clase_documento=TipoDocumentoConstants.CLASE_FACTURA_COMPRA,
        )
        ctx = _ctx(
            clase=ClaseOperacion.FACTURA_COMPRA,
            calidad=_calidad(declarante=True),
            empresa=_empresa(),
            items=[_item_producto(grupo.id)],
        )
        out = ReglaReteFuenteDeclaranteFC().calcular(ctx)
        assert out.aplico is True
        assert out.valor_retefuente == Decimal("25000.00")


@pytest.mark.django_db
@pytest.mark.unit
class TestGatesNoDeclaranteFC:
    """
    HU 699 — rf.no_declarante.fc.
    """

    def test_aplica_no_declarante(self):
        ctx = _ctx(
            clase=ClaseOperacion.FACTURA_COMPRA,
            calidad=_calidad(declarante=False),
            empresa=_empresa(),
        )
        assert ReglaReteFuenteNoDeclaranteFC().aplica(ctx) is True
        assert ReglaReteFuenteDeclaranteFC().aplica(ctx) is False

    def test_calculo_pct_no_declarante(self, uvt_2026):
        grupo = GrupoFactory()
        concepto = ConceptoRetencionFactory(
            anio=2026,
            valor_base_uvt=Decimal("0"),
            pct_declarante=Decimal("2.5"),
            pct_no_declarante=Decimal("3.5"),
        )
        TipoInventarioRetencionCuentaContableFactory(
            grupo=grupo,
            concepto_retencion=concepto,
            clase_documento=TipoDocumentoConstants.CLASE_FACTURA_COMPRA,
        )
        ctx = _ctx(
            clase=ClaseOperacion.FACTURA_COMPRA,
            calidad=_calidad(declarante=False),
            empresa=_empresa(),
            items=[_item_producto(grupo.id)],
        )
        out = ReglaReteFuenteNoDeclaranteFC().calcular(ctx)
        assert out.aplico is True
        assert out.valor_retefuente == Decimal("35000.00")


@pytest.mark.django_db
@pytest.mark.unit
class TestGatesDeclaranteFV:
    """
    HU 698 — rf.declarante.fv.
    """

    def test_aplica_cliente_declarante_sin_agente_venta(self):
        ctx = _ctx(
            clase=ClaseOperacion.FACTURA_VENTA,
            calidad=_calidad(declarante=True, agente_venta=False),
            empresa=_empresa(),
        )
        assert ReglaReteFuenteDeclaranteFV().aplica(ctx) is True

    def test_no_aplica_empresa_natural(self):
        ctx = _ctx(
            clase=ClaseOperacion.FACTURA_VENTA,
            calidad=_calidad(declarante=True, agente_venta=False),
            empresa=_empresa(tipo="natural"),
        )
        assert ReglaReteFuenteDeclaranteFV().aplica(ctx) is False
        assert "natural" in ReglaReteFuenteDeclaranteFV().motivo_no_aplica(ctx).lower()

    def test_no_aplica_empresa_exenta(self):
        ctx = _ctx(
            clase=ClaseOperacion.FACTURA_VENTA,
            calidad=_calidad(declarante=True, agente_venta=True),
            empresa=_empresa(exenta=True),
        )
        assert ReglaReteFuenteDeclaranteFV().aplica(ctx) is False
        assert "exenta" in ReglaReteFuenteDeclaranteFV().motivo_no_aplica(ctx).lower()

    def test_calculo_fv_usa_param_clase_venta(self, uvt_2026):
        grupo = GrupoFactory()
        concepto = ConceptoRetencionFactory(
            anio=2026,
            valor_base_uvt=Decimal("0"),
            pct_declarante=Decimal("4"),
            pct_no_declarante=Decimal("6"),
        )
        TipoInventarioRetencionCuentaContableFactory(
            grupo=grupo,
            concepto_retencion=concepto,
            clase_documento=TipoDocumentoConstants.CLASE_FACTURA_VENTA,
        )
        ctx = _ctx(
            clase=ClaseOperacion.FACTURA_VENTA,
            calidad=_calidad(declarante=True, agente_venta=True),
            empresa=_empresa(),
            items=[_item_producto(grupo.id)],
        )
        out = ReglaReteFuenteDeclaranteFV().calcular(ctx)
        assert out.aplico is True
        assert out.valor_retefuente == Decimal("40000.00")


@pytest.mark.django_db
@pytest.mark.unit
class TestGatesNoDeclaranteFV:
    """
    HU 700 — rf.no_declarante.fv.
    """

    def test_aplica_no_declarante_empresa_juridica(self):
        ctx = _ctx(
            clase=ClaseOperacion.FACTURA_VENTA,
            calidad=_calidad(declarante=False, agente_venta=True),
            empresa=_empresa(tipo="juridica"),
        )
        assert ReglaReteFuenteNoDeclaranteFV().aplica(ctx) is True

    def test_no_aplica_empresa_natural(self):
        ctx = _ctx(
            clase=ClaseOperacion.FACTURA_VENTA,
            calidad=_calidad(declarante=False, agente_venta=True),
            empresa=_empresa(tipo="natural"),
        )
        assert ReglaReteFuenteNoDeclaranteFV().aplica(ctx) is False
        assert (
            "natural" in ReglaReteFuenteNoDeclaranteFV().motivo_no_aplica(ctx).lower()
        )


@pytest.mark.django_db
@pytest.mark.unit
class TestGatesReteICA:
    """
    HU 701 — ri.municipal.
    """

    def test_aplica_fc_natural_no_declarante_misma_ciudad(self):
        c = CiudadFactory()
        ctx = _ctx(
            clase=ClaseOperacion.FACTURA_COMPRA,
            calidad=_calidad(
                declarante=False,
                naturaleza=NaturalezaJuridica.NATURAL,
                ciudad_id=c.id,
            ),
            empresa=_empresa(ciudad_id=c.id),
            items=[_item_producto(1)],
        )
        assert ReglaReteICA().aplica(ctx) is True

    def test_no_aplica_declarante(self):
        c = CiudadFactory()
        ctx = _ctx(
            clase=ClaseOperacion.FACTURA_COMPRA,
            calidad=_calidad(declarante=True, ciudad_id=c.id),
            empresa=_empresa(ciudad_id=c.id),
            items=[_item_producto(1)],
        )
        assert ReglaReteICA().aplica(ctx) is False

    def test_no_aplica_juridica(self):
        c = CiudadFactory()
        ctx = _ctx(
            clase=ClaseOperacion.FACTURA_COMPRA,
            calidad=_calidad(
                declarante=False,
                naturaleza=NaturalezaJuridica.JURIDICA,
                ciudad_id=c.id,
            ),
            empresa=_empresa(ciudad_id=c.id),
            items=[_item_producto(1)],
        )
        assert ReglaReteICA().aplica(ctx) is False

    def test_no_aplica_ciudad_distinta(self):
        c1, c2 = CiudadFactory(), CiudadFactory()
        ctx = _ctx(
            clase=ClaseOperacion.FACTURA_COMPRA,
            calidad=_calidad(declarante=False, ciudad_id=c1.id),
            empresa=_empresa(ciudad_id=c2.id),
            items=[_item_producto(1)],
        )
        assert ReglaReteICA().aplica(ctx) is False

    def test_no_aplica_en_fv(self):
        c = CiudadFactory()
        ctx = _ctx(
            clase=ClaseOperacion.FACTURA_VENTA,
            calidad=_calidad(declarante=False, ciudad_id=c.id),
            empresa=_empresa(ciudad_id=c.id),
            items=[_item_producto(1)],
        )
        assert ReglaReteICA().aplica(ctx) is False

    def test_sin_rf_previa_no_calcula(self):
        c = CiudadFactory()
        ctx = _ctx(
            clase=ClaseOperacion.FACTURA_COMPRA,
            calidad=_calidad(declarante=False, ciudad_id=c.id),
            empresa=_empresa(ciudad_id=c.id),
            items=[_item_producto(1)],
            meta={"tot_rf_acumulado": "0"},
        )
        out = ReglaReteICA().calcular(ctx)
        assert out.aplico is False

    def test_formula_por_mil(self):
        c = CiudadFactory()
        ctx = _ctx(
            clase=ClaseOperacion.FACTURA_COMPRA,
            calidad=_calidad(declarante=False, ciudad_id=c.id),
            empresa=_empresa(ciudad_id=c.id),
            items=[_item_producto(1)],
            base=Decimal("1000000"),
            meta={"tot_rf_acumulado": "25000"},
        )
        out = ReglaReteICA().calcular(ctx)
        assert out.aplico is True
        # default 10 por mil → 1000000 * 10 / 1000 = 10000
        assert out.valor_reteica == Decimal("10000.00")
