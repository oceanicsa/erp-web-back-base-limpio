"""Pruebas — POST anular documento contable."""

from decimal import Decimal

import pytest
from django.contrib.auth.models import Permission
from django.core.management import call_command

from ewoa.common.errors.errores_periodo import PeriodoNotFoundError
from ewoa.common.models.periodo import EstadoPeriodoChoices
from ewoa.common.tests.factories import PeriodoFactory
from ewoa.contabilidad.errors.errores_documento_ct import DocumentoCtPermissionError
from ewoa.contabilidad.models.documento_ct import DocumentoCt
from ewoa.contabilidad.models.documento_ct_anulado_item import DocumentoCtAnuladoItem
from ewoa.contabilidad.models.documento_ct_item import DocumentoCtItem
from ewoa.contabilidad.models.plan_de_cuentas import TipoCuentaChoices
from ewoa.contabilidad.models.saldo_contable import SaldoContable
from ewoa.contabilidad.services.documento_ct_service import DocumentoCtService
from ewoa.contabilidad.tests.factories import (
    DocumentoCtFactory,
    DocumentoCtItemFactory,
    PlanDeCuentasFactory,
)
from ewoa.users.tests.factories import UserFactory

URL = "/api/contabilidad/documentos-ct/"


@pytest.fixture(autouse=True)
def _instalar_trigger_saldos_contables(db):
    call_command("instalar_trigger_saldos_contables", verbosity=0)


def _url_anular(documento_id: int) -> str:
    return f"{URL}{documento_id}/anular/"


def _error_code(response):
    return response.data["errors"][0]["code"]


def _grant_change_documentoct(user):
    perm = Permission.objects.get(
        codename="change_documentoct",
        content_type__app_label="contabilidad",
        content_type__model="documentoct",
    )
    user.user_permissions.add(perm)


def _entorno_documento(usuario, *, anio=2024, mes=6, **kwargs):
    PeriodoFactory(anio=anio, mes=mes, estado=EstadoPeriodoChoices.ABIERTO)
    return DocumentoCtFactory(usuario=usuario, anio=anio, mes=mes, **kwargs)


def _documento_con_item(usuario, *, valor=Decimal("100"), dc="D", **kwargs):
    documento = _entorno_documento(usuario, **kwargs)
    cuenta = PlanDeCuentasFactory(
        tipo_cuenta=TipoCuentaChoices.DETALLE,
        cuenta_contable=f"110505{documento.id:02d}",
    )
    DocumentoCtItemFactory(
        documento=documento,
        cuenta_contable=cuenta,
        valor_movimiento=valor,
        debito_credito=dc,
        numero_item=1,
    )
    debitos = valor if dc == "D" else Decimal("0")
    creditos = valor if dc == "C" else Decimal("0")
    DocumentoCt.objects.filter(pk=documento.pk).update(
        total_debitos=debitos,
        total_creditos=creditos,
    )
    documento.refresh_from_db()
    return documento, cuenta


@pytest.mark.django_db
def test_anular_documento_exitoso(api_client, admin):
    documento = _entorno_documento(admin)
    api_client.force_authenticate(user=admin)

    response = api_client.post(_url_anular(documento.id))

    assert response.status_code == 200
    assert response.data["message"] == "Documento anulado exitosamente"
    assert response.data["data"]["anulado"] is True
    documento.refresh_from_db()
    assert documento.anulado is True
    assert documento.total_debitos == Decimal("0")
    assert documento.total_creditos == Decimal("0")


@pytest.mark.django_db
def test_anular_mueve_items_a_tabla_anulados(api_client, admin):
    documento, cuenta = _documento_con_item(admin, valor=Decimal("250"), dc="D")
    item_id = documento.items.first().id
    api_client.force_authenticate(user=admin)

    response = api_client.post(_url_anular(documento.id))

    assert response.status_code == 200
    assert not DocumentoCtItem.objects.filter(documento=documento).exists()
    anulado = DocumentoCtAnuladoItem.objects.get(documento=documento)
    assert anulado.item_id_origen == item_id
    assert anulado.numero_item == 1
    assert anulado.cuenta_contable_id == cuenta.id
    assert anulado.valor_movimiento == Decimal("250")
    assert anulado.debito_credito == "D"


@pytest.mark.django_db
def test_anular_revierte_saldos_contables(api_client, admin):
    documento, cuenta = _documento_con_item(
        admin, anio=2024, mes=6, valor=Decimal("180"), dc="D"
    )
    saldo = SaldoContable.objects.get(
        anio=2024,
        mes=6,
        cuenta_contable=cuenta,
        tercero=None,
        centro_costo=None,
    )
    assert saldo.total_debitos == Decimal("180")
    api_client.force_authenticate(user=admin)

    response = api_client.post(_url_anular(documento.id))

    assert response.status_code == 200
    saldo.refresh_from_db()
    assert saldo.total_debitos == Decimal("0")


@pytest.mark.django_db
def test_anular_mes_13_periodo_abierto(api_client, admin):
    documento, _ = _documento_con_item(
        admin,
        anio=2024,
        mes=13,
        dia=31,
        valor=Decimal("90"),
        dc="C",
    )
    api_client.force_authenticate(user=admin)

    response = api_client.post(_url_anular(documento.id))

    assert response.status_code == 200
    assert response.data["data"]["anulado"] is True
    assert DocumentoCtAnuladoItem.objects.filter(documento=documento).count() == 1


@pytest.mark.django_db
def test_anular_documento_ya_anulado(api_client, admin):
    documento = _entorno_documento(admin, anulado=True)
    api_client.force_authenticate(user=admin)

    response = api_client.post(_url_anular(documento.id))

    assert response.status_code == 400
    assert _error_code(response) == "DOCCT_010"


@pytest.mark.django_db
def test_anular_documento_no_existe(api_client, admin):
    api_client.force_authenticate(user=admin)
    response = api_client.post(_url_anular(999999))
    assert response.status_code == 404
    assert _error_code(response) == "DOCCT_003"


@pytest.mark.django_db
def test_anular_sin_permiso_api(api_client):
    user = UserFactory()
    documento = _entorno_documento(user)
    api_client.force_authenticate(user=user)

    response = api_client.post(_url_anular(documento.id))

    assert response.status_code == 403
    assert _error_code(response) == "DOCCT_001"


@pytest.mark.django_db
def test_anular_periodo_cerrado(api_client, admin):
    PeriodoFactory(anio=2024, mes=6, estado=EstadoPeriodoChoices.CERRADO)
    documento = DocumentoCtFactory(usuario=admin, anio=2024, mes=6)
    api_client.force_authenticate(user=admin)

    response = api_client.post(_url_anular(documento.id))

    assert response.status_code == 400
    assert _error_code(response) == "PER_007"


@pytest.mark.django_db
def test_anular_periodo_no_existe(api_client, admin):
    documento = DocumentoCtFactory(usuario=admin, anio=2024, mes=8)
    api_client.force_authenticate(user=admin)

    response = api_client.post(_url_anular(documento.id))

    assert response.status_code == 404
    assert _error_code(response) == "PER_003"


@pytest.mark.django_db
def test_anular_servicio_sin_permiso():
    user = UserFactory()
    documento = _entorno_documento(user)
    with pytest.raises(DocumentoCtPermissionError):
        DocumentoCtService.anular(user=user, documento_id=documento.id)


@pytest.mark.django_db
def test_anular_servicio_periodo_inexistente(admin):
    documento = DocumentoCtFactory(usuario=admin, anio=2024, mes=10)
    _grant_change_documentoct(admin)
    with pytest.raises(PeriodoNotFoundError):
        DocumentoCtService.anular(user=admin, documento_id=documento.id)
