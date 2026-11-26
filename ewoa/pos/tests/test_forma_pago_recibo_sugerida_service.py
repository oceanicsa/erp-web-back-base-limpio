"""Pruebas unitarias: sugerencia forma de pago recibos POS."""

# pylint: disable=no-member

import pytest
from django.contrib.auth.models import Permission
from django.utils import timezone

from ewoa.common.tests.factories import TerceroFactory, VendedoresFactory
from ewoa.inventory.tests.factories import BodegaFactory, FormaDePagoFactory
from ewoa.pos.errors.errores_forma_pago_sugerida import (
    PosFormaPagoSugeridaNotFoundError,
    PosFormaPagoSugeridaPermissionError,
    PosFormaPagoSugeridaTipoReciboInvalidoError,
)
from ewoa.pos.services.forma_pago_recibo_sugerida_service import (
    FormaPagoReciboSugeridaService,
)
from ewoa.pos.tests.factories import PosReciboEgresoFactory, PosReciboIngresoFactory
from ewoa.users.tests.factories import UserFactory


def _user_with_perms(*codenames: str):
    user = UserFactory()
    for c in codenames:
        perm = Permission.objects.get(codename=c)
        user.user_permissions.add(perm)
    user.save()
    return user


@pytest.mark.django_db
@pytest.mark.unit
class TestFormaPagoReciboSugeridaIngreso:
    def test_desde_forma_predeterminada_tercero(self):
        fp = FormaDePagoFactory(activo=True)
        t = TerceroFactory(activo=True, forma_de_pago_predeterminada=fp)
        user = _user_with_perms("view_posreciboingreso")

        out = FormaPagoReciboSugeridaService.sugerir(user, t.id, "ingreso")

        assert out["message"] == "Se encontró una forma de pago sugerida"
        assert out["data"]["forma_de_pago"] == fp.id
        assert out["data"]["forma_de_pago_desc"] == fp.descripcion

    def test_predeterminada_tiene_prioridad_sobre_recibo(self):
        fp_maestro = FormaDePagoFactory(activo=True)
        fp_recibo = FormaDePagoFactory(activo=True)
        t = TerceroFactory(activo=True, forma_de_pago_predeterminada=fp_maestro)
        user = _user_with_perms("view_posreciboingreso")
        b = BodegaFactory(activo=True)
        v = VendedoresFactory(activo=True)

        PosReciboIngresoFactory(
            bodega=b,
            tercero=t,
            vendedor=v,
            forma_de_pago=fp_recibo,
            numero=1,
        )

        out = FormaPagoReciboSugeridaService.sugerir(user, t.id, "ingreso")

        assert out["data"]["forma_de_pago"] == fp_maestro.id

    def test_sin_predeterminada_usa_ultimo_recibo(self):
        fp = FormaDePagoFactory(activo=True)
        t = TerceroFactory(activo=True, forma_de_pago_predeterminada=None)
        user = _user_with_perms("view_posreciboingreso")
        b = BodegaFactory(activo=True)
        v = VendedoresFactory(activo=True)

        PosReciboIngresoFactory(
            bodega=b,
            tercero=t,
            vendedor=v,
            forma_de_pago=fp,
            numero=1,
        )

        out = FormaPagoReciboSugeridaService.sugerir(user, t.id, "ingreso")
        assert out["data"]["forma_de_pago"] == fp.id

    def test_ultimo_por_created_at(self):
        t = TerceroFactory(activo=True, forma_de_pago_predeterminada=None)
        user = _user_with_perms("view_posreciboingreso")
        b = BodegaFactory(activo=True)
        v = VendedoresFactory(activo=True)
        fp1 = FormaDePagoFactory(activo=True)
        fp2 = FormaDePagoFactory(activo=True)

        r1 = PosReciboIngresoFactory(
            bodega=b,
            tercero=t,
            vendedor=v,
            forma_de_pago=fp1,
            numero=1,
        )
        r2 = PosReciboIngresoFactory(
            bodega=b,
            tercero=t,
            vendedor=v,
            forma_de_pago=fp2,
            numero=2,
        )
        r1.created_at = timezone.now() - timezone.timedelta(days=1)
        r1.save(update_fields=["created_at"])
        r2.created_at = timezone.now()
        r2.save(update_fields=["created_at"])

        out = FormaPagoReciboSugeridaService.sugerir(user, t.id, "ingreso")
        assert out["data"]["forma_de_pago"] == fp2.id


@pytest.mark.django_db
@pytest.mark.unit
class TestFormaPagoReciboSugeridaEgreso:
    def test_desde_forma_proveedor_tercero(self):
        fp = FormaDePagoFactory(activo=True)
        t = TerceroFactory(activo=True, forma_de_pago_proveedor=fp)
        user = _user_with_perms("view_posreciboegreso")

        out = FormaPagoReciboSugeridaService.sugerir(user, t.id, "egreso")

        assert out["data"]["forma_de_pago"] == fp.id

    def test_desde_ultimo_recibo_egreso(self):
        t = TerceroFactory(activo=True, forma_de_pago_proveedor=None)
        fp = FormaDePagoFactory(activo=True)
        user = _user_with_perms("view_posreciboegreso")
        b = BodegaFactory(activo=True)
        v = VendedoresFactory(activo=True)
        PosReciboEgresoFactory(
            bodega=b,
            tercero=t,
            vendedor=v,
            forma_de_pago=fp,
        )

        out = FormaPagoReciboSugeridaService.sugerir(user, t.id, "egreso")
        assert out["data"]["forma_de_pago"] == fp.id


@pytest.mark.django_db
@pytest.mark.unit
class TestFormaPagoReciboSugeridaErrores:
    def test_sin_permiso_ingreso(self):
        user = UserFactory()
        t = TerceroFactory(activo=True)
        with pytest.raises(PosFormaPagoSugeridaPermissionError):
            FormaPagoReciboSugeridaService.sugerir(user, t.id, "ingreso")

    def test_sin_permiso_egreso(self):
        user = _user_with_perms("view_posreciboingreso")
        t = TerceroFactory(activo=True)
        with pytest.raises(PosFormaPagoSugeridaPermissionError):
            FormaPagoReciboSugeridaService.sugerir(user, t.id, "egreso")

    def test_tipo_recibo_invalido(self):
        user = _user_with_perms("view_posreciboingreso")
        t = TerceroFactory(activo=True)
        with pytest.raises(PosFormaPagoSugeridaTipoReciboInvalidoError):
            FormaPagoReciboSugeridaService.sugerir(user, t.id, "otro")

    def test_404_sin_datos(self):
        t = TerceroFactory(activo=True)
        t.forma_de_pago_predeterminada = None
        t.forma_de_pago_proveedor = None
        t.save()
        user = _user_with_perms("view_posreciboingreso", "view_posreciboegreso")

        with pytest.raises(PosFormaPagoSugeridaNotFoundError):
            FormaPagoReciboSugeridaService.sugerir(user, t.id, "ingreso")

    def test_forma_predeterminada_inactiva_caen_a_recibo(self):
        fp_inactiva = FormaDePagoFactory(activo=False)
        fp_recibo = FormaDePagoFactory(activo=True)
        t = TerceroFactory(activo=True, forma_de_pago_predeterminada=fp_inactiva)
        user = _user_with_perms("view_posreciboingreso")
        b = BodegaFactory(activo=True)
        v = VendedoresFactory(activo=True)
        PosReciboIngresoFactory(
            bodega=b,
            tercero=t,
            vendedor=v,
            forma_de_pago=fp_recibo,
        )

        out = FormaPagoReciboSugeridaService.sugerir(user, t.id, "ingreso")
        assert out["data"]["forma_de_pago"] == fp_recibo.id
