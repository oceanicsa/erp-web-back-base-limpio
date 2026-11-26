"""
Pull aplicar: documentos y recibos vía servicios de entrada.
"""

from __future__ import annotations

from unittest.mock import patch

import pytest

from ewoa.core.tests.factories import SuscriptorEmpresaFactory
from ewoa.integraciones.registry.entidades import (
    ENTIDAD_DOCUMENTOS,
    ENTIDAD_RECIBOS_CAJA,
)
from ewoa.integraciones.services.cliente_service import IntegracionClienteService
from ewoa.integraciones.services.conexion_pull_aplicar_service import (
    IntegracionConexionPullAplicarService,
)
from ewoa.integraciones.services.tenant_ejecucion import alias_bd_empresa

pytestmark = pytest.mark.django_db


def _cliente(empresa_id: int, scopes: str = "terceros.crear productos.crear") -> str:
    creado = IntegracionClienteService.crear(
        empresa_id=empresa_id,
        nombre="Pull aplicar",
        scopes=scopes,
    )
    return creado["cliente"].client_id


@patch(
    (
        "ewoa.integraciones.services.conexion_pull_aplicar_service."
        "SistextDocumentoService.aplicar_mensaje"
    ),
    return_value={"recurso_id": 9001, "documentos_creados": [9001]},
)
def test_pull_aplicar_documento(mock_doc):
    empresa = SuscriptorEmpresaFactory()
    db_alias = alias_bd_empresa(empresa.id)
    client_id = _cliente(empresa.id, scopes="documentos.crear")
    rid = IntegracionConexionPullAplicarService.aplicar(
        entidad=ENTIDAD_DOCUMENTOS,
        payload={"tipo_documento": "fv", "numero": 1},
        empresa_id=empresa.id,
        db_alias=db_alias,
        client_id=client_id,
    )
    assert rid == 9001
    mock_doc.assert_called_once()


@patch(
    (
        "ewoa.integraciones.services.conexion_pull_aplicar_service."
        "IntegracionEntradaReciboService.aplicar_mensaje"
    ),
    return_value={"recurso_id": 77},
)
def test_pull_aplicar_recibo(mock_recibo):
    empresa = SuscriptorEmpresaFactory()
    db_alias = alias_bd_empresa(empresa.id)
    client_id = _cliente(empresa.id, scopes="recibos_caja.crear")
    rid = IntegracionConexionPullAplicarService.aplicar(
        entidad=ENTIDAD_RECIBOS_CAJA,
        payload={"tipo_documento": "recibo", "fecha": "2026-04-10"},
        empresa_id=empresa.id,
        db_alias=db_alias,
        client_id=client_id,
    )
    assert rid == 77
    mock_recibo.assert_called_once()
