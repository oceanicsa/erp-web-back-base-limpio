"""
Tests método contabilización IA (tenant).
"""

# pylint: disable=redefined-outer-name

from unittest.mock import patch

import pytest

from ewoa.contabilidad.models.contabilidad_metodo_ia import (
    ContabilidadMetodoIa,
    MetodoContabilizacionChoices,
)
from ewoa.contabilidad.services.contabilidad_metodo_ia_service import (
    ContabilidadMetodoIaService,
)

pytestmark = pytest.mark.django_db

URL_METODO = "/api/contabilidad/metodo-ia/"
URL_PROBAR = "/api/contabilidad/metodo-ia/probar/"
URL_POR_REVISAR = "/api/contabilidad/ia/por-revisar/"


@pytest.fixture
def usuario_contabilidad_ia(user):
    from django.contrib.auth.models import Permission
    from django.contrib.contenttypes.models import ContentType

    ct = ContentType.objects.get_for_model(ContabilidadMetodoIa)
    for codename in ("view_contabilidadmetodoia", "change_contabilidadmetodoia"):
        perm = Permission.objects.get(content_type=ct, codename=codename)
        user.user_permissions.add(perm)
    user.empresa_id = 1
    return user


def test_singleton_metodo_ia():
    a = ContabilidadMetodoIa.obtener_o_crear()
    b = ContabilidadMetodoIa.obtener_o_crear()
    assert a.pk == b.pk


def test_metodo_ia_get_sin_auth(api_client):
    assert api_client.get(URL_METODO).status_code == 401


@patch(
    "ewoa.contabilidad.services.contabilidad_metodo_ia_service."
    "ContabilidadIaCupoService.estado_cupo"
)
def test_metodo_ia_get_ok(mock_cupo, api_client, usuario_contabilidad_ia):
    mock_cupo.return_value = type(
        "C",
        (),
        {
            "consumo_mes": 2,
            "limite_mensual": 50,
            "activo": True,
            "restante": 48,
            "agotado": False,
        },
    )()
    api_client.force_authenticate(user=usuario_contabilidad_ia)
    resp = api_client.get(URL_METODO)
    assert resp.status_code == 200
    assert resp.data["metodo"] == "parametrizacion"
    assert resp.data["consumo_usado"] == 2
    assert resp.data["consumo_limite"] == 50


@patch(
    "ewoa.contabilidad.services.contabilidad_metodo_ia_service."
    "ContabilidadIaCupoService.estado_cupo"
)
def test_metodo_ia_put_ia_sin_hibrido_sin_cupo(
    mock_cupo, api_client, usuario_contabilidad_ia
):
    mock_cupo.return_value = type(
        "C",
        (),
        {
            "consumo_mes": 0,
            "limite_mensual": 50,
            "activo": True,
            "restante": 50,
            "agotado": False,
        },
    )()
    api_client.force_authenticate(user=usuario_contabilidad_ia)
    resp = api_client.put(
        URL_METODO,
        {
            "metodo": "ia",
            "umbral": 88,
            "sin_cupo": "parametrizacion",
            "instrucciones": "Honorarios siempre 5110",
        },
        format="json",
    )
    assert resp.status_code == 200
    assert resp.data["metodo"] == "ia"
    assert resp.data["sin_cupo"] == "por_revisar"


def test_usar_ia_flag():
    cfg = ContabilidadMetodoIa.obtener_o_crear()
    cfg.metodo = MetodoContabilizacionChoices.IA
    cfg.save(update_fields=["metodo"])
    assert ContabilidadMetodoIaService.usar_ia() is True


def test_por_revisar_lista_vacia(api_client, usuario_contabilidad_ia):
    api_client.force_authenticate(user=usuario_contabilidad_ia)
    resp = api_client.get(URL_POR_REVISAR)
    assert resp.status_code == 200
    assert resp.data == []
