# -*- coding: utf-8 -*-
"""
Cálculo real RF/ICA según mapa (HUs 697–701).
"""

from datetime import date
from decimal import Decimal
from unittest.mock import patch
from uuid import uuid4

import pytest

from ewoa.common.models.tercero import NaturalezaJuridica
from ewoa.common.tests.factories import CiudadFactory, TerceroFactory
from ewoa.contabilidad.tests.factories import (
    ConceptoRetencionFactory,
    GastoRetencionCuentaContableFactory,
    TipoInventarioRetencionCuentaContableFactory,
    asegurar_uvt,
)
from ewoa.inventory.constants.tipo_documento_constants import TipoDocumentoConstants
from ewoa.inventory.models.log_retencion_aplicada import LogRetencionAplicada
from ewoa.inventory.services.retenciones.contratos import (
    CalidadTercero,
    CalidadTerceroDetalle,
    ClaseOperacion,
    ContextoRetencion,
    EmpresaConfigRetencion,
    ItemContextoRetencion,
    TipoItemRetencion,
)
from ewoa.inventory.services.retenciones.orquestador import (
    RetencionesAutomaticasService,
)
from ewoa.inventory.services.retenciones.registro_reglas import limpiar_registro
from ewoa.inventory.services.retenciones.reglas import (
    ReglaReteFuenteDeclaranteFC,
    ReglaReteFuenteNoDeclaranteFC,
    ReglaReteICA,
    cargar_reglas_default,
)
from ewoa.inventory.tests.factories import (
    DocumentoFactory,
    DocumentoItemFactory,
    GrupoFactory,
    ProductoFactory,
    TipoDocumentoFactory,
)


@pytest.fixture(autouse=True)
def _reset_reglas():
    limpiar_registro()
    yield
    limpiar_registro()


@pytest.fixture
def uvt_2026():
    return asegurar_uvt(2026, Decimal("52374"))


def _empresa_juridica(*, ciudad_id=None):
    return EmpresaConfigRetencion(
        tipo_persona="juridica",
        es_regimen_simple=False,
        ciudad_id=ciudad_id,
    )


def _ctx_fc(
    *,
    declarante: bool,
    items,
    ciudad_tercero=None,
    ciudad_empresa=None,
    naturaleza=NaturalezaJuridica.NATURAL,
    base_doc=None,
):
    calidad = CalidadTerceroDetalle(
        es_declarante=declarante,
        naturaleza_juridica=naturaleza,
        autorretenedor_en_compra=False,
        agente_retenedor_en_venta=False,
        regimen_simple_o47=False,
        calidad=(
            CalidadTercero.DECLARANTE if declarante else CalidadTercero.NO_DECLARANTE
        ),
        ciudad_id=ciudad_tercero,
    )
    base = base_doc
    if base is None:
        base = sum((i.base_sin_iva for i in items), Decimal("0"))
    return ContextoRetencion(
        documento_id=1,
        fecha_documento=date(2026, 3, 15),
        anio_documento=2026,
        clase_documento=TipoDocumentoConstants.CLASE_FACTURA_COMPRA,
        clase_operacion=ClaseOperacion.FACTURA_COMPRA,
        tercero_id=1,
        calidad_tercero=calidad,
        tipo_operacion=None,
        items=list(items),
        empresa_config=_empresa_juridica(ciudad_id=ciudad_empresa),
        base_documento_sin_iva=base,
        meta={},
    )


@pytest.mark.django_db
@pytest.mark.unit
class TestCalculoReteFuenteMapa:
    def test_rf_declarante_fc_producto_por_grupo(self, uvt_2026):
        grupo = GrupoFactory()
        concepto = ConceptoRetencionFactory(
            anio=2026,
            valor_base_uvt=Decimal("0"),
            pct_declarante=Decimal("2.5000"),
            pct_no_declarante=Decimal("3.5000"),
        )
        TipoInventarioRetencionCuentaContableFactory(
            grupo=grupo,
            concepto_retencion=concepto,
            clase_documento=TipoDocumentoConstants.CLASE_FACTURA_COMPRA,
        )
        items = [
            ItemContextoRetencion(
                origen="producto",
                tipo_item=TipoItemRetencion.PRODUCTO,
                referencia_id=1,
                base_sin_iva=Decimal("1000000"),
                grupo_id=grupo.id,
            )
        ]
        ctx = _ctx_fc(declarante=True, items=items)
        regla = ReglaReteFuenteDeclaranteFC()
        assert regla.aplica(ctx) is True
        out = regla.calcular(ctx)
        assert out.aplico is True
        # 1_000_000 * 2.5% = 25_000
        assert out.valor_retefuente == Decimal("25000.00")

    def test_rf_no_declarante_fc_gasto_individual(self, uvt_2026):
        param = GastoRetencionCuentaContableFactory(
            concepto_retencion=ConceptoRetencionFactory(
                anio=2026,
                valor_base_uvt=Decimal("0"),
                pct_declarante=Decimal("10"),
                pct_no_declarante=Decimal("11"),
            )
        )
        items = [
            ItemContextoRetencion(
                origen="gasto",
                tipo_item=TipoItemRetencion.GASTO,
                referencia_id=1,
                base_sin_iva=Decimal("500000"),
                gasto_id=param.gasto_id,
            )
        ]
        ctx = _ctx_fc(declarante=False, items=items)
        regla = ReglaReteFuenteNoDeclaranteFC()
        out = regla.calcular(ctx)
        assert out.aplico is True
        # 500_000 * 11% = 55_000
        assert out.valor_retefuente == Decimal("55000.00")

    def test_rf_no_supera_base_minima(self, uvt_2026):
        grupo = GrupoFactory()
        # 27 UVT * 52374 ≈ 1_414_098
        concepto = ConceptoRetencionFactory(
            anio=2026,
            valor_base_uvt=Decimal("27"),
            pct_declarante=Decimal("2.5"),
            pct_no_declarante=Decimal("2.5"),
        )
        TipoInventarioRetencionCuentaContableFactory(
            grupo=grupo,
            concepto_retencion=concepto,
            clase_documento=TipoDocumentoConstants.CLASE_FACTURA_COMPRA,
        )
        items = [
            ItemContextoRetencion(
                origen="producto",
                tipo_item=TipoItemRetencion.PRODUCTO,
                base_sin_iva=Decimal("100000"),  # bajo mínimo
                grupo_id=grupo.id,
            )
        ]
        ctx = _ctx_fc(declarante=True, items=items)
        out = ReglaReteFuenteDeclaranteFC().calcular(ctx)
        assert out.aplico is False
        assert out.valor_retefuente == Decimal("0")
        assert (
            "mínima" in out.motivo.lower()
            or "minima" in out.motivo.lower()
            or "<" in out.motivo
        )

    def test_orquestador_integra_producto_y_escribe_cabecera(self, uvt_2026):
        grupo = GrupoFactory()
        concepto = ConceptoRetencionFactory(
            anio=2026,
            valor_base_uvt=Decimal("0"),
            pct_declarante=Decimal("2.5"),
            pct_no_declarante=Decimal("2.5"),
        )
        TipoInventarioRetencionCuentaContableFactory(
            grupo=grupo,
            concepto_retencion=concepto,
            clase_documento=TipoDocumentoConstants.CLASE_FACTURA_COMPRA,
        )
        tipo = TipoDocumentoFactory(
            clase_documento=TipoDocumentoConstants.CLASE_FACTURA_COMPRA,
            codigo=f"FC{uuid4().hex[:10].upper()}",
        )
        tercero = TerceroFactory(es_declarante=True)
        doc = DocumentoFactory(
            tipo_de_documento=tipo,
            tercero=tercero,
            fecha=date(2026, 3, 15),
            tot_gran_total=Decimal("1190000"),
            tot_valor_iva=Decimal("190000"),
        )
        producto = ProductoFactory(grupo=grupo)
        DocumentoItemFactory(
            documento=doc,
            producto=producto,
            tot_base=Decimal("1000000"),
            tot_gran_total=Decimal("1190000"),
            tot_valor_iva=Decimal("190000"),
            tot_valor_inc=Decimal("0"),
            icui_valor=Decimal("0"),
            impuesto_icl_valor=Decimal("0"),
        )
        cargar_reglas_default()
        with patch(
            "ewoa.inventory.services.retenciones.resolver_contexto."
            "ResolverContextoRetencion._empresa_config",
            return_value=_empresa_juridica(),
        ):
            out = RetencionesAutomaticasService.ejecutar(doc)

        assert out is not None
        assert out.tot_valor_retefuente == Decimal("25000.00")
        doc.refresh_from_db()
        assert doc.tot_valor_retefuente == Decimal("25000.00")
        assert LogRetencionAplicada.objects.filter(
            documento=doc, regla_ejecutada="rf.declarante.fc", aplico=True
        ).exists()


@pytest.mark.django_db
@pytest.mark.unit
class TestCalculoReteIcaMapa:
    def test_ica_requiere_rf_previa_misma_ciudad_natural_no_decl(self, uvt_2026):
        ciudad = CiudadFactory()
        items = [
            ItemContextoRetencion(
                origen="producto",
                tipo_item=TipoItemRetencion.PRODUCTO,
                base_sin_iva=Decimal("1000000"),
                grupo_id=1,
            )
        ]
        ctx = _ctx_fc(
            declarante=False,
            items=items,
            ciudad_tercero=ciudad.id,
            ciudad_empresa=ciudad.id,
            naturaleza=NaturalezaJuridica.NATURAL,
            base_doc=Decimal("1000000"),
        )
        regla = ReglaReteICA()
        assert regla.aplica(ctx) is True

        ctx.meta["tot_rf_acumulado"] = Decimal("0")
        out_sin_rf = regla.calcular(ctx)
        assert out_sin_rf.aplico is False
        assert (
            "retefuente" in out_sin_rf.motivo.lower()
            or "rf" in out_sin_rf.motivo.lower()
        )

        ctx.meta["tot_rf_acumulado"] = Decimal("25000")
        out = regla.calcular(ctx)
        assert out.aplico is True
        # default 1% → 10_000
        assert out.valor_reteica == Decimal("10000.00")

    def test_ica_usa_base_rf_aplicada_no_total_documento(self, uvt_2026):
        """
        Si solo un gasto/grupo retuvo RF, ICA usa esa base (no el total doc).
        """
        ciudad = CiudadFactory()
        items = [
            ItemContextoRetencion(
                origen="gasto",
                tipo_item=TipoItemRetencion.GASTO,
                base_sin_iva=Decimal("600000"),
                gasto_id=1,
            ),
            ItemContextoRetencion(
                origen="gasto",
                tipo_item=TipoItemRetencion.GASTO,
                base_sin_iva=Decimal("600000"),
                gasto_id=2,
            ),
        ]
        ctx = _ctx_fc(
            declarante=False,
            items=items,
            ciudad_tercero=ciudad.id,
            ciudad_empresa=ciudad.id,
            naturaleza=NaturalezaJuridica.NATURAL,
            base_doc=Decimal("1200000"),
        )
        ctx.meta["tot_rf_acumulado"] = Decimal("21000")
        ctx.meta["base_rf_aplicada"] = Decimal("600000")
        out = ReglaReteICA().calcular(ctx)
        assert out.aplico is True
        # 600_000 * 10 / 1000 = 6_000 (no 12_000 del total doc)
        assert out.valor_reteica == Decimal("6000.00")
        assert out.detalle["base"] == "600000"

    def test_ica_no_aplica_declarante(self):
        ciudad = CiudadFactory()
        ctx = _ctx_fc(
            declarante=True,
            items=[
                ItemContextoRetencion(
                    origen="producto",
                    tipo_item=TipoItemRetencion.PRODUCTO,
                    base_sin_iva=Decimal("1000000"),
                )
            ],
            ciudad_tercero=ciudad.id,
            ciudad_empresa=ciudad.id,
        )
        assert ReglaReteICA().aplica(ctx) is False

    def test_ica_no_aplica_ciudad_distinta(self):
        c1 = CiudadFactory()
        c2 = CiudadFactory()
        ctx = _ctx_fc(
            declarante=False,
            items=[
                ItemContextoRetencion(
                    origen="producto",
                    tipo_item=TipoItemRetencion.PRODUCTO,
                    base_sin_iva=Decimal("1000000"),
                )
            ],
            ciudad_tercero=c1.id,
            ciudad_empresa=c2.id,
            naturaleza=NaturalezaJuridica.NATURAL,
        )
        assert ReglaReteICA().aplica(ctx) is False
        assert "ciudad" in ReglaReteICA().motivo_no_aplica(ctx).lower()


@pytest.mark.django_db
@pytest.mark.unit
class TestBaseYAgregacionReteFuente:
    def test_agrega_base_por_grupo_antes_de_uvt(self, uvt_2026):
        """
        Ítems bajo UVT individual sí retienen si el grupo supera el mínimo.
        """
        grupo = GrupoFactory()
        # 1 UVT = 52374 — cada línea de 50k quedaría bajo el mínimo
        concepto = ConceptoRetencionFactory(
            anio=2026,
            valor_base_uvt=Decimal("1"),
            pct_declarante=Decimal("2.5"),
            pct_no_declarante=Decimal("2.5"),
        )
        TipoInventarioRetencionCuentaContableFactory(
            grupo=grupo,
            concepto_retencion=concepto,
            clase_documento=TipoDocumentoConstants.CLASE_FACTURA_COMPRA,
        )
        items = [
            ItemContextoRetencion(
                origen="producto",
                tipo_item=TipoItemRetencion.PRODUCTO,
                referencia_id=1,
                base_sin_iva=Decimal("100000"),
                grupo_id=grupo.id,
            ),
            ItemContextoRetencion(
                origen="producto",
                tipo_item=TipoItemRetencion.PRODUCTO,
                referencia_id=2,
                base_sin_iva=Decimal("100000"),
                grupo_id=grupo.id,
            ),
            ItemContextoRetencion(
                origen="producto",
                tipo_item=TipoItemRetencion.PRODUCTO,
                referencia_id=3,
                base_sin_iva=Decimal("50000"),
                grupo_id=grupo.id,
            ),
        ]
        ctx = _ctx_fc(declarante=True, items=items)
        out = ReglaReteFuenteDeclaranteFC().calcular(ctx)
        assert out.aplico is True
        # 250_000 * 2.5% = 6_250
        assert out.valor_retefuente == Decimal("6250.00")

    def test_base_rf_excluye_impoconsumo_usa_tot_base(self, uvt_2026):
        grupo = GrupoFactory()
        concepto = ConceptoRetencionFactory(
            anio=2026,
            valor_base_uvt=Decimal("0"),
            pct_declarante=Decimal("2.5"),
            pct_no_declarante=Decimal("2.5"),
        )
        TipoInventarioRetencionCuentaContableFactory(
            grupo=grupo,
            concepto_retencion=concepto,
            clase_documento=TipoDocumentoConstants.CLASE_FACTURA_VENTA,
        )
        tipo = TipoDocumentoFactory(
            clase_documento=TipoDocumentoConstants.CLASE_FACTURA_VENTA,
            codigo=f"FV{uuid4().hex[:10].upper()}",
        )
        from ewoa.common.models.tercero import SiNo

        tercero = TerceroFactory(
            es_declarante=True,
            agente_retenedor_en_venta=SiNo.SI,
        )
        doc = DocumentoFactory(
            tipo_de_documento=tipo,
            tercero=tercero,
            fecha=date(2026, 3, 15),
            tot_gran_total=Decimal("635000"),
            tot_valor_iva=Decimal("95000"),
            tot_valor_inc=Decimal("40000"),
        )
        producto = ProductoFactory(grupo=grupo)
        DocumentoItemFactory(
            documento=doc,
            producto=producto,
            tot_base=Decimal("500000"),
            tot_gran_total=Decimal("635000"),
            tot_valor_iva=Decimal("95000"),
            tot_valor_inc=Decimal("40000"),
        )
        from ewoa.inventory.services.retenciones.calculador_retefuente import (
            calcular_retefuente_items,
        )
        from ewoa.inventory.services.retenciones.resolver_contexto import (
            ResolverContextoRetencion,
        )

        with patch(
            "ewoa.inventory.services.retenciones.resolver_contexto."
            "ResolverContextoRetencion._empresa_config",
            return_value=_empresa_juridica(),
        ):
            ctx = ResolverContextoRetencion.resolver(doc)
        assert ctx.items[0].base_sin_iva == Decimal("500000")
        calc = calcular_retefuente_items(ctx)
        # 500_000 * 2.5% = 12_500 (sin incluir INC)
        assert calc.total == Decimal("12500.00")
