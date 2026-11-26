"""Pruebas unitarias: consecutivo recibo ingreso POS."""

# pylint: disable=no-member

import pytest
from django.contrib.auth.models import Permission
from rest_framework.test import APIRequestFactory

from ewoa.inventory.tests.factories import BodegaFactory
from ewoa.pos.errors.errores_consecutivo_recibo_ingreso import (
    PosConsecutivoReciboIngresoConsecutivoInvalidoError,
    PosConsecutivoReciboIngresoDeleteAllError,
    PosConsecutivoReciboIngresoDuplicadoBodegaError,
    PosConsecutivoReciboIngresoNotFoundError,
    PosConsecutivoReciboIngresoPermissionError,
)
from ewoa.pos.errors.errores_seccion_bodega import PosSeccionBodegaBodegaInactivaError
from ewoa.pos.models.recibos_ingreso_egreso import PosConsecutivoReciboIngreso
from ewoa.pos.services.consecutivo_recibo_ingreso_services import (
    PosConsecutivoReciboIngresoService,
)
from ewoa.pos.tests.factories import PosConsecutivoReciboIngresoFactory
from ewoa.users.tests.factories import UserFactory


def _user_with_perms(*codenames: str):
    user = UserFactory()
    for c in codenames:
        perm = Permission.objects.get(codename=c)
        user.user_permissions.add(perm)
    user.save()
    return user


def _request_con_usuario(usuario):
    """Request mínimo para `DeleteAllService.delete_all_safe` (igual criterio que ciudades)."""
    factory = APIRequestFactory()
    solicitud = factory.post("/api/pos/consecutivo-recibo-ingreso/delete-all/")
    solicitud.user = usuario
    return solicitud


@pytest.mark.django_db
@pytest.mark.unit
class TestPosConsecutivoReciboIngresoCreate:
    def test_crea_ok(self):
        user = _user_with_perms("add_posconsecutivoreciboingreso")
        b = BodegaFactory(activo=True)
        out = PosConsecutivoReciboIngresoService.crear(
            user, {"bodega": b.id, "consecutivo": 0}
        )
        assert out["message"] == "Consecutivo creado exitosamente"
        assert out["data"]["bodega"] == b.id
        assert out["data"]["consecutivo"] == 0

    def test_sin_permiso_coning_001(self):
        user = UserFactory()
        b = BodegaFactory(activo=True)
        with pytest.raises(PosConsecutivoReciboIngresoPermissionError) as ex:
            PosConsecutivoReciboIngresoService.crear(
                user, {"bodega": b.id, "consecutivo": 1}
            )
        assert ex.value.detail["errors"][0]["code"] == "CONING_001"

    def test_bodega_duplicada_coning_002(self):
        user = _user_with_perms("add_posconsecutivoreciboingreso")
        b = BodegaFactory(activo=True)
        PosConsecutivoReciboIngresoFactory(bodega=b, consecutivo=0)
        with pytest.raises(PosConsecutivoReciboIngresoDuplicadoBodegaError) as ex:
            PosConsecutivoReciboIngresoService.crear(
                user, {"bodega": b.id, "consecutivo": 5}
            )
        assert ex.value.detail["errors"][0]["code"] == "CONING_002"

    def test_bodega_inactiva_bod_007(self):
        user = _user_with_perms("add_posconsecutivoreciboingreso")
        b = BodegaFactory(activo=False)
        with pytest.raises(PosSeccionBodegaBodegaInactivaError):
            PosConsecutivoReciboIngresoService.crear(
                user, {"bodega": b.id, "consecutivo": 0}
            )

    def test_consecutivo_negativo_coning_006(self):
        user = _user_with_perms("add_posconsecutivoreciboingreso")
        b = BodegaFactory(activo=True)
        with pytest.raises(PosConsecutivoReciboIngresoConsecutivoInvalidoError) as ex:
            PosConsecutivoReciboIngresoService.crear(
                user, {"bodega": b.id, "consecutivo": -1}
            )
        assert ex.value.detail["errors"][0]["code"] == "CONING_006"

    def test_consecutivo_decimal_no_entero_coning_006(self):
        user = _user_with_perms("add_posconsecutivoreciboingreso")
        b = BodegaFactory(activo=True)
        with pytest.raises(PosConsecutivoReciboIngresoConsecutivoInvalidoError):
            PosConsecutivoReciboIngresoService.crear(
                user, {"bodega": b.id, "consecutivo": "2.7"}
            )


@pytest.mark.django_db
@pytest.mark.unit
class TestPosConsecutivoReciboIngresoUpdateDelete:
    def test_modifica_no_existe_coning_003(self):
        user = _user_with_perms("change_posconsecutivoreciboingreso")
        with pytest.raises(PosConsecutivoReciboIngresoNotFoundError) as ex:
            PosConsecutivoReciboIngresoService.actualizar(
                user, 99999, {"consecutivo": 1}
            )
        assert ex.value.detail["errors"][0]["code"] == "CONING_003"

    def test_elimina_no_existe_coning_003(self):
        user = _user_with_perms("delete_posconsecutivoreciboingreso")
        with pytest.raises(PosConsecutivoReciboIngresoNotFoundError):
            PosConsecutivoReciboIngresoService.eliminar(user, 99999)

    def test_delete_all(self):
        user = _user_with_perms("delete_posconsecutivoreciboingreso")
        PosConsecutivoReciboIngresoFactory()
        PosConsecutivoReciboIngresoFactory()
        out = PosConsecutivoReciboIngresoService.delete_all(_request_con_usuario(user))
        assert out["data"]["eliminados"] >= 0

    def test_delete_all_sin_permiso(self):
        user = UserFactory()
        PosConsecutivoReciboIngresoFactory()
        with pytest.raises(PosConsecutivoReciboIngresoDeleteAllError):
            PosConsecutivoReciboIngresoService.delete_all(_request_con_usuario(user))

    def test_model_tomar_siguiente_y_decrementar_si_ultimo(self):
        b = BodegaFactory(activo=True)
        c = PosConsecutivoReciboIngresoFactory(bodega=b, consecutivo=3)
        siguiente = PosConsecutivoReciboIngreso.tomar_siguiente_consecutivo(b.id)
        assert siguiente == 4
        c.refresh_from_db()
        assert c.consecutivo == 4

        assert (
            PosConsecutivoReciboIngreso.decrementar_si_ultimo(
                bodega_id=b.id,
                numero_recibo_eliminado=3,
            )
            is False
        )
        c.refresh_from_db()
        assert c.consecutivo == 4

        assert (
            PosConsecutivoReciboIngreso.decrementar_si_ultimo(
                bodega_id=b.id,
                numero_recibo_eliminado=4,
            )
            is True
        )
        c.refresh_from_db()
        assert c.consecutivo == 3
