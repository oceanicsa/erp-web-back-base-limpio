"""
Tests de la configuración de credenciales DIAN.

Cubre:
  - GET sin registro → respuesta vacía bien formada
  - GET con registro → datos correctos sin contraseña
  - PATCH → guarda, cifra y no expone contraseña
  - PATCH sin cédula → error tipado
  - PATCH correo inválido → error tipado
  - Permiso GET / PATCH rechazados sin permisos
"""

from __future__ import annotations

import pytest

from ewoa.users.tests.factories import UserFactory

URL_CONFIG = "/api/contabilidad/consultas-dian/config/"


@pytest.fixture
def user_con_permisos(db):
    """Usuario administrador con permiso view + change plandecuentas."""
    from django.contrib.auth.models import Permission

    user = UserFactory(is_staff=True)
    for codename in ("view_plandecuentas", "change_plandecuentas"):
        perm = Permission.objects.get(
            codename=codename, content_type__app_label="contabilidad"
        )
        user.user_permissions.add(perm)
    user = type(user).objects.get(pk=user.pk)  # refresca cache de permisos
    return user


@pytest.fixture
def user_sin_permisos(db):
    return UserFactory()


# ──────────────────────────────────────────────────────────────────────
# GET
# ──────────────────────────────────────────────────────────────────────


def test_get_config_sin_registro(client, user_con_permisos):
    client.force_login(user_con_permisos)
    resp = client.get(URL_CONFIG)
    assert resp.status_code == 200
    data = resp.json()["data"]
    assert data["cedula_representante"] == ""
    assert data["nit_tercero"] == ""
    assert data["tiene_contrasena"] is False


def test_get_config_con_registro(client, user_con_permisos):
    from ewoa.contabilidad.models.consultas_dian_config import ConsultasDianConfig

    config = ConsultasDianConfig()
    config.cedula_representante = "12345678"
    config.nit_tercero = "900111222"
    config.correo_electronico = "test@empresa.com"
    config.establecer_contrasena("secreto123")
    config.save()

    client.force_login(user_con_permisos)
    resp = client.get(URL_CONFIG)
    assert resp.status_code == 200
    data = resp.json()["data"]
    assert data["cedula_representante"] == "12345678"
    assert data["nit_tercero"] == "900111222"
    assert data["correo_electronico"] == "test@empresa.com"
    assert data["tiene_contrasena"] is True
    assert "contrasena" not in data
    assert "contrasena_cifrada" not in data


def test_get_config_sin_permiso(client, user_sin_permisos):
    client.force_login(user_sin_permisos)
    resp = client.get(URL_CONFIG)
    assert resp.status_code in (403, 401)


# ──────────────────────────────────────────────────────────────────────
# PATCH
# ──────────────────────────────────────────────────────────────────────


def test_patch_config_crea_registro(client, user_con_permisos):
    from ewoa.contabilidad.models.consultas_dian_config import ConsultasDianConfig

    client.force_login(user_con_permisos)
    payload = {
        "cedula_representante": "900123456",
        "nit_tercero": "800555444",
        "correo_electronico": "admin@empresa.co",
        "contrasena": "ClaveSegura!1",
        "enviar_por_correo": True,
    }
    resp = client.patch(URL_CONFIG, payload, content_type="application/json")
    assert resp.status_code == 200

    config = ConsultasDianConfig.objects.first()
    assert config is not None
    assert config.cedula_representante == "900123456"
    assert config.nit_tercero == "800555444"
    assert config.tiene_contrasena is True
    # Contraseña debe estar cifrada, no en plano
    assert config.contrasena_cifrada != "ClaveSegura!1"
    # Descifrado correcto
    assert config.obtener_contrasena() == "ClaveSegura!1"


def test_patch_config_actualiza_sin_cambiar_contrasena(client, user_con_permisos):
    from ewoa.contabilidad.models.consultas_dian_config import ConsultasDianConfig

    config = ConsultasDianConfig()
    config.cedula_representante = "111"
    config.establecer_contrasena("original")
    config.save()

    client.force_login(user_con_permisos)
    payload = {"cedula_representante": "222"}
    resp = client.patch(URL_CONFIG, payload, content_type="application/json")
    assert resp.status_code == 200

    config.refresh_from_db()
    assert config.cedula_representante == "222"
    # Contraseña no debe borrarse si no se envió nueva
    assert config.obtener_contrasena() == "original"


def test_patch_config_sin_cedula_retorna_error(client, user_con_permisos):
    client.force_login(user_con_permisos)
    resp = client.patch(
        URL_CONFIG,
        {"correo_electronico": "x@y.com"},
        content_type="application/json",
    )
    assert resp.status_code == 400
    body = resp.json()
    assert any(e["code"] == "INFCTDIAN_003" for e in body.get("errors", []))


def test_patch_config_correo_invalido_retorna_error(client, user_con_permisos):
    client.force_login(user_con_permisos)
    resp = client.patch(
        URL_CONFIG,
        {"cedula_representante": "123", "correo_electronico": "no-es-correo"},
        content_type="application/json",
    )
    assert resp.status_code == 400
    body = resp.json()
    assert any(e["field"] == "correo_electronico" for e in body.get("errors", []))


def test_patch_config_sin_permiso(client, user_sin_permisos):
    client.force_login(user_sin_permisos)
    resp = client.patch(
        URL_CONFIG,
        {"cedula_representante": "123"},
        content_type="application/json",
    )
    assert resp.status_code in (403, 401)
