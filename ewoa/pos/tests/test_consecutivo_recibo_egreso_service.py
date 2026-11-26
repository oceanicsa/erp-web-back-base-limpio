"""Pruebas unitarias: consecutivo recibo egreso POS."""

# pylint: disable=no-member

import pytest
from django.contrib.auth.models import Permission
from rest_framework.test import APIRequestFactory

from ewoa.inventory.tests.factories import BodegaFactory
from ewoa.pos.errors.errores_consecutivo_recibo_egreso import (
    PosConsecutivoReciboEgresoConsecutivoInvalidoError,
    PosConsecutivoReciboEgresoDeleteAllError,
    PosConsecutivoReciboEgresoDuplicadoBodegaError,
    PosConsecutivoReciboEgresoNotFoundError,
    PosConsecutivoReciboEgresoPermissionError,
)
from ewoa.pos.errors.errores_seccion_bodega import PosSeccionBodegaBodegaInactivaError
from ewoa.pos.models.recibos_ingreso_egreso import PosConsecutivoReciboEgreso
from ewoa.pos.services.consecutivo_recibo_egreso_services import (
    PosConsecutivoReciboEgresoService,
)
from ewoa.pos.tests.factories import PosConsecutivoReciboEgresoFactory
from ewoa.users.tests.factories import UserFactory


def _user_with_perms(*codenames: str):
    user = UserFactory()
    for c in codenames:
        perm = Permission.objects.get(codename=c)
        user.user_permissions.add(perm)
    user.save()
    return user


def _request_con_usuario(usuario):
    factory = APIRequestFactory()
    solicitud = factory.post("/api/pos/consecutivo-recibo-egreso/delete-all/")
    solicitud.user = usuario
    return solicitud


@pytest.mark.django_db
@pytest.mark.unit
class TestPosConsecutivoReciboEgresoCreate:
    def test_crea_ok(self):
        user = _user_with_perms("add_posconsecutivoreciboegreso")
        b = BodegaFactory(activo=True)
        out = PosConsecutivoReciboEgresoService.crear(
            user, {"bodega": b.id, "consecutivo": 0}
        )
        assert out["message"] == "Consecutivo creado exitosamente"
        assert out["data"]["bodega"] == b.id
        assert out["data"]["consecutivo"] == 0

    def test_sin_permiso_conegr_001(self):
        user = UserFactory()
        b = BodegaFactory(activo=True)
        with pytest.raises(PosConsecutivoReciboEgresoPermissionError) as ex:
            PosConsecutivoReciboEgresoService.crear(
                user, {"bodega": b.id, "consecutivo": 1}
            )
        assert ex.value.detail["errors"][0]["code"] == "CONEGR_001"

    def test_bodega_duplicada_conegr_002(self):
        user = _user_with_perms("add_posconsecutivoreciboegreso")
        b = BodegaFactory(activo=True)
        PosConsecutivoReciboEgresoFactory(bodega=b, consecutivo=0)
        with pytest.raises(PosConsecutivoReciboEgresoDuplicadoBodegaError) as ex:
            PosConsecutivoReciboEgresoService.crear(
                user, {"bodega": b.id, "consecutivo": 5}
            )
        assert ex.value.detail["errors"][0]["code"] == "CONEGR_002"

    def test_bodega_inactiva_bod_007(self):
        user = _user_with_perms("add_posconsecutivoreciboegreso")
        b = BodegaFactory(activo=False)
        with pytest.raises(PosSeccionBodegaBodegaInactivaError):
            PosConsecutivoReciboEgresoService.crear(
                user, {"bodega": b.id, "consecutivo": 0}
            )

    def test_consecutivo_negativo_conegr_006(self):
        user = _user_with_perms("add_posconsecutivoreciboegreso")
        b = BodegaFactory(activo=True)
        with pytest.raises(PosConsecutivoReciboEgresoConsecutivoInvalidoError) as ex:
            PosConsecutivoReciboEgresoService.crear(
                user, {"bodega": b.id, "consecutivo": -1}
            )
        assert ex.value.detail["errors"][0]["code"] == "CONEGR_006"

    def test_consecutivo_decimal_no_entero_conegr_006(self):
        user = _user_with_perms("add_posconsecutivoreciboegreso")
        b = BodegaFactory(activo=True)
        with pytest.raises(PosConsecutivoReciboEgresoConsecutivoInvalidoError):
            PosConsecutivoReciboEgresoService.crear(
                user, {"bodega": b.id, "consecutivo": "2.7"}
            )


@pytest.mark.django_db
@pytest.mark.unit
class TestPosConsecutivoReciboEgresoUpdateDelete:
    def test_modifica_no_existe_conegr_003(self):
        user = _user_with_perms("change_posconsecutivoreciboegreso")
        with pytest.raises(PosConsecutivoReciboEgresoNotFoundError) as ex:
            PosConsecutivoReciboEgresoService.actualizar(
                user, 99999, {"consecutivo": 1}
            )
        assert ex.value.detail["errors"][0]["code"] == "CONEGR_003"

    def test_elimina_no_existe_conegr_003(self):
        user = _user_with_perms("delete_posconsecutivoreciboegreso")
        with pytest.raises(PosConsecutivoReciboEgresoNotFoundError):
            PosConsecutivoReciboEgresoService.eliminar(user, 99999)

    def test_delete_all(self):
        user = _user_with_perms("delete_posconsecutivoreciboegreso")
        PosConsecutivoReciboEgresoFactory()
        PosConsecutivoReciboEgresoFactory()
        out = PosConsecutivoReciboEgresoService.delete_all(_request_con_usuario(user))
        assert out["data"]["eliminados"] >= 0

    def test_delete_all_sin_permiso(self):
        user = UserFactory()
        PosConsecutivoReciboEgresoFactory()
        with pytest.raises(PosConsecutivoReciboEgresoDeleteAllError):
            PosConsecutivoReciboEgresoService.delete_all(_request_con_usuario(user))

    def test_model_tomar_siguiente_y_decrementar_si_ultimo(self):
        b = BodegaFactory(activo=True)
        c = PosConsecutivoReciboEgresoFactory(bodega=b, consecutivo=3)
        siguiente = PosConsecutivoReciboEgreso.tomar_siguiente_consecutivo(b.id)
        assert siguiente == 4
        c.refresh_from_db()
        assert c.consecutivo == 4

        assert (
            PosConsecutivoReciboEgreso.decrementar_si_ultimo(
                bodega_id=b.id,
                numero_recibo_eliminado=3,
            )
            is False
        )
        c.refresh_from_db()
        assert c.consecutivo == 4

        assert (
            PosConsecutivoReciboEgreso.decrementar_si_ultimo(
                bodega_id=b.id,
                numero_recibo_eliminado=4,
            )
            is True
        )
        c.refresh_from_db()
        assert c.consecutivo == 3
