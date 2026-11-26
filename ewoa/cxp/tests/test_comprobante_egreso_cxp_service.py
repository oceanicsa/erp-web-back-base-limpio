"""Pruebas: comprobante de egreso / nota crédito CxP.

Cobertura alineada a la especificación (casos CP-01…CP-28) y consecutivo/anulado.
"""

from datetime import date
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import patch

import pytest
from django.contrib.auth.models import Permission
from django.http import FileResponse

from ewoa.common.models.periodo import EstadoPeriodoChoices, Periodo
from ewoa.common.tests.factories import PeriodoFactory, TerceroFactory
from ewoa.cxc.models import BancoCaja, CuentaBancariaCaja
from ewoa.cxp.errors.errores_cxp import CxpError
from ewoa.cxp.models import (
    ConsecutivoEgresoCxp,
    DocumentoCxp,
    EgresoObligacionPagada,
    EgresoPago,
    SaldoAnticipoTerceroCxp,
    TipoDocumentoEgresoChoices,
)
from ewoa.contabilidad.services.reversion_interfaz_contabilidad_service import (
    ReversionInterfazContabilidadService,
)
from ewoa.cxc.services.configuracion_cxc_service import ConfiguracionCxcService
from ewoa.cxp.services.comprobante_egreso_cxp_service import ComprobanteEgresoCxpService
from ewoa.inventory.tests.factories import BodegaFactory, DocumentoFactory
from ewoa.users.tests.factories import UserFactory


def _grant_egreso(user, codename: str) -> None:
    perm = Permission.objects.get(
        codename=codename,
        content_type__app_label="cxp",
        content_type__model="egresopago",
    )
    user.user_permissions.add(perm)


def _setup_base_cxp(*, tercero, fecha: date, saldo: Decimal) -> tuple:
    PeriodoFactory(
        anio=fecha.year, mes=fecha.month, estado=EstadoPeriodoChoices.ABIERTO
    )
    bodega = BodegaFactory(activo=True)
    doc = DocumentoFactory(
        tercero=tercero,
        fecha=fecha,
        prefijo="OC",
        numero_documento=1,
        anulado=False,
    )
    forma = doc.forma_de_pago
    doc_cxp = DocumentoCxp.objects.create(
        documento=doc,
        forma_de_pago=forma,
        fecha_vencimiento=fecha,
        valor_obligacion=Decimal("1000"),
        saldo=saldo,
    )
    banco = BancoCaja.objects.create(descripcion="Banco t", activo=True)
    cuenta = CuentaBancariaCaja.objects.create(
        banco_caja=banco, numero_cuenta="CXP-1", activo=True
    )
    return bodega, doc_cxp, cuenta


def _nueva_obligacion(
    tercero, fecha: date, saldo: Decimal, numero_doc: int
) -> DocumentoCxp:
    doc = DocumentoFactory(
        tercero=tercero,
        fecha=fecha,
        prefijo="OC",
        numero_documento=numero_doc,
        anulado=False,
    )
    forma = doc.forma_de_pago
    return DocumentoCxp.objects.create(
        documento=doc,
        forma_de_pago=forma,
        fecha_vencimiento=fecha,
        valor_obligacion=saldo,
        saldo=saldo,
    )


def _pago_base(
    *,
    bodega,
    tercero,
    cuenta,
    descripcion: str = "Pago",
    monto: str = "100",
) -> dict:
    return {
        "tipo_documento": "comprobante-egreso",
        "bodega": bodega.id,
        "fecha": "2026-04-10",
        "tercero": tercero.id,
        "descripcion": descripcion,
        "valor_cuenta_bancaria": [
            {"cuenta_bancaria_caja": cuenta.id, "valor_pagado": monto}
        ],
    }


@pytest.mark.django_db
def test_cp01_usuario_sin_permiso():
    user = UserFactory()
    tercero = TerceroFactory(activo=True)
    fd = date(2026, 4, 10)
    bodega, _, cuenta = _setup_base_cxp(tercero=tercero, fecha=fd, saldo=Decimal("100"))
    payload = {
        "tipo_documento": "comprobante-egreso",
        "bodega": bodega.id,
        "fecha": "2026-04-10",
        "tercero": tercero.id,
        "descripcion": "Pago",
        "valor_cuenta_bancaria": [
            {"cuenta_bancaria_caja": cuenta.id, "valor_pagado": "1000"}
        ],
    }
    with pytest.raises(CxpError) as exc:
        ComprobanteEgresoCxpService.crear(user, payload)
    assert exc.value.detail["errors"][0]["code"] == "CXPEGR_001"


@pytest.mark.django_db
def test_cp02_periodo_no_existe():
    user = UserFactory()
    _grant_egreso(user, "add_egresopago")
    tercero = TerceroFactory(activo=True)
    bodega = BodegaFactory(activo=True)
    banco = BancoCaja.objects.create(descripcion="B", activo=True)
    cuenta = CuentaBancariaCaja.objects.create(
        banco_caja=banco, numero_cuenta="X", activo=True
    )
    payload = {
        "tipo_documento": "comprobante-egreso",
        "bodega": bodega.id,
        "fecha": "2030-01-15",
        "tercero": tercero.id,
        "descripcion": "P",
        "valor_cuenta_bancaria": [
            {"cuenta_bancaria_caja": cuenta.id, "valor_pagado": "100"}
        ],
    }
    with pytest.raises(CxpError) as exc:
        ComprobanteEgresoCxpService.crear(user, payload)
    assert exc.value.detail["errors"][0]["code"] == "PER_003"


@pytest.mark.django_db
def test_cp03_periodo_cerrado():
    user = UserFactory()
    _grant_egreso(user, "add_egresopago")
    tercero = TerceroFactory(activo=True)
    PeriodoFactory(anio=2026, mes=3, estado=EstadoPeriodoChoices.CERRADO)
    bodega = BodegaFactory(activo=True)
    banco = BancoCaja.objects.create(descripcion="B", activo=True)
    cuenta = CuentaBancariaCaja.objects.create(
        banco_caja=banco, numero_cuenta="X", activo=True
    )
    payload = {
        "tipo_documento": "comprobante-egreso",
        "bodega": bodega.id,
        "fecha": "2026-03-20",
        "tercero": tercero.id,
        "descripcion": "P",
        "valor_cuenta_bancaria": [
            {"cuenta_bancaria_caja": cuenta.id, "valor_pagado": "100"}
        ],
    }
    with pytest.raises(CxpError) as exc:
        ComprobanteEgresoCxpService.crear(user, payload)
    assert exc.value.detail["errors"][0]["code"] == "PER_007"


@pytest.mark.django_db
def test_cp04_tercero_inactivo():
    user = UserFactory()
    _grant_egreso(user, "add_egresopago")
    tercero = TerceroFactory(activo=False)
    fd = date(2026, 4, 10)
    bodega, _, cuenta = _setup_base_cxp(tercero=tercero, fecha=fd, saldo=Decimal("0"))
    payload = {
        "tipo_documento": "comprobante-egreso",
        "bodega": bodega.id,
        "fecha": "2026-04-10",
        "tercero": tercero.id,
        "descripcion": "P",
        "valor_cuenta_bancaria": [
            {"cuenta_bancaria_caja": cuenta.id, "valor_pagado": "100"}
        ],
    }
    with pytest.raises(CxpError) as exc:
        ComprobanteEgresoCxpService.crear(user, payload)
    assert exc.value.detail["errors"][0]["code"] == "TER_007"


@pytest.mark.django_db
def test_consecutivo_primera_vez_numero_1_y_segundo_incrementa():
    user = UserFactory()
    _grant_egreso(user, "add_egresopago")
    tercero = TerceroFactory(activo=True)
    fd = date(2026, 4, 10)
    bodega, _, cuenta = _setup_base_cxp(tercero=tercero, fecha=fd, saldo=Decimal("500"))

    def _payload(n: str) -> dict:
        return {
            "tipo_documento": "comprobante-egreso",
            "bodega": bodega.id,
            "fecha": "2026-04-10",
            "tercero": tercero.id,
            "descripcion": f"P {n}",
            "valor_cuenta_bancaria": [
                {"cuenta_bancaria_caja": cuenta.id, "valor_pagado": "10"}
            ],
        }

    a = ComprobanteEgresoCxpService.crear(user, _payload("1"))
    b = ComprobanteEgresoCxpService.crear(user, _payload("2"))
    assert a["data"]["numero_egreso"] == 1
    assert b["data"]["numero_egreso"] == 2
    assert ConsecutivoEgresoCxp.objects.get(bodega_id=bodega.id).consecutivo == 2


@pytest.mark.django_db
def test_consecutivo_reutiliza_hueco_tras_eliminar_egreso():
    user = UserFactory()
    _grant_egreso(user, "add_egresopago")
    _grant_egreso(user, "delete_egresopago")
    tercero = TerceroFactory(activo=True)
    fd = date(2026, 4, 10)
    bodega, _, cuenta = _setup_base_cxp(tercero=tercero, fecha=fd, saldo=Decimal("500"))

    def _payload(desc: str) -> dict:
        return {
            "tipo_documento": "comprobante-egreso",
            "bodega": bodega.id,
            "fecha": "2026-04-10",
            "tercero": tercero.id,
            "descripcion": desc,
            "valor_cuenta_bancaria": [
                {"cuenta_bancaria_caja": cuenta.id, "valor_pagado": "10"}
            ],
        }

    nums = []
    egreso_id = None
    for i in range(4):
        creado = ComprobanteEgresoCxpService.crear(user, _payload(f"P {i}"))
        nums.append(creado["data"]["numero_egreso"])
        egreso_id = int(creado["data"]["id"])
    assert nums == [1, 2, 3, 4]
    ComprobanteEgresoCxpService.eliminar(user, egreso_id)
    nuevo = ComprobanteEgresoCxpService.crear(user, _payload("reutiliza 4"))
    assert nuevo["data"]["numero_egreso"] == 4
    assert (
        ComprobanteEgresoCxpService.obtener_numero_sugerido(
            user, tipo_documento="comprobante-egreso", bodega_id=bodega.id
        )
        == 5
    )


@pytest.mark.django_db
def test_consecutivo_no_rellena_hueco_intermedio_tras_eliminar_egreso():
    user = UserFactory()
    _grant_egreso(user, "add_egresopago")
    _grant_egreso(user, "delete_egresopago")
    tercero = TerceroFactory(activo=True)
    fd = date(2026, 4, 10)
    bodega, _, cuenta = _setup_base_cxp(tercero=tercero, fecha=fd, saldo=Decimal("500"))

    def _payload(desc: str) -> dict:
        return {
            "tipo_documento": "comprobante-egreso",
            "bodega": bodega.id,
            "fecha": "2026-04-10",
            "tercero": tercero.id,
            "descripcion": desc,
            "valor_cuenta_bancaria": [
                {"cuenta_bancaria_caja": cuenta.id, "valor_pagado": "10"}
            ],
        }

    ids_por_num = {}
    for i in range(4):
        creado = ComprobanteEgresoCxpService.crear(user, _payload(f"P {i}"))
        ids_por_num[int(creado["data"]["numero_egreso"])] = int(creado["data"]["id"])
    ComprobanteEgresoCxpService.eliminar(user, ids_por_num[3])
    nuevo = ComprobanteEgresoCxpService.crear(user, _payload("no rellena 3"))
    assert nuevo["data"]["numero_egreso"] == 5


@pytest.mark.django_db
def test_cp22_cuadre_exacto_y_cp23_faltante():
    user = UserFactory()
    _grant_egreso(user, "add_egresopago")
    tercero = TerceroFactory(activo=True)
    fd = date(2026, 4, 10)
    # Caja 1000; abono bruto 1100 con rete 100 → neto 1000 (CP-22)
    bodega, doc_cxp, cuenta = _setup_base_cxp(
        tercero=tercero, fecha=fd, saldo=Decimal("2000")
    )

    r_ok = ComprobanteEgresoCxpService.crear(
        user,
        {
            "tipo_documento": "comprobante-egreso",
            "bodega": bodega.id,
            "fecha": "2026-04-10",
            "tercero": tercero.id,
            "descripcion": "Cuadre 1000",
            "valor_cuenta_bancaria": [
                {"cuenta_bancaria_caja": cuenta.id, "valor_pagado": "1000"}
            ],
            "obligaciones_pagadas": [
                {
                    "obligacion": doc_cxp.id,
                    "valor_pagado": "1100",
                    "valor_retefuente": "100",
                    "valor_descuento": "0",
                    "valor_reteica": "0",
                }
            ],
        },
    )
    assert Decimal(str(r_ok["data"]["valor_pagado"])) == Decimal("1100")

    forma = doc_cxp.forma_de_pago
    tipo = doc_cxp.documento.tipo_de_documento
    doc2 = DocumentoFactory(
        tercero=tercero,
        fecha=fd,
        prefijo="OC",
        numero_documento=99,
        forma_de_pago=forma,
        tipo_de_documento=tipo,
        anulado=False,
    )
    doc_cxp2 = DocumentoCxp.objects.create(
        documento=doc2,
        forma_de_pago=forma,
        fecha_vencimiento=fd,
        valor_obligacion=Decimal("5000"),
        saldo=Decimal("5000"),
    )
    with pytest.raises(CxpError) as exc:
        ComprobanteEgresoCxpService.crear(
            user,
            {
                "tipo_documento": "comprobante-egreso",
                "bodega": bodega.id,
                "fecha": "2026-04-10",
                "tercero": tercero.id,
                "descripcion": "Faltante",
                "valor_cuenta_bancaria": [
                    {"cuenta_bancaria_caja": cuenta.id, "valor_pagado": "1000"}
                ],
                "obligaciones_pagadas": [
                    {
                        "obligacion": doc_cxp2.id,
                        "valor_pagado": "1100",
                        "valor_retefuente": "0",
                        "valor_descuento": "0",
                        "valor_reteica": "0",
                    }
                ],
            },
        )
    assert "más del valor pagado" in exc.value.detail["errors"][0]["message"]


@pytest.mark.django_db
def test_cp24_sobrante():
    user = UserFactory()
    _grant_egreso(user, "add_egresopago")
    tercero = TerceroFactory(activo=True)
    fd = date(2026, 4, 10)
    bodega, doc_cxp, cuenta = _setup_base_cxp(
        tercero=tercero, fecha=fd, saldo=Decimal("1000")
    )
    with pytest.raises(CxpError) as exc:
        ComprobanteEgresoCxpService.crear(
            user,
            {
                "tipo_documento": "comprobante-egreso",
                "bodega": bodega.id,
                "fecha": "2026-04-10",
                "tercero": tercero.id,
                "descripcion": "Sobrante",
                "valor_cuenta_bancaria": [
                    {"cuenta_bancaria_caja": cuenta.id, "valor_pagado": "1000"}
                ],
                "obligaciones_pagadas": [
                    {
                        "obligacion": doc_cxp.id,
                        "valor_pagado": "1000",
                        "valor_retefuente": "100",
                        "valor_descuento": "0",
                        "valor_reteica": "0",
                    }
                ],
            },
        )
    assert "menos del valor pagado" in exc.value.detail["errors"][0]["message"]


@pytest.mark.django_db
def test_cp18_anticipo_sin_obligaciones():
    user = UserFactory()
    _grant_egreso(user, "add_egresopago")
    tercero = TerceroFactory(activo=True)
    fd = date(2026, 4, 10)
    bodega, _, cuenta = _setup_base_cxp(tercero=tercero, fecha=fd, saldo=Decimal("0"))
    r = ComprobanteEgresoCxpService.crear(
        user,
        {
            "tipo_documento": "comprobante-egreso",
            "bodega": bodega.id,
            "fecha": "2026-04-10",
            "tercero": tercero.id,
            "descripcion": "Solo caja a anticipo",
            "valor_cuenta_bancaria": [
                {"cuenta_bancaria_caja": cuenta.id, "valor_pagado": "500"}
            ],
        },
    )
    sa = SaldoAnticipoTerceroCxp.objects.get(anio=2026, mes=4, tercero_id=tercero.id)
    assert sa.saldo == Decimal("500.000000")
    assert r["data"]["valor_pagado"] == 0


@pytest.mark.django_db
def test_cp20_anticipo_sin_obligaciones_rechazado():
    user = UserFactory()
    _grant_egreso(user, "add_egresopago")
    tercero = TerceroFactory(activo=True)
    fd = date(2026, 4, 10)
    bodega, _, cuenta = _setup_base_cxp(tercero=tercero, fecha=fd, saldo=Decimal("0"))
    with pytest.raises(CxpError) as exc:
        ComprobanteEgresoCxpService.crear(
            user,
            {
                "tipo_documento": "comprobante-egreso",
                "bodega": bodega.id,
                "fecha": "2026-04-10",
                "tercero": tercero.id,
                "descripcion": "Mal",
                "valor_anticipo_aplicado": "10",
                "valor_cuenta_bancaria": [
                    {"cuenta_bancaria_caja": cuenta.id, "valor_pagado": "500"}
                ],
            },
        )
    assert (
        "anticipo sin obligaciones" in exc.value.detail["errors"][0]["message"].lower()
    )


@pytest.mark.django_db
def test_cp07_nota_credito_ok():
    user = UserFactory()
    _grant_egreso(user, "add_egresopago")
    tercero = TerceroFactory(activo=True)
    fd = date(2026, 4, 10)
    bodega, doc_cxp, _ = _setup_base_cxp(
        tercero=tercero, fecha=fd, saldo=Decimal("300")
    )
    r = ComprobanteEgresoCxpService.crear(
        user,
        {
            "tipo_documento": "nota_credito",
            "bodega": bodega.id,
            "fecha": "2026-04-10",
            "tercero": tercero.id,
            "descripcion": "NC a factura",
            "valor_cuenta_bancaria": [],
            "obligaciones_pagadas": [
                {
                    "obligacion": doc_cxp.id,
                    "valor_pagado": "200",
                    "valor_descuento": "0",
                    "valor_retefuente": "0",
                    "valor_reteica": "0",
                }
            ],
        },
    )
    assert r["data"]["obligaciones_pagadas"]
    eg = EgresoPago.objects.get(pk=r["data"]["id"])
    assert eg.tipo_documento_egreso == TipoDocumentoEgresoChoices.NOTA_CREDITO
    doc_cxp.refresh_from_db()
    assert doc_cxp.valor_notas_credito == Decimal("200")


@pytest.mark.django_db
def test_nota_credito_rechaza_anticipo_aplicado_mayor_a_cero():
    user = UserFactory()
    _grant_egreso(user, "add_egresopago")
    tercero = TerceroFactory(activo=True)
    fd = date(2026, 4, 10)
    bodega, doc_cxp, _ = _setup_base_cxp(
        tercero=tercero, fecha=fd, saldo=Decimal("300")
    )
    with pytest.raises(CxpError) as exc:
        ComprobanteEgresoCxpService.crear(
            user,
            {
                "tipo_documento": "nota_credito",
                "bodega": bodega.id,
                "fecha": "2026-04-10",
                "tercero": tercero.id,
                "descripcion": "NC con anticipo",
                "valor_anticipo_aplicado": "10",
                "valor_cuenta_bancaria": [],
                "obligaciones_pagadas": [
                    {
                        "obligacion": doc_cxp.id,
                        "valor_pagado": "200",
                    }
                ],
            },
        )
    err = exc.value.detail["errors"][0]
    assert err["field"] == "valor_anticipo_aplicado"
    assert "nota crédito no se permite aplicar anticipo" in err["message"].lower()


@pytest.mark.django_db
def test_cp08_nota_credito_sin_obligaciones():
    user = UserFactory()
    _grant_egreso(user, "add_egresopago")
    tercero = TerceroFactory(activo=True)
    fd = date(2026, 4, 10)
    bodega, _, _ = _setup_base_cxp(tercero=tercero, fecha=fd, saldo=Decimal("0"))
    with pytest.raises(CxpError) as exc:
        ComprobanteEgresoCxpService.crear(
            user,
            {
                "tipo_documento": "nota_credito",
                "bodega": bodega.id,
                "fecha": "2026-04-10",
                "tercero": tercero.id,
                "descripcion": "Sin líneas",
                "valor_cuenta_bancaria": [],
            },
        )
    assert "obligaciones" in exc.value.detail["errors"][0]["message"].lower()


@pytest.mark.django_db
def test_cp05_egreso_valido_y_crear_anulado_false():
    """CP-05: pago a caja; consecutivo: anulado = false al crear."""
    user = UserFactory()
    _grant_egreso(user, "add_egresopago")
    tercero = TerceroFactory(activo=True)
    fd = date(2026, 4, 10)
    bodega, _, cuenta = _setup_base_cxp(tercero=tercero, fecha=fd, saldo=Decimal("0"))
    r = ComprobanteEgresoCxpService.crear(
        user, _pago_base(bodega=bodega, tercero=tercero, cuenta=cuenta, monto="99.5")
    )
    assert r["data"]["anulado"] is False
    assert EgresoPago.objects.get(pk=r["data"]["id"]).anulado is False


@pytest.mark.django_db
def test_cp06_egreso_sin_cuenta_bancaria():
    user = UserFactory()
    _grant_egreso(user, "add_egresopago")
    tercero = TerceroFactory(activo=True)
    fd = date(2026, 4, 10)
    bodega, _, _ = _setup_base_cxp(tercero=tercero, fecha=fd, saldo=Decimal("0"))
    with pytest.raises(CxpError) as e:
        ComprobanteEgresoCxpService.crear(
            user,
            {
                "tipo_documento": "comprobante-egreso",
                "bodega": bodega.id,
                "fecha": "2026-04-10",
                "tercero": tercero.id,
                "descripcion": "X",
                "valor_cuenta_bancaria": [],
            },
        )
    assert e.value.detail["errors"][0]["code"] == "CXPEGR_006"


@pytest.mark.django_db
def test_cp09_cuenta_bancaria_no_existe_ctaban_003():
    user = UserFactory()
    _grant_egreso(user, "add_egresopago")
    tercero = TerceroFactory(activo=True)
    fd = date(2026, 4, 10)
    bodega, _, _ = _setup_base_cxp(tercero=tercero, fecha=fd, saldo=Decimal("0"))
    with pytest.raises(CxpError) as e:
        ComprobanteEgresoCxpService.crear(
            user,
            {
                "tipo_documento": "comprobante-egreso",
                "bodega": bodega.id,
                "fecha": "2026-04-10",
                "tercero": tercero.id,
                "descripcion": "X",
                "valor_cuenta_bancaria": [
                    {"cuenta_bancaria_caja": 999_999, "valor_pagado": "100"}
                ],
            },
        )
    assert e.value.detail["errors"][0]["code"] == "CTABAN_003"


@pytest.mark.django_db
def test_cp10_cuenta_bancaria_inactiva_ctaban_007():
    user = UserFactory()
    _grant_egreso(user, "add_egresopago")
    tercero = TerceroFactory(activo=True)
    fd = date(2026, 4, 10)
    bodega, _, _ = _setup_base_cxp(tercero=tercero, fecha=fd, saldo=Decimal("0"))
    b = BancoCaja.objects.create(descripcion="B-inact-test", activo=True)
    cuenta = CuentaBancariaCaja.objects.create(
        banco_caja=b, numero_cuenta="IN-1", activo=False
    )
    with pytest.raises(CxpError) as e:
        ComprobanteEgresoCxpService.crear(
            user,
            {
                "tipo_documento": "comprobante-egreso",
                "bodega": bodega.id,
                "fecha": "2026-04-10",
                "tercero": tercero.id,
                "descripcion": "X",
                "valor_cuenta_bancaria": [
                    {"cuenta_bancaria_caja": cuenta.id, "valor_pagado": "10"}
                ],
            },
        )
    assert e.value.detail["errors"][0]["code"] == "CTABAN_007"


@pytest.mark.django_db
def test_cp11_valor_pagado_cero():
    user = UserFactory()
    _grant_egreso(user, "add_egresopago")
    tercero = TerceroFactory(activo=True)
    fd = date(2026, 4, 10)
    bodega, _, cuenta = _setup_base_cxp(tercero=tercero, fecha=fd, saldo=Decimal("0"))
    with pytest.raises(CxpError) as e:
        ComprobanteEgresoCxpService.crear(
            user, _pago_base(bodega=bodega, tercero=tercero, cuenta=cuenta, monto="0")
        )
    assert e.value.detail["errors"][0]["code"] == "CXPEGR_006"


@pytest.mark.django_db
def test_cp12_valor_pagado_negativo():
    user = UserFactory()
    _grant_egreso(user, "add_egresopago")
    tercero = TerceroFactory(activo=True)
    fd = date(2026, 4, 10)
    bodega, _, cuenta = _setup_base_cxp(tercero=tercero, fecha=fd, saldo=Decimal("0"))
    with pytest.raises(CxpError) as e:
        ComprobanteEgresoCxpService.crear(
            user, _pago_base(bodega=bodega, tercero=tercero, cuenta=cuenta, monto="-1")
        )
    assert e.value.detail["errors"][0]["code"] == "CXPEGR_006"


@pytest.mark.django_db
def test_cp13_obligacion_sin_saldo():
    user = UserFactory()
    _grant_egreso(user, "add_egresopago")
    tercero = TerceroFactory(activo=True)
    fd = date(2026, 4, 10)
    bodega, doc0, cuenta = _setup_base_cxp(
        tercero=tercero, fecha=fd, saldo=Decimal("0")
    )
    with pytest.raises(CxpError) as e:
        ComprobanteEgresoCxpService.crear(
            user,
            {
                **_pago_base(bodega=bodega, tercero=tercero, cuenta=cuenta, monto="1"),
                "obligaciones_pagadas": [
                    {
                        "obligacion": doc0.id,
                        "valor_pagado": "1",
                        "valor_descuento": "0",
                        "valor_retefuente": "0",
                        "valor_reteica": "0",
                    }
                ],
            },
        )
    assert "no tiene saldo" in e.value.detail["errors"][0]["message"].lower()


@pytest.mark.django_db
def test_cp14_abono_mayor_al_saldo():
    user = UserFactory()
    _grant_egreso(user, "add_egresopago")
    tercero = TerceroFactory(activo=True)
    fd = date(2026, 4, 10)
    bodega, doc_cxp, cuenta = _setup_base_cxp(
        tercero=tercero, fecha=fd, saldo=Decimal("100")
    )
    with pytest.raises(CxpError) as e:
        ComprobanteEgresoCxpService.crear(
            user,
            {
                **_pago_base(
                    bodega=bodega, tercero=tercero, cuenta=cuenta, monto="200"
                ),
                "obligaciones_pagadas": [
                    {
                        "obligacion": doc_cxp.id,
                        "valor_pagado": "150",
                        "valor_descuento": "0",
                        "valor_retefuente": "0",
                        "valor_reteica": "0",
                    }
                ],
            },
        )
    assert "supera" in e.value.detail["errors"][0]["message"].lower()


@pytest.mark.django_db
def test_cp15_retefuente_mayor_que_saldo():
    user = UserFactory()
    _grant_egreso(user, "add_egresopago")
    tercero = TerceroFactory(activo=True)
    fd = date(2026, 4, 10)
    bodega, doc_cxp, cuenta = _setup_base_cxp(
        tercero=tercero, fecha=fd, saldo=Decimal("100")
    )
    with pytest.raises(CxpError) as e:
        ComprobanteEgresoCxpService.crear(
            user,
            {
                **_pago_base(
                    bodega=bodega, tercero=tercero, cuenta=cuenta, monto="100"
                ),
                "obligaciones_pagadas": [
                    {
                        "obligacion": doc_cxp.id,
                        "valor_pagado": "100",
                        "valor_descuento": "0",
                        "valor_retefuente": "120",
                        "valor_reteica": "0",
                    }
                ],
            },
        )
    assert (
        "retefuente" in e.value.detail["errors"][0]["message"].lower()
        or "rete" in e.value.detail["errors"][0]["message"].lower()
    )


@pytest.mark.django_db
def test_cp16_descuento_mayor_que_saldo():
    user = UserFactory()
    _grant_egreso(user, "add_egresopago")
    tercero = TerceroFactory(activo=True)
    fd = date(2026, 4, 10)
    bodega, doc_cxp, cuenta = _setup_base_cxp(
        tercero=tercero, fecha=fd, saldo=Decimal("100")
    )
    with pytest.raises(CxpError) as e:
        ComprobanteEgresoCxpService.crear(
            user,
            {
                **_pago_base(
                    bodega=bodega, tercero=tercero, cuenta=cuenta, monto="100"
                ),
                "obligaciones_pagadas": [
                    {
                        "obligacion": doc_cxp.id,
                        "valor_pagado": "100",
                        "valor_descuento": "150",
                        "valor_retefuente": "0",
                        "valor_reteica": "0",
                    }
                ],
            },
        )
    assert "descuento" in e.value.detail["errors"][0]["message"].lower()


@pytest.mark.django_db
def test_cp17_multiples_obligaciones():
    user = UserFactory()
    _grant_egreso(user, "add_egresopago")
    tercero = TerceroFactory(activo=True)
    fd = date(2026, 4, 10)
    bodega, d1, cuenta = _setup_base_cxp(
        tercero=tercero, fecha=fd, saldo=Decimal("300")
    )
    d2 = _nueva_obligacion(tercero, fd, Decimal("200"), 2)
    r = ComprobanteEgresoCxpService.crear(
        user,
        {
            **_pago_base(bodega=bodega, tercero=tercero, cuenta=cuenta, monto="200"),
            "obligaciones_pagadas": [
                {
                    "obligacion": d1.id,
                    "valor_pagado": "100",
                    "valor_descuento": "0",
                    "valor_retefuente": "0",
                    "valor_reteica": "0",
                },
                {
                    "obligacion": d2.id,
                    "valor_pagado": "100",
                    "valor_descuento": "0",
                    "valor_retefuente": "0",
                    "valor_reteica": "0",
                },
            ],
        },
    )
    assert Decimal(str(r["data"]["valor_pagado"])) == Decimal("200")
    assert (
        EgresoObligacionPagada.objects.filter(egreso_pago_id=r["data"]["id"]).count()
        == 2
    )


@pytest.mark.django_db
def test_cp19_anticipo_aplicado_con_obligaciones():
    user = UserFactory()
    _grant_egreso(user, "add_egresopago")
    tercero = TerceroFactory(activo=True)
    fd = date(2026, 4, 10)
    bodega, doc_cxp, cuenta = _setup_base_cxp(
        tercero=tercero, fecha=fd, saldo=Decimal("1000")
    )
    # Saldo inicial de anticipo vía egreso (la BD recalcula cpe_saldo_anticipo_tercero solo desde egresos).
    ComprobanteEgresoCxpService.crear(
        user,
        {
            "tipo_documento": "comprobante-egreso",
            "bodega": bodega.id,
            "fecha": "2026-04-10",
            "tercero": tercero.id,
            "descripcion": "Carga anticipo",
            "valor_cuenta_bancaria": [
                {"cuenta_bancaria_caja": cuenta.id, "valor_pagado": "400"}
            ],
        },
    )
    r = ComprobanteEgresoCxpService.crear(
        user,
        {
            **_pago_base(bodega=bodega, tercero=tercero, cuenta=cuenta, monto="200"),
            "valor_anticipo_aplicado": "300",
            "obligaciones_pagadas": [
                {
                    "obligacion": doc_cxp.id,
                    "valor_pagado": "500",
                    "valor_descuento": "0",
                    "valor_retefuente": "0",
                    "valor_reteica": "0",
                }
            ],
        },
    )
    sa = SaldoAnticipoTerceroCxp.objects.get(anio=2026, mes=4, tercero_id=tercero.id)
    assert sa.saldo == Decimal("100.000000")
    assert Decimal(str(r["data"]["valor_anticipo_aplicado"])) == Decimal("300")


@pytest.mark.django_db
def test_cp21_anticipo_mayor_que_disponible():
    user = UserFactory()
    _grant_egreso(user, "add_egresopago")
    tercero = TerceroFactory(activo=True)
    fd = date(2026, 4, 10)
    bodega, doc_cxp, cuenta = _setup_base_cxp(
        tercero=tercero, fecha=fd, saldo=Decimal("200")
    )
    ComprobanteEgresoCxpService.crear(
        user,
        {
            "tipo_documento": "comprobante-egreso",
            "bodega": bodega.id,
            "fecha": "2026-04-10",
            "tercero": tercero.id,
            "descripcion": "Anticipo disponible",
            "valor_cuenta_bancaria": [
                {"cuenta_bancaria_caja": cuenta.id, "valor_pagado": "100"}
            ],
        },
    )
    with pytest.raises(CxpError) as e:
        ComprobanteEgresoCxpService.crear(
            user,
            {
                **_pago_base(bodega=bodega, tercero=tercero, cuenta=cuenta, monto="10"),
                "valor_anticipo_aplicado": "150",
                "obligaciones_pagadas": [
                    {
                        "obligacion": doc_cxp.id,
                        "valor_pagado": "20",
                        "valor_descuento": "0",
                        "valor_retefuente": "0",
                        "valor_reteica": "0",
                    }
                ],
            },
        )
    assert "anticipo" in e.value.detail["errors"][0]["message"].lower()


@pytest.mark.django_db
def test_cp25_pago_mas_anticipo_cuadre_900_mas_100_rete():
    """Pago 500 + anticipo 500; bruto 1100 con rete 100 → neto 1000 (cuadre)."""
    user = UserFactory()
    _grant_egreso(user, "add_egresopago")
    tercero = TerceroFactory(activo=True)
    fd = date(2026, 4, 10)
    bodega, doc_cxp, cuenta = _setup_base_cxp(
        tercero=tercero, fecha=fd, saldo=Decimal("5000")
    )
    ComprobanteEgresoCxpService.crear(
        user,
        {
            "tipo_documento": "comprobante-egreso",
            "bodega": bodega.id,
            "fecha": "2026-04-10",
            "tercero": tercero.id,
            "descripcion": "Anticipo disponible",
            "valor_cuenta_bancaria": [
                {"cuenta_bancaria_caja": cuenta.id, "valor_pagado": "500"}
            ],
        },
    )
    r = ComprobanteEgresoCxpService.crear(
        user,
        {
            **_pago_base(bodega=bodega, tercero=tercero, cuenta=cuenta, monto="500"),
            "valor_anticipo_aplicado": "500",
            "obligaciones_pagadas": [
                {
                    "obligacion": doc_cxp.id,
                    "valor_pagado": "1100",
                    "valor_descuento": "0",
                    "valor_retefuente": "100",
                    "valor_reteica": "0",
                }
            ],
        },
    )
    assert Decimal(str(r["data"]["valor_pagado"])) == Decimal("1100")


@pytest.mark.django_db
def test_cp26_exceso_neto_versus_disponible_menos_rete():
    """Caja+anticipo 1000, rete 100 en línea, neto 950 vs disponible 1000 → sobrante."""
    user = UserFactory()
    _grant_egreso(user, "add_egresopago")
    tercero = TerceroFactory(activo=True)
    fd = date(2026, 4, 10)
    bodega, doc_cxp, cuenta = _setup_base_cxp(
        tercero=tercero, fecha=fd, saldo=Decimal("2000")
    )
    with pytest.raises(CxpError) as e:
        ComprobanteEgresoCxpService.crear(
            user,
            {
                **_pago_base(
                    bodega=bodega, tercero=tercero, cuenta=cuenta, monto="1000"
                ),
                "obligaciones_pagadas": [
                    {
                        "obligacion": doc_cxp.id,
                        "valor_pagado": "1050",
                        "valor_descuento": "0",
                        "valor_retefuente": "100",
                        "valor_reteica": "0",
                    }
                ],
            },
        )
    assert "menos" in e.value.detail["errors"][0]["message"].lower()


@pytest.mark.django_db
def test_cp27_nota_credito_con_retenciones_cuadre_linea():
    user = UserFactory()
    _grant_egreso(user, "add_egresopago")
    tercero = TerceroFactory(activo=True)
    fd = date(2026, 4, 10)
    bodega, doc_cxp, _ = _setup_base_cxp(
        tercero=tercero, fecha=fd, saldo=Decimal("500")
    )
    r = ComprobanteEgresoCxpService.crear(
        user,
        {
            "tipo_documento": "nota_credito",
            "bodega": bodega.id,
            "fecha": "2026-04-10",
            "tercero": tercero.id,
            "descripcion": "NC rete",
            "valor_cuenta_bancaria": [],
            "obligaciones_pagadas": [
                {
                    "obligacion": doc_cxp.id,
                    "valor_pagado": "100",
                    "valor_descuento": "0",
                    "valor_retefuente": "20",
                    "valor_reteica": "0",
                }
            ],
        },
    )
    assert Decimal(
        str(r["data"]["obligaciones_pagadas"][0]["valor_retefuente"])
    ) == Decimal("20")


@pytest.mark.django_db
def test_cp28_nota_credito_rete_mayor_que_saldo_oblig():
    user = UserFactory()
    _grant_egreso(user, "add_egresopago")
    tercero = TerceroFactory(activo=True)
    fd = date(2026, 4, 10)
    bodega, doc_cxp, _ = _setup_base_cxp(
        tercero=tercero, fecha=fd, saldo=Decimal("100")
    )
    with pytest.raises(CxpError) as e:
        ComprobanteEgresoCxpService.crear(
            user,
            {
                "tipo_documento": "nota_credito",
                "bodega": bodega.id,
                "fecha": "2026-04-10",
                "tercero": tercero.id,
                "descripcion": "Inconsistente",
                "obligaciones_pagadas": [
                    {
                        "obligacion": doc_cxp.id,
                        "valor_pagado": "100",
                        "valor_retefuente": "200",
                        "valor_descuento": "0",
                        "valor_reteica": "0",
                    }
                ],
            },
        )
    assert e.value.detail["errors"][0]["code"] == "CXPEGR_006"


@pytest.mark.django_db
def test_obtener_get_export_excel_y_pdf():
    user = UserFactory()
    _grant_egreso(user, "add_egresopago")
    _grant_egreso(user, "view_egresopago")
    tercero = TerceroFactory(activo=True)
    fd = date(2026, 4, 10)
    bodega, _, cuenta = _setup_base_cxp(tercero=tercero, fecha=fd, saldo=Decimal("0"))
    c = ComprobanteEgresoCxpService.crear(
        user, _pago_base(bodega=bodega, tercero=tercero, cuenta=cuenta, monto="1")
    )
    eid = c["data"]["id"]
    x = ComprobanteEgresoCxpService.obtener(user, eid, export="excel")
    assert isinstance(x, FileResponse)
    assert "spreadsheet" in (x.get("Content-Type") or "")

    with patch(
        "ewoa.cxp.services.comprobante_egreso_cxp_service.HTML.write_pdf",
        return_value=b"%PDF-1.4",
    ):
        p = ComprobanteEgresoCxpService.obtener(user, eid, export="pdf")
    assert isinstance(p, FileResponse)
    assert p.get("Content-Type") == "application/pdf"


@pytest.mark.django_db
def test_perm_view_obtener():
    user = UserFactory()
    _grant_egreso(user, "add_egresopago")
    tercero = TerceroFactory(activo=True)
    fd = date(2026, 4, 10)
    bodega, _, cuenta = _setup_base_cxp(tercero=tercero, fecha=fd, saldo=Decimal("0"))
    creado = ComprobanteEgresoCxpService.crear(
        user,
        {
            "tipo_documento": "comprobante-egreso",
            "bodega": bodega.id,
            "fecha": "2026-04-10",
            "tercero": tercero.id,
            "descripcion": "X",
            "valor_cuenta_bancaria": [
                {"cuenta_bancaria_caja": cuenta.id, "valor_pagado": "50"}
            ],
        },
    )
    u2 = UserFactory()
    with pytest.raises(CxpError) as exc:
        ComprobanteEgresoCxpService.obtener(u2, int(creado["data"]["id"]))
    assert exc.value.detail["errors"][0]["code"] == "CXPEGR_001"
    u2.is_staff = True
    u2.is_superuser = True
    u2.save(update_fields=["is_staff", "is_superuser"])
    g = ComprobanteEgresoCxpService.obtener(u2, int(creado["data"]["id"]))
    assert g["data"]["id"] == creado["data"]["id"]


@pytest.mark.django_db
def test_enviar_comprobante_email_sin_permiso():
    user = UserFactory()
    with pytest.raises(CxpError) as exc:
        ComprobanteEgresoCxpService.enviar_comprobante_por_email(
            user,
            1,
            {"emails": ["correo@example.com"]},
        )
    assert exc.value.detail["errors"][0]["code"] == "CXPEGR_001"
    assert (
        "enviar comprobantes de egreso por correo"
        in exc.value.detail["errors"][0]["message"].lower()
    )


@pytest.mark.django_db
def test_enviar_comprobante_email_emails_requerido():
    user = UserFactory()
    _grant_egreso(user, "add_egresopago")
    _grant_egreso(user, "view_egresopago")
    tercero = TerceroFactory(activo=True)
    fd = date(2026, 4, 10)
    bodega, _, cuenta = _setup_base_cxp(tercero=tercero, fecha=fd, saldo=Decimal("0"))
    creado = ComprobanteEgresoCxpService.crear(
        user, _pago_base(bodega=bodega, tercero=tercero, cuenta=cuenta, monto="50")
    )
    with pytest.raises(CxpError) as exc:
        ComprobanteEgresoCxpService.enviar_comprobante_por_email(
            user,
            int(creado["data"]["id"]),
            {"emails": []},
        )
    assert exc.value.detail["errors"][0]["code"] == "CXPEGR_006"
    assert exc.value.detail["errors"][0]["field"] == "emails"


@pytest.mark.django_db
def test_enviar_comprobante_email_ok():
    user = UserFactory()
    _grant_egreso(user, "add_egresopago")
    _grant_egreso(user, "view_egresopago")
    tercero = TerceroFactory(activo=True)
    fd = date(2026, 4, 10)
    bodega, _, cuenta = _setup_base_cxp(tercero=tercero, fecha=fd, saldo=Decimal("0"))
    creado = ComprobanteEgresoCxpService.crear(
        user, _pago_base(bodega=bodega, tercero=tercero, cuenta=cuenta, monto="50")
    )
    eid = int(creado["data"]["id"])

    with patch(
        "ewoa.cxp.services.comprobante_egreso_cxp_service.HTML.write_pdf",
        return_value=b"%PDF-1.4",
    ), patch(
        "ewoa.cxp.services.comprobante_egreso_cxp_service.EnvioCorreo.enviar_correo_servidor_oceanic",
        return_value="Correo electrónico enviado",
    ) as enviar_mock:
        out = ComprobanteEgresoCxpService.enviar_comprobante_por_email(
            user,
            eid,
            {"emails": ["correo@example.com"]},
        )
    assert out["message"] == "Comprobante de Egreso enviado exitosamente"
    assert out["data"]["respuesta"] == "Correo electrónico enviado"
    assert enviar_mock.call_count == 1


def test__perm_usa_has_perm_comprobante_egreso():
    calls = {"n": 0}

    def fake_has_perm(p):
        calls["n"] += 1
        return p == "cxp.add_egresopago"

    user = SimpleNamespace(
        is_authenticated=True, has_perm=fake_has_perm, pk=1, get_username=lambda: "u"
    )
    ComprobanteEgresoCxpService._perm(user, "cxp.add_egresopago")
    with pytest.raises(CxpError) as e:
        ComprobanteEgresoCxpService._perm(user, "cxp.view_egresopago")
    assert e.value.detail["errors"][0]["code"] == "CXPEGR_001"


@pytest.mark.django_db
def test_anular_comprobante_no_existe_cxpegr_003():
    user = UserFactory(is_staff=True, is_superuser=True)
    with pytest.raises(CxpError) as exc:
        ComprobanteEgresoCxpService.anular(user, 999999)
    assert exc.value.detail["errors"][0]["code"] == "CXPEGR_003"
    assert (
        exc.value.detail["errors"][0]["message"] == "Comprobante de egreso no existe."
    )


@pytest.mark.django_db
def test_anular_comprobante_sin_permiso():
    user = UserFactory()
    with pytest.raises(CxpError) as exc:
        ComprobanteEgresoCxpService.anular(user, 1)
    assert exc.value.detail["errors"][0]["code"] == "CXPEGR_001"
    assert "anular comprobantes" in exc.value.detail["errors"][0]["message"].lower()


@pytest.mark.django_db
def test_anular_comprobante_periodo_cerrado():
    user = UserFactory(is_staff=True, is_superuser=True)
    creador = UserFactory()
    _grant_egreso(creador, "add_egresopago")
    tercero = TerceroFactory(activo=True)
    bodega, _, cuenta = _setup_base_cxp(
        tercero=tercero, fecha=date(2026, 4, 10), saldo=Decimal("0")
    )
    creado = ComprobanteEgresoCxpService.crear(
        creador,
        _pago_base(bodega=bodega, tercero=tercero, cuenta=cuenta, monto="100"),
    )
    Periodo.objects.filter(anio=2026, mes=4).update(estado=EstadoPeriodoChoices.CERRADO)
    with pytest.raises(CxpError) as exc:
        ComprobanteEgresoCxpService.anular(user, int(creado["data"]["id"]))
    assert exc.value.detail["errors"][0]["code"] == "PER_007"


@pytest.mark.django_db
def test_anular_comprobante_ya_anulado():
    user = UserFactory(is_staff=True, is_superuser=True)
    creador = UserFactory()
    _grant_egreso(creador, "add_egresopago")
    tercero = TerceroFactory(activo=True)
    fd = date(2026, 4, 10)
    bodega, _, cuenta = _setup_base_cxp(tercero=tercero, fecha=fd, saldo=Decimal("0"))
    creado = ComprobanteEgresoCxpService.crear(
        creador,
        _pago_base(bodega=bodega, tercero=tercero, cuenta=cuenta, monto="100"),
    )
    eid = int(creado["data"]["id"])
    ComprobanteEgresoCxpService.anular(user, eid)
    with pytest.raises(CxpError) as exc:
        ComprobanteEgresoCxpService.anular(user, eid)
    assert "ya fue anulado" in exc.value.detail["errors"][0]["message"].lower()


@pytest.mark.django_db
def test_anular_reversa_saldos_y_anticipo():
    user = UserFactory(is_staff=True, is_superuser=True)
    creador = UserFactory()
    _grant_egreso(creador, "add_egresopago")
    tercero = TerceroFactory(activo=True)
    fd = date(2026, 4, 10)
    bodega, doc_cxp, cuenta = _setup_base_cxp(
        tercero=tercero, fecha=fd, saldo=Decimal("1000")
    )
    ComprobanteEgresoCxpService.crear(
        creador,
        {
            "tipo_documento": "comprobante-egreso",
            "bodega": bodega.id,
            "fecha": "2026-04-10",
            "tercero": tercero.id,
            "descripcion": "Anticipo inicial",
            "valor_cuenta_bancaria": [
                {"cuenta_bancaria_caja": cuenta.id, "valor_pagado": "300"}
            ],
        },
    )
    creado = ComprobanteEgresoCxpService.crear(
        creador,
        {
            **_pago_base(bodega=bodega, tercero=tercero, cuenta=cuenta, monto="200"),
            "valor_anticipo_aplicado": "100",
            "obligaciones_pagadas": [
                {
                    "obligacion": doc_cxp.id,
                    "valor_pagado": "300",
                    "valor_descuento": "0",
                    "valor_retefuente": "0",
                    "valor_reteica": "0",
                }
            ],
        },
    )
    eid = int(creado["data"]["id"])
    anulado = ComprobanteEgresoCxpService.anular(user, eid)
    assert anulado["data"]["anulado"] is True

    doc_cxp.refresh_from_db()
    assert doc_cxp.saldo == Decimal("1000.000000")

    anticipo = SaldoAnticipoTerceroCxp.objects.get(anio=2026, mes=4, tercero=tercero)
    assert anticipo.saldo == Decimal("300.000000")


@pytest.mark.django_db
def test_eliminar_comprobante_no_existe_cxpegr_003():
    user = UserFactory(is_staff=True, is_superuser=True)
    with pytest.raises(CxpError) as exc:
        ComprobanteEgresoCxpService.eliminar(user, 999999)
    assert exc.value.detail["errors"][0]["code"] == "CXPEGR_003"
    assert (
        exc.value.detail["errors"][0]["message"] == "Comprobante de egreso no existe."
    )


@pytest.mark.django_db
def test_eliminar_comprobante_sin_permiso():
    user = UserFactory()
    with pytest.raises(CxpError) as exc:
        ComprobanteEgresoCxpService.eliminar(user, 1)
    assert exc.value.detail["errors"][0]["code"] == "CXPEGR_001"
    assert "eliminar" in exc.value.detail["errors"][0]["message"].lower()


@pytest.mark.django_db
def test_eliminar_comprobante_periodo_cerrado():
    user = UserFactory(is_staff=True, is_superuser=True)
    creador = UserFactory()
    _grant_egreso(creador, "add_egresopago")
    _grant_egreso(user, "delete_egresopago")
    tercero = TerceroFactory(activo=True)
    bodega, _, cuenta = _setup_base_cxp(
        tercero=tercero, fecha=date(2026, 4, 10), saldo=Decimal("0")
    )
    creado = ComprobanteEgresoCxpService.crear(
        creador,
        _pago_base(bodega=bodega, tercero=tercero, cuenta=cuenta, monto="100"),
    )
    Periodo.objects.filter(anio=2026, mes=4).update(estado=EstadoPeriodoChoices.CERRADO)
    with pytest.raises(CxpError) as exc:
        ComprobanteEgresoCxpService.eliminar(user, int(creado["data"]["id"]))
    assert exc.value.detail["errors"][0]["code"] == "PER_007"


@pytest.mark.django_db
def test_eliminar_reversa_saldos_y_anticipo():
    user = UserFactory(is_staff=True, is_superuser=True)
    _grant_egreso(user, "delete_egresopago")
    creador = UserFactory()
    _grant_egreso(creador, "add_egresopago")
    tercero = TerceroFactory(activo=True)
    fd = date(2026, 4, 10)
    bodega, doc_cxp, cuenta = _setup_base_cxp(
        tercero=tercero, fecha=fd, saldo=Decimal("1000")
    )
    ComprobanteEgresoCxpService.crear(
        creador,
        {
            "tipo_documento": "comprobante-egreso",
            "bodega": bodega.id,
            "fecha": "2026-04-10",
            "tercero": tercero.id,
            "descripcion": "Anticipo inicial",
            "valor_cuenta_bancaria": [
                {"cuenta_bancaria_caja": cuenta.id, "valor_pagado": "300"}
            ],
        },
    )
    creado = ComprobanteEgresoCxpService.crear(
        creador,
        {
            **_pago_base(bodega=bodega, tercero=tercero, cuenta=cuenta, monto="200"),
            "valor_anticipo_aplicado": "100",
            "obligaciones_pagadas": [
                {
                    "obligacion": doc_cxp.id,
                    "valor_pagado": "300",
                    "valor_descuento": "0",
                    "valor_retefuente": "0",
                    "valor_reteica": "0",
                }
            ],
        },
    )
    eid = int(creado["data"]["id"])
    eliminado = ComprobanteEgresoCxpService.eliminar(user, eid)
    assert eliminado["data"]["id"] == eid
    assert not EgresoPago.objects.filter(id=eid).exists()

    doc_cxp.refresh_from_db()
    assert doc_cxp.saldo == Decimal("1000.000000")

    anticipo = SaldoAnticipoTerceroCxp.objects.get(anio=2026, mes=4, tercero=tercero)
    assert anticipo.saldo == Decimal("300.000000")


@pytest.mark.django_db
def test_crear_rechaza_cuenta_bancaria_duplicada_en_payload():
    user = UserFactory()
    _grant_egreso(user, "add_egresopago")
    tercero = TerceroFactory(activo=True)
    fd = date(2026, 4, 10)
    bodega, _, cuenta = _setup_base_cxp(tercero=tercero, fecha=fd, saldo=Decimal("0"))

    with pytest.raises(CxpError) as exc:
        ComprobanteEgresoCxpService.crear(
            user,
            {
                "tipo_documento": "comprobante-egreso",
                "bodega": bodega.id,
                "fecha": "2026-04-10",
                "tercero": tercero.id,
                "descripcion": "Cuenta repetida",
                "valor_cuenta_bancaria": [
                    {"cuenta_bancaria_caja": cuenta.id, "valor_pagado": "50"},
                    {"cuenta_bancaria_caja": cuenta.id, "valor_pagado": "50"},
                ],
            },
        )
    err = exc.value.detail["errors"][0]
    assert err["field"] == "valor_cuenta_bancaria"
    assert "repetir la misma cuenta" in err["message"]


@pytest.mark.django_db
def test_crear_rechaza_obligacion_duplicada_en_payload():
    user = UserFactory()
    _grant_egreso(user, "add_egresopago")
    tercero = TerceroFactory(activo=True)
    fd = date(2026, 4, 10)
    bodega, doc_cxp, cuenta = _setup_base_cxp(
        tercero=tercero, fecha=fd, saldo=Decimal("500")
    )

    with pytest.raises(CxpError) as exc:
        ComprobanteEgresoCxpService.crear(
            user,
            {
                "tipo_documento": "comprobante-egreso",
                "bodega": bodega.id,
                "fecha": "2026-04-10",
                "tercero": tercero.id,
                "descripcion": "Obligación repetida",
                "valor_cuenta_bancaria": [
                    {"cuenta_bancaria_caja": cuenta.id, "valor_pagado": "100"}
                ],
                "obligaciones_pagadas": [
                    {"obligacion": doc_cxp.id, "valor_pagado": "50"},
                    {"obligacion": doc_cxp.id, "valor_pagado": "50"},
                ],
            },
        )
    err = exc.value.detail["errors"][0]
    assert err["field"] == "obligaciones_pagadas"
    assert "repetir la misma obligación" in err["message"]


@pytest.mark.django_db
def test_listar_filtra_por_anulado():
    user = UserFactory()
    _grant_egreso(user, "add_egresopago")
    _grant_egreso(user, "change_egresopago")
    _grant_egreso(user, "view_egresopago")
    tercero = TerceroFactory(activo=True)
    fecha = date(2026, 4, 10)
    bodega, _, cuenta = _setup_base_cxp(
        tercero=tercero, fecha=fecha, saldo=Decimal("1000")
    )

    activo = ComprobanteEgresoCxpService.crear(
        user,
        _pago_base(bodega=bodega, tercero=tercero, cuenta=cuenta, descripcion="Activo"),
    )["data"]
    anulado = ComprobanteEgresoCxpService.crear(
        user,
        _pago_base(
            bodega=bodega,
            tercero=tercero,
            cuenta=cuenta,
            descripcion="Anulado",
            monto="200",
        ),
    )["data"]
    ComprobanteEgresoCxpService.anular(user, anulado["id"])

    todos = ComprobanteEgresoCxpService.listar(user, tipo="comprobante-egreso")["data"]
    pagados = ComprobanteEgresoCxpService.listar(
        user, tipo="comprobante-egreso", anulado=False
    )["data"]
    solo_anulados = ComprobanteEgresoCxpService.listar(
        user, tipo="comprobante-egreso", anulado=True
    )["data"]

    assert len(todos) == 2
    assert len(pagados) == 1
    assert pagados[0]["id"] == activo["id"]
    assert len(solo_anulados) == 1
    assert solo_anulados[0]["id"] == anulado["id"]


@pytest.mark.django_db
@patch(
    "ewoa.cxp.services.comprobante_egreso_cxp_service."
    "EgresoInterfazContabilidadService.encolar_si_aplica",
    return_value={"aplica": False},
)
@patch.object(ConfiguracionCxcService, "get_ajuste_al_peso", return_value=Decimal("500"))
def test_pago_ajuste_al_peso_cierra_faltante_hasta_tope(_mock_ajuste, _mock_ctb):
    """Saldo 59.500, caja 59.000: el faltante 500 va a ajuste al peso (tope 500)."""
    user = UserFactory()
    _grant_egreso(user, "add_egresopago")
    tercero = TerceroFactory(activo=True)
    fd = date(2026, 4, 10)
    bodega, doc_cxp, cuenta = _setup_base_cxp(
        tercero=tercero, fecha=fd, saldo=Decimal("59500")
    )
    r = ComprobanteEgresoCxpService.crear(
        user,
        {
            "tipo_documento": "comprobante-egreso",
            "bodega": bodega.id,
            "fecha": "2026-04-10",
            "tercero": tercero.id,
            "descripcion": "Pago con ajuste",
            "valor_cuenta_bancaria": [
                {"cuenta_bancaria_caja": cuenta.id, "valor_pagado": "59000"}
            ],
            "obligaciones_pagadas": [
                {
                    "obligacion": doc_cxp.id,
                    "valor_pagado": "59000",
                    "valor_descuento": "0",
                    "valor_retefuente": "0",
                    "valor_reteica": "0",
                }
            ],
        },
    )
    det = EgresoObligacionPagada.objects.get(egreso_pago_id=r["data"]["id"])
    assert det.ajuste_al_peso == Decimal("500")
    assert det.valor_pagado == Decimal("59500")
    doc_cxp.refresh_from_db()
    assert doc_cxp.saldo == Decimal("0")


@pytest.mark.django_db
@patch(
    "ewoa.cxp.services.comprobante_egreso_cxp_service."
    "EgresoInterfazContabilidadService.encolar_si_aplica",
    return_value={"aplica": False},
)
@patch.object(
    ReversionInterfazContabilidadService,
    "revertir_egreso_cxp_al_eliminar",
    return_value={"aplica": True, "revertido_ct": False},
)
def test_eliminar_egreso_invoca_reversion_contabilidad(mock_revertir, _mock_ctb):
    user = UserFactory()
    _grant_egreso(user, "add_egresopago")
    _grant_egreso(user, "delete_egresopago")
    tercero = TerceroFactory(activo=True)
    fd = date(2026, 4, 10)
    bodega, doc_cxp, cuenta = _setup_base_cxp(
        tercero=tercero, fecha=fd, saldo=Decimal("1000")
    )
    creado = ComprobanteEgresoCxpService.crear(
        user,
        {
            "tipo_documento": "comprobante-egreso",
            "bodega": bodega.id,
            "fecha": "2026-04-10",
            "tercero": tercero.id,
            "descripcion": "P",
            "valor_cuenta_bancaria": [
                {"cuenta_bancaria_caja": cuenta.id, "valor_pagado": "100"}
            ],
            "obligaciones_pagadas": [
                {
                    "obligacion": doc_cxp.id,
                    "valor_pagado": "100",
                    "valor_descuento": "0",
                    "valor_retefuente": "0",
                    "valor_reteica": "0",
                }
            ],
        },
    )
    egreso_id = creado["data"]["id"]
    ComprobanteEgresoCxpService.eliminar(user, egreso_id)
    mock_revertir.assert_called_once_with(user, egreso_id)
