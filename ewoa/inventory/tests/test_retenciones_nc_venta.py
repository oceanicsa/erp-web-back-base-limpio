"""
Retenciones en Nota Crédito venta: mismas reglas FV, sin monto mínimo.
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from unittest.mock import patch
from uuid import uuid4

import pytest

from ewoa.common.models.tercero import SiNo
from ewoa.common.tests.factories import TerceroFactory
from ewoa.contabilidad.tests.factories import (
    ConceptoRetencionFactory,
    TipoInventarioRetencionCuentaContableFactory,
    asegurar_uvt,
)
from ewoa.inventory.constants.tipo_documento_constants import TipoDocumentoConstants
from ewoa.inventory.models.log_retencion_aplicada import LogRetencionAplicada
from ewoa.inventory.services.retenciones.contratos import EmpresaConfigRetencion
from ewoa.inventory.services.retenciones.orquestador import (
    RetencionesAutomaticasService,
)
from ewoa.inventory.services.retenciones.registro_reglas import limpiar_registro
from ewoa.inventory.services.retenciones.reglas import (
    ReglaReteFuenteDeclaranteFV,
    cargar_reglas_default,
)
from ewoa.inventory.services.retenciones.resolver_contexto import (
    ResolverContextoRetencion,
    documento_aplica_orquestador,
    factura_origen_tiene_retenciones,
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


def _empresa_juridica():
    return EmpresaConfigRetencion(
        tipo_persona="juridica",
        es_regimen_simple=False,
        es_exenta_retencion=False,
        es_agente_retenedor=True,
    )


def _setup_param_fv(*, valor_base_uvt: Decimal, pct: Decimal = Decimal("2.5")):
    grupo = GrupoFactory()
    concepto = ConceptoRetencionFactory(
        anio=2026,
        valor_base_uvt=valor_base_uvt,
        pct_declarante=pct,
        pct_no_declarante=pct,
    )
    TipoInventarioRetencionCuentaContableFactory(
        grupo=grupo,
        concepto_retencion=concepto,
        clase_documento=TipoDocumentoConstants.CLASE_FACTURA_VENTA,
    )
    return grupo, concepto


def _doc_fv_origen(*, tot_rf: Decimal, tot_ri: Decimal = Decimal("0")):
    tipo = TipoDocumentoFactory(
        clase_documento=TipoDocumentoConstants.CLASE_FACTURA_VENTA,
        codigo=f"FV{uuid4().hex[:10].upper()}",
    )
    tercero = TerceroFactory(
        es_declarante=True,
        agente_retenedor_en_venta=SiNo.SI,
    )
    return DocumentoFactory(
        tipo_de_documento=tipo,
        tercero=tercero,
        fecha=date(2026, 3, 15),
        tot_gran_total=Decimal("2000000"),
        tot_valor_iva=Decimal("0"),
        tot_valor_retefuente=tot_rf,
        tot_valor_reteica=tot_ri,
    )


def _doc_nc(*, origen, grupo, base: Decimal = Decimal("100000")):
    tipo_nc = TipoDocumentoFactory(
        clase_documento=TipoDocumentoConstants.CLASE_NC_FACTURA_VENTA,
        codigo=f"NC{uuid4().hex[:10].upper()}",
    )
    doc = DocumentoFactory(
        tipo_de_documento=tipo_nc,
        tercero=origen.tercero,
        factura_origen=origen,
        fecha=date(2026, 3, 20),
        tot_gran_total=base,
        tot_valor_iva=Decimal("0"),
        tot_valor_retefuente=Decimal("0"),
        tot_valor_reteica=Decimal("0"),
    )
    producto = ProductoFactory(grupo=grupo)
    DocumentoItemFactory(
        documento=doc,
        producto=producto,
        tot_gran_total=base,
        tot_valor_iva=Decimal("0"),
        tot_base=base,
    )
    return doc


@pytest.mark.django_db
@pytest.mark.unit
class TestGatesNcVentaRetenciones:
    def test_factura_origen_sin_rete_no_aplica(self):
        origen = _doc_fv_origen(tot_rf=Decimal("0"), tot_ri=Decimal("0"))
        assert factura_origen_tiene_retenciones(origen) is False
        tipo_nc = TipoDocumentoFactory(
            clase_documento=TipoDocumentoConstants.CLASE_NC_FACTURA_VENTA,
            codigo=f"NC{uuid4().hex[:10].upper()}",
        )
        nc = DocumentoFactory(
            tipo_de_documento=tipo_nc,
            tercero=origen.tercero,
            factura_origen=origen,
        )
        assert documento_aplica_orquestador(nc) is False
        assert RetencionesAutomaticasService.ejecutar_si_aplica(nc) is None

    def test_factura_origen_con_rf_aplica(self):
        origen = _doc_fv_origen(tot_rf=Decimal("50000"))
        tipo_nc = TipoDocumentoFactory(
            clase_documento=TipoDocumentoConstants.CLASE_NC_FACTURA_VENTA,
            codigo=f"NC{uuid4().hex[:10].upper()}",
        )
        nc = DocumentoFactory(
            tipo_de_documento=tipo_nc,
            tercero=origen.tercero,
            factura_origen=origen,
        )
        assert factura_origen_tiene_retenciones(nc) is True
        assert documento_aplica_orquestador(nc) is True

    def test_contexto_nc_mapea_a_fv_y_omite_minimo(self):
        origen = _doc_fv_origen(tot_rf=Decimal("1000"))
        grupo, _ = _setup_param_fv(valor_base_uvt=Decimal("0"))
        nc = _doc_nc(origen=origen, grupo=grupo)
        with patch(
            "ewoa.inventory.services.retenciones.resolver_contexto."
            "ResolverContextoRetencion._empresa_config",
            return_value=_empresa_juridica(),
        ):
            ctx = ResolverContextoRetencion.resolver(nc)
        assert ctx.clase_documento == TipoDocumentoConstants.CLASE_NC_FACTURA_VENTA
        assert ctx.meta["omitir_monto_minimo"] is True
        assert ctx.meta["factura_origen_id"] == origen.id
        # Reglas FV aplican porque clase_operacion = FV
        assert ReglaReteFuenteDeclaranteFV().aplica(ctx) is True


@pytest.mark.django_db
@pytest.mark.unit
class TestCalculoNcVentaSinMontoMinimo:
    def test_nc_calcula_aunque_base_bajo_minimo_uvt(self, uvt_2026):
        """
        FV omitiría por UVT; NC ignora mínimo y persiste RF.
        """
        # 27 UVT * 52374 ≈ 1_414_098 — base 100_000 queda bajo el mínimo
        grupo, _ = _setup_param_fv(valor_base_uvt=Decimal("27"), pct=Decimal("2.5"))
        origen = _doc_fv_origen(tot_rf=Decimal("35000"))
        nc = _doc_nc(origen=origen, grupo=grupo, base=Decimal("100000"))

        cargar_reglas_default()
        with patch(
            "ewoa.inventory.services.retenciones.resolver_contexto."
            "ResolverContextoRetencion._empresa_config",
            return_value=_empresa_juridica(),
        ):
            out = RetencionesAutomaticasService.ejecutar_si_aplica(nc)

        assert out is not None
        # 100_000 * 2.5% = 2_500
        assert out.tot_valor_retefuente == Decimal("2500.00")
        nc.refresh_from_db()
        assert nc.tot_valor_retefuente == Decimal("2500.00")
        assert LogRetencionAplicada.objects.filter(
            documento=nc, regla_ejecutada="rf.declarante.fv", aplico=True
        ).exists()

    def test_fv_con_misma_base_no_aplica_por_minimo(self, uvt_2026):
        """
        Regresión: FV sí respeta monto mínimo UVT.
        """
        grupo, _ = _setup_param_fv(valor_base_uvt=Decimal("27"), pct=Decimal("2.5"))
        tipo = TipoDocumentoFactory(
            clase_documento=TipoDocumentoConstants.CLASE_FACTURA_VENTA,
            codigo=f"FV{uuid4().hex[:10].upper()}",
        )
        tercero = TerceroFactory(
            es_declarante=True,
            agente_retenedor_en_venta=SiNo.SI,
        )
        doc = DocumentoFactory(
            tipo_de_documento=tipo,
            tercero=tercero,
            fecha=date(2026, 3, 15),
            tot_gran_total=Decimal("100000"),
            tot_valor_iva=Decimal("0"),
            tot_valor_retefuente=Decimal("0"),
        )
        producto = ProductoFactory(grupo=grupo)
        DocumentoItemFactory(
            documento=doc,
            producto=producto,
            tot_gran_total=Decimal("100000"),
            tot_valor_iva=Decimal("0"),
            tot_base=Decimal("100000"),
        )
        cargar_reglas_default()
        with patch(
            "ewoa.inventory.services.retenciones.resolver_contexto."
            "ResolverContextoRetencion._empresa_config",
            return_value=_empresa_juridica(),
        ):
            out = RetencionesAutomaticasService.ejecutar(doc)

        assert out is not None
        assert out.reglas_aplicadas == 0
        doc.refresh_from_db()
        assert doc.tot_valor_retefuente == Decimal("0")

    def test_nc_sin_origen_rete_no_persiste(self, uvt_2026):
        grupo, _ = _setup_param_fv(valor_base_uvt=Decimal("0"))
        origen = _doc_fv_origen(tot_rf=Decimal("0"))
        nc = _doc_nc(origen=origen, grupo=grupo)
        cargar_reglas_default()
        assert RetencionesAutomaticasService.ejecutar_si_aplica(nc) is None
        nc.refresh_from_db()
        assert nc.tot_valor_retefuente == Decimal("0")
