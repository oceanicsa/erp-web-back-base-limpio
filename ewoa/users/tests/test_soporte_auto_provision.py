"""Tests — plantilla y usuario soporte obligatorio por empresa."""

from __future__ import annotations

from contextlib import contextmanager
from unittest.mock import MagicMock, patch

import pytest

from ewoa.users.services.global_empresa_access_service import (
    _sincronizar_password_plantilla_oceanic_con_soporte,
    asegurar_plantilla_soporte_oceanic,
    asegurar_plantillas_oceanic_servicio,
    provisionar_acceso_global_en_empresa,
)


@pytest.mark.unit
def test_sincronizar_password_copia_hash_soporte(monkeypatch):
    ref = MagicMock(pk=1, password="hash_soporte")
    plantilla = MagicMock(
        pk=2,
        email="oceanicdesarrollo@oceanicsa.com",
        password="otro",
    )
    monkeypatch.setattr(
        "ewoa.users.services.global_empresa_access_service._email_soporte_oceanic_config",
        lambda: "oceanicsoporte@oceanicsa.com",
    )
    monkeypatch.setattr(
        "ewoa.users.services.global_empresa_access_service._plantilla_soporte_referencia",
        lambda: ref,
    )

    assert _sincronizar_password_plantilla_oceanic_con_soporte(plantilla) is True
    assert plantilla.password == "hash_soporte"
    plantilla.save.assert_called_once_with(update_fields=["password"])


@pytest.mark.unit
def test_asegurar_plantillas_incluye_desarrollo_implementacion_comercial(monkeypatch):
    upsert = MagicMock(side_effect=lambda **kwargs: MagicMock(email=kwargs["email_base"]))
    monkeypatch.setattr(
        "ewoa.users.services.global_empresa_access_service.obtener_usuario_plantilla_global",
        lambda _email: None,
    )
    monkeypatch.setattr(
        "ewoa.users.services.global_empresa_access_service._upsert_plantilla_global",
        upsert,
    )

    plantillas = asegurar_plantillas_oceanic_servicio()

    assert len(plantillas) == 4
    emails = {call.kwargs["email_base"] for call in upsert.call_args_list}
    assert "oceanicsoporte@oceanicsa.com" in emails
    assert "oceanicdesarrollo@oceanicsa.com" in emails
    assert "oceanicimplementacion@oceanicsa.com" in emails
    assert "oceaniccomercial@oceanicsa.com" in emails


@pytest.mark.unit
def test_asegurar_plantilla_crea_oceanicsoporte_si_falta(monkeypatch):
    plantilla_creada = MagicMock()
    monkeypatch.setattr(
        "ewoa.users.services.global_empresa_access_service.obtener_usuario_plantilla_global",
        lambda _email: None,
    )
    upsert = MagicMock(return_value=plantilla_creada)
    monkeypatch.setattr(
        "ewoa.users.services.global_empresa_access_service._upsert_plantilla_global",
        upsert,
    )

    result = asegurar_plantilla_soporte_oceanic()

    assert result is plantilla_creada
    upsert.assert_called_once()
    kwargs = upsert.call_args.kwargs
    assert kwargs["email_base"] == "oceanicsoporte@oceanicsa.com"
    assert kwargs["username_base"] == "oceanicsoporte"


@pytest.mark.unit
def test_provisionar_empresa_sin_plantilla_previa_llama_asegurar(monkeypatch):
    empresa = MagicMock(id=99, activo=True)
    monkeypatch.setattr(
        "ewoa.users.services.global_empresa_access_service.SuscriptorEmpresa.objects.using",
        lambda _db: MagicMock(
            only=MagicMock(
                return_value=MagicMock(
                    filter=MagicMock(
                        return_value=MagicMock(first=MagicMock(return_value=empresa))
                    )
                )
            )
        ),
    )
    asegurar = MagicMock()
    monkeypatch.setattr(
        "ewoa.users.services.global_empresa_access_service.asegurar_plantillas_oceanic_servicio",
        asegurar,
    )

    def _user_filter(*_args, **_kwargs):
        qs = MagicMock()
        qs.order_by.return_value.distinct.return_value = []
        qs.filter.return_value = []
        return qs

    monkeypatch.setattr(
        "ewoa.users.services.global_empresa_access_service.User.all_objects.filter",
        _user_filter,
    )
    monkeypatch.setattr(
        "ewoa.users.services.global_empresa_access_service._reparar_usuarios_prefijo_sin_empresa",
        lambda _eid: 0,
    )
    monkeypatch.setattr(
        "ewoa.users.services.global_empresa_access_service.finalizar_asignacion_empresa_bodega_usuarios",
        lambda _eid: {"skipped": True},
    )
    monkeypatch.setattr(
        "ewoa.users.services.global_empresa_access_service.estado_provision_soporte_empresa",
        lambda _eid: {
            "empresa_id": _eid,
            "username": f"{_eid}_oceanicsoporte",
            "default_ok": True,
            "tenant_ok": True,
            "tenant_disponible": True,
            "soporte_ok": True,
        },
    )
    monkeypatch.setattr(
        "ewoa.users.services.global_empresa_access_service."
        "_usuario_global_oceanic_existe_en_tenant",
        lambda _eid, _email: True,
    )

    provisionar_acceso_global_en_empresa(99)

    asegurar.assert_called_once()


@pytest.mark.unit
def test_provisionar_usuario_asigna_rol_despues_de_sync(monkeypatch):
    from ewoa.users.services.global_empresa_access_service import (
        _provisionar_usuario_en_empresa,
    )

    calls: list[str] = []
    plantilla = MagicMock(
        email="oceanicsoporte@oceanicsa.com",
        password="hash",
        name="oceanicsoporte",
        first_name="",
        last_name="",
    )
    empresa = MagicMock(id=408)
    usuario = MagicMock(
        id=6700,
        pk=6700,
        username="408_oceanicsoporte",
        email="408_oceanicsoporte@oceanicsa.com",
        empresa_id=408,
        bodega_id=None,
        password="hash",
        is_active=True,
        is_deleted=False,
    )

    monkeypatch.setattr(
        "ewoa.users.services.global_empresa_access_service._empresa_tiene_bd_disponible",
        lambda _eid: True,
    )
    monkeypatch.setattr(
        "ewoa.users.services.global_empresa_access_service.User.all_objects.filter",
        MagicMock(
            return_value=MagicMock(
                first=MagicMock(return_value=None),
            )
        ),
    )
    monkeypatch.setattr(
        "ewoa.users.services.global_empresa_access_service.User",
        MagicMock(return_value=usuario),
    )
    monkeypatch.setattr(
        "ewoa.users.services.global_empresa_access_service._aplicar_password_desde_plantilla",
        lambda *a, **k: True,
    )

    def _tenant(_usuario, _empresa_id, _role, **kwargs):
        calls.append("tenant")

    monkeypatch.setattr(
        "ewoa.users.services.global_empresa_access_service._asegurar_usuario_global_en_tenant",
        _tenant,
    )
    monkeypatch.setattr(
        "ewoa.users.services.global_empresa_access_service._asegurar_empresa_id_en_default",
        lambda *_a: None,
    )
    monkeypatch.setattr(
        "ewoa.users.services.global_empresa_access_service._asignar_bodega_preferente",
        lambda *_a, **_k: False,
    )
    role_config = MagicMock(is_staff=True, is_superuser=True)
    monkeypatch.setattr(
        "ewoa.users.services.global_empresa_access_service._role_administrador",
        lambda: role_config,
    )

    @contextmanager
    def _fake_atomic(**_kwargs):
        yield

    monkeypatch.setattr(
        "ewoa.users.services.global_empresa_access_service.transaction.atomic",
        _fake_atomic,
    )

    usuario.refresh_from_db = MagicMock()
    usuario.save = MagicMock()

    _provisionar_usuario_en_empresa(
        plantilla=plantilla,
        empresa=empresa,
        password=None,
    )

    assert calls == ["tenant"]


@pytest.mark.unit
def test_estado_provision_soporte_exige_default_y_tenant(monkeypatch):
    from ewoa.users.services.global_empresa_access_service import (
        estado_provision_soporte_empresa,
    )

    monkeypatch.setattr(
        "ewoa.users.services.global_empresa_access_service._empresa_tiene_bd_disponible",
        lambda _eid: True,
    )
    monkeypatch.setattr(
        "ewoa.users.services.global_empresa_access_service.usuario_soporte_existe_en_default",
        lambda _eid: True,
    )
    monkeypatch.setattr(
        "ewoa.users.services.global_empresa_access_service.usuario_soporte_existe_en_tenant",
        lambda _eid: False,
    )
    monkeypatch.setattr(
        "ewoa.users.services.global_empresa_access_service.username_soporte_prefijado",
        lambda _eid: "408_oceanicsoporte",
    )

    estado = estado_provision_soporte_empresa(408)

    assert estado["default_ok"] is True
    assert estado["tenant_ok"] is False
    assert estado["soporte_ok"] is False
