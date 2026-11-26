"""Orden del historial y reapertura de un tipo de nómina inactivo."""

# pylint: disable=redefined-outer-name

from datetime import date

import pytest

from ewoa.nomina.errors.errores_nomina import NominaNotFoundError
from ewoa.nomina.models import NominaEncabezado
from ewoa.nomina.services.liquidacion_service import LiquidacionService
from ewoa.nomina.tests.conftest import grant_nomina_permissions
from ewoa.nomina.tests.factories import TipoNominaFactory

URL = "/api/nomina/liquidaciones/"


def _encabezado(tipo, inicio, fin, nombre, pago=None):
    return NominaEncabezado.objects.create(
        tipo_nomina=tipo,
        fecha_inicio=inicio,
        fecha_fin=fin,
        nombre=nombre,
        fecha_pago=pago,
    )


@pytest.mark.django_db
def test_listado_pone_la_fecha_de_pago_mas_nueva_primero(
    api_client, nomina_user
):
    user = grant_nomina_permissions(nomina_user, "view_nominaencabezado")
    tipo = TipoNominaFactory(numero_periodos_mes=1, activo=True)
    _encabezado(
        tipo, date(2026, 1, 1), date(2026, 1, 31), "Enero", date(2026, 1, 15)
    )
    _encabezado(tipo, date(2026, 12, 1), date(2026, 12, 31), "Diciembre")
    _encabezado(
        tipo, date(2026, 6, 1), date(2026, 6, 30), "Junio", date(2026, 6, 30)
    )
    api_client.force_authenticate(user=user)

    res = api_client.get(URL, {"orden": "fecha_pago", "page_size": 50})
    assert res.status_code == 200, res.data
    nombres = [
        fila["nombre"]
        for fila in res.data["results"]
        if fila["tipo_nomina"] == tipo.pk
    ]
    assert nombres == ["Junio", "Enero", "Diciembre"]


def _liquidar(user):
    return grant_nomina_permissions(user, "liquidar", "view_nominaencabezado")


@pytest.mark.django_db
def test_preview_de_nomina_guardada_acepta_tipo_inactivo(nomina_user):
    user = _liquidar(nomina_user)
    tipo = TipoNominaFactory(numero_periodos_mes=1, activo=False)
    encabezado = _encabezado(
        tipo, date(2026, 3, 1), date(2026, 3, 31), "Marzo"
    )
    kwargs = {
        "tipo_nomina_id": tipo.pk,
        "anio": 2026,
        "mes": 3,
        "quincena": None,
    }
    with pytest.raises(NominaNotFoundError):
        LiquidacionService.previsualizar_empleados(user, **kwargs)

    resultado = LiquidacionService.previsualizar_empleados(
        user, encabezado_id=encabezado.pk, **kwargs
    )
    assert resultado["fecha_inicio"] == date(2026, 3, 1)
    assert resultado["encabezado_existente_id"] == encabezado.pk


@pytest.mark.django_db
def test_borrador_nuevo_rechaza_tipo_inactivo_y_el_guardado_sigue(nomina_user):
    user = _liquidar(nomina_user)
    tipo = TipoNominaFactory(numero_periodos_mes=1, activo=False)
    with pytest.raises(NominaNotFoundError):
        LiquidacionService.crear_borrador(
            user,
            tipo_nomina_id=tipo.pk,
            anio=2026,
            mes=4,
            quincena=None,
            nombre="Abril",
        )
    encabezado = _encabezado(
        tipo, date(2026, 4, 1), date(2026, 4, 30), "Abril viejo"
    )
    guardado = LiquidacionService.crear_borrador(
        user,
        tipo_nomina_id=tipo.pk,
        anio=2026,
        mes=4,
        quincena=None,
        nombre="Abril nuevo",
        fecha_pago=date(2026, 4, 30),
    )
    assert guardado.pk == encabezado.pk
    assert guardado.nombre == "Abril nuevo"
