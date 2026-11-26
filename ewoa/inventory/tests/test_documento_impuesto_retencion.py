"""Tests — detalle ``inm_documento_impuesto`` y constantes del paquete."""

from datetime import date
from decimal import Decimal
from uuid import uuid4

import pytest

from ewoa.inventory.constants.tipo_documento_constants import TipoDocumentoConstants
from ewoa.inventory.models.documento_impuesto import TipoDocumentoImpuestoChoices
from ewoa.inventory.services.retenciones.constants import (
    DOCINV_RET_005,
    FAMILIA_RETEFUENTE,
    FAMILIA_RETEICA,
    PREFIJO_REGLA_RETEFUENTE,
    PREFIJO_REGLA_RETEICA,
)
from ewoa.inventory.services.retenciones.documento_impuesto_service import (
    listar_serializado,
    reemplazar_impuestos_documento,
    sincronizar_desde_totales_cabecera,
    totales_desde_detalle,
)
from ewoa.inventory.services.retenciones.orquestador import _familia_regla
from ewoa.inventory.tests.factories import DocumentoFactory, TipoDocumentoFactory


def _doc_fv(**kwargs):
    tipo = TipoDocumentoFactory(
        clase_documento=TipoDocumentoConstants.CLASE_FACTURA_VENTA,
        codigo=f"T{uuid4().hex[:10].upper()}",
    )
    defaults = dict(
        tipo_de_documento=tipo,
        fecha=date(2026, 3, 15),
        tot_gran_total=Decimal("1000000"),
        tot_valor_iva=Decimal("190000"),
        tot_valor_retefuente=Decimal("0"),
        tot_valor_reteica=Decimal("0"),
    )
    defaults.update(kwargs)
    return DocumentoFactory(**defaults)


@pytest.mark.django_db
@pytest.mark.unit
class TestDocumentoImpuestoService:
    def test_reemplazar_y_totales_suman_por_tipo(self):
        doc = _doc_fv()
        reemplazar_impuestos_documento(
            doc,
            [
                {
                    "tipo": TipoDocumentoImpuestoChoices.RETEFUENTE,
                    "base": "1000000",
                    "porcentaje": "3.5",
                    "valor": "35000",
                    "origen": "manual",
                },
                {
                    "tipo": TipoDocumentoImpuestoChoices.RETEFUENTE,
                    "base": "500000",
                    "porcentaje": "2",
                    "valor": "10000",
                    "origen": "manual",
                },
                {
                    "tipo": TipoDocumentoImpuestoChoices.RETEICA,
                    "base": "1500000",
                    "porcentaje": "0.414",
                    "valor": "6210",
                    "origen": "manual",
                },
            ],
        )
        rf, ri = totales_desde_detalle(doc.id)
        assert rf == Decimal("45000.000000")
        assert ri == Decimal("6210.000000")
        filas = listar_serializado(doc.id)
        assert len(filas) == 2
        assert {f["tipo"] for f in filas} == {"retefuente", "reteica"}

    def test_reemplazar_fusiona_duplicado_mismo_grupo_misma_base(self):
        from ewoa.inventory.tests.factories import GrupoFactory

        doc = _doc_fv()
        grupo = GrupoFactory()
        reemplazar_impuestos_documento(
            doc,
            [
                {
                    "tipo": TipoDocumentoImpuestoChoices.RETEFUENTE,
                    "grupo": grupo.id,
                    "base": "952380.95",
                    "porcentaje": "4",
                    "valor": "38095.24",
                    "origen": "manual",
                },
                {
                    "tipo": TipoDocumentoImpuestoChoices.RETEFUENTE,
                    "grupo": grupo.id,
                    "base": "952380.95",
                    "porcentaje": "4",
                    "valor": "38095.24",
                    "origen": "manual",
                },
            ],
        )
        filas = listar_serializado(doc.id)
        assert len(filas) == 1
        assert filas[0]["valor"] == "38095.240000"
        rf, ri = totales_desde_detalle(doc.id)
        assert rf == Decimal("38095.240000")
        assert ri == Decimal("0.000000")

    def test_sincronizar_desde_cabecera_crea_filas_agregadas(self):
        doc = _doc_fv(
            tot_valor_retefuente=Decimal("12000"),
            tot_valor_reteica=Decimal("800"),
        )
        sincronizar_desde_totales_cabecera(doc, origen="manual")
        rf, ri = totales_desde_detalle(doc.id)
        assert rf == Decimal("12000.000000")
        assert ri == Decimal("800.000000")
        assert len(listar_serializado(doc.id)) == 2

    def test_reemplazar_ignora_valor_cero_y_tipo_invalido(self):
        doc = _doc_fv()
        reemplazar_impuestos_documento(
            doc,
            [
                {"tipo": "retefuente", "valor": "0", "base": "1", "porcentaje": "1"},
                {"tipo": "otro", "valor": "100", "base": "1", "porcentaje": "1"},
                {
                    "tipo": "retefuente",
                    "valor": "50",
                    "base": "1000",
                    "porcentaje": "5",
                },
            ],
        )
        assert len(listar_serializado(doc.id)) == 1
        rf, ri = totales_desde_detalle(doc.id)
        assert rf == Decimal("50.000000")
        assert ri == Decimal("0.000000")


@pytest.mark.unit
class TestConstantesFamiliaRegla:
    def test_familia_regla_por_prefijo(self):
        assert _familia_regla("rf.declarante.fc") == FAMILIA_RETEFUENTE
        assert _familia_regla("ri.municipal") == FAMILIA_RETEICA
        assert _familia_regla("otra") is None
        assert PREFIJO_REGLA_RETEFUENTE == "rf."
        assert PREFIJO_REGLA_RETEICA == "ri."
        assert DOCINV_RET_005 == "DOCINV_RET_005"
