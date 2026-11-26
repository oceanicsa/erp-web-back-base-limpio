"""Pruebas unitarias: recibo ingreso POS."""

# pylint: disable=no-member

from decimal import Decimal
from unittest.mock import MagicMock

import pytest
from django.contrib.auth.models import Permission
from django.utils import timezone

from ewoa.common.models.periodo import EstadoPeriodoChoices, Periodo
from ewoa.common.tests.factories import TerceroFactory, VendedoresFactory
from ewoa.inventory.errors.errores_documento import DocumentoInvalidDataError
from ewoa.inventory.tests.factories import BodegaFactory, FormaDePagoFactory
from ewoa.pos.errors.errores_recibo_ingreso import (
    PosReciboIngresoAnuladoNoEditableError,
    PosReciboIngresoNotFoundError,
    PosReciboIngresoNumeroDuplicadoError,
    PosReciboIngresoPermissionError,
    PosReciboIngresoRequiredFieldError,
    PosReciboIngresoValorInvalidoError,
)
from ewoa.pos.models.control_diario import PosControlDiario
from ewoa.pos.models.recibos_ingreso_egreso import PosReciboIngreso
from ewoa.pos.services.recibo_ingreso_services import PosReciboIngresoService
from ewoa.pos.tests.factories import (
    PosConsecutivoReciboIngresoFactory,
    PosReciboIngresoFactory,
)
from ewoa.users.tests.factories import UserFactory


def _user_with_perms(*codenames: str):
    user = UserFactory()
    for c in codenames:
        perm = Permission.objects.get(codename=c)
        user.user_permissions.add(perm)
    user.save()
    return user


def _periodo_abierto_hoy():
    d = timezone.localdate()
    Periodo.objects.update_or_create(
        anio=d.year,
        mes=d.month,
        defaults={"estado": EstadoPeriodoChoices.ABIERTO},
    )


def _control_aperturado_bodega(bodega, *, usuario, fecha=None):
    d = fecha or timezone.localdate()
    return PosControlDiario.objects.create(
        fecha=d,
        bodega=bodega,
        esta_aperturado=True,
        base_inicial=Decimal("0"),
        usuario_aperturo=usuario,
    )


def _payload_base(bodega, tercero, vendedor, forma):
    return {
        "bodega": bodega.id,
        "tercero": tercero.id,
        "vendedor": vendedor.id,
        "forma_de_pago": forma.id,
        "valor": 100,
        "observaciones": "nota",
    }


@pytest.mark.django_db
@pytest.mark.unit
class TestPosReciboIngresoCreate:
    def test_crea_incrementa_consecutivo_y_fecha_operativa(self):
        _periodo_abierto_hoy()
        user = _user_with_perms("add_posreciboingreso")
        b = BodegaFactory(activo=True)
        cons = PosConsecutivoReciboIngresoFactory(bodega=b, consecutivo=0)
        _control_aperturado_bodega(b, usuario=user)
        t = TerceroFactory(activo=True)
        v = VendedoresFactory(activo=True)
        fp = FormaDePagoFactory()
        data = _payload_base(b, t, v, fp)

        out = PosReciboIngresoService.create_recibo(user, data)
        assert out["message"] == "Recibo creado exitosamente"
        assert out["data"]["numero"] == 1
        assert out["data"]["fecha"] == timezone.localdate().isoformat()
        assert out["data"]["anulado"] is False
        cons.refresh_from_db()
        assert cons.consecutivo == 1

    def test_sin_consecutivo_crea_desde_cero(self):
        _periodo_abierto_hoy()
        user = _user_with_perms("add_posreciboingreso")
        b = BodegaFactory(activo=True)
        _control_aperturado_bodega(b, usuario=user)
        t = TerceroFactory(activo=True)
        v = VendedoresFactory(activo=True)
        fp = FormaDePagoFactory()
        data = _payload_base(b, t, v, fp)
        out = PosReciboIngresoService.create_recibo(user, data)
        assert out["data"]["numero"] == 1
        assert PosReciboIngreso.objects.filter(id=out["data"]["id"]).exists()

    def test_dia_cerrado_condia_007(self):
        user = _user_with_perms("add_posreciboingreso")
        b = BodegaFactory(activo=True)
        PosConsecutivoReciboIngresoFactory(bodega=b, consecutivo=0)
        d = timezone.localdate()
        Periodo.objects.update_or_create(
            anio=d.year,
            mes=d.month,
            defaults={"estado": EstadoPeriodoChoices.CERRADO},
        )
        _control_aperturado_bodega(b, usuario=user, fecha=d)
        t = TerceroFactory(activo=True)
        v = VendedoresFactory(activo=True)
        fp = FormaDePagoFactory()
        data = _payload_base(b, t, v, fp)
        with pytest.raises(DocumentoInvalidDataError) as ex:
            PosReciboIngresoService.create_recibo(user, data)
        assert ex.value.detail["errors"][0]["code"] == "CONDIA_007"

    def test_valor_decimal_recing_006(self):
        _periodo_abierto_hoy()
        user = _user_with_perms("add_posreciboingreso")
        b = BodegaFactory(activo=True)
        PosConsecutivoReciboIngresoFactory(bodega=b, consecutivo=0)
        _control_aperturado_bodega(b, usuario=user)
        t = TerceroFactory(activo=True)
        v = VendedoresFactory(activo=True)
        fp = FormaDePagoFactory()
        data = _payload_base(b, t, v, fp)
        data["valor"] = 10.5
        with pytest.raises(PosReciboIngresoValorInvalidoError):
            PosReciboIngresoService.create_recibo(user, data)

    def test_sin_permiso_recing_001(self):
        _periodo_abierto_hoy()
        user = UserFactory()
        b = BodegaFactory(activo=True)
        PosConsecutivoReciboIngresoFactory(bodega=b, consecutivo=0)
        _control_aperturado_bodega(b, usuario=user)
        t = TerceroFactory(activo=True)
        v = VendedoresFactory(activo=True)
        fp = FormaDePagoFactory()
        data = _payload_base(b, t, v, fp)
        with pytest.raises(PosReciboIngresoPermissionError) as ex:
            PosReciboIngresoService.create_recibo(user, data)
        assert ex.value.detail["errors"][0]["code"] == "RECING_001"


@pytest.mark.django_db
@pytest.mark.unit
class TestPosReciboIngresoUpdateAnularDelete:
    def _recibo_en_bd(self):
        _periodo_abierto_hoy()
        user = _user_with_perms("add_posreciboingreso")
        b = BodegaFactory(activo=True)
        PosConsecutivoReciboIngresoFactory(bodega=b, consecutivo=0)
        _control_aperturado_bodega(b, usuario=user)
        t = TerceroFactory(activo=True)
        v = VendedoresFactory(activo=True)
        fp = FormaDePagoFactory()
        out = PosReciboIngresoService.create_recibo(user, _payload_base(b, t, v, fp))
        rid = out["data"]["id"]
        return user, rid, b, t, v, fp

    def test_modifica_no_existe_recing_003(self):
        user = _user_with_perms("change_posreciboingreso")
        t = TerceroFactory(activo=True)
        v = VendedoresFactory(activo=True)
        fp = FormaDePagoFactory()
        with pytest.raises(PosReciboIngresoNotFoundError):
            PosReciboIngresoService.update_recibo(
                user,
                99999,
                {
                    "tercero": t.id,
                    "vendedor": v.id,
                    "forma_de_pago": fp.id,
                    "valor": 50,
                    "observaciones": "x",
                },
            )

    def test_anular_agrega_motivo_observaciones(self):
        _, rid, *_rest = self._recibo_en_bd()
        user = _user_with_perms("add_posreciboingreso", "change_posreciboingreso")
        out = PosReciboIngresoService.anular_recibo(user, rid, {"motivo": "error caja"})
        assert out["data"]["anulado"] is True
        assert "Motivo anulación: error caja" in out["data"]["observaciones"]

    def test_modificar_anulado_falla(self):
        _, rid, _, _, _, _ = self._recibo_en_bd()
        user = _user_with_perms(
            "add_posreciboingreso",
            "change_posreciboingreso",
        )
        PosReciboIngresoService.anular_recibo(user, rid, {"motivo": "x"})
        t2 = TerceroFactory(activo=True)
        v2 = VendedoresFactory(activo=True)
        fp2 = FormaDePagoFactory()
        with pytest.raises(PosReciboIngresoAnuladoNoEditableError):
            PosReciboIngresoService.update_recibo(
                user,
                rid,
                {
                    "tercero": t2.id,
                    "vendedor": v2.id,
                    "forma_de_pago": fp2.id,
                    "valor": 10,
                    "observaciones": "y",
                },
            )

    def test_eliminar_no_existe_recing_003(self):
        user = _user_with_perms("delete_posreciboingreso")
        with pytest.raises(PosReciboIngresoNotFoundError):
            PosReciboIngresoService.delete_recibo(user, 99999)

    def test_eliminar_ok(self):
        _, rid, *_rest = self._recibo_en_bd()
        user = _user_with_perms("delete_posreciboingreso")
        PosReciboIngresoService.delete_recibo(user, rid)
        assert not PosReciboIngreso.objects.filter(id=rid).exists()

    def test_eliminar_ultimo_decrementa_consecutivo(self):
        _periodo_abierto_hoy()
        user_add = _user_with_perms("add_posreciboingreso")
        user_del = _user_with_perms("delete_posreciboingreso")
        b = BodegaFactory(activo=True)
        cons = PosConsecutivoReciboIngresoFactory(bodega=b, consecutivo=0)
        _control_aperturado_bodega(b, usuario=user_add)
        t = TerceroFactory(activo=True)
        v = VendedoresFactory(activo=True)
        fp = FormaDePagoFactory()
        data = _payload_base(b, t, v, fp)
        r1 = PosReciboIngresoService.create_recibo(user_add, data)
        r2 = PosReciboIngresoService.create_recibo(user_add, data)
        cons.refresh_from_db()
        assert cons.consecutivo == 2

        PosReciboIngresoService.delete_recibo(user_del, r2["data"]["id"])
        cons.refresh_from_db()
        assert cons.consecutivo == 1

        PosReciboIngresoService.delete_recibo(user_del, r1["data"]["id"])
        cons.refresh_from_db()
        assert cons.consecutivo == 0

    def test_eliminar_no_ultimo_no_decrementa_consecutivo(self):
        _periodo_abierto_hoy()
        user_add = _user_with_perms("add_posreciboingreso")
        user_del = _user_with_perms("delete_posreciboingreso")
        b = BodegaFactory(activo=True)
        cons = PosConsecutivoReciboIngresoFactory(bodega=b, consecutivo=0)
        _control_aperturado_bodega(b, usuario=user_add)
        t = TerceroFactory(activo=True)
        v = VendedoresFactory(activo=True)
        fp = FormaDePagoFactory()
        data = _payload_base(b, t, v, fp)
        r1 = PosReciboIngresoService.create_recibo(user_add, data)
        PosReciboIngresoService.create_recibo(user_add, data)

        PosReciboIngresoService.delete_recibo(user_del, r1["data"]["id"])
        cons.refresh_from_db()
        assert cons.consecutivo == 2

    def test_update_rechaza_ids_decimales_no_enteros(self):
        _periodo_abierto_hoy()
        user_add = _user_with_perms("add_posreciboingreso")
        user_upd = _user_with_perms("change_posreciboingreso")
        b = BodegaFactory(activo=True)
        PosConsecutivoReciboIngresoFactory(bodega=b, consecutivo=0)
        _control_aperturado_bodega(b, usuario=user_add)
        t = TerceroFactory(activo=True)
        v = VendedoresFactory(activo=True)
        fp = FormaDePagoFactory()
        creado = PosReciboIngresoService.create_recibo(
            user_add, _payload_base(b, t, v, fp)
        )
        rid = creado["data"]["id"]

        with pytest.raises(PosReciboIngresoRequiredFieldError):
            PosReciboIngresoService.update_recibo(
                user_upd,
                rid,
                {
                    "tercero": "1.5",
                    "vendedor": v.id,
                    "forma_de_pago": fp.id,
                    "valor": 10,
                    "observaciones": "x",
                },
            )

    def test_crear_choque_numero_por_consecutivo_bajado_recing_009(self):
        _periodo_abierto_hoy()
        user = _user_with_perms(
            "add_posreciboingreso", "change_posconsecutivoreciboingreso"
        )
        b = BodegaFactory(activo=True)
        cons = PosConsecutivoReciboIngresoFactory(bodega=b, consecutivo=0)
        _control_aperturado_bodega(b, usuario=user)
        t = TerceroFactory(activo=True)
        v = VendedoresFactory(activo=True)
        fp = FormaDePagoFactory()
        data = _payload_base(b, t, v, fp)

        out = PosReciboIngresoService.create_recibo(user, data)
        assert out["data"]["numero"] == 1

        cons.consecutivo = 0
        cons.save(update_fields=["consecutivo", "updated_at"])

        with pytest.raises(PosReciboIngresoNumeroDuplicadoError) as ex:
            PosReciboIngresoService.create_recibo(user, data)
        assert ex.value.detail["errors"][0]["code"] == "RECING_009"


@pytest.mark.django_db
@pytest.mark.unit
class TestPosReciboIngresoPdfTirilla:
    def test_pdf_sin_permiso(self):
        user = _user_with_perms()
        req = MagicMock()
        req.query_params = {"numero": "1", "bodega": "1"}
        with pytest.raises(PosReciboIngresoPermissionError):
            PosReciboIngresoService.pdf_tirilla_desde_peticion(user, req)

    def test_pdf_falta_numero(self):
        user = _user_with_perms("view_posreciboingreso")
        req = MagicMock()
        req.query_params = {"bodega": "1"}
        with pytest.raises(PosReciboIngresoRequiredFieldError) as ex:
            PosReciboIngresoService.pdf_tirilla_desde_peticion(user, req)
        errs = (ex.value.detail or {}).get("errors") or []
        assert any(e.get("field") == "numero" for e in errs)

    def test_pdf_no_encontrado(self):
        user = _user_with_perms("view_posreciboingreso")
        b = BodegaFactory(activo=True)
        req = MagicMock()
        req.query_params = {"numero": "99999", "bodega": str(b.id)}
        with pytest.raises(PosReciboIngresoNotFoundError):
            PosReciboIngresoService.pdf_tirilla_desde_peticion(user, req)

    def test_pdf_ok_bodega_id_alias(self):
        user = _user_with_perms("view_posreciboingreso")
        b = BodegaFactory(activo=True)
        PosReciboIngresoFactory(bodega=b, numero=12, observaciones="nota tirilla")
        req = MagicMock()
        req.query_params = {"numero": "12", "bodega_id": str(b.id)}
        resp = PosReciboIngresoService.pdf_tirilla_desde_peticion(user, req)
        assert resp.status_code == 200
        assert resp["Content-Type"] == "application/pdf"
        data = b"".join(resp.streaming_content)
        assert data[:4] == b"%PDF"
