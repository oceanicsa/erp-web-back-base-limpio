"""
Entrada terceros — mismo contrato que POST /api/general/tercero/.
"""

# pylint: disable=protected-access

import pytest
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Permission

from ewoa.common.models.tercero import Tercero
from ewoa.common.tests.factories import TipoDeIdentificacionFactory
from ewoa.integraciones.errors.errores_integracion import IntegracionNegocioError
from ewoa.integraciones.services.integracion_entrada_tercero_payload import (
    normalizar_payload_tercero_entrada,
)
from ewoa.integraciones.services.integracion_entrada_tercero_service import (
    IntegracionEntradaTerceroService,
)

User = get_user_model()
pytestmark = pytest.mark.django_db


def _usuario_crear():
    user = User.objects.create_user(
        username="int_terc_user",
        email="int_terc@test.com",
        password="testpass123",
    )
    perms = Permission.objects.filter(
        codename__in=["add_tercero", "view_tercero"],
        content_type__app_label="common",
    )
    user.user_permissions.set(perms)
    return user


def test_legacy_identificacion_mapea_a_nit_y_camelcase():
    tipo = TipoDeIdentificacionFactory()
    out = normalizar_payload_tercero_entrada(
        {
            "identificacion": "900999001",
            "nombre": "Juan",
            "apellido": "Pérez",
            "es_cliente": True,
        },
        db_alias="default",
    )
    assert out["nit"] == "900999001"
    assert out["primerNombre"] == "Juan"
    assert out["apellido"] == "Pérez"
    assert out["docType"] == tipo.id
    assert out["esCliente"] is True


def test_aplicar_uno_crea_con_payload_api():
    tipo = TipoDeIdentificacionFactory(requiere_nombre_completo=True)
    user = _usuario_crear()
    tid = IntegracionEntradaTerceroService._aplicar_uno(
        user=user,
        raw={
            "nit": "800111222",
            "docType": tipo.id,
            "primerNombre": "María",
            "apellido": "López",
            "esCliente": True,
            "esProveedor": False,
            "naturalezaJuridica": "N",
        },
        db_alias="default",
    )
    tercero = Tercero.objects.get(pk=tid)
    assert tercero.identificacion == "800111222"
    assert tercero.nombre_1 == "María"
    assert tercero.apellido_1 == "López"


def test_aplicar_uno_mensaje_legible_si_supera_longitud_nombre():
    tipo = TipoDeIdentificacionFactory()
    user = _usuario_crear()
    with pytest.raises(IntegracionNegocioError) as exc:
        IntegracionEntradaTerceroService._aplicar_uno(
            user=user,
            raw={
                "nit": "800111223",
                "docType": tipo.id,
                "primerNombre": "x" * 101,
                "apellido": "Valido",
                "esCliente": True,
            },
            db_alias="default",
        )
    assert exc.value.code == "INTEGRACION_TERCERO"
    assert "primerNombre" in exc.value.message or "caracteres" in exc.value.message
