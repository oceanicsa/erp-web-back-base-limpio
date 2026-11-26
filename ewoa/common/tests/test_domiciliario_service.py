"""Pruebas del servicio CRUD de Domiciliario."""

import pytest
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Permission

from ewoa.common.errors.errores_domiciliario import (
    DomiciliarioAlreadyExistsError,
    DomiciliarioInUseError,
    DomiciliarioNotFoundError,
    DomiciliarioPermissionError,
    DomiciliarioRequiredFieldError,
)
from ewoa.common.models.domiciliario import Domiciliario
from ewoa.common.serializers.domiciliario import DomiciliarioSerializer
from ewoa.common.services.domiciliario_services import DomiciliarioService
from ewoa.common.tests.factories import DomiciliarioFactory
from ewoa.inventory.tests.factories import DocumentoFactory

User = get_user_model()


def _user_con_perms(*codenames):
    user = User.objects.create_user(
        username=f"domiciliario_user_{User.objects.count()}",
        email=f"dom_{User.objects.count()}@ex.com",
        password="testpass123",
    )
    perms = Permission.objects.filter(
        codename__in=codenames,
        content_type__app_label="common",
    )
    user.user_permissions.set(perms)
    return user


@pytest.mark.django_db
@pytest.mark.unit
@pytest.mark.service
class TestDomiciliarioService:
    def test_crear_ok(self):
        user = _user_con_perms("add_domiciliario", "view_domiciliario")
        serializer = DomiciliarioSerializer(
            data={
                "nombre": "Repartidor Uno",
                "telefono": "3001112233",
                "identificacion": "CC1",
                "activo": True,
            }
        )
        result = DomiciliarioService.create_domiciliario(user, serializer)
        assert "exitosamente" in result["message"].lower()
        assert result["data"]["nombre"] == "Repartidor Uno"
        assert Domiciliario.objects.filter(nombre="Repartidor Uno").exists()

    def test_crear_sin_activo_default_true(self):
        user = _user_con_perms("add_domiciliario")
        serializer = DomiciliarioSerializer(data={"nombre": "Sin Activo Explicit"})
        result = DomiciliarioService.create_domiciliario(user, serializer)
        assert result["data"]["activo"] is True

    def test_crear_nombre_duplicado(self):
        user = _user_con_perms("add_domiciliario")
        DomiciliarioFactory(nombre="Duplicado")
        serializer = DomiciliarioSerializer(
            data={"nombre": "duplicado", "activo": True}
        )
        with pytest.raises(DomiciliarioAlreadyExistsError):
            DomiciliarioService.create_domiciliario(user, serializer)

    def test_crear_sin_nombre_falla(self):
        user = _user_con_perms("add_domiciliario")
        serializer = DomiciliarioSerializer(data={"activo": True})
        with pytest.raises(DomiciliarioRequiredFieldError):
            DomiciliarioService.create_domiciliario(user, serializer)

    def test_crear_telefono_demasiado_largo(self):
        from ewoa.common.errors.errores_domiciliario import DomiciliarioValidationError

        user = _user_con_perms("add_domiciliario")
        serializer = DomiciliarioSerializer(
            data={
                "nombre": "Luis",
                "telefono": "123131312312312232",
                "identificacion": "533",
                "activo": True,
            }
        )
        with pytest.raises(DomiciliarioValidationError) as exc_info:
            DomiciliarioService.create_domiciliario(user, serializer)
        errors = exc_info.value.detail["errors"]
        assert isinstance(errors, list)
        assert errors[0]["field"] == "telefono"
        assert errors[0]["code"] == "DOMIC_010"
        assert "15" in errors[0]["message"]

    def test_crear_sin_permiso(self):
        user = User.objects.create_user(
            username="no_perm_dom", email="x@x.com", password="x"
        )
        serializer = DomiciliarioSerializer(data={"nombre": "X", "activo": True})
        with pytest.raises(DomiciliarioPermissionError):
            DomiciliarioService.create_domiciliario(user, serializer)

    def test_actualizar_ok(self):
        user = _user_con_perms("change_domiciliario")
        instance = DomiciliarioFactory(nombre="Viejo", telefono="300")
        serializer = DomiciliarioSerializer(
            instance,
            data={"nombre": "Nuevo Nombre", "telefono": "3012223344", "activo": True},
            partial=True,
        )
        result = DomiciliarioService.update_domiciliario(user, serializer)
        assert result["data"]["nombre"] == "Nuevo Nombre"
        instance.refresh_from_db()
        assert instance.telefono == "3012223344"

    def test_eliminar_ok(self):
        user = _user_con_perms("delete_domiciliario")
        instance = DomiciliarioFactory()
        pk = instance.id
        result = DomiciliarioService.delete_domiciliario(user, pk)
        assert "eliminado" in result["message"].lower()
        assert not Domiciliario.objects.filter(id=pk).exists()

    def test_eliminar_inexistente(self):
        user = _user_con_perms("delete_domiciliario")
        with pytest.raises(DomiciliarioNotFoundError):
            DomiciliarioService.delete_domiciliario(user, 999999)

    def test_eliminar_en_uso(self):
        user = _user_con_perms("delete_domiciliario")
        instance = DomiciliarioFactory()
        DocumentoFactory(domiciliario=instance, domicilio_activo=True)
        with pytest.raises(DomiciliarioInUseError):
            DomiciliarioService.delete_domiciliario(user, instance.id)
