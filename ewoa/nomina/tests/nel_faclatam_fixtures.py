"""
Fixtures compartidas tests nómina electrónica FacLatam.
"""

from __future__ import annotations

import calendar
from datetime import date
from decimal import Decimal
from types import SimpleNamespace

import pytest

from ewoa.common.tests.factories import CiudadFactory, TipoDeIdentificacionFactory
from ewoa.core.models.configuracion_general import ConfiguracionGeneral
from ewoa.core.models.folios import IncFolio
from ewoa.core.models.suscriptor import SuscriptorEmpresa
from ewoa.inventory.constants.documento_electronico_constants import (
    CONFIG_FACLATAM_SOFTWARE_ID_EMPRESA_PREFIX,
    CONFIG_FACLATAM_TOKEN_EMPRESA_PREFIX,
)
from ewoa.inventory.models.forma_pago import MedioPagoDian
from ewoa.nomina.models import (
    EstadoNominaChoices,
    NominaConcepto,
    NominaConceptoCalculado,
    NominaDetalle,
    NominaElectronica,
    NominaEncabezado,
    TipoDocumentoNelChoices,
)
from ewoa.nomina.tests.helpers_liquidacion import seed_conceptos_d2

# pylint: disable=redefined-outer-name


@pytest.fixture
def empresa_emisora_nel(db):
    ciudad = CiudadFactory(faclatam_id=600)
    emp = SuscriptorEmpresa.objects.filter(id=1).first()
    if emp is None:
        emp = SuscriptorEmpresa.objects.order_by("id").first()
    if emp is None:
        return SimpleNamespace(
            id=1,
            razon_social="Empresa Test NEL",
            direccion="Calle 1",
            telefono="3000000",
            email="nomina@test.co",
            ciudad=ciudad,
            ciudad_id=ciudad.id,
        )
    emp.ciudad = ciudad
    emp.ciudad_id = ciudad.id
    emp.direccion = emp.direccion or "Calle 1"
    emp.telefono = emp.telefono or "3000000"
    emp.email = emp.email or "nomina@test.co"
    emp.save(update_fields=["ciudad", "ciudad_id", "direccion", "telefono", "email"])
    if emp.ciudad_id is None:
        emp.ciudad_id = ciudad.id
    return emp


@pytest.fixture
def company_id_nel(empresa_emisora_nel):
    return empresa_emisora_nel.id


@pytest.fixture
def patch_empresa_nel(monkeypatch, empresa_emisora_nel, db):
    ConfiguracionGeneral.objects.update_or_create(
        configuracion=CONFIG_FACLATAM_TOKEN_EMPRESA_PREFIX,
        defaults={"valor_texto": "nel-test-token"},
    )
    ConfiguracionGeneral.objects.update_or_create(
        configuracion=CONFIG_FACLATAM_SOFTWARE_ID_EMPRESA_PREFIX,
        defaults={"valor_texto": "nel-test-software-id"},
    )
    IncFolio.objects.get_or_create(
        factura_venta="NEL-TEST-FOLIOS",
        defaults={
            "fecha": date.today(),
            "folios_adquiridos": 5000,
            "observaciones": "Fixture NEL",
        },
    )
    monkeypatch.setattr(
        "ewoa.nomina.services.faclatam.precondiciones_envio._probar_token_apidian",
        lambda **_kw: True,
    )
    monkeypatch.setattr(
        "ewoa.nomina.services.faclatam.payload_builder.get_empresa_from_default",
        lambda _cid: empresa_emisora_nel,
    )
    monkeypatch.setattr(
        "ewoa.core.services.company_db_resolver.get_empresa_from_default",
        lambda _cid: empresa_emisora_nel,
    )
    monkeypatch.setattr(
        "ewoa.core.services.company_db_resolver.get_company_db_name",
        lambda _cid: "default",
    )
    monkeypatch.setattr(
        "ewoa.nomina.services.faclatam.envio_service.get_company_db_name",
        lambda _cid: "default",
    )
    monkeypatch.setattr(
        "ewoa.nomina.services.nomina_electronica_service.get_company_db_name",
        lambda _cid: "default",
    )
    return empresa_emisora_nel


@pytest.fixture
def api_nomina(nomina_user, empresa_emisora_nel, monkeypatch):
    from rest_framework.test import APIClient

    from ewoa.nomina.tests.conftest import grant_nomina_permissions

    monkeypatch.setattr(
        "ewoa.nomina.views.nomina_electronica._company_id_desde_request",
        lambda _request: int(empresa_emisora_nel.id),
    )
    grant_nomina_permissions(nomina_user, "liquidar")
    client = APIClient()
    client.force_authenticate(user=nomina_user)
    return client


def preparar_contrato_nel(contrato_activo):
    seed_conceptos_d2()
    contrato = contrato_activo
    empleado = contrato.empleado
    empleado.tipo_identificacion = TipoDeIdentificacionFactory(codigo_dian="13")
    empleado.ciudad_residencia = CiudadFactory(faclatam_id=601)
    empleado.save()
    contrato.ciudad_laboral = empleado.ciudad_residencia
    medio, _ = MedioPagoDian.objects.get_or_create(
        codigo="10",
        defaults={"descripcion": "Efectivo", "faclatam_id": 10},
    )
    contrato.medio_pago = medio
    contrato.tipo_cuenta = "A"
    contrato.cuenta_bancaria = "123456"
    contrato.save()
    tipo = contrato.tipo_nomina
    tipo.numero_periodos_mes = 1
    tipo.save(update_fields=["numero_periodos_mes"])
    return contrato


def crear_encabezado_liquidado(contrato, *, anio=2027, mes=12):
    return NominaEncabezado.objects.create(
        tipo_nomina=contrato.tipo_nomina,
        nombre=f"NEL {mes}/{anio}",
        fecha_inicio=date(anio, mes, 1),
        fecha_fin=date(anio, mes, calendar.monthrange(anio, mes)[1]),
        fecha_pago=date(anio, mes, calendar.monthrange(anio, mes)[1]),
        estado=EstadoNominaChoices.LIQUIDADA,
    )


def crear_detalle_con_conceptos(encabezado, empleado):
    det = NominaDetalle.objects.create(
        encabezado=encabezado,
        empleado=empleado,
        estado=EstadoNominaChoices.LIQUIDADA,
        dias_netos=Decimal("30"),
        devengado_salarial=Decimal("3000000"),
        neto=Decimal("2800000"),
    )
    for codigo, valor, tipo_linea in (
        ("SALARIO", Decimal("3000000"), "devengo"),
        ("SALUD_EMP", Decimal("120000"), "deduccion"),
        ("PENSION_EMP", Decimal("120000"), "deduccion"),
    ):
        concepto = NominaConcepto.objects.get(codigo=codigo)
        NominaConceptoCalculado.objects.create(
            detalle=det,
            concepto=concepto,
            codigo=codigo,
            nombre=codigo,
            tipo=tipo_linea,
            clase=tipo_linea,
            valor=valor,
            cantidad=Decimal("30") if codigo == "SALARIO" else None,
        )
    return det


def crear_doc_nel(detalle, **kwargs):
    defaults = {
        "detalle": detalle,
        "tipo_documento": TipoDocumentoNelChoices.SOPORTE,
        "prefijo": "NE",
        "numero": 1,
        "consecutivo": "NE1",
    }
    defaults.update(kwargs)
    return NominaElectronica.objects.create(**defaults)
