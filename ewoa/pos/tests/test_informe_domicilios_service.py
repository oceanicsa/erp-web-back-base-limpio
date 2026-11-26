"""Pruebas acotadas del informe de domicilios (parseo de query y utilidades)."""

from __future__ import annotations

from datetime import date

import pytest
from django.http import QueryDict

from ewoa.pos.errors.errores_informe_domicilios import InformeDomiciliosValidationError
from ewoa.pos.services.informe_domicilios_service import (
    MODO_DETALLADO,
    MODO_TOTALIZADO,
    InformeDomiciliosService,
)

pytestmark = pytest.mark.django_db


@pytest.mark.unit
def test_informe_domicilios_params_desde_query_minimo():
    q = QueryDict(mutable=True)
    q.setlist("fecha_inicial", ["2026-04-01"])
    q.setlist("fecha_final", ["2026-04-05"])
    q.setlist("bodega", ["7"])
    q.setlist("modo", ["detallado"])

    p = InformeDomiciliosService.params_desde_query(q)
    assert p.fecha_inicial == date(2026, 4, 1)
    assert p.fecha_final == date(2026, 4, 5)
    assert p.bodega_id == 7
    assert p.modo == MODO_DETALLADO
    assert p.por_vendedor is False


@pytest.mark.unit
def test_informe_domicilios_params_por_vendedor_true():
    q = QueryDict(mutable=True)
    q["fecha_inicial"] = "2026-04-01"
    q["fecha_final"] = "2026-04-10"
    q["bodega_id"] = "3"
    q["modo"] = "totalizado"
    q["por_vendedor"] = "true"

    p = InformeDomiciliosService.params_desde_query(q)
    assert p.modo == MODO_TOTALIZADO
    assert p.por_vendedor is True


@pytest.mark.unit
def test_informe_domicilios_params_fecha_final_antes_de_inicial():
    q = QueryDict(mutable=True)
    q["fecha_inicial"] = "2026-04-10"
    q["fecha_final"] = "2026-04-01"
    q["bodega"] = "1"
    q["modo"] = "detallado"

    with pytest.raises(InformeDomiciliosValidationError) as exc:
        InformeDomiciliosService.params_desde_query(q)
    assert exc.value.detail["errors"][0]["field"] == "fecha_final"


@pytest.mark.unit
def test_informe_domicilios_params_modo_invalido():
    q = QueryDict(mutable=True)
    q["fecha_inicial"] = "2026-04-01"
    q["fecha_final"] = "2026-04-02"
    q["bodega"] = "1"
    q["modo"] = "otro"

    with pytest.raises(InformeDomiciliosValidationError) as exc:
        InformeDomiciliosService.params_desde_query(q)
    assert exc.value.detail["errors"][0]["field"] == "modo"


@pytest.mark.django_db
@pytest.mark.unit
@pytest.mark.service
def test_informe_domicilios_incluye_si_unico():
    """Facturas SI_UNICO con domicilio en cabecera deben entrar al informe."""
    from datetime import date
    from decimal import Decimal

    from ewoa.inventory.constants.tipo_documento_constants import TipoDocumentoConstants
    from ewoa.inventory.models.tipo_documento import CabReqFormaPagoChoices
    from ewoa.inventory.tests.factories import (
        BodegaFactory,
        DocumentoFactory,
        TipoDocumentoFactory,
    )
    from ewoa.pos.services.informe_domicilios_service import InformeDomiciliosParams
    from ewoa.users.tests.factories import UserFactory

    bodega = BodegaFactory(prefijo="POS", descripcion="Bodega POS")
    tipo = TipoDocumentoFactory(
        codigo="FV",
        clase_documento=TipoDocumentoConstants.CLASE_FACTURA_VENTA,
        cab_req_forma_pago=CabReqFormaPagoChoices.SI_UNICO,
        activo=True,
        es_documento_electronico=False,
    )
    doc = DocumentoFactory(
        tipo_de_documento=tipo,
        prefijo="POS",
        fecha=date(2026, 4, 2),
        anulado=False,
        domicilio_activo=True,
        domicilio_monto=Decimal("3500"),
    )
    user = UserFactory(is_superuser=True)
    params = InformeDomiciliosParams(
        fecha_inicial=date(2026, 4, 1),
        fecha_final=date(2026, 4, 5),
        bodega_id=bodega.id,
        modo=MODO_DETALLADO,
        por_vendedor=False,
    )
    data = InformeDomiciliosService._build_payload(user, params)

    facturas = [f.factura_fmt for f in data.get("filas", [])]
    assert any(str(doc.numero_documento) in f for f in facturas)
    assert data["totales"]["general"] == Decimal("3500")


def _payload_domicilios_dos_formas():
    from decimal import Decimal

    from ewoa.common.tests.factories import DomiciliarioFactory
    from ewoa.inventory.constants.tipo_documento_constants import TipoDocumentoConstants
    from ewoa.inventory.models.tipo_documento import CabReqFormaPagoChoices
    from ewoa.inventory.tests.factories import (
        BodegaFactory,
        DocumentoFactory,
        FormaDePagoFactory,
        TipoDocumentoFactory,
    )
    from ewoa.pos.services.informe_domicilios_service import InformeDomiciliosParams
    from ewoa.users.tests.factories import UserFactory

    bodega = BodegaFactory(prefijo="POSD", descripcion="Bodega POS Domicilios")
    tipo = TipoDocumentoFactory(
        codigo="FV",
        clase_documento=TipoDocumentoConstants.CLASE_FACTURA_VENTA,
        cab_req_forma_pago=CabReqFormaPagoChoices.SI_UNICO,
        activo=True,
        es_documento_electronico=False,
    )
    forma_consignacion = FormaDePagoFactory(
        descripcion="Consignación", es_efectivo=False
    )
    forma_efectivo = FormaDePagoFactory(descripcion="Efectivo", es_efectivo=True)
    domiciliario = DomiciliarioFactory(nombre="Carlos Repartidor")
    DocumentoFactory(
        tipo_de_documento=tipo,
        prefijo="POSD",
        fecha=date(2026, 8, 6),
        anulado=False,
        domicilio_activo=True,
        domicilio_monto=Decimal("10000"),
        forma_de_pago=forma_consignacion,
        domiciliario=domiciliario,
    )
    DocumentoFactory(
        tipo_de_documento=tipo,
        prefijo="POSD",
        fecha=date(2026, 8, 6),
        anulado=False,
        domicilio_activo=True,
        domicilio_monto=Decimal("3500"),
        forma_de_pago=forma_efectivo,
        domiciliario=domiciliario,
    )
    user = UserFactory(is_superuser=True)
    params = InformeDomiciliosParams(
        fecha_inicial=date(2026, 8, 6),
        fecha_final=date(2026, 8, 6),
        bodega_id=bodega.id,
        modo=MODO_DETALLADO,
        por_vendedor=False,
    )
    return InformeDomiciliosService._build_payload(user, params), domiciliario


@pytest.mark.django_db
@pytest.mark.unit
@pytest.mark.service
def test_informe_domicilios_desglosa_cada_forma_de_pago():
    """El pie debe listar cada forma de pago con su total, no agrupar en efectivo/tarjetas."""
    from decimal import Decimal

    from ewoa.utils.formatters import formato_colombiano

    data, _domiciliario = _payload_domicilios_dos_formas()
    resumen = {r["label"]: r["valor_fmt"] for r in data.get("resumen_forma_pago") or []}
    resumen_totales = {
        r["label"]: r["valor_fmt"] for r in data.get("resumen_totales") or []
    }

    assert resumen["Consignación"] == formato_colombiano(Decimal("10000"))
    assert resumen["Efectivo"] == formato_colombiano(Decimal("3500"))
    assert "En efectivo" not in resumen
    assert "En tarjetas" not in resumen
    assert resumen == resumen_totales
    assert data["totales"]["general"] == Decimal("13500")


@pytest.mark.django_db
@pytest.mark.unit
@pytest.mark.service
def test_informe_domicilios_incluye_nombre_domiciliario():
    """Cada fila detallada debe exponer el nombre del domiciliario, no la forma de pago."""
    data, domiciliario = _payload_domicilios_dos_formas()
    filas = data.get("filas") or []
    assert filas
    assert all(f.domiciliario_fmt == domiciliario.nombre for f in filas)
