"""Resolución de tipos_doc por defecto en informes/cuadre POS."""

import pytest
from django.http import QueryDict

from ewoa.inventory.constants.tipo_documento_constants import TipoDocumentoConstants
from ewoa.inventory.tests.factories import TipoDocumentoFactory
from ewoa.pos.utils.informe_tipos_documento import (
    resolver_tipos_doc_informe_pos,
    tipos_doc_desde_peticion,
)


@pytest.mark.django_db
@pytest.mark.unit
def test_resolver_tipos_doc_sin_param_usa_todos_los_fv_activos():
    t1 = TipoDocumentoFactory(
        clase_documento=TipoDocumentoConstants.CLASE_FACTURA_VENTA,
        activo=True,
    )
    t2 = TipoDocumentoFactory(
        clase_documento=TipoDocumentoConstants.CLASE_FACTURA_VENTA,
        activo=True,
    )
    TipoDocumentoFactory(
        clase_documento=TipoDocumentoConstants.CLASE_FACTURA_VENTA,
        activo=False,
    )

    assert resolver_tipos_doc_informe_pos(None) == (t1.id, t2.id)


@pytest.mark.django_db
@pytest.mark.unit
def test_tipos_doc_desde_peticion_respeta_param_explicito():
    t1 = TipoDocumentoFactory(
        clase_documento=TipoDocumentoConstants.CLASE_FACTURA_VENTA,
        activo=True,
    )
    TipoDocumentoFactory(
        clase_documento=TipoDocumentoConstants.CLASE_FACTURA_VENTA,
        activo=True,
    )
    qp = QueryDict(f"tipos_doc={t1.id}")

    assert tipos_doc_desde_peticion(qp) == (t1.id,)
