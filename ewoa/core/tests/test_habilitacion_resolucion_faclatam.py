"""
Registro Faclatam tras guardar resolución en wizard habilitación.
"""

import pytest
from rest_framework import status

from ewoa.core.services.habilitacion_resolucion_faclatam_service import (
    registrar_resolucion_habilitacion_en_faclatam,
)
from ewoa.core.tests.test_resolucion_manual import _auth_client, _make_user_with_empresa
from ewoa.inventory.models.bodega import Bodega
from ewoa.inventory.models.resoluciones import Resolucion
from ewoa.inventory.models.tipo_documento import TipoDocumento
from ewoa.inventory.tests.factories import BodegaFactory

RESOLUCION_MANUAL_URL = "/api/habilitacion-dian/resoluciones/guardar-manual/"


@pytest.mark.django_db
def test_manual_sin_tipo_ni_bodega_rechaza_serializer():
    user, _empresa = _make_user_with_empresa()
    client = _auth_client(user)
    payload = {
        "numero_resolucion": "SINFACLATAM001",
        "prefijo": "SETP",
        "numero_inicial": 1,
        "numero_final": 100,
        "fecha_expedicion": "2025-01-15",
    }

    response = client.post(RESOLUCION_MANUAL_URL, payload, format="json")

    assert response.status_code == status.HTTP_400_BAD_REQUEST
    assert response.json().get("success") is False


@pytest.mark.django_db
def test_registrar_servicio_asigna_tipo_y_bodega_cuando_encola(mocker):
    mocker.patch(
        "ewoa.core.services.habilitacion_resolucion_faclatam_service."
        "get_company_db_name",
        return_value="default",
    )
    user, _empresa = _make_user_with_empresa()
    resolucion = Resolucion.objects.create(
        numero_resolucion="FACLATAMTEST001",
        prefijo_facturacion="SET",
        factura_inicial=1,
        factura_final=100,
        fecha_expedicion="2025-01-01",
        vigencia=12,
        tipo=1,
    )
    bodega = Bodega.objects.first() or BodegaFactory()
    tipo = TipoDocumento.objects.filter(es_documento_electronico=True).first()
    if not tipo:
        from ewoa.inventory.tests.factories import TipoDocumentoFactory

        tipo = TipoDocumentoFactory(activo=True, es_documento_electronico=True)

    mocker.patch(
        "ewoa.inventory.services.resoluciones_services."
        "ResolucionesService.encolar_registro_faclatam_desde_validated",
        return_value={"id": 99},
    )

    result = registrar_resolucion_habilitacion_en_faclatam(
        user,
        resolucion,
        tipo_documento_id=tipo.id,
        bodega_id=bodega.id,
    )

    assert result["estado"] == "encolado"
    assert result["peticion_id"] == 99
    resolucion.refresh_from_db()
    assert resolucion.tipo_documento_id == tipo.id
    assert resolucion.bodega_id == bodega.id
