"""Tests — provisionamiento acceso global (password/bodega/vínculo empresa)."""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from ewoa.users.services.global_empresa_access_service import (
    _aplicar_password_desde_plantilla,
    _asignar_bodega_preferente,
    _vincular_usuario_global_a_empresa,
)


@pytest.mark.unit
def test_aplicar_password_copia_hash_plantilla_si_no_hay_plain():
    plantilla = SimpleNamespace(password="hashed$plantilla")
    usuario = SimpleNamespace(password="otro$hash")
    changed = _aplicar_password_desde_plantilla(
        usuario, plantilla=plantilla, password_plain=None
    )
    assert changed is True
    assert usuario.password == "hashed$plantilla"


@pytest.mark.unit
def test_aplicar_password_plain_usa_set_password(monkeypatch):
    called = {}

    class FakeUser:
        password = "old"

        def set_password(self, raw):
            called["raw"] = raw
            self.password = f"hashed:{raw}"

    usuario = FakeUser()
    plantilla = SimpleNamespace(password="hashed$plantilla")
    changed = _aplicar_password_desde_plantilla(
        usuario, plantilla=plantilla, password_plain="Secreto123"
    )
    assert changed is True
    assert called["raw"] == "Secreto123"
    assert usuario.password == "hashed:Secreto123"


@pytest.mark.unit
def test_aplicar_password_sin_cambio_si_hash_igual():
    plantilla = SimpleNamespace(password="mismo$hash")
    usuario = SimpleNamespace(password="mismo$hash")
    changed = _aplicar_password_desde_plantilla(
        usuario, plantilla=plantilla, password_plain=None
    )
    assert changed is False


@pytest.mark.unit
def test_vincular_fuerza_empresa_password_y_activo():
    role = SimpleNamespace(is_staff=True, is_superuser=True)
    plantilla = SimpleNamespace(
        password="hash$plantilla",
        name="Oceanic Soporte",
        first_name="",
        last_name="",
    )
    empresa = SimpleNamespace(id=342)
    usuario = SimpleNamespace(
        username="old",
        email="old@x.com",
        empresa_id=None,
        empresa=None,
        acceso_todas_empresas=True,
        is_deleted=True,
        is_active=False,
        name="",
        first_name="x",
        last_name="y",
        is_staff=False,
        is_superuser=False,
        password="otro",
    )

    changed = _vincular_usuario_global_a_empresa(
        usuario=usuario,
        plantilla=plantilla,
        empresa=empresa,
        password_plain=None,
        role_config=role,
        username_base="oceanicsoporte",
        prefixed_username="342_oceanicsoporte",
        prefixed_email="342_oceanicsoporte@oceanicsa.com",
    )

    assert "empresa_id" in changed
    assert "password" in changed
    assert "is_active" in changed
    assert usuario.empresa_id == 342 or usuario.empresa is empresa
    assert usuario.password == "hash$plantilla"
    assert usuario.is_active is True
    assert usuario.is_deleted is False
    assert usuario.acceso_todas_empresas is False
    assert usuario.username == "342_oceanicsoporte"


@pytest.mark.unit
def test_asignar_bodega_preferente_copia_admin(monkeypatch):
    usuario = SimpleNamespace(pk=10, bodega_id=None)

    def _fake_save(*, update_fields=None):
        assert update_fields == ["bodega_id"]

    usuario.save = _fake_save

    monkeypatch.setattr(
        "ewoa.users.services.global_empresa_access_service._bodega_id_de_otro_usuario_empresa",
        lambda empresa_id, excluir_user_id=None: 77,
    )
    monkeypatch.setattr(
        "ewoa.users.services.global_empresa_access_service.asignar_bodega_desde_empresa_tenant",
        MagicMock(return_value=False),
    )

    assert _asignar_bodega_preferente(usuario, 342) is True
    assert usuario.bodega_id == 77


@pytest.mark.unit
def test_tenant_user_field_values_sync_temprano_sin_empresa():
    from ewoa.users.utils import _tenant_user_field_values

    user = SimpleNamespace(
        id=99,
        username="346_oceanicsoporte",
        email="346_oceanicsoporte@oceanicsa.com",
        password="hash",
        first_name="",
        last_name="",
        is_staff=True,
        is_active=True,
        is_superuser=True,
        date_joined=None,
        name="oceanicsoporte",
        logo=None,
        empresa_id=346,
        last_login=None,
        es_vendedor=False,
        codigo_vendedor="",
        mostrar_lista_descuentos=False,
        solo_tipos_factura_venta_compra=False,
        is_deleted=False,
        acceso_todas_empresas=False,
    )
    vals = _tenant_user_field_values(user, tenant_bodega_id=1)
    # Sync temprano: empresa_id queda None; el paso final lo escribe.
    assert vals["empresa_id"] is None
    assert vals["bodega_id"] == 1


@pytest.mark.unit
def test_defaults_sync_no_borra_bodega_con_none():
    from ewoa.users.utils import _defaults_sync_tenant_user

    defaults = _defaults_sync_tenant_user(
        {"id": 1, "empresa_id": 346, "bodega_id": None, "username": "x"}
    )
    assert "bodega_id" not in defaults
    assert defaults["empresa_id"] == 346
