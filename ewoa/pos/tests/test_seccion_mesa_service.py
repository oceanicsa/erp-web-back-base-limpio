"""
Pruebas unitarias para el servicio de Secciones Mesa POS.
"""

from unittest.mock import patch

import pytest
from django.contrib.auth.models import Permission

from ewoa.core.utils.validators import normalizar_descripcion
from ewoa.inventory.tests.factories import BodegaFactory, DocumentoFactory
from ewoa.pos.errors.errores_seccion_bodega import (
    PosSeccionBodegaBodegaInactivaError,
    PosSeccionBodegaNotFoundError,
)
from ewoa.pos.errors.errores_seccion_mesa import (
    PosSeccionMesaDatoInvalidoError,
    PosSeccionMesaDescripcionDuplicadaError,
    PosSeccionMesaEnUsoError,
    PosSeccionMesaNotFoundError,
    PosSeccionMesaPermissionError,
    PosSeccionMesaRequiredFieldError,
)
from ewoa.pos.models.bodega_secciones import PosSeccionMesa
from ewoa.pos.services.seccion_mesa_services import PosSeccionMesaService
from ewoa.pos.tests.factories import PosSeccionBodegaFactory, PosSeccionMesaFactory
from ewoa.users.tests.factories import UserFactory


def _create_user_with_mesa_permissions(*codenames: str):
    user = UserFactory()
    for codename in codenames:
        perm = Permission.objects.get(codename=codename)
        user.user_permissions.add(perm)
    user.save()
    return user


@pytest.mark.django_db
@pytest.mark.unit
@pytest.mark.service
class TestPosSeccionMesaServiceCreate:
    def test_cuando_se_adiciona_mesa_con_datos_validos_entonces_crea(self):
        user = _create_user_with_mesa_permissions("add_posseccionmesa")
        seccion = PosSeccionBodegaFactory(activo=True)
        data = {
            "seccion": seccion.id,
            "descripcion": "Mesa A",
            "capacidad": 4,
        }

        result = PosSeccionMesaService.create_mesa(user, data)

        assert result["message"] == "Mesa creada exitosamente"
        assert result["data"]["activo"] is True
        assert result["data"]["seccion"] == seccion.id
        assert result["data"]["descripcion"] == "Mesa A"
        assert result["data"]["capacidad"] == 4
        assert "id" in result["data"]

    def test_cuando_faltan_seccion_o_descripcion_entonces_error_messec_004(self):
        user = _create_user_with_mesa_permissions("add_posseccionmesa")
        with pytest.raises(PosSeccionMesaRequiredFieldError) as exc_info:
            PosSeccionMesaService.create_mesa(
                user, {"descripcion": "Mesa A", "capacidad": 1}
            )
        assert exc_info.value.detail["errors"][0]["code"] == "MESSEC_004"
        assert exc_info.value.detail["errors"][0]["field"] == "seccion"

        with pytest.raises(PosSeccionMesaRequiredFieldError) as exc_info2:
            PosSeccionMesaService.create_mesa(user, {"seccion": 1, "capacidad": 1})
        assert exc_info2.value.detail["errors"][0]["code"] == "MESSEC_004"
        assert exc_info2.value.detail["errors"][0]["field"] == "descripcion"

    def test_cuando_capacidad_no_valida_entonces_error_messec_006(self):
        user = _create_user_with_mesa_permissions("add_posseccionmesa")
        seccion = PosSeccionBodegaFactory(activo=True)
        with pytest.raises(PosSeccionMesaDatoInvalidoError) as exc_info:
            PosSeccionMesaService.create_mesa(
                user,
                {"seccion": seccion.id, "descripcion": "Mesa A", "capacidad": -1},
            )
        assert exc_info.value.detail["errors"][0]["code"] == "MESSEC_006"
        assert exc_info.value.detail["errors"][0]["field"] == "capacidad"

    def test_cuando_seccion_inactiva_entonces_error_bod_007(self):
        user = _create_user_with_mesa_permissions("add_posseccionmesa")
        seccion = PosSeccionBodegaFactory(activo=False)
        with pytest.raises(PosSeccionBodegaBodegaInactivaError) as exc_info:
            PosSeccionMesaService.create_mesa(
                user,
                {"seccion": seccion.id, "descripcion": "Mesa A", "capacidad": 0},
            )
        assert exc_info.value.detail["errors"][0]["code"] == "BOD_007"

    def test_cuando_se_agrega_duplicada_entonces_error_messec_002(self):
        user = _create_user_with_mesa_permissions("add_posseccionmesa")
        seccion = PosSeccionBodegaFactory(activo=True)
        PosSeccionMesaFactory(seccion_bodega=seccion, descripcion="Mesa X")
        with pytest.raises(PosSeccionMesaDescripcionDuplicadaError) as exc_info:
            PosSeccionMesaService.create_mesa(
                user,
                {"seccion": seccion.id, "descripcion": "Mesa X", "capacidad": 1},
            )
        assert exc_info.value.detail["errors"][0]["code"] == "MESSEC_002"

    def test_cuando_seccion_no_existe_entonces_error_messec_006(self):
        user = _create_user_with_mesa_permissions("add_posseccionmesa")
        with pytest.raises(PosSeccionMesaDatoInvalidoError) as exc_info:
            PosSeccionMesaService.create_mesa(
                user,
                {"seccion": 999999, "descripcion": "Mesa A", "capacidad": 1},
            )
        assert exc_info.value.detail["errors"][0]["code"] == "MESSEC_006"
        assert exc_info.value.detail["errors"][0]["field"] == "seccion"

    def test_cuando_sin_permiso_entonces_error_messec_001(self):
        user = UserFactory()
        seccion = PosSeccionBodegaFactory(activo=True)
        with pytest.raises(PosSeccionMesaPermissionError) as exc_info:
            PosSeccionMesaService.create_mesa(
                user,
                {"seccion": seccion.id, "descripcion": "Mesa A", "capacidad": 1},
            )
        assert exc_info.value.detail["errors"][0]["code"] == "MESSEC_001"


@pytest.mark.django_db
@pytest.mark.unit
@pytest.mark.service
class TestPosSeccionMesaServiceUpdate:
    def test_cuando_se_modifica_a_inactiva_entonces_queda_inactiva(self):
        user = _create_user_with_mesa_permissions("change_posseccionmesa")
        mesa = PosSeccionMesaFactory(activo=True)
        seccion = PosSeccionBodegaFactory(activo=True)
        data = {
            "seccion": seccion.id,
            "descripcion": mesa.descripcion,
            "capacidad": mesa.capacidad,
            "activo": False,
        }
        PosSeccionMesaService.update_mesa(user, mesa.id, data)
        mesa.refresh_from_db()
        assert mesa.activo is False

    def test_cuando_se_modifica_que_no_existe_entonces_error_messec_003(self):
        user = _create_user_with_mesa_permissions("change_posseccionmesa")
        seccion = PosSeccionBodegaFactory(activo=True)
        with pytest.raises(PosSeccionMesaNotFoundError) as exc_info:
            PosSeccionMesaService.update_mesa(
                user,
                999999,
                {
                    "seccion": seccion.id,
                    "descripcion": "Mesa X",
                    "capacidad": 0,
                    "activo": True,
                },
            )
        assert exc_info.value.detail["errors"][0]["code"] == "MESSEC_003"

    def test_cuando_sin_permiso_entonces_error_messec_001(self):
        user = UserFactory()
        mesa = PosSeccionMesaFactory()
        data = {
            "seccion": mesa.seccion_bodega.id,
            "descripcion": mesa.descripcion,
            "capacidad": mesa.capacidad,
            "activo": True,
        }
        with pytest.raises(PosSeccionMesaPermissionError) as exc_info:
            PosSeccionMesaService.update_mesa(user, mesa.id, data)
        assert exc_info.value.detail["errors"][0]["code"] == "MESSEC_001"


@pytest.mark.django_db
@pytest.mark.unit
@pytest.mark.service
class TestPosSeccionMesaServiceDelete:
    @patch(
        "ewoa.pos.services.seccion_mesa_services.PosSeccionMesaService._validate_mesa_not_in_use",
        return_value=None,
    )
    def test_cuando_se_elimina_entonces_se_elimina(self, _mock_no_en_uso):
        user = _create_user_with_mesa_permissions("delete_posseccionmesa")
        mesa = PosSeccionMesaFactory()
        PosSeccionMesaService.delete_mesa(user, mesa.id)
        assert not PosSeccionMesa.objects.filter(id=mesa.id).exists()

    def test_cuando_sin_permiso_entonces_error_messec_001(self):
        user = UserFactory()
        mesa = PosSeccionMesaFactory()
        with pytest.raises(PosSeccionMesaPermissionError) as exc_info:
            PosSeccionMesaService.delete_mesa(user, mesa.id)
        assert exc_info.value.detail["errors"][0]["code"] == "MESSEC_001"

    def test_cuando_no_existe_entonces_error_messec_003(self):
        user = _create_user_with_mesa_permissions("delete_posseccionmesa")
        with pytest.raises(PosSeccionMesaNotFoundError) as exc_info:
            PosSeccionMesaService.delete_mesa(user, 999999)
        assert exc_info.value.detail["errors"][0]["code"] == "MESSEC_003"

    def test_cuando_en_uso_entonces_error_messec_005(self):
        user = _create_user_with_mesa_permissions("delete_posseccionmesa")
        mesa = PosSeccionMesaFactory()
        DocumentoFactory(mesa_id=mesa.id)
        with pytest.raises(PosSeccionMesaEnUsoError) as exc_info:
            PosSeccionMesaService.delete_mesa(user, mesa.id)
        assert exc_info.value.detail["errors"][0]["code"] == "MESSEC_005"


@pytest.mark.django_db
@pytest.mark.unit
@pytest.mark.service
class TestPosSeccionMesaServiceDeleteAll:
    def test_cuando_se_eliminan_masivamente_entonces_no_quedan_mesas(self):
        user = _create_user_with_mesa_permissions("delete_posseccionmesa")
        PosSeccionMesaFactory()
        PosSeccionMesaFactory()
        result = PosSeccionMesaService.delete_all_mesas(user)
        assert result["data"]["eliminados"] == 2
        assert PosSeccionMesa.objects.count() == 0

    def test_cuando_no_hay_mesas_retorna_cero(self):
        user = _create_user_with_mesa_permissions("delete_posseccionmesa")
        PosSeccionMesa.objects.all().delete()
        result = PosSeccionMesaService.delete_all_mesas(user)
        assert result["data"]["eliminados"] == 0
        assert result["data"]["no_eliminados"] == 0

    def test_cuando_sin_permiso_entonces_error_messec_001(self):
        user = UserFactory()
        PosSeccionMesaFactory()
        with pytest.raises(PosSeccionMesaPermissionError) as exc_info:
            PosSeccionMesaService.delete_all_mesas(user)
        assert exc_info.value.detail["errors"][0]["code"] == "MESSEC_001"


@pytest.mark.django_db
@pytest.mark.unit
@pytest.mark.service
class TestPosSeccionMesaServiceListGet:
    def test_list_cuando_no_envia_filtros_entonces_retorna_todas(self):
        user = _create_user_with_mesa_permissions("view_posseccionmesa")
        mesa_1 = PosSeccionMesaFactory()
        mesa_2 = PosSeccionMesaFactory()

        result = PosSeccionMesaService.list_mesas(user, None)
        returned_ids = {m["id"] for m in result["data"]}
        assert mesa_1.id in returned_ids
        assert mesa_2.id in returned_ids

    def test_list_con_paginacion_solo_serializa_un_slice(self):
        user = _create_user_with_mesa_permissions("view_posseccionmesa")
        PosSeccionMesaFactory()
        PosSeccionMesaFactory()
        result = PosSeccionMesaService.list_mesas(user, None, page=1, page_size=1)
        assert len(result["data"]) == 1
        assert "pagination" in result
        assert result["pagination"]["page_size"] == 1
        assert result["pagination"]["count"] >= 2

    def test_list_si_bodega_entonces_retorna_mesas_de_la_bodega(self):
        user = _create_user_with_mesa_permissions("view_posseccionmesa")
        bodega = BodegaFactory()

        seccion_1 = PosSeccionBodegaFactory(bodega=bodega)
        seccion_2 = PosSeccionBodegaFactory(bodega=bodega)

        mesa_1 = PosSeccionMesaFactory(seccion_bodega=seccion_1, descripcion="Mesa 1")
        mesa_2 = PosSeccionMesaFactory(seccion_bodega=seccion_2, descripcion="Mesa 2")

        result = PosSeccionMesaService.list_mesas(
            user,
            None,
            bodega_id=bodega.id,
        )

        returned_ids = {m["id"] for m in result["data"]}
        assert mesa_1.id in returned_ids
        assert mesa_2.id in returned_ids

    def test_list_cuando_seccion_no_existe_entonces_error_sec_bod_003(self):
        user = _create_user_with_mesa_permissions("view_posseccionmesa")
        with pytest.raises(PosSeccionBodegaNotFoundError) as exc_info:
            PosSeccionMesaService.list_mesas(user, seccion_id=999999)
        assert exc_info.value.detail["errors"][0]["code"] == "SECBOD_003"

    def test_list_si_seccion_inactiva_retorna_mesas(self):
        user = _create_user_with_mesa_permissions("view_posseccionmesa")
        seccion = PosSeccionBodegaFactory(activo=False)
        mesa = PosSeccionMesaFactory(seccion_bodega=seccion)
        result = PosSeccionMesaService.list_mesas(user, seccion_id=seccion.id)
        assert result["data"][0]["id"] == mesa.id

    def test_get_cuando_no_existe_entonces_messec_003(self):
        user = _create_user_with_mesa_permissions("view_posseccionmesa")
        with pytest.raises(PosSeccionMesaNotFoundError) as exc_info:
            PosSeccionMesaService.get_mesa_by_id(user, 999999)
        assert exc_info.value.detail["errors"][0]["code"] == "MESSEC_003"


@pytest.mark.django_db
@pytest.mark.unit
@pytest.mark.service
class TestPosSeccionMesaServiceAutoCreate:
    def test_cuando_no_hay_mesas_entonces_crea_hasta_capacidad_mesas(self):
        user = _create_user_with_mesa_permissions("add_posseccionmesa")
        seccion = PosSeccionBodegaFactory(
            activo=True, capacidad_mesas=3, prefijo="Mesa"
        )

        result = PosSeccionMesaService.crear_mesas_automaticas(
            user, {"seccion": seccion.id, "capacidad_mesa": 0}
        )

        assert result["data"]["creadas"] == 3
        assert PosSeccionMesa.objects.filter(seccion_bodega=seccion).count() == 3

        expected_1 = normalizar_descripcion("Mesa1")
        expected_2 = normalizar_descripcion("Mesa2")
        expected_3 = normalizar_descripcion("Mesa3")

        assert PosSeccionMesa.objects.filter(
            seccion_bodega=seccion, descripcion__iexact=expected_1
        ).exists()
        assert PosSeccionMesa.objects.filter(
            seccion_bodega=seccion, descripcion__iexact=expected_2
        ).exists()
        assert PosSeccionMesa.objects.filter(
            seccion_bodega=seccion, descripcion__iexact=expected_3
        ).exists()

    def test_cuando_existen_mesas_entonces_crea_solo_faltantes(self):
        user = _create_user_with_mesa_permissions("add_posseccionmesa")
        seccion = PosSeccionBodegaFactory(
            activo=True, capacidad_mesas=3, prefijo="Mesa"
        )
        PosSeccionMesaFactory(seccion_bodega=seccion, descripcion="Mesa2")

        result = PosSeccionMesaService.crear_mesas_automaticas(
            user, {"seccion": seccion.id, "capacidad_mesa": 0}
        )

        assert result["data"]["creadas"] == 2
        assert PosSeccionMesa.objects.filter(seccion_bodega=seccion).count() == 3

    def test_cuando_seccion_inactiva_entonces_error(self):
        user = _create_user_with_mesa_permissions("add_posseccionmesa")
        seccion = PosSeccionBodegaFactory(
            activo=False, capacidad_mesas=3, prefijo="Mesa"
        )

        with pytest.raises(PosSeccionBodegaBodegaInactivaError) as exc_info:
            PosSeccionMesaService.crear_mesas_automaticas(
                user, {"seccion": seccion.id, "capacidad_mesa": 0}
            )
        assert exc_info.value.detail["errors"][0]["code"] == "BOD_007"
