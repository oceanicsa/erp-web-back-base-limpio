"""
Pruebas unitarias para el servicio de Secciones POS (Bodega).
"""

import pytest
from django.contrib.auth.models import Permission

from ewoa.core.utils.validators import normalizar_descripcion
from ewoa.inventory.tests.factories import BodegaFactory
from ewoa.pos.errors.errores_seccion_bodega import (
    PosSeccionBodegaBodegaInactivaError,
    PosSeccionBodegaDatoInvalidoError,
    PosSeccionBodegaDescripcionDuplicadaError,
    PosSeccionBodegaEnUsoError,
    PosSeccionBodegaNotFoundError,
    PosSeccionBodegaPermissionError,
    PosSeccionBodegaRequiredFieldError,
)
from ewoa.pos.models.bodega_secciones import PosSeccionBodega
from ewoa.pos.services.seccion_bodega_services import PosSeccionBodegaService
from ewoa.pos.tests.factories import PosSeccionBodegaFactory, PosSeccionMesaFactory
from ewoa.users.tests.factories import UserFactory


def _create_user_with_seccion_bodega_permissions(*codenames: str):
    """Crear usuario con permisos de Sección Bodega POS."""
    user = UserFactory()
    for codename in codenames:
        perm = Permission.objects.get(codename=codename)
        user.user_permissions.add(perm)
    user.save()
    return user


@pytest.mark.django_db
@pytest.mark.unit
@pytest.mark.service
class TestPosSeccionBodegaServiceCreate:
    def test_cuando_se_adiciona_con_datos_validos_entonces_crea(self):
        user = _create_user_with_seccion_bodega_permissions("add_posseccionbodega")
        bodega = BodegaFactory(activo=True)
        descripcion = "Sección Cocina"
        capacidad = 5
        data = {
            "bodega": bodega.id,
            "descripcion": descripcion,
            "ubicacion": "A1",
            "capacidad_mesas": capacidad,
        }

        result = PosSeccionBodegaService.create_seccion(user, data)

        assert result["message"] == "Sección creada exitosamente"
        assert result["data"]["activo"] is True
        expected_desc = normalizar_descripcion(descripcion)
        assert result["data"]["descripcion"] == expected_desc
        assert "id" in result["data"]

        seccion = PosSeccionBodega.objects.get(id=result["data"]["id"])
        assert seccion.capacidad_mesas == capacidad

    @pytest.mark.parametrize(
        "data, campo",
        [
            ({"descripcion": "X", "capacidad_mesas": 0}, "bodega"),
            ({"bodega": 1, "capacidad_mesas": 0}, "descripcion"),
            ({"bodega": 1, "descripcion": "X"}, "capacidad_mesas"),
        ],
    )
    def test_cuando_faltan_datos_requeridos_entonces_error_secbod_004(
        self, data, campo
    ):
        user = _create_user_with_seccion_bodega_permissions("add_posseccionbodega")
        with pytest.raises(PosSeccionBodegaRequiredFieldError) as exc_info:
            PosSeccionBodegaService.create_seccion(user, data)

        assert exc_info.value.detail["errors"][0]["code"] == "SECBOD_004"
        assert exc_info.value.detail["errors"][0]["field"] == campo

    def test_cuando_capacidad_no_valida_entonces_error_secbod_006(self):
        user = _create_user_with_seccion_bodega_permissions("add_posseccionbodega")
        bodega = BodegaFactory(activo=True)
        data = {
            "bodega": bodega.id,
            "descripcion": "Sección Test",
            "capacidad_mesas": -1,
        }
        with pytest.raises(PosSeccionBodegaDatoInvalidoError) as exc_info:
            PosSeccionBodegaService.create_seccion(user, data)
        assert exc_info.value.detail["errors"][0]["code"] == "SECBOD_006"

    def test_cuando_bodega_inactiva_entonces_error_bod_007(self):
        user = _create_user_with_seccion_bodega_permissions("add_posseccionbodega")
        bodega = BodegaFactory(activo=False)
        data = {
            "bodega": bodega.id,
            "descripcion": "Sección Test",
            "capacidad_mesas": 0,
        }
        with pytest.raises(PosSeccionBodegaBodegaInactivaError) as exc_info:
            PosSeccionBodegaService.create_seccion(user, data)
        assert exc_info.value.detail["errors"][0]["code"] == "BOD_007"

    def test_cuando_seccion_duplicada_en_misma_bodega_entonces_error_secbod_002(self):
        user = _create_user_with_seccion_bodega_permissions("add_posseccionbodega")
        bodega = BodegaFactory(activo=True)
        descripcion = "Sección Duplicada"
        PosSeccionBodegaFactory(bodega=bodega, descripcion=descripcion)
        data = {
            "bodega": bodega.id,
            "descripcion": descripcion,
            "capacidad_mesas": 1,
        }
        with pytest.raises(PosSeccionBodegaDescripcionDuplicadaError) as exc_info:
            PosSeccionBodegaService.create_seccion(user, data)
        assert exc_info.value.detail["errors"][0]["code"] == "SECBOD_002"

    def test_cuando_bodega_no_existe_entonces_error_secbod_006(self):
        user = _create_user_with_seccion_bodega_permissions("add_posseccionbodega")
        data = {
            "bodega": 999999,
            "descripcion": "Sección Test",
            "capacidad_mesas": 0,
        }
        with pytest.raises(PosSeccionBodegaDatoInvalidoError) as exc_info:
            PosSeccionBodegaService.create_seccion(user, data)
        assert exc_info.value.detail["errors"][0]["code"] == "SECBOD_006"

    def test_cuando_se_adiciona_por_usuario_sin_permiso_entonces_error_secbod_001(self):
        user = UserFactory()
        bodega = BodegaFactory(activo=True)
        data = {"bodega": bodega.id, "descripcion": "X", "capacidad_mesas": 0}
        with pytest.raises(PosSeccionBodegaPermissionError) as exc_info:
            PosSeccionBodegaService.create_seccion(user, data)
        assert exc_info.value.detail["errors"][0]["code"] == "SECBOD_001"


@pytest.mark.django_db
@pytest.mark.unit
@pytest.mark.service
class TestPosSeccionBodegaServiceUpdate:
    def test_cuando_se_modifica_a_inactiva_entonces_queda_inactiva(self):
        user = _create_user_with_seccion_bodega_permissions("change_posseccionbodega")
        seccion = PosSeccionBodegaFactory(activo=True)
        data = {
            "bodega": seccion.bodega.id,
            "descripcion": seccion.descripcion,
            "ubicacion": seccion.ubicacion,
            "capacidad_mesas": seccion.capacidad_mesas,
            "activo": False,
        }
        result = PosSeccionBodegaService.update_seccion(user, seccion.id, data)
        assert result["data"]["activo"] is False
        seccion.refresh_from_db()
        assert seccion.activo is False

    def test_cuando_se_modifica_a_activa_entonces_queda_activa(self):
        user = _create_user_with_seccion_bodega_permissions("change_posseccionbodega")
        seccion = PosSeccionBodegaFactory(activo=False)
        data = {
            "bodega": seccion.bodega.id,
            "descripcion": seccion.descripcion,
            "ubicacion": seccion.ubicacion,
            "capacidad_mesas": seccion.capacidad_mesas,
            "activo": True,
        }
        result = PosSeccionBodegaService.update_seccion(user, seccion.id, data)
        assert result["data"]["activo"] is True

    def test_cuando_se_modifica_que_no_existe_entonces_error_secbod_003(self):
        user = _create_user_with_seccion_bodega_permissions("change_posseccionbodega")
        bodega = BodegaFactory(activo=True)
        data = {
            "bodega": bodega.id,
            "descripcion": "X",
            "ubicacion": None,
            "capacidad_mesas": 0,
            "activo": True,
        }
        with pytest.raises(PosSeccionBodegaNotFoundError) as exc_info:
            PosSeccionBodegaService.update_seccion(user, 999999, data)
        assert exc_info.value.detail["errors"][0]["code"] == "SECBOD_003"

    def test_cuando_se_modifica_por_usuario_sin_permiso_entonces_error_secbod_001(self):
        user = UserFactory()
        seccion = PosSeccionBodegaFactory()
        data = {
            "bodega": seccion.bodega.id,
            "descripcion": seccion.descripcion,
            "ubicacion": seccion.ubicacion,
            "capacidad_mesas": seccion.capacidad_mesas,
            "activo": True,
        }
        with pytest.raises(PosSeccionBodegaPermissionError) as exc_info:
            PosSeccionBodegaService.update_seccion(user, seccion.id, data)
        assert exc_info.value.detail["errors"][0]["code"] == "SECBOD_001"


@pytest.mark.django_db
@pytest.mark.unit
@pytest.mark.service
class TestPosSeccionBodegaServiceDelete:
    def test_cuando_se_elimina_entonces_se_elimina(self):
        user = _create_user_with_seccion_bodega_permissions("delete_posseccionbodega")
        seccion = PosSeccionBodegaFactory()
        result = PosSeccionBodegaService.delete_seccion(user, seccion.id)
        assert result["message"] == "Sección eliminada exitosamente"
        assert not PosSeccionBodega.objects.filter(id=seccion.id).exists()

    def test_cuando_se_elimina_en_uso_entonces_error_secbod_005(self):
        user = _create_user_with_seccion_bodega_permissions("delete_posseccionbodega")
        seccion = PosSeccionBodegaFactory()
        PosSeccionMesaFactory(seccion_bodega=seccion)
        with pytest.raises(PosSeccionBodegaEnUsoError) as exc_info:
            PosSeccionBodegaService.delete_seccion(user, seccion.id)
        assert exc_info.value.detail["errors"][0]["code"] == "SECBOD_005"

    def test_cuando_se_elimina_que_no_existe_entonces_error_secbod_003(self):
        user = _create_user_with_seccion_bodega_permissions("delete_posseccionbodega")
        with pytest.raises(PosSeccionBodegaNotFoundError) as exc_info:
            PosSeccionBodegaService.delete_seccion(user, 999999)
        assert exc_info.value.detail["errors"][0]["code"] == "SECBOD_003"

    def test_cuando_se_elimina_por_usuario_sin_permiso_entonces_error_secbod_001(self):
        user = UserFactory()
        seccion = PosSeccionBodegaFactory()
        with pytest.raises(PosSeccionBodegaPermissionError) as exc_info:
            PosSeccionBodegaService.delete_seccion(user, seccion.id)
        assert exc_info.value.detail["errors"][0]["code"] == "SECBOD_001"


@pytest.mark.django_db
@pytest.mark.unit
@pytest.mark.service
class TestPosSeccionBodegaServiceDeleteAll:
    def test_cuando_se_eliminan_masivamente_entonces_no_quedan_secciones(self):
        user = _create_user_with_seccion_bodega_permissions("delete_posseccionbodega")
        PosSeccionBodegaFactory()
        PosSeccionBodegaFactory()
        result = PosSeccionBodegaService.delete_all_secciones(user)
        assert result["data"]["eliminados"] == 2
        assert PosSeccionBodega.objects.count() == 0

    def test_cuando_delete_all_y_una_esta_en_uso_entonces_no_elimina_esa(self):
        user = _create_user_with_seccion_bodega_permissions("delete_posseccionbodega")
        seccion_en_uso = PosSeccionBodegaFactory()
        PosSeccionMesaFactory(seccion_bodega=seccion_en_uso)
        seccion_libre = PosSeccionBodegaFactory()

        result = PosSeccionBodegaService.delete_all_secciones(user)
        assert result["data"]["eliminados"] == 1
        assert result["data"]["no_eliminados"] == 1
        assert PosSeccionBodega.objects.filter(id=seccion_en_uso.id).exists()
        assert not PosSeccionBodega.objects.filter(id=seccion_libre.id).exists()

    def test_cuando_no_hay_secciones_entonces_retorna_cero(self):
        user = _create_user_with_seccion_bodega_permissions("delete_posseccionbodega")
        PosSeccionBodega.objects.all().delete()
        result = PosSeccionBodegaService.delete_all_secciones(user)
        assert result["data"]["eliminados"] == 0
        assert result["data"]["no_eliminados"] == 0

    def test_cuando_delete_all_por_usuario_sin_permiso_entonces_error_secbod_001(self):
        user = UserFactory()
        PosSeccionBodegaFactory()
        with pytest.raises(PosSeccionBodegaPermissionError) as exc_info:
            PosSeccionBodegaService.delete_all_secciones(user)
        assert exc_info.value.detail["errors"][0]["code"] == "SECBOD_001"
