# -*- coding: utf-8 -*-
"""Casos reales FV: ReteFuente se genera (o no) según agente retenedor y grupo."""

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
)
from ewoa.inventory.constants.tipo_documento_constants import TipoDocumentoConstants
from ewoa.inventory.models.log_retencion_aplicada import LogRetencionAplicada
from ewoa.inventory.services.retenciones.contratos import EmpresaConfigRetencion
from ewoa.inventory.services.retenciones.orquestador import (
    RetencionesAutomaticasService,
)
from ewoa.inventory.services.retenciones.registro_reglas import limpiar_registro
from ewoa.inventory.services.retenciones.reglas import cargar_reglas_default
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


@pytest.fixture(autouse=True)
def _uvt_2026(monkeypatch):
    monkeypatch.setattr(
        "ewoa.contabilidad.models.concepto_retencion.ConceptoRetencion.valor_uvt_anio",
        lambda self, uvt_por_anio=None: Decimal("52374"),
    )


def _empresa_juridica():
    return EmpresaConfigRetencion(
        tipo_persona="juridica",
        es_regimen_simple=False,
        es_exenta_retencion=False,
        es_agente_retenedor=True,
    )


def _documento_fv(*, agente_venta: bool, grupo):
    tipo = TipoDocumentoFactory(
        clase_documento=TipoDocumentoConstants.CLASE_FACTURA_VENTA,
        codigo=f"FV{uuid4().hex[:10].upper()}",
    )
    tercero = TerceroFactory(
        identificacion=f"T{uuid4().hex[:12]}",
        es_declarante=True,
        agente_retenedor_en_venta=SiNo.SI if agente_venta else SiNo.NO,
    )
    doc = DocumentoFactory(
        tipo_de_documento=tipo,
        tercero=tercero,
        fecha=date(2026, 3, 15),
        tot_gran_total=Decimal("1190000"),
        tot_valor_iva=Decimal("190000"),
        tot_valor_retefuente=Decimal("0"),
        tot_valor_reteica=Decimal("0"),
    )
    producto = ProductoFactory(grupo=grupo)
    DocumentoItemFactory(
        documento=doc,
        producto=producto,
        tot_base=Decimal("1000000"),
        tot_gran_total=Decimal("1190000"),
        tot_valor_iva=Decimal("190000"),
        tot_valor_inc=Decimal("0"),
    )
    return doc


@pytest.mark.django_db
@pytest.mark.unit
class TestOrquestadorFacturaVentaCasos:
    def test_fv_declarante_agente_con_param_clase_venta_genera_rf(self):
        cargar_reglas_default()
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
            clase_documento=TipoDocumentoConstants.CLASE_FACTURA_VENTA,
        )
        doc = _documento_fv(agente_venta=True, grupo=grupo)

        with patch(
            "ewoa.inventory.services.retenciones.resolver_contexto."
            "ResolverContextoRetencion._empresa_config",
            return_value=_empresa_juridica(),
        ):
            out = RetencionesAutomaticasService.ejecutar(doc)

        assert out is not None
        doc.refresh_from_db()
        log_rf = LogRetencionAplicada.objects.get(
            documento=doc, regla_ejecutada="rf.declarante.fv"
        )
        assert log_rf.aplico is True, log_rf.motivo
        assert doc.tot_valor_retefuente == Decimal("25000.00"), log_rf.motivo
        assert log_rf.valor_retefuente == Decimal("25000.00")
        from ewoa.inventory.services.retenciones.documento_impuesto_service import (
            listar_serializado,
        )

        filas_rf = [
            f for f in listar_serializado(doc.id) if f["tipo"] == "retefuente"
        ]
        assert len(filas_rf) == 1

    def test_fv_sin_agente_retenedor_genera_rf_si_param_y_base(self):
        cargar_reglas_default()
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
            clase_documento=TipoDocumentoConstants.CLASE_FACTURA_VENTA,
        )
        doc = _documento_fv(agente_venta=False, grupo=grupo)

        with patch(
            "ewoa.inventory.services.retenciones.resolver_contexto."
            "ResolverContextoRetencion._empresa_config",
            return_value=_empresa_juridica(),
        ):
            out = RetencionesAutomaticasService.ejecutar(doc)

        assert out is not None
        doc.refresh_from_db()
        assert doc.tot_valor_retefuente == Decimal("25000.00")
        log_rf = LogRetencionAplicada.objects.get(
            documento=doc, regla_ejecutada="rf.declarante.fv"
        )
        assert log_rf.aplico is True, log_rf.motivo
