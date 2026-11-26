"""Pruebas de persistencia de fecha de nacimiento en TerceroCreateSerializer."""

from datetime import date

import pytest

from ewoa.common.serializers.tercero import TerceroCreateSerializer
from ewoa.common.tests.factories import TerceroFactory, TipoDeIdentificacionFactory


@pytest.mark.django_db
@pytest.mark.unit
def test_create_serializer_mapea_fecha_nacimiento():
    tipo = TipoDeIdentificacionFactory()
    serializer = TerceroCreateSerializer(
        data={
            "nit": "987654321",
            "docType": tipo.pk,
            "fechaNacimiento": "1990-05-15",
        }
    )

    assert serializer.is_valid(), serializer.errors
    assert serializer.validated_data["fecha_nacimiento"] == date(1990, 5, 15)


@pytest.mark.django_db
@pytest.mark.unit
def test_update_serializer_persiste_fecha_nacimiento():
    tercero = TerceroFactory()
    payload = {
        "nit": tercero.identificacion,
        "docType": tercero.tipo_identificacion_id,
        "fechaNacimiento": "1985-03-20",
    }
    serializer = TerceroCreateSerializer(instance=tercero, data=payload)
    assert serializer.is_valid(), serializer.errors

    tercero_actualizado = serializer.save()
    tercero_actualizado.refresh_from_db()

    assert tercero_actualizado.fecha_nacimiento == date(1985, 3, 20)


@pytest.mark.django_db
@pytest.mark.unit
def test_update_serializer_limpia_fecha_nacimiento_con_null():
    tercero = TerceroFactory(fecha_nacimiento=date(1990, 1, 1))
    payload = {
        "nit": tercero.identificacion,
        "docType": tercero.tipo_identificacion_id,
        "fechaNacimiento": None,
    }
    serializer = TerceroCreateSerializer(instance=tercero, data=payload)
    assert serializer.is_valid(), serializer.errors

    tercero_actualizado = serializer.save()
    tercero_actualizado.refresh_from_db()

    assert tercero_actualizado.fecha_nacimiento is None
