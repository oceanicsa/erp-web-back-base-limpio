"""Pruebas — simulación y mensajes de retención automática."""

from datetime import date
from decimal import Decimal
from uuid import uuid4

import pytest

from ewoa.common.tests.factories import TerceroFactory
from ewoa.inventory.constants.tipo_documento_constants import TipoDocumentoConstants
from ewoa.inventory.services.retenciones.notificacion_retenciones import (
    construir_payload_retenciones_documento,
    simular_retenciones_automaticas,
)
from ewoa.inventory.tests.factories import (
    DocumentoFactory,
    DocumentoItemFactory,
    GrupoFactory,
    ProductoFactory,
    TipoDocumentoFactory,
)


def _doc_fv(**kwargs):
    tipo = TipoDocumentoFactory(
        clase_documento=TipoDocumentoConstants.CLASE_FACTURA_VENTA,
        codigo=f"T{uuid4().hex[:8].upper()}",
    )
    tercero = TerceroFactory(identificacion=f"T{uuid4().hex[:10]}")
    defaults = dict(
        tipo_de_documento=tipo,
        tercero=tercero,
        fecha=date(2026, 11, 3),
        tot_gran_total=Decimal("5000"),
        tot_valor_iva=Decimal("238.1"),
        tot_valor_retefuente=Decimal("0"),
        tot_valor_reteica=Decimal("0"),
    )
    defaults.update(kwargs)
    return DocumentoFactory(**defaults)


@pytest.mark.django_db
@pytest.mark.unit
class TestNotificacionRetenciones:
    def test_simular_fv_natural_no_aplica_rf(self):
        doc = _doc_fv()
        grupo = GrupoFactory()
        producto = ProductoFactory(grupo=grupo)
        DocumentoItemFactory(
            documento=doc,
            producto=producto,
            tot_base=Decimal("4761.9"),
        )
        out = simular_retenciones_automaticas(doc.id)
        assert out is not None
        assert out["simulacion"] is True
        assert Decimal(out["tot_valor_retefuente"]) == 0
        assert out["retefuente"]["aplico"] is False
        assert out["reteica"]["aplico"] is False
        assert "ri.municipal" in out["reteica"]["mensaje"] or "ica" in (
            out["reteica"]["mensaje"].lower()
        )

    def test_payload_tras_manual(self):
        doc = _doc_fv(
            tot_valor_retefuente=Decimal("190.476"),
            retencion_manual=True,
        )
        payload = construir_payload_retenciones_documento(doc.id)
        assert payload["retencion_manual"] is True
        assert payload["retefuente"]["aplico"] is True
        assert Decimal(payload["retefuente"]["valor"]) > 0
