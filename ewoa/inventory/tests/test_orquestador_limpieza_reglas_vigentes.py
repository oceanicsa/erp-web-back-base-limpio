# -*- coding: utf-8 -*-
"""Regresión: RF stale se limpia si al pagar/cerrar ya no aplican reglas."""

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


def _empresa(*, agente: bool):
    return EmpresaConfigRetencion(
        tipo_persona="juridica",
        es_regimen_simple=False,
        es_exenta_retencion=False,
        es_agente_retenedor=agente,
    )


def _doc_fc_con_item(*, retefuente: Decimal):
    tipo = TipoDocumentoFactory(
        clase_documento=TipoDocumentoConstants.CLASE_FACTURA_COMPRA,
        codigo=f"FC{uuid4().hex[:10].upper()}",
    )
    tercero = TerceroFactory(
        identificacion=f"T{uuid4().hex[:12]}",
        es_declarante=True,
    )
    doc = DocumentoFactory(
        tipo_de_documento=tipo,
        tercero=tercero,
        fecha=date(2026, 3, 15),
        tot_gran_total=Decimal("1190000"),
        tot_valor_iva=Decimal("190000"),
        tot_valor_retefuente=retefuente,
        tot_valor_reteica=Decimal("0"),
        retencion_manual=False,
    )
    grupo = GrupoFactory()
    producto = ProductoFactory(grupo=grupo)
    DocumentoItemFactory(
        documento=doc,
        producto=producto,
        tot_base=Decimal("1000000"),
        tot_gran_total=Decimal("1190000"),
        tot_valor_iva=Decimal("190000"),
        tot_valor_inc=Decimal("0"),
    )
    return doc, grupo


@pytest.mark.django_db
@pytest.mark.unit
class TestOrquestadorLimpiezaReglasVigentes:
    def test_sin_agente_retenedor_limpia_rf_previa_al_recalcular(self):
        cargar_reglas_default()
        doc, grupo = _doc_fc_con_item(retefuente=Decimal("25000"))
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

        patch_path = (
            "ewoa.inventory.services.retenciones.resolver_contexto."
            "ResolverContextoRetencion._empresa_config"
        )
        with patch(patch_path, return_value=_empresa(agente=False)):
            out = RetencionesAutomaticasService.ejecutar(doc)

        assert out is not None
        doc.refresh_from_db()
        assert doc.tot_valor_retefuente == Decimal("0.000000")
        assert LogRetencionAplicada.objects.filter(
            documento=doc,
            regla_ejecutada__in=(
                "orquestador.limpieza_sin_aplicacion",
                "orquestador.cero_tras_evaluacion",
            ),
        ).exists()

    def test_autorretenedor_limpia_rf_stale_con_reglas_default(self):
        """Regresión doc 4737: ICA en 0 no debe dejar RF stale si RF no aplicó."""
        cargar_reglas_default()
        doc, grupo = _doc_fc_con_item(retefuente=Decimal("3000000"))
        doc.tercero.autorretenedor_en_compra = SiNo.SI
        doc.tercero.save(update_fields=["autorretenedor_en_compra"])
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
        patch_path = (
            "ewoa.inventory.services.retenciones.resolver_contexto."
            "ResolverContextoRetencion._empresa_config"
        )
        with patch(patch_path, return_value=_empresa(agente=True)):
            RetencionesAutomaticasService.ejecutar(doc)
        doc.refresh_from_db()
        assert doc.tot_valor_retefuente == Decimal("0.000000")

    def test_retencion_manual_no_limpia_al_cambiar_reglas(self):
        cargar_reglas_default()
        doc, _grupo = _doc_fc_con_item(retefuente=Decimal("25000"))
        doc.retencion_manual = True
        doc.save(update_fields=["retencion_manual"])

        patch_path = (
            "ewoa.inventory.services.retenciones.resolver_contexto."
            "ResolverContextoRetencion._empresa_config"
        )
        with patch(patch_path, return_value=_empresa(agente=False)):
            out = RetencionesAutomaticasService.ejecutar(doc)

        assert out is not None
        assert out.reglas_evaluadas == 0
        doc.refresh_from_db()
        assert doc.tot_valor_retefuente == Decimal("25000")
