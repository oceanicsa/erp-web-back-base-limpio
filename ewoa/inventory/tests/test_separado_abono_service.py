"""Tests — SeparadoAbonoService (registro, anulación, reglas, cuadre)."""

from datetime import date
from decimal import Decimal
from unittest.mock import MagicMock

import pytest
from django.contrib.auth.models import Permission

from ewoa.common.models.periodo import EstadoPeriodoChoices
from ewoa.common.tests.factories import PeriodoFactory
from ewoa.inventory.errors.errores_separado_abono import (
    SeparadoAbonoNotFoundError,
    SeparadoAbonoPermissionError,
    SeparadoAbonoReglaNegocioError,
)
from ewoa.inventory.models.documentos import EstadoSeparadoChoices
from ewoa.inventory.models.separado import DocumentoSeparadoAbono
from ewoa.inventory.services.separado_abono_service import SeparadoAbonoService
from ewoa.inventory.services.separado_documento_service import (
    SeparadoDocumentoService,
)
from ewoa.inventory.tests.factories import (
    BodegaFactory,
    DocumentoFactory,
    DocumentoItemFactory,
    FormaDePagoFactory,
    ProductoFactory,
)
from ewoa.inventory.tests.separado_test_utils import tipo_separado
from ewoa.pos.models.recibos_ingreso_egreso import PosConsecutivoReciboIngreso
from ewoa.pos.models.control_diario import PosControlDiario
from ewoa.pos.services.cuadre_caja_payload import (
    CuadreCajaContextoOperativo,
    construir_cuadre_caja_payload,
)
from ewoa.users.tests.factories import UserFactory

pytestmark = pytest.mark.django_db


def _user_abonos():
    user = UserFactory()
    for codename in (
        "add_documentopago",
        "view_documentopago",
        "change_documentopago",
    ):
        app = "inventory"
        model = "documentopago"
        perm = Permission.objects.get(
            codename=codename,
            content_type__app_label=app,
            content_type__model=model,
        )
        user.user_permissions.add(perm)
    return user


def _separado_activo(tot=Decimal("10000"), user=None):
    PeriodoFactory(anio=2026, mes=5, estado=EstadoPeriodoChoices.ABIERTO)
    user = user or _user_abonos()
    tipo = tipo_separado()
    doc = DocumentoFactory(
        tipo_de_documento=tipo,
        fecha=date(2026, 5, 10),
        tot_gran_total=tot,
        estado_separado=EstadoSeparadoChoices.ACTIVO,
    )
    bodega = BodegaFactory(activo=True, maneja_existencias=True)
    producto = ProductoFactory(maneja_existencias=True)
    DocumentoItemFactory(
        documento=doc,
        bodega=bodega,
        producto=producto,
        cantidad=Decimal("1"),
        precio_unitario=tot,
    )
    PosConsecutivoReciboIngreso.objects.create(bodega=bodega, consecutivo=1)
    PosControlDiario.objects.create(
        fecha=date(2026, 5, 10),
        bodega=bodega,
        esta_aperturado=True,
        base_inicial=Decimal("0"),
        usuario_aperturo=user,
    )
    forma = FormaDePagoFactory(activo=True, para_ventas=True)
    return doc, bodega, forma


def test_registrar_abono_ok_y_completado():
    user = _user_abonos()
    doc, bodega, forma = _separado_activo()
    out = SeparadoAbonoService.registrar_abono(
        user,
        doc.id,
        {"valor": "10000", "forma_pago_id": forma.id, "bodega_id": bodega.id},
    )
    assert out["data"]["numero_recibo"].startswith("RC-")
    doc.refresh_from_db()
    assert doc.estado_separado == EstadoSeparadoChoices.COMPLETADO
    assert SeparadoDocumentoService.saldo_pendiente(doc) == Decimal("0")


def test_registrar_abono_rechaza_mayor_saldo():
    user = _user_abonos()
    doc, bodega, forma = _separado_activo(tot=Decimal("5000"))
    with pytest.raises(SeparadoAbonoReglaNegocioError):
        SeparadoAbonoService.registrar_abono(
            user,
            doc.id,
            {"valor": "6000", "forma_pago_id": forma.id, "bodega_id": bodega.id},
        )


def test_registrar_abono_parcial_deja_activo():
    user = _user_abonos()
    doc, bodega, forma = _separado_activo()
    SeparadoAbonoService.registrar_abono(
        user,
        doc.id,
        {"valor": "3000", "forma_pago_id": forma.id, "bodega_id": bodega.id},
    )
    doc.refresh_from_db()
    assert doc.estado_separado == EstadoSeparadoChoices.ACTIVO
    assert SeparadoDocumentoService.saldo_pendiente(doc) == Decimal("7000")


def test_anular_abono_recalcula_saldo_y_estado():
    user = _user_abonos()
    doc, bodega, forma = _separado_activo()
    out = SeparadoAbonoService.registrar_abono(
        user,
        doc.id,
        {"valor": "10000", "forma_pago_id": forma.id, "bodega_id": bodega.id},
    )
    abono_id = out["data"]["id"]
    SeparadoAbonoService.anular_abono(user, doc.id, abono_id)
    doc.refresh_from_db()
    assert doc.estado_separado == EstadoSeparadoChoices.ACTIVO
    assert SeparadoDocumentoService.saldo_pendiente(doc) == Decimal("10000")
    assert DocumentoSeparadoAbono.objects.get(id=abono_id).anulado is True


def test_anular_abono_facturado_falla():
    user = _user_abonos()
    doc, bodega, forma = _separado_activo()
    out = SeparadoAbonoService.registrar_abono(
        user,
        doc.id,
        {"valor": "5000", "forma_pago_id": forma.id, "bodega_id": bodega.id},
    )
    doc.estado_separado = EstadoSeparadoChoices.FACTURADO
    doc.save(update_fields=["estado_separado"])
    with pytest.raises(SeparadoAbonoReglaNegocioError):
        SeparadoAbonoService.anular_abono(user, doc.id, out["data"]["id"])


def test_listar_abonos_incluye_totales():
    user = _user_abonos()
    doc, bodega, forma = _separado_activo()
    SeparadoAbonoService.registrar_abono(
        user,
        doc.id,
        {"valor": "2000", "forma_pago_id": forma.id, "bodega_id": bodega.id},
    )
    payload = SeparadoAbonoService.listar_abonos(user, doc.id)
    assert len(payload["data"]["abonos"]) == 1
    assert Decimal(payload["data"]["saldo_pendiente"]) == Decimal("8000")


def test_abonos_cuadre_por_bodega_fecha():
    user = _user_abonos()
    doc, bodega, forma = _separado_activo()
    SeparadoAbonoService.registrar_abono(
        user,
        doc.id,
        {"valor": "1500", "forma_pago_id": forma.id, "bodega_id": bodega.id},
    )
    filas = SeparadoAbonoService.abonos_cuadre_por_bodega_fecha(
        bodega.id, date(2026, 5, 10)
    )
    assert len(filas) == 1
    assert filas[0].valor == Decimal("1500")


def test_abono_suma_en_totales_cuadre_caja():
    user = _user_abonos()
    doc, bodega, forma = _separado_activo()
    SeparadoAbonoService.registrar_abono(
        user,
        doc.id,
        {"valor": "1500", "forma_pago_id": forma.id, "bodega_id": bodega.id},
    )
    ctx = CuadreCajaContextoOperativo(
        fecha=date(2026, 5, 10),
        bodega=bodega,
        control=None,
    )
    payload = construir_cuadre_caja_payload(ctx)
    total_ri = Decimal(payload["totales_cuadre"]["total_recibos_ingreso"])
    assert total_ri >= Decimal("1500")


def test_anular_abono_inexistente():
    user = _user_abonos()
    doc, _, _ = _separado_activo()
    with pytest.raises(SeparadoAbonoNotFoundError):
        SeparadoAbonoService.anular_abono(user, doc.id, 999999)


def test_pdf_abono_sin_permiso():
    user = UserFactory()
    req = MagicMock()
    req.query_params = {"abono_id": "1"}
    with pytest.raises(SeparadoAbonoPermissionError):
        SeparadoAbonoService.pdf_tirilla_abono(user, 1, req)


def test_pdf_abono_falta_abono_id():
    user = _user_abonos()
    req = MagicMock()
    req.query_params = {}
    with pytest.raises(SeparadoAbonoReglaNegocioError) as ex:
        SeparadoAbonoService.pdf_tirilla_abono(user, 1, req)
    errs = (ex.value.detail or {}).get("errors") or []
    assert any(e.get("field") == "abono_id" for e in errs)


def test_pdf_abono_no_encontrado():
    user = _user_abonos()
    doc, _, _ = _separado_activo()
    req = MagicMock()
    req.query_params = {"abono_id": "99999"}
    with pytest.raises(SeparadoAbonoNotFoundError):
        SeparadoAbonoService.pdf_tirilla_abono(user, doc.id, req)


def test_pdf_abono_ok():
    user = _user_abonos()
    doc, bodega, forma = _separado_activo()
    out = SeparadoAbonoService.registrar_abono(
        user,
        doc.id,
        {
            "valor": "2500",
            "forma_pago_id": forma.id,
            "bodega_id": bodega.id,
            "observacion": "nota tirilla abono",
        },
    )
    req = MagicMock()
    req.query_params = {"abono_id": str(out["data"]["id"])}
    resp = SeparadoAbonoService.pdf_tirilla_abono(user, doc.id, req)
    assert resp.status_code == 200
    assert resp["Content-Type"] == "application/pdf"
    data = b"".join(resp.streaming_content)
    assert data[:4] == b"%PDF"
