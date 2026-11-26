from datetime import date
from decimal import Decimal
from unittest.mock import patch

import pytest
from django.contrib.auth.models import Permission

from ewoa.common.models.periodo import EstadoPeriodoChoices, Periodo
from ewoa.common.tests.factories import PeriodoFactory, TerceroFactory
from ewoa.cxc.errors.errores_catalogos_cxc import CxcCatalogoError
from ewoa.cxc.models import (
    BancoCaja,
    ConsecutivoNotaCreditoCxc,
    ConsecutivoReciboCxc,
    CuentaBancariaCaja,
    DocumentoCxc,
    ReciboCaja,
    ReciboCuentaBancaria,
    ReciboFacturaPagada,
    SaldoCxc,
)
from ewoa.cxc.models.documento_saldo import SaldoAnticipoTercero
from ewoa.cxc.services.configuracion_cxc_service import ConfiguracionCxcService
from ewoa.cxc.services.listado_recibos_cxc_service import ListadoRecibosCxcService
from ewoa.contabilidad.services.reversion_interfaz_contabilidad_service import (
    ReversionInterfazContabilidadService,
)
from ewoa.cxc.services.recibo_cxc_service import (
    MSG_CXC_RECIBO_OTRO_DOC_CREADO,
    MSG_CXC_RECIBO_PAGO_A_FACTURAS,
    MSG_CXC_RECIBO_PAGO_CON_EXCEDENTE,
    MSG_CXC_RECIBO_SOLO_EXCEDENTE,
    NAT_CXC_OTRO_DOC,
    NAT_CXC_RECIBO_PAGO_EXC,
    NAT_CXC_RECIBO_PAGO_FACTURAS,
    NAT_CXC_RECIBO_SOLO_EXCEDENTE,
    ReciboCxcService,
)
from ewoa.inventory.tests.factories import (
    BodegaFactory,
    DocumentoFactory,
    FormaDePagoFactory,
)
from ewoa.users.tests.factories import UserFactory


def _grant_perm(user, codename, model):
    perm = Permission.objects.get(
        codename=codename,
        content_type__app_label="cxc",
        content_type__model=model,
    )
    user.user_permissions.add(perm)


@pytest.mark.django_db
def test_create_recibo_ok_con_factura_pagada_y_excedente():
    user = UserFactory()
    _grant_perm(user, "add_recibocaja", "recibocaja")
    PeriodoFactory(anio=2026, mes=4, estado=EstadoPeriodoChoices.ABIERTO)
    bodega = BodegaFactory(activo=True)
    tercero = TerceroFactory(activo=True)
    banco = BancoCaja.objects.create(descripcion="Caja principal", activo=True)
    cuenta = CuentaBancariaCaja.objects.create(
        banco_caja=banco,
        numero_cuenta="001",
        activo=True,
    )

    documento = DocumentoFactory(
        tercero=tercero,
        fecha=date(2026, 4, 2),
        prefijo="FV",
        numero_documento=123,
        anulado=False,
    )
    doc_cxc = DocumentoCxc.objects.create(
        documento=documento,
        forma_de_pago=documento.forma_de_pago,
        fecha_vencimiento=date(2026, 4, 30),
        valor_factura=Decimal("100"),
        saldo=Decimal("100"),
    )

    payload = {
        "tipo_documento": "recibo",
        "bodega": bodega.id,
        "fecha": "2026-04-10",
        "tercero": tercero.id,
        "descripcion": "Pago parcial de cartera",
        "valor_cuenta_bancaria": [
            {"cuenta_bancaria_caja": cuenta.id, "valor_recibido": "120"}
        ],
        "facturas_pagadas": [
            {
                "factura": doc_cxc.id,
                "valor_pagado": "100",
                "valor_descuento": "0",
                "valor_retefuente": "0",
                "valor_reteica": "0",
                "ajuste_al_peso": "0",
            }
        ],
    }

    out = ReciboCxcService().create_recibo(user, payload)

    assert out["message"] == MSG_CXC_RECIBO_PAGO_CON_EXCEDENTE
    assert out["data"]["naturaleza_creacion"] == NAT_CXC_RECIBO_PAGO_EXC
    assert out["data"]["numero_recibo"] == 1
    assert Decimal(str(out["data"]["valor_excedente"])) == Decimal("20")
    detalle = ReciboFacturaPagada.objects.get(
        recibo_caja_id=out["data"]["id"], documento=documento
    )
    assert detalle.valor_pagado == Decimal("100")
    assert ConsecutivoReciboCxc.objects.filter(
        bodega_id=bodega.id, consecutivo=1
    ).exists()
    recibo = ReciboCaja.objects.get(pk=out["data"]["id"])
    assert recibo.saldo_cartera == Decimal("0")


@pytest.mark.django_db
def test_create_recibo_saldo_cartera_refleja_cartera_despues_del_pago():
    user = UserFactory()
    _grant_perm(user, "add_recibocaja", "recibocaja")
    PeriodoFactory(anio=2026, mes=4, estado=EstadoPeriodoChoices.ABIERTO)
    bodega = BodegaFactory(activo=True)
    tercero = TerceroFactory(activo=True)
    forma = FormaDePagoFactory(activo=True)
    doc1 = DocumentoFactory(
        tercero=tercero,
        fecha=date(2026, 4, 2),
        prefijo="01",
        numero_documento=10,
        anulado=False,
    )
    doc_cxc1 = DocumentoCxc.objects.create(
        documento=doc1,
        forma_de_pago=doc1.forma_de_pago,
        fecha_vencimiento=date(2026, 4, 30),
        valor_factura=Decimal("20000"),
        saldo=Decimal("4000"),
    )
    doc2 = DocumentoFactory(
        tercero=tercero,
        fecha=date(2026, 4, 2),
        prefijo="01",
        numero_documento=11,
        anulado=False,
    )
    doc_cxc2 = DocumentoCxc.objects.create(
        documento=doc2,
        forma_de_pago=doc2.forma_de_pago,
        fecha_vencimiento=date(2026, 5, 18),
        valor_factura=Decimal("20000"),
        saldo=Decimal("20000"),
    )
    out = ReciboCxcService().create_recibo(
        user,
        {
            "tipo_documento": "recibo",
            "bodega": bodega.id,
            "fecha": "2026-04-10",
            "tercero": tercero.id,
            "valor_cuenta_bancaria": [
                {"forma_pago": forma.id, "valor_recibido": "14000"}
            ],
            "facturas_pagadas": [
                {"factura": doc_cxc1.id, "valor_pagado": "4000"},
                {"factura": doc_cxc2.id, "valor_pagado": "10000"},
            ],
        },
    )
    recibo = ReciboCaja.objects.get(pk=out["data"]["id"])
    assert recibo.saldo_cartera == Decimal("10000")
    doc_cxc1.refresh_from_db()
    doc_cxc2.refresh_from_db()
    assert doc_cxc1.saldo == Decimal("0")
    assert doc_cxc2.saldo == Decimal("10000")


@pytest.mark.django_db
def test_create_nota_credito_crea_consecutivo_si_no_existe():
    user = UserFactory()
    _grant_perm(user, "add_recibocaja", "recibocaja")
    PeriodoFactory(anio=2026, mes=4, estado=EstadoPeriodoChoices.ABIERTO)
    bodega = BodegaFactory(activo=True)
    tercero = TerceroFactory(activo=True)

    payload = {
        "tipo_documento": "nota_credito",
        "bodega": bodega.id,
        "fecha": "2026-04-10",
        "tercero": tercero.id,
        "descripcion": "Nota crédito CxC",
    }

    out = ReciboCxcService().create_recibo(user, payload)

    assert out["message"] == MSG_CXC_RECIBO_OTRO_DOC_CREADO
    assert out["data"]["naturaleza_creacion"] == NAT_CXC_OTRO_DOC
    assert out["data"]["numero_recibo"] == 1
    assert ConsecutivoNotaCreditoCxc.objects.filter(
        bodega_id=bodega.id,
        consecutivo=1,
    ).exists()
    assert not ReciboCuentaBancaria.objects.filter(
        recibo_caja_id=out["data"]["id"]
    ).exists()


@pytest.mark.django_db
def test_create_nota_debito_sin_valor_cuenta_bancaria_ok():
    user = UserFactory()
    _grant_perm(user, "add_recibocaja", "recibocaja")
    PeriodoFactory(anio=2026, mes=4, estado=EstadoPeriodoChoices.ABIERTO)
    bodega = BodegaFactory(activo=True)
    tercero = TerceroFactory(activo=True)
    out = ReciboCxcService().create_recibo(
        user,
        {
            "tipo_documento": "nota_debito",
            "bodega": bodega.id,
            "fecha": "2026-04-10",
            "tercero": tercero.id,
            "descripcion": "ND sin caja",
        },
    )
    assert out["message"] == MSG_CXC_RECIBO_OTRO_DOC_CREADO
    assert out["data"]["naturaleza_creacion"] == NAT_CXC_OTRO_DOC
    assert ConsecutivoReciboCxc.objects.filter(
        bodega_id=bodega.id,
        consecutivo=1,
    ).exists()
    assert not ReciboCuentaBancaria.objects.filter(
        recibo_caja_id=out["data"]["id"]
    ).exists()


def _payload_nota_debito_minimo(*, bodega_id: int, tercero_id: int, desc: str) -> dict:
    return {
        "tipo_documento": "nota_debito",
        "bodega": bodega_id,
        "fecha": "2026-04-10",
        "tercero": tercero_id,
        "descripcion": desc,
    }


@pytest.mark.django_db
def test_consecutivo_reutiliza_hueco_tras_eliminar_recibo():
    user = UserFactory()
    _grant_perm(user, "add_recibocaja", "recibocaja")
    _grant_perm(user, "delete_recibocaja", "recibocaja")
    PeriodoFactory(anio=2026, mes=4, estado=EstadoPeriodoChoices.ABIERTO)
    bodega = BodegaFactory(activo=True)
    tercero = TerceroFactory(activo=True)
    svc = ReciboCxcService()
    nums = []
    recibo_4_id = None
    for i in range(4):
        out = svc.create_recibo(
            user,
            _payload_nota_debito_minimo(
                bodega_id=bodega.id, tercero_id=tercero.id, desc=f"ND {i}"
            ),
        )
        nums.append(out["data"]["numero_recibo"])
        recibo_4_id = out["data"]["id"]
    assert nums == [1, 2, 3, 4]
    svc.delete_recibo(user, recibo_4_id)
    out_nuevo = svc.create_recibo(
        user,
        _payload_nota_debito_minimo(
            bodega_id=bodega.id, tercero_id=tercero.id, desc="ND reutiliza 4"
        ),
    )
    assert out_nuevo["data"]["numero_recibo"] == 4
    assert (
        svc.obtener_numero_sugerido(
            user, tipo_documento="nota_debito", bodega_id=bodega.id
        )
        == 5
    )


@pytest.mark.django_db
def test_consecutivo_anulado_no_libera_numero_siguiente_es_max_mas_uno():
    user = UserFactory()
    _grant_perm(user, "add_recibocaja", "recibocaja")
    _grant_perm(user, "change_recibocaja", "recibocaja")
    PeriodoFactory(anio=2026, mes=4, estado=EstadoPeriodoChoices.ABIERTO)
    bodega = BodegaFactory(activo=True)
    tercero = TerceroFactory(activo=True)
    svc = ReciboCxcService()
    ultimo_id = None
    for i in range(3):
        out = svc.create_recibo(
            user,
            _payload_nota_debito_minimo(
                bodega_id=bodega.id, tercero_id=tercero.id, desc=f"ND {i}"
            ),
        )
        ultimo_id = out["data"]["id"]
    svc.anular_recibo(user, ultimo_id, "anulado")
    out = svc.create_recibo(
        user,
        _payload_nota_debito_minimo(
            bodega_id=bodega.id, tercero_id=tercero.id, desc="Siguiente tras anulado"
        ),
    )
    assert out["data"]["numero_recibo"] == 4


@pytest.mark.django_db
def test_consecutivo_no_rellena_hueco_intermedio_tras_eliminar():
    user = UserFactory()
    _grant_perm(user, "add_recibocaja", "recibocaja")
    _grant_perm(user, "delete_recibocaja", "recibocaja")
    PeriodoFactory(anio=2026, mes=4, estado=EstadoPeriodoChoices.ABIERTO)
    bodega = BodegaFactory(activo=True)
    tercero = TerceroFactory(activo=True)
    svc = ReciboCxcService()
    ids_por_num = {}
    for i in range(4):
        out = svc.create_recibo(
            user,
            _payload_nota_debito_minimo(
                bodega_id=bodega.id, tercero_id=tercero.id, desc=f"ND {i}"
            ),
        )
        ids_por_num[out["data"]["numero_recibo"]] = out["data"]["id"]
    svc.delete_recibo(user, ids_por_num[3])
    out = svc.create_recibo(
        user,
        _payload_nota_debito_minimo(
            bodega_id=bodega.id, tercero_id=tercero.id, desc="No rellena 3"
        ),
    )
    assert out["data"]["numero_recibo"] == 5


@pytest.mark.django_db
def test_create_recibo_error_si_falta_valor_cuenta_bancaria():
    """Solo el tipo recibo exige detalle en valor_cuenta_bancaria."""
    user = UserFactory()
    _grant_perm(user, "add_recibocaja", "recibocaja")
    PeriodoFactory(anio=2026, mes=4, estado=EstadoPeriodoChoices.ABIERTO)
    bodega = BodegaFactory(activo=True)
    tercero = TerceroFactory(activo=True)
    payload = {
        "tipo_documento": "recibo",
        "bodega": bodega.id,
        "fecha": "2026-04-10",
        "tercero": tercero.id,
        "descripcion": "Recibo sin cuentas",
    }
    with pytest.raises(CxcCatalogoError) as exc_info:
        ReciboCxcService().create_recibo(user, payload)
    assert exc_info.value.detail["errors"][0]["field"] == "valor_cuenta_bancaria"


@pytest.mark.django_db
def test_create_nota_credito_con_factura_sin_cuentas_bancarias_ok():
    user = UserFactory()
    _grant_perm(user, "add_recibocaja", "recibocaja")
    PeriodoFactory(anio=2026, mes=4, estado=EstadoPeriodoChoices.ABIERTO)
    bodega = BodegaFactory(activo=True)
    tercero = TerceroFactory(activo=True)
    documento = DocumentoFactory(
        tercero=tercero,
        fecha=date(2026, 4, 2),
        prefijo="FV",
        numero_documento=501,
        anulado=False,
    )
    doc_cxc = DocumentoCxc.objects.create(
        documento=documento,
        forma_de_pago=documento.forma_de_pago,
        fecha_vencimiento=date(2026, 4, 30),
        valor_factura=Decimal("40"),
        saldo=Decimal("40"),
    )
    out = ReciboCxcService().create_recibo(
        user,
        {
            "tipo_documento": "nota_credito",
            "bodega": bodega.id,
            "fecha": "2026-04-10",
            "tercero": tercero.id,
            "descripcion": "NC aplica cartera sin caja",
            "facturas_pagadas": [
                {
                    "documento": documento.id,
                    "valor_pagado": "40",
                    "valor_descuento": "0",
                    "valor_retefuente": "0",
                    "valor_reteica": "0",
                    "ajuste_al_peso": "0",
                }
            ],
        },
    )
    assert out["message"] == MSG_CXC_RECIBO_OTRO_DOC_CREADO
    assert out["data"]["naturaleza_creacion"] == NAT_CXC_OTRO_DOC
    assert Decimal(str(out["data"]["valor_excedente"])) == Decimal("0")
    detalle = ReciboFacturaPagada.objects.get(
        recibo_caja_id=out["data"]["id"], documento=documento
    )
    assert detalle.valor_pagado == Decimal("40")
    assert not ReciboCuentaBancaria.objects.filter(
        recibo_caja_id=out["data"]["id"]
    ).exists()


@pytest.mark.django_db
def test_update_nota_credito_no_exige_valor_cuenta_bancaria():
    user = UserFactory()
    _grant_perm(user, "add_recibocaja", "recibocaja")
    _grant_perm(user, "change_recibocaja", "recibocaja")
    PeriodoFactory(anio=2026, mes=4, estado=EstadoPeriodoChoices.ABIERTO)
    bodega = BodegaFactory(activo=True)
    tercero = TerceroFactory(activo=True)
    out = ReciboCxcService().create_recibo(
        user,
        {
            "tipo_documento": "nota_credito",
            "bodega": bodega.id,
            "fecha": "2026-04-10",
            "tercero": tercero.id,
            "descripcion": "NC para actualizar",
        },
    )
    recibo_id = out["data"]["id"]
    actualizado = ReciboCxcService().update_recibo(
        user,
        recibo_id,
        {
            "fecha": "2026-04-11",
            "tercero": tercero.id,
            "descripcion": "NC actualizada",
            "facturas_pagadas": [],
        },
    )
    assert actualizado["message"] == "Recibo modificado exitosamente"
    assert not ReciboCuentaBancaria.objects.filter(recibo_caja_id=recibo_id).exists()


@pytest.mark.django_db
def test_create_recibo_error_periodo_cerrado():
    user = UserFactory()
    _grant_perm(user, "add_recibocaja", "recibocaja")
    PeriodoFactory(anio=2026, mes=4, estado=EstadoPeriodoChoices.CERRADO)
    bodega = BodegaFactory(activo=True)
    tercero = TerceroFactory(activo=True)
    banco = BancoCaja.objects.create(descripcion="Caja 1", activo=True)
    cuenta = CuentaBancariaCaja.objects.create(
        banco_caja=banco,
        numero_cuenta="002",
        activo=True,
    )

    payload = {
        "tipo_documento": "recibo",
        "bodega": bodega.id,
        "fecha": "2026-04-05",
        "tercero": tercero.id,
        "descripcion": "Prueba cierre",
        "valor_cuenta_bancaria": [
            {"cuenta_bancaria_caja": cuenta.id, "valor_recibido": "10"}
        ],
    }

    with pytest.raises(CxcCatalogoError) as exc_info:
        ReciboCxcService().create_recibo(user, payload)
    assert exc_info.value.detail["errors"][0]["code"] == "PER_007"


@pytest.mark.django_db
def test_create_recibo_error_si_valor_pagado_supera_saldo():
    user = UserFactory()
    _grant_perm(user, "add_recibocaja", "recibocaja")
    PeriodoFactory(anio=2026, mes=4, estado=EstadoPeriodoChoices.ABIERTO)
    bodega = BodegaFactory(activo=True)
    tercero = TerceroFactory(activo=True)
    banco = BancoCaja.objects.create(descripcion="Caja 2", activo=True)
    cuenta = CuentaBancariaCaja.objects.create(
        banco_caja=banco,
        numero_cuenta="003",
        activo=True,
    )

    documento = DocumentoFactory(
        tercero=tercero,
        fecha=date(2026, 4, 3),
        prefijo="FV",
        numero_documento=250,
        anulado=False,
    )
    doc_cxc = DocumentoCxc.objects.create(
        documento=documento,
        forma_de_pago=documento.forma_de_pago,
        fecha_vencimiento=date(2026, 4, 28),
        valor_factura=Decimal("90"),
        saldo=Decimal("90"),
    )

    payload = {
        "tipo_documento": "recibo",
        "bodega": bodega.id,
        "fecha": "2026-04-12",
        "tercero": tercero.id,
        "descripcion": "Intento de sobrepago",
        "valor_cuenta_bancaria": [
            {"cuenta_bancaria_caja": cuenta.id, "valor_recibido": "100"}
        ],
        "facturas_pagadas": [
            {"factura": doc_cxc.id, "valor_pagado": "120"},
        ],
    }

    with pytest.raises(CxcCatalogoError) as exc_info:
        ReciboCxcService().create_recibo(user, payload)
    assert exc_info.value.detail["errors"][0]["code"] == "CXCREC_006"


@pytest.mark.django_db
def test_create_recibo_usa_saldo_periodo_si_cabecera_esta_en_cero():
    """Grilla usa SaldoCxc; cabecera en 0 no debe bloquear el pago."""
    user = UserFactory()
    _grant_perm(user, "add_recibocaja", "recibocaja")
    PeriodoFactory(anio=2026, mes=4, estado=EstadoPeriodoChoices.ABIERTO)
    bodega = BodegaFactory(activo=True)
    tercero = TerceroFactory(activo=True)
    banco = BancoCaja.objects.create(descripcion="Caja corte", activo=True)
    cuenta = CuentaBancariaCaja.objects.create(
        banco_caja=banco,
        numero_cuenta="corte-01",
        activo=True,
    )
    documento = DocumentoFactory(
        tercero=tercero,
        fecha=date(2026, 4, 1),
        prefijo="FV",
        numero_documento=18,
        anulado=False,
    )
    doc_cxc = DocumentoCxc.objects.create(
        documento=documento,
        forma_de_pago=documento.forma_de_pago,
        fecha_vencimiento=date(2026, 4, 30),
        valor_factura=Decimal("101150"),
        saldo=Decimal("0"),
    )
    SaldoCxc.objects.filter(
        anio=2026, mes=4, documento=documento
    ).update(saldo=Decimal("101150"))
    payload = {
        "tipo_documento": "recibo",
        "bodega": bodega.id,
        "fecha": "2026-04-15",
        "tercero": tercero.id,
        "descripcion": "Pago con saldo de periodo",
        "valor_cuenta_bancaria": [
            {"cuenta_bancaria_caja": cuenta.id, "valor_recibido": "101150"}
        ],
        "facturas_pagadas": [
            {"factura": doc_cxc.id, "valor_pagado": "101150"},
        ],
    }
    out = ReciboCxcService().create_recibo(user, payload)
    assert out["data"]["naturaleza_creacion"] == NAT_CXC_RECIBO_PAGO_FACTURAS
    detalle = ReciboFacturaPagada.objects.get(
        recibo_caja_id=out["data"]["id"], documento=documento
    )
    assert detalle.valor_pagado == Decimal("101150")


@pytest.mark.django_db
def test_create_recibo_valor_pagado_mayor_saldo_pero_dentro_tope_se_absorbe_en_ajuste_linea():
    """Declarar valor_pagado hasta saldo+tope: el trigger recibe a lo sumo el saldo; el resto es ajuste."""
    user = UserFactory()
    _grant_perm(user, "add_recibocaja", "recibocaja")
    PeriodoFactory(anio=2026, mes=4, estado=EstadoPeriodoChoices.ABIERTO)
    bodega = BodegaFactory(activo=True)
    tercero = TerceroFactory(activo=True)
    banco = BancoCaja.objects.create(descripcion="Caja decl", activo=True)
    cuenta = CuentaBancariaCaja.objects.create(
        banco_caja=banco, numero_cuenta="DECL-1", activo=True
    )
    documento = DocumentoFactory(
        tercero=tercero,
        fecha=date(2026, 4, 3),
        prefijo="FE",
        numero_documento=97,
        anulado=False,
    )
    doc_cxc = DocumentoCxc.objects.create(
        documento=documento,
        forma_de_pago=documento.forma_de_pago,
        fecha_vencimiento=date(2026, 4, 28),
        valor_factura=Decimal("1000000"),
        saldo=Decimal("1000000"),
    )
    payload = {
        "tipo_documento": "recibo",
        "bodega": bodega.id,
        "fecha": "2026-04-12",
        "tercero": tercero.id,
        "descripcion": "Declarado 1001000 vs saldo 1M",
        "valor_cuenta_bancaria": [
            {"cuenta_bancaria_caja": cuenta.id, "valor_recibido": "1001000"}
        ],
        "facturas_pagadas": [{"factura": doc_cxc.id, "valor_pagado": "1001000"}],
    }
    with patch(
        "ewoa.cxc.services.recibo_cxc_service.ConfiguracionCxcService.get_ajuste_al_peso",
        return_value=Decimal("1000"),
    ):
        out = ReciboCxcService().create_recibo(user, payload)
    det = ReciboFacturaPagada.objects.get(
        recibo_caja_id=out["data"]["id"], documento=documento
    )
    assert det.valor_pagado == Decimal("1000000")
    assert det.ajuste_al_peso == Decimal("1000")
    doc_cxc.refresh_from_db()
    assert doc_cxc.saldo == Decimal("0")


@pytest.mark.django_db
def test_anular_recibo_revierte_saldo_documento_cxc():
    user = UserFactory()
    _grant_perm(user, "add_recibocaja", "recibocaja")
    _grant_perm(user, "change_recibocaja", "recibocaja")
    PeriodoFactory(anio=2026, mes=4, estado=EstadoPeriodoChoices.ABIERTO)
    bodega = BodegaFactory(activo=True)
    tercero = TerceroFactory(activo=True)
    banco = BancoCaja.objects.create(descripcion="Caja anular", activo=True)
    cuenta = CuentaBancariaCaja.objects.create(
        banco_caja=banco,
        numero_cuenta="004",
        activo=True,
    )
    documento = DocumentoFactory(
        tercero=tercero,
        fecha=date(2026, 4, 9),
        prefijo="FV",
        numero_documento=500,
        anulado=False,
    )
    doc_cxc = DocumentoCxc.objects.create(
        documento=documento,
        forma_de_pago=documento.forma_de_pago,
        fecha_vencimiento=date(2026, 4, 30),
        valor_factura=Decimal("80"),
        saldo=Decimal("80"),
    )
    payload = {
        "tipo_documento": "recibo",
        "bodega": bodega.id,
        "fecha": "2026-04-10",
        "tercero": tercero.id,
        "descripcion": "Pago para anular",
        "valor_cuenta_bancaria": [
            {"cuenta_bancaria_caja": cuenta.id, "valor_recibido": "80"}
        ],
        "facturas_pagadas": [{"documento": documento.id, "valor_pagado": "80"}],
    }
    out = ReciboCxcService().create_recibo(user, payload)
    recibo_id = out["data"]["id"]
    assert ReciboFacturaPagada.objects.filter(
        recibo_caja_id=recibo_id, documento=documento
    ).exists()

    anulado = ReciboCxcService().anular_recibo(user, recibo_id, "reversión")
    assert anulado["message"] == "Recibo anulado exitosamente"
    assert anulado["data"]["id"] == recibo_id
    assert anulado["data"]["anulado"] is True
    assert ReciboCaja.objects.get(pk=recibo_id).anulado is True


@pytest.mark.django_db
def test_delete_recibo_revierte_saldo_si_esta_activo():
    user = UserFactory()
    _grant_perm(user, "add_recibocaja", "recibocaja")
    _grant_perm(user, "delete_recibocaja", "recibocaja")
    PeriodoFactory(anio=2026, mes=4, estado=EstadoPeriodoChoices.ABIERTO)
    bodega = BodegaFactory(activo=True)
    tercero = TerceroFactory(activo=True)
    banco = BancoCaja.objects.create(descripcion="Caja delete", activo=True)
    cuenta = CuentaBancariaCaja.objects.create(
        banco_caja=banco,
        numero_cuenta="005",
        activo=True,
    )
    documento = DocumentoFactory(
        tercero=tercero,
        fecha=date(2026, 4, 9),
        prefijo="FV",
        numero_documento=501,
        anulado=False,
    )
    doc_cxc = DocumentoCxc.objects.create(
        documento=documento,
        forma_de_pago=documento.forma_de_pago,
        fecha_vencimiento=date(2026, 4, 30),
        valor_factura=Decimal("70"),
        saldo=Decimal("70"),
    )
    payload = {
        "tipo_documento": "recibo",
        "bodega": bodega.id,
        "fecha": "2026-04-10",
        "tercero": tercero.id,
        "descripcion": "Pago para borrar",
        "valor_cuenta_bancaria": [
            {"cuenta_bancaria_caja": cuenta.id, "valor_recibido": "70"}
        ],
        "facturas_pagadas": [{"documento": documento.id, "valor_pagado": "70"}],
    }
    out = ReciboCxcService().create_recibo(user, payload)
    recibo_id = out["data"]["id"]
    assert ReciboFacturaPagada.objects.filter(
        recibo_caja_id=recibo_id, documento=documento
    ).exists()

    eliminado = ReciboCxcService().delete_recibo(user, recibo_id)
    assert eliminado["message"] == "Recibo eliminado exitosamente"
    assert eliminado["data"]["id"] == recibo_id
    assert not ReciboCaja.objects.filter(pk=recibo_id).exists()


@pytest.mark.django_db
@patch.object(
    ReversionInterfazContabilidadService,
    "revertir_recibo_cxc_al_eliminar",
    return_value={"aplica": True, "revertido_ct": False},
)
def test_delete_recibo_invoca_reversion_contabilidad(mock_revertir):
    user = UserFactory()
    _grant_perm(user, "add_recibocaja", "recibocaja")
    _grant_perm(user, "delete_recibocaja", "recibocaja")
    PeriodoFactory(anio=2026, mes=4, estado=EstadoPeriodoChoices.ABIERTO)
    bodega = BodegaFactory(activo=True)
    tercero = TerceroFactory(activo=True)
    banco = BancoCaja.objects.create(descripcion="Caja rev delete", activo=True)
    cuenta = CuentaBancariaCaja.objects.create(
        banco_caja=banco,
        numero_cuenta="006",
        activo=True,
    )
    documento = DocumentoFactory(
        tercero=tercero,
        fecha=date(2026, 4, 9),
        prefijo="FV",
        numero_documento=502,
        anulado=False,
    )
    DocumentoCxc.objects.create(
        documento=documento,
        forma_de_pago=documento.forma_de_pago,
        fecha_vencimiento=date(2026, 4, 30),
        valor_factura=Decimal("50"),
        saldo=Decimal("50"),
    )
    out = ReciboCxcService().create_recibo(
        user,
        {
            "tipo_documento": "recibo",
            "bodega": bodega.id,
            "fecha": "2026-04-10",
            "tercero": tercero.id,
            "descripcion": "Pago rev contab",
            "valor_cuenta_bancaria": [
                {"cuenta_bancaria_caja": cuenta.id, "valor_recibido": "50"}
            ],
            "facturas_pagadas": [{"documento": documento.id, "valor_pagado": "50"}],
        },
    )
    recibo_id = out["data"]["id"]
    ReciboCxcService().delete_recibo(user, recibo_id)
    mock_revertir.assert_called_once_with(user, recibo_id)


@pytest.mark.django_db
def test_update_recibo_rechaza_campos_no_editables():
    user = UserFactory()
    _grant_perm(user, "add_recibocaja", "recibocaja")
    _grant_perm(user, "change_recibocaja", "recibocaja")
    PeriodoFactory(anio=2026, mes=4, estado=EstadoPeriodoChoices.ABIERTO)
    bodega = BodegaFactory(activo=True)
    tercero = TerceroFactory(activo=True)
    banco = BancoCaja.objects.create(descripcion="Caja update", activo=True)
    cuenta = CuentaBancariaCaja.objects.create(
        banco_caja=banco,
        numero_cuenta="006",
        activo=True,
    )
    payload = {
        "tipo_documento": "recibo",
        "bodega": bodega.id,
        "fecha": "2026-04-10",
        "tercero": tercero.id,
        "descripcion": "Recibo para update",
        "valor_cuenta_bancaria": [
            {"cuenta_bancaria_caja": cuenta.id, "valor_recibido": "50"}
        ],
    }
    out = ReciboCxcService().create_recibo(user, payload)
    recibo_id = out["data"]["id"]

    with pytest.raises(CxcCatalogoError) as exc_info:
        ReciboCxcService().update_recibo(
            user,
            recibo_id,
            {
                "fecha": "2026-04-11",
                "tercero": tercero.id,
                "descripcion": "texto",
                "valor_cuenta_bancaria": [
                    {"cuenta_bancaria_caja": cuenta.id, "valor_recibido": "50"}
                ],
                "facturas_pagadas": [],
                "bodega": bodega.id,
            },
        )
    assert exc_info.value.detail["errors"][0]["code"] == "CXCREC_006"


@pytest.mark.django_db
def test_update_recibo_error_si_no_existe():
    user = UserFactory()
    _grant_perm(user, "change_recibocaja", "recibocaja")
    PeriodoFactory(anio=2026, mes=4, estado=EstadoPeriodoChoices.ABIERTO)
    tercero = TerceroFactory(activo=True)
    banco = BancoCaja.objects.create(descripcion="Caja update none", activo=True)
    cuenta = CuentaBancariaCaja.objects.create(
        banco_caja=banco,
        numero_cuenta="007",
        activo=True,
    )

    with pytest.raises(CxcCatalogoError) as exc_info:
        ReciboCxcService().update_recibo(
            user,
            999999,
            {
                "fecha": "2026-04-11",
                "tercero": tercero.id,
                "descripcion": "No existe",
                "valor_cuenta_bancaria": [
                    {"cuenta_bancaria_caja": cuenta.id, "valor_recibido": "10"}
                ],
                "facturas_pagadas": [],
            },
        )
    assert exc_info.value.detail["errors"][0]["code"] == "CXCREC_003"


@pytest.mark.django_db
def test_update_recibo_rechaza_si_esta_anulado():
    user = UserFactory()
    _grant_perm(user, "add_recibocaja", "recibocaja")
    _grant_perm(user, "change_recibocaja", "recibocaja")
    PeriodoFactory(anio=2026, mes=4, estado=EstadoPeriodoChoices.ABIERTO)
    bodega = BodegaFactory(activo=True)
    tercero = TerceroFactory(activo=True)
    banco = BancoCaja.objects.create(descripcion="Caja update anulado", activo=True)
    cuenta = CuentaBancariaCaja.objects.create(
        banco_caja=banco,
        numero_cuenta="008",
        activo=True,
    )
    payload = {
        "tipo_documento": "recibo",
        "bodega": bodega.id,
        "fecha": "2026-04-10",
        "tercero": tercero.id,
        "descripcion": "Recibo para anular y editar",
        "valor_cuenta_bancaria": [
            {"cuenta_bancaria_caja": cuenta.id, "valor_recibido": "30"}
        ],
    }
    out = ReciboCxcService().create_recibo(user, payload)
    recibo_id = out["data"]["id"]
    ReciboCxcService().anular_recibo(user, recibo_id, "anulado")

    with pytest.raises(CxcCatalogoError) as exc_info:
        ReciboCxcService().update_recibo(
            user,
            recibo_id,
            {
                "fecha": "2026-04-11",
                "tercero": tercero.id,
                "descripcion": "editar anulado",
                "valor_cuenta_bancaria": [
                    {"cuenta_bancaria_caja": cuenta.id, "valor_recibido": "30"}
                ],
                "facturas_pagadas": [],
            },
        )
    assert exc_info.value.detail["errors"][0]["code"] == "CXCREC_010"


@pytest.mark.django_db
def test_update_recibo_revierte_y_aplica_facturas_nuevas():
    user = UserFactory()
    _grant_perm(user, "add_recibocaja", "recibocaja")
    _grant_perm(user, "change_recibocaja", "recibocaja")
    PeriodoFactory(anio=2026, mes=4, estado=EstadoPeriodoChoices.ABIERTO)
    bodega = BodegaFactory(activo=True)
    tercero = TerceroFactory(activo=True)
    banco = BancoCaja.objects.create(descripcion="Caja update saldos", activo=True)
    cuenta = CuentaBancariaCaja.objects.create(
        banco_caja=banco,
        numero_cuenta="009",
        activo=True,
    )

    doc1 = DocumentoFactory(
        tercero=tercero,
        fecha=date(2026, 4, 9),
        prefijo="FV",
        numero_documento=700,
        anulado=False,
    )
    cxc1 = DocumentoCxc.objects.create(
        documento=doc1,
        forma_de_pago=doc1.forma_de_pago,
        fecha_vencimiento=date(2026, 4, 30),
        valor_factura=Decimal("80"),
        saldo=Decimal("80"),
    )
    doc2 = DocumentoFactory(
        tercero=tercero,
        fecha=date(2026, 4, 9),
        prefijo="FV",
        numero_documento=701,
        anulado=False,
    )
    cxc2 = DocumentoCxc.objects.create(
        documento=doc2,
        forma_de_pago=doc2.forma_de_pago,
        fecha_vencimiento=date(2026, 4, 30),
        valor_factura=Decimal("60"),
        saldo=Decimal("60"),
    )

    out = ReciboCxcService().create_recibo(
        user,
        {
            "tipo_documento": "recibo",
            "bodega": bodega.id,
            "fecha": "2026-04-10",
            "tercero": tercero.id,
            "descripcion": "Recibo inicial",
            "valor_cuenta_bancaria": [
                {"cuenta_bancaria_caja": cuenta.id, "valor_recibido": "80"}
            ],
            "facturas_pagadas": [{"documento": doc1.id, "valor_pagado": "80"}],
        },
    )
    recibo_id = out["data"]["id"]
    assert ReciboFacturaPagada.objects.filter(
        recibo_caja_id=recibo_id, documento=doc1
    ).exists()
    assert not ReciboFacturaPagada.objects.filter(
        recibo_caja_id=recibo_id, documento=doc2
    ).exists()

    actualizado = ReciboCxcService().update_recibo(
        user,
        recibo_id,
        {
            "fecha": "2026-04-11",
            "tercero": tercero.id,
            "descripcion": "Recibo actualizado",
            "valor_anticipo_aplicado": "0",
            "valor_cuenta_bancaria": [
                {"cuenta_bancaria_caja": cuenta.id, "valor_recibido": "60"}
            ],
            "facturas_pagadas": [{"documento": doc2.id, "valor_pagado": "60"}],
        },
    )

    assert actualizado["message"] == "Recibo modificado exitosamente"
    assert not ReciboFacturaPagada.objects.filter(
        recibo_caja_id=recibo_id, documento=doc1
    ).exists()
    assert ReciboFacturaPagada.objects.filter(
        recibo_caja_id=recibo_id, documento=doc2
    ).exists()


@pytest.mark.django_db
def test_delete_recibo_error_si_no_existe():
    user = UserFactory()
    _grant_perm(user, "delete_recibocaja", "recibocaja")

    with pytest.raises(CxcCatalogoError) as exc_info:
        ReciboCxcService().delete_recibo(user, 999999)
    assert exc_info.value.detail["errors"][0]["code"] == "CXCREC_003"


@pytest.mark.django_db
def test_delete_recibo_error_si_no_tiene_permiso():
    user = UserFactory()
    with pytest.raises(CxcCatalogoError) as exc_info:
        ReciboCxcService().delete_recibo(user, 1)
    assert exc_info.value.detail["errors"][0]["code"] == "CXCREC_001"


@pytest.mark.django_db
def test_delete_recibo_error_periodo_cerrado():
    user = UserFactory()
    _grant_perm(user, "add_recibocaja", "recibocaja")
    _grant_perm(user, "delete_recibocaja", "recibocaja")
    PeriodoFactory(anio=2026, mes=4, estado=EstadoPeriodoChoices.ABIERTO)
    bodega = BodegaFactory(activo=True)
    tercero = TerceroFactory(activo=True)
    banco = BancoCaja.objects.create(descripcion="Caja periodo delete", activo=True)
    cuenta = CuentaBancariaCaja.objects.create(
        banco_caja=banco,
        numero_cuenta="011",
        activo=True,
    )
    payload = {
        "tipo_documento": "recibo",
        "bodega": bodega.id,
        "fecha": "2026-04-10",
        "tercero": tercero.id,
        "descripcion": "Recibo periodo cerrado delete",
        "valor_cuenta_bancaria": [
            {"cuenta_bancaria_caja": cuenta.id, "valor_recibido": "20"}
        ],
    }
    out = ReciboCxcService().create_recibo(user, payload)
    recibo_id = out["data"]["id"]
    periodo = Periodo.objects.filter(anio=2026, mes=4).first()
    periodo.estado = EstadoPeriodoChoices.CERRADO
    periodo.save(update_fields=["estado", "updated_at"])

    with pytest.raises(CxcCatalogoError) as exc_info:
        ReciboCxcService().delete_recibo(user, recibo_id)
    assert exc_info.value.detail["errors"][0]["code"] == "PER_007"


@pytest.mark.django_db
def test_anular_recibo_error_si_no_existe():
    user = UserFactory()
    _grant_perm(user, "change_recibocaja", "recibocaja")

    with pytest.raises(CxcCatalogoError) as exc_info:
        ReciboCxcService().anular_recibo(user, 999999, "")
    assert exc_info.value.detail["errors"][0]["code"] == "CXCREC_003"


@pytest.mark.django_db
def test_anular_recibo_error_si_no_tiene_permiso():
    user = UserFactory()

    with pytest.raises(CxcCatalogoError) as exc_info:
        ReciboCxcService().anular_recibo(user, 1, "")
    assert exc_info.value.detail["errors"][0]["code"] == "CXCREC_001"


@pytest.mark.django_db
def test_anular_recibo_error_si_periodo_cerrado():
    user = UserFactory()
    _grant_perm(user, "add_recibocaja", "recibocaja")
    _grant_perm(user, "change_recibocaja", "recibocaja")
    PeriodoFactory(anio=2026, mes=4, estado=EstadoPeriodoChoices.ABIERTO)
    bodega = BodegaFactory(activo=True)
    tercero = TerceroFactory(activo=True)
    banco = BancoCaja.objects.create(descripcion="Caja anular periodo", activo=True)
    cuenta = CuentaBancariaCaja.objects.create(
        banco_caja=banco,
        numero_cuenta="012",
        activo=True,
    )
    payload = {
        "tipo_documento": "recibo",
        "bodega": bodega.id,
        "fecha": "2026-04-10",
        "tercero": tercero.id,
        "descripcion": "Recibo anular periodo cerrado",
        "valor_cuenta_bancaria": [
            {"cuenta_bancaria_caja": cuenta.id, "valor_recibido": "20"}
        ],
    }
    out = ReciboCxcService().create_recibo(user, payload)
    recibo_id = out["data"]["id"]
    periodo = Periodo.objects.filter(anio=2026, mes=4).first()
    periodo.estado = EstadoPeriodoChoices.CERRADO
    periodo.save(update_fields=["estado", "updated_at"])

    with pytest.raises(CxcCatalogoError) as exc_info:
        ReciboCxcService().anular_recibo(user, recibo_id, "")
    assert exc_info.value.detail["errors"][0]["code"] == "PER_007"


@pytest.mark.django_db
def test_anular_recibo_error_si_ya_esta_anulado():
    user = UserFactory()
    _grant_perm(user, "add_recibocaja", "recibocaja")
    _grant_perm(user, "change_recibocaja", "recibocaja")
    PeriodoFactory(anio=2026, mes=4, estado=EstadoPeriodoChoices.ABIERTO)
    bodega = BodegaFactory(activo=True)
    tercero = TerceroFactory(activo=True)
    banco = BancoCaja.objects.create(descripcion="Caja anular duplicado", activo=True)
    cuenta = CuentaBancariaCaja.objects.create(
        banco_caja=banco,
        numero_cuenta="013",
        activo=True,
    )
    payload = {
        "tipo_documento": "recibo",
        "bodega": bodega.id,
        "fecha": "2026-04-10",
        "tercero": tercero.id,
        "descripcion": "Recibo ya anulado",
        "valor_cuenta_bancaria": [
            {"cuenta_bancaria_caja": cuenta.id, "valor_recibido": "10"}
        ],
    }
    out = ReciboCxcService().create_recibo(user, payload)
    recibo_id = out["data"]["id"]
    ReciboCxcService().anular_recibo(user, recibo_id, "")

    with pytest.raises(CxcCatalogoError) as exc_info:
        ReciboCxcService().anular_recibo(user, recibo_id, "")
    assert exc_info.value.detail["errors"][0]["code"] == "CXCREC_010"


@pytest.mark.django_db
def test_contexto_pdf_recibo_con_solo_forma_pago():
    user = UserFactory()
    _grant_perm(user, "add_recibocaja", "recibocaja")
    PeriodoFactory(anio=2026, mes=4, estado=EstadoPeriodoChoices.ABIERTO)
    bodega = BodegaFactory(activo=True)
    tercero = TerceroFactory(activo=True)
    forma = FormaDePagoFactory(activo=True, descripcion="Efectivo PDF")
    out = ReciboCxcService().create_recibo(
        user,
        {
            "tipo_documento": "recibo",
            "bodega": bodega.id,
            "fecha": "2026-04-10",
            "tercero": tercero.id,
            "descripcion": "Recibo forma pago",
            "valor_cuenta_bancaria": [
                {"forma_pago": forma.id, "valor_recibido": "100"}
            ],
        },
    )
    recibo = ReciboCaja.objects.prefetch_related("cuentas_bancarias__forma_pago").get(
        pk=out["data"]["id"]
    )
    ctx = ReciboCxcService()._contexto_pdf_recibo(None, recibo)

    assert len(ctx["cuentas"]) == 1
    assert ctx["cuentas"][0]["banco"] == "Efectivo PDF"
    assert ctx["cuentas"][0]["numero_cuenta"] == "—"


@pytest.mark.django_db
def test_contexto_pdf_recibo_usa_valor_factura_y_referencia_importacion():
    user = UserFactory()
    _grant_perm(user, "add_recibocaja", "recibocaja")
    PeriodoFactory(anio=2026, mes=4, estado=EstadoPeriodoChoices.ABIERTO)
    bodega = BodegaFactory(activo=True)
    tercero = TerceroFactory(activo=True)
    forma = FormaDePagoFactory(activo=True, descripcion="Nequi")
    documento = DocumentoFactory(
        tercero=tercero,
        fecha=date(2026, 4, 2),
        prefijo="01",
        numero_documento=11,
        documento_externo="IMPORTACION-CXC(FV-EXT-9001)",
        anulado=False,
    )
    doc_cxc = DocumentoCxc.objects.create(
        documento=documento,
        forma_de_pago=documento.forma_de_pago,
        fecha_vencimiento=date(2026, 4, 30),
        valor_factura=Decimal("20000"),
        saldo=Decimal("20000"),
    )
    out = ReciboCxcService().create_recibo(
        user,
        {
            "tipo_documento": "recibo",
            "bodega": bodega.id,
            "fecha": "2026-04-10",
            "tercero": tercero.id,
            "valor_cuenta_bancaria": [
                {"forma_pago": forma.id, "valor_recibido": "10000"}
            ],
            "facturas_pagadas": [
                {
                    "factura": doc_cxc.id,
                    "valor_pagado": "10000",
                }
            ],
        },
    )
    recibo = ReciboCaja.objects.prefetch_related(
        "cuentas_bancarias__forma_pago",
        "facturas_pagadas__documento__cxc_documento",
    ).get(pk=out["data"]["id"])
    ctx = ReciboCxcService()._contexto_pdf_recibo(None, recibo)

    assert len(ctx["facturas"]) == 1
    factura = ctx["facturas"][0]
    assert factura["prefijo"] == ""
    assert factura["numero"] == "FV-EXT-9001"
    assert factura["referencia_importacion"] == "FV-EXT-9001"
    assert factura["valor_factura"] == Decimal("20000")
    assert factura["saldo_pendiente"] == Decimal("10000")
    assert factura["valor_pagado"] == Decimal("10000")


@pytest.mark.django_db
def test_listado_cuentas_texto_con_solo_forma_pago():
    user = UserFactory()
    _grant_perm(user, "add_recibocaja", "recibocaja")
    PeriodoFactory(anio=2026, mes=4, estado=EstadoPeriodoChoices.ABIERTO)
    bodega = BodegaFactory(activo=True)
    tercero = TerceroFactory(activo=True)
    forma = FormaDePagoFactory(activo=True, descripcion="Transferencia listado")
    out = ReciboCxcService().create_recibo(
        user,
        {
            "tipo_documento": "recibo",
            "bodega": bodega.id,
            "fecha": "2026-04-10",
            "tercero": tercero.id,
            "descripcion": "Recibo listado forma pago",
            "valor_cuenta_bancaria": [
                {"forma_pago": forma.id, "valor_recibido": "250"}
            ],
        },
    )
    recibo = ReciboCaja.objects.prefetch_related("cuentas_bancarias__forma_pago").get(
        pk=out["data"]["id"]
    )

    texto = ListadoRecibosCxcService._cuentas_texto(recibo)
    assert "Transferencia listado" in texto
    assert "250,00" in texto


@pytest.mark.django_db
@patch("ewoa.cxc.services.recibo_cxc_service.exportar_generico")
@patch(
    "ewoa.cxc.services.recibo_cxc_service.EnvioCorreo.enviar_correo_servidor_oceanic"
)
def test_enviar_recibo_por_email_ok_un_destinatario(mock_send, mock_exportar):
    user = UserFactory()
    _grant_perm(user, "add_recibocaja", "recibocaja")
    _grant_perm(user, "view_recibocaja", "recibocaja")
    PeriodoFactory(anio=2026, mes=4, estado=EstadoPeriodoChoices.ABIERTO)
    bodega = BodegaFactory(activo=True)
    tercero = TerceroFactory(activo=True, descripcion="Cliente Test")
    banco = BancoCaja.objects.create(descripcion="Caja mail", activo=True)
    cuenta = CuentaBancariaCaja.objects.create(
        banco_caja=banco,
        numero_cuenta="014",
        activo=True,
    )
    out = ReciboCxcService().create_recibo(
        user,
        {
            "tipo_documento": "recibo",
            "bodega": bodega.id,
            "fecha": "2026-04-10",
            "tercero": tercero.id,
            "descripcion": "Recibo mail",
            "valor_cuenta_bancaria": [
                {"cuenta_bancaria_caja": cuenta.id, "valor_recibido": "10"}
            ],
        },
    )
    recibo_id = out["data"]["id"]

    class DummyPdfResponse:
        streaming_content = [b"%PDF-1.4"]

    mock_exportar.return_value = DummyPdfResponse()
    mock_send.return_value = {
        "resultado": "ok",
        "respuesta": "Correo electrónico enviado",
    }

    result = ReciboCxcService().enviar_recibo_por_email(
        user, recibo_id, request=None, payload={"emails": ["correo@example.com"]}
    )

    assert result["message"] == "Recibo enviado exitosamente"
    assert result["data"]["respuesta"] == "Correo electrónico enviado"
    mock_send.assert_called_once()


@pytest.mark.django_db
@patch("ewoa.cxc.services.recibo_cxc_service.exportar_generico")
@patch(
    "ewoa.cxc.services.recibo_cxc_service.EnvioCorreo.enviar_correo_servidor_oceanic"
)
def test_enviar_recibo_por_email_varios_destinatarios_envio_individual(
    mock_send, mock_exportar
):
    user = UserFactory()
    _grant_perm(user, "add_recibocaja", "recibocaja")
    _grant_perm(user, "view_recibocaja", "recibocaja")
    PeriodoFactory(anio=2026, mes=4, estado=EstadoPeriodoChoices.ABIERTO)
    bodega = BodegaFactory(activo=True)
    tercero = TerceroFactory(activo=True)
    banco = BancoCaja.objects.create(descripcion="Caja mail multi", activo=True)
    cuenta = CuentaBancariaCaja.objects.create(
        banco_caja=banco,
        numero_cuenta="015",
        activo=True,
    )
    out = ReciboCxcService().create_recibo(
        user,
        {
            "tipo_documento": "recibo",
            "bodega": bodega.id,
            "fecha": "2026-04-10",
            "tercero": tercero.id,
            "descripcion": "Recibo mail multi",
            "valor_cuenta_bancaria": [
                {"cuenta_bancaria_caja": cuenta.id, "valor_recibido": "10"}
            ],
        },
    )
    recibo_id = out["data"]["id"]

    class DummyPdfResponse:
        streaming_content = [b"%PDF-1.4"]

    mock_exportar.return_value = DummyPdfResponse()
    mock_send.return_value = {
        "resultado": "ok",
        "respuesta": "Correo electrónico enviado",
    }

    ReciboCxcService().enviar_recibo_por_email(
        user,
        recibo_id,
        request=None,
        payload={"emails": ["uno@example.com", "dos@example.com"]},
    )

    assert mock_send.call_count == 2


@pytest.mark.django_db
def test_enviar_recibo_por_email_error_sin_permiso():
    user = UserFactory()
    with pytest.raises(CxcCatalogoError) as exc_info:
        ReciboCxcService().enviar_recibo_por_email(
            user,
            1,
            request=None,
            payload={"emails": ["correo@example.com"]},
        )
    assert exc_info.value.detail["errors"][0]["code"] == "CXCREC_001"


@pytest.mark.django_db
def test_enviar_recibo_por_email_error_si_no_existe():
    user = UserFactory()
    _grant_perm(user, "view_recibocaja", "recibocaja")
    with pytest.raises(CxcCatalogoError) as exc_info:
        ReciboCxcService().enviar_recibo_por_email(
            user,
            999999,
            request=None,
            payload={"emails": ["correo@example.com"]},
        )
    assert exc_info.value.detail["errors"][0]["code"] == "CXCREC_003"


@pytest.mark.django_db
def test_enviar_recibo_por_email_error_emails_requerido():
    user = UserFactory()
    _grant_perm(user, "add_recibocaja", "recibocaja")
    _grant_perm(user, "view_recibocaja", "recibocaja")
    PeriodoFactory(anio=2026, mes=4, estado=EstadoPeriodoChoices.ABIERTO)
    bodega = BodegaFactory(activo=True)
    tercero = TerceroFactory(activo=True)
    banco = BancoCaja.objects.create(descripcion="Caja mail req", activo=True)
    cuenta = CuentaBancariaCaja.objects.create(
        banco_caja=banco,
        numero_cuenta="016",
        activo=True,
    )
    out = ReciboCxcService().create_recibo(
        user,
        {
            "tipo_documento": "recibo",
            "bodega": bodega.id,
            "fecha": "2026-04-10",
            "tercero": tercero.id,
            "descripcion": "Recibo mail req",
            "valor_cuenta_bancaria": [
                {"cuenta_bancaria_caja": cuenta.id, "valor_recibido": "10"}
            ],
        },
    )

    with pytest.raises(CxcCatalogoError) as exc_info:
        ReciboCxcService().enviar_recibo_por_email(
            user,
            out["data"]["id"],
            request=None,
            payload={},
        )
    assert exc_info.value.detail["errors"][0]["code"] == "CXCREC_006"


@pytest.mark.django_db
def test_create_recibo_rechaza_factura_de_otro_tercero():
    user = UserFactory()
    _grant_perm(user, "add_recibocaja", "recibocaja")
    PeriodoFactory(anio=2026, mes=4, estado=EstadoPeriodoChoices.ABIERTO)
    bodega = BodegaFactory(activo=True)
    tercero_recibo = TerceroFactory(activo=True)
    tercero_factura = TerceroFactory(activo=True)
    banco = BancoCaja.objects.create(descripcion="Caja terceros", activo=True)
    cuenta = CuentaBancariaCaja.objects.create(
        banco_caja=banco,
        numero_cuenta="007",
        activo=True,
    )
    documento = DocumentoFactory(
        tercero=tercero_factura,
        fecha=date(2026, 4, 10),
        prefijo="FV",
        numero_documento=600,
        anulado=False,
    )
    doc_cxc = DocumentoCxc.objects.create(
        documento=documento,
        forma_de_pago=documento.forma_de_pago,
        fecha_vencimiento=date(2026, 4, 30),
        valor_factura=Decimal("50"),
        saldo=Decimal("50"),
    )
    payload = {
        "tipo_documento": "recibo",
        "bodega": bodega.id,
        "fecha": "2026-04-10",
        "tercero": tercero_recibo.id,
        "descripcion": "Terceros cruzados",
        "valor_cuenta_bancaria": [
            {"cuenta_bancaria_caja": cuenta.id, "valor_recibido": "50"}
        ],
        "facturas_pagadas": [{"factura": doc_cxc.id, "valor_pagado": "50"}],
    }

    with pytest.raises(CxcCatalogoError) as exc_info:
        ReciboCxcService().create_recibo(user, payload)
    assert exc_info.value.detail["errors"][0]["code"] == "CXCREC_006"


@pytest.mark.django_db
def test_update_recibo_rechaza_cambiar_tercero_con_facturas_ligadas():
    user = UserFactory()
    _grant_perm(user, "add_recibocaja", "recibocaja")
    _grant_perm(user, "change_recibocaja", "recibocaja")
    PeriodoFactory(anio=2026, mes=4, estado=EstadoPeriodoChoices.ABIERTO)
    bodega = BodegaFactory(activo=True)
    tercero = TerceroFactory(activo=True)
    tercero_nuevo = TerceroFactory(activo=True)
    banco = BancoCaja.objects.create(descripcion="Caja cambio tercero", activo=True)
    cuenta = CuentaBancariaCaja.objects.create(
        banco_caja=banco,
        numero_cuenta="008",
        activo=True,
    )
    documento = DocumentoFactory(
        tercero=tercero,
        fecha=date(2026, 4, 8),
        prefijo="FV",
        numero_documento=601,
        anulado=False,
    )
    doc_cxc = DocumentoCxc.objects.create(
        documento=documento,
        forma_de_pago=documento.forma_de_pago,
        fecha_vencimiento=date(2026, 4, 30),
        valor_factura=Decimal("100"),
        saldo=Decimal("100"),
    )
    payload = {
        "tipo_documento": "recibo",
        "bodega": bodega.id,
        "fecha": "2026-04-10",
        "tercero": tercero.id,
        "descripcion": "Cambio tercero",
        "valor_cuenta_bancaria": [
            {"cuenta_bancaria_caja": cuenta.id, "valor_recibido": "100"}
        ],
        "facturas_pagadas": [{"factura": doc_cxc.id, "valor_pagado": "100"}],
    }
    out = ReciboCxcService().create_recibo(user, payload)

    with pytest.raises(CxcCatalogoError) as exc_info:
        ReciboCxcService().update_recibo(
            user,
            out["data"]["id"],
            {"tercero": tercero_nuevo.id},
        )
    assert exc_info.value.detail["errors"][0]["code"] == "CXCREC_006"


@pytest.mark.django_db
def test_create_recibo_permite_abonos_parciales_en_varios_recibos():
    user = UserFactory()
    _grant_perm(user, "add_recibocaja", "recibocaja")
    PeriodoFactory(anio=2026, mes=4, estado=EstadoPeriodoChoices.ABIERTO)
    bodega = BodegaFactory(activo=True)
    tercero = TerceroFactory(activo=True)
    banco = BancoCaja.objects.create(descripcion="Caja abonos", activo=True)
    cuenta = CuentaBancariaCaja.objects.create(
        banco_caja=banco,
        numero_cuenta="009",
        activo=True,
    )
    documento = DocumentoFactory(
        tercero=tercero,
        fecha=date(2026, 4, 5),
        prefijo="FV",
        numero_documento=602,
        anulado=False,
    )
    doc_cxc = DocumentoCxc.objects.create(
        documento=documento,
        forma_de_pago=documento.forma_de_pago,
        fecha_vencimiento=date(2026, 4, 30),
        valor_factura=Decimal("100"),
        saldo=Decimal("100"),
    )

    payload_1 = {
        "tipo_documento": "recibo",
        "bodega": bodega.id,
        "fecha": "2026-04-10",
        "tercero": tercero.id,
        "descripcion": "Abono 1",
        "valor_cuenta_bancaria": [
            {"cuenta_bancaria_caja": cuenta.id, "valor_recibido": "40"}
        ],
        "facturas_pagadas": [{"factura": doc_cxc.id, "valor_pagado": "40"}],
    }
    payload_2 = {
        "tipo_documento": "recibo",
        "bodega": bodega.id,
        "fecha": "2026-04-11",
        "tercero": tercero.id,
        "descripcion": "Abono 2",
        "valor_cuenta_bancaria": [
            {"cuenta_bancaria_caja": cuenta.id, "valor_recibido": "60"}
        ],
        "facturas_pagadas": [{"factura": doc_cxc.id, "valor_pagado": "60"}],
    }

    out_1 = ReciboCxcService().create_recibo(user, payload_1)
    out_2 = ReciboCxcService().create_recibo(user, payload_2)

    assert out_1["data"]["id"] != out_2["data"]["id"]
    assert ReciboFacturaPagada.objects.filter(documento=documento).count() == 2


@pytest.mark.django_db
def test_create_recibo_efectivo_mas_anticipo_cubre_total_facturas():
    """Efectivo más anticipo suman lo aplicado a facturas; no debe disparar error de fondeo."""
    user = UserFactory()
    _grant_perm(user, "add_recibocaja", "recibocaja")
    PeriodoFactory(anio=2026, mes=4, estado=EstadoPeriodoChoices.ABIERTO)
    bodega = BodegaFactory(activo=True)
    tercero = TerceroFactory(activo=True)
    SaldoAnticipoTercero.objects.create(
        anio=2026,
        mes=4,
        tercero=tercero,
        saldo=Decimal("50000"),
    )
    banco = BancoCaja.objects.create(descripcion="Caja mixta", activo=True)
    cuenta = CuentaBancariaCaja.objects.create(
        banco_caja=banco,
        numero_cuenta="MIX-01",
        activo=True,
    )
    doc1 = DocumentoFactory(
        tercero=tercero,
        fecha=date(2026, 4, 3),
        prefijo="FV",
        numero_documento=701,
        anulado=False,
    )
    cxc1 = DocumentoCxc.objects.create(
        documento=doc1,
        forma_de_pago=doc1.forma_de_pago,
        fecha_vencimiento=date(2026, 4, 30),
        valor_factura=Decimal("50000"),
        saldo=Decimal("50000"),
    )
    doc2 = DocumentoFactory(
        tercero=tercero,
        fecha=date(2026, 4, 3),
        prefijo="FV",
        numero_documento=702,
        anulado=False,
    )
    cxc2 = DocumentoCxc.objects.create(
        documento=doc2,
        forma_de_pago=doc2.forma_de_pago,
        fecha_vencimiento=date(2026, 4, 30),
        valor_factura=Decimal("20000"),
        saldo=Decimal("20000"),
    )
    payload = {
        "tipo_documento": "recibo",
        "bodega": bodega.id,
        "fecha": "2026-04-10",
        "tercero": tercero.id,
        "descripcion": "Pago 20k caja + 50k anticipo",
        "valor_cuenta_bancaria": [
            {"cuenta_bancaria_caja": cuenta.id, "valor_recibido": "20000"}
        ],
        "valor_anticipo_aplicado": "50000",
        "facturas_pagadas": [
            {"factura": cxc1.id, "valor_pagado": "50000"},
            {"factura": cxc2.id, "valor_pagado": "20000"},
        ],
    }
    out = ReciboCxcService().create_recibo(user, payload)
    assert out["message"] == MSG_CXC_RECIBO_PAGO_A_FACTURAS
    assert out["data"]["naturaleza_creacion"] == NAT_CXC_RECIBO_PAGO_FACTURAS
    assert Decimal(str(out["data"]["valor_excedente"])) == Decimal("0")
    detalle_1 = ReciboFacturaPagada.objects.get(
        recibo_caja_id=out["data"]["id"], documento=doc1
    )
    detalle_2 = ReciboFacturaPagada.objects.get(
        recibo_caja_id=out["data"]["id"], documento=doc2
    )
    assert detalle_1.valor_pagado == Decimal("50000")
    assert detalle_2.valor_pagado == Decimal("20000")
    recibo = ReciboCaja.objects.get(pk=out["data"]["id"])
    assert recibo.valor_anticipo_aplicado == Decimal("50000")


@pytest.mark.django_db
def test_create_recibo_error_si_efectivo_mas_anticipo_no_cubre_facturas():
    """Si efectivo + anticipo es menor que el total aplicado y supera el ajuste permitido, falla."""
    user = UserFactory()
    _grant_perm(user, "add_recibocaja", "recibocaja")
    PeriodoFactory(anio=2026, mes=4, estado=EstadoPeriodoChoices.ABIERTO)
    bodega = BodegaFactory(activo=True)
    tercero = TerceroFactory(activo=True)
    SaldoAnticipoTercero.objects.create(
        anio=2026,
        mes=4,
        tercero=tercero,
        saldo=Decimal("20000"),
    )
    banco = BancoCaja.objects.create(descripcion="Caja insuf", activo=True)
    cuenta = CuentaBancariaCaja.objects.create(
        banco_caja=banco,
        numero_cuenta="INS-01",
        activo=True,
    )
    documento = DocumentoFactory(
        tercero=tercero,
        fecha=date(2026, 4, 4),
        prefijo="FV",
        numero_documento=703,
        anulado=False,
    )
    doc_cxc = DocumentoCxc.objects.create(
        documento=documento,
        forma_de_pago=documento.forma_de_pago,
        fecha_vencimiento=date(2026, 4, 30),
        valor_factura=Decimal("40000"),
        saldo=Decimal("40000"),
    )
    payload = {
        "tipo_documento": "recibo",
        "bodega": bodega.id,
        "fecha": "2026-04-10",
        "tercero": tercero.id,
        "descripcion": "Solo 30k entre caja y anticipo frente a 40k aplicados",
        "valor_cuenta_bancaria": [
            {"cuenta_bancaria_caja": cuenta.id, "valor_recibido": "10000"}
        ],
        "valor_anticipo_aplicado": "20000",
        "facturas_pagadas": [{"factura": doc_cxc.id, "valor_pagado": "40000"}],
    }
    with patch(
        "ewoa.cxc.services.recibo_cxc_service.ConfiguracionCxcService.get_ajuste_al_peso",
        return_value=Decimal("0"),
    ):
        with pytest.raises(CxcCatalogoError) as exc_info:
            ReciboCxcService().create_recibo(user, payload)
    assert exc_info.value.detail["errors"][0]["code"] == "CXCREC_006"


@pytest.mark.django_db
def test_create_recibo_sin_facturas_deja_todo_en_excedente():
    """Recibo solo con caja y sin facturas: no hay aplicación y el efectivo queda como excedente."""
    user = UserFactory()
    _grant_perm(user, "add_recibocaja", "recibocaja")
    PeriodoFactory(anio=2026, mes=4, estado=EstadoPeriodoChoices.ABIERTO)
    bodega = BodegaFactory(activo=True)
    tercero = TerceroFactory(activo=True)
    banco = BancoCaja.objects.create(descripcion="Caja anticipo caja", activo=True)
    cuenta = CuentaBancariaCaja.objects.create(
        banco_caja=banco,
        numero_cuenta="ANT-CAJ",
        activo=True,
    )
    payload = {
        "tipo_documento": "recibo",
        "bodega": bodega.id,
        "fecha": "2026-04-10",
        "tercero": tercero.id,
        "descripcion": "Ingreso a caja sin aplicar cartera",
        "valor_cuenta_bancaria": [
            {"cuenta_bancaria_caja": cuenta.id, "valor_recibido": "15000"}
        ],
    }
    out = ReciboCxcService().create_recibo(user, payload)
    assert Decimal(str(out["data"]["valor_excedente"])) == Decimal("15000")
    assert not ReciboFacturaPagada.objects.filter(
        recibo_caja_id=out["data"]["id"]
    ).exists()


@pytest.mark.django_db
def test_create_recibo_pequena_diferencia_absorbida_por_ajuste_al_peso():
    """Si falta poco respecto al total aplicado y está dentro del ajuste al peso, el recibo se acepta."""
    user = UserFactory()
    _grant_perm(user, "add_recibocaja", "recibocaja")
    PeriodoFactory(anio=2026, mes=4, estado=EstadoPeriodoChoices.ABIERTO)
    bodega = BodegaFactory(activo=True)
    tercero = TerceroFactory(activo=True)
    banco = BancoCaja.objects.create(descripcion="Caja ajuste", activo=True)
    cuenta = CuentaBancariaCaja.objects.create(
        banco_caja=banco,
        numero_cuenta="AJ-01",
        activo=True,
    )
    documento = DocumentoFactory(
        tercero=tercero,
        fecha=date(2026, 4, 6),
        prefijo="FV",
        numero_documento=704,
        anulado=False,
    )
    doc_cxc = DocumentoCxc.objects.create(
        documento=documento,
        forma_de_pago=documento.forma_de_pago,
        fecha_vencimiento=date(2026, 4, 30),
        valor_factura=Decimal("100"),
        saldo=Decimal("100"),
    )
    payload = {
        "tipo_documento": "recibo",
        "bodega": bodega.id,
        "fecha": "2026-04-10",
        "tercero": tercero.id,
        "descripcion": "98 en caja, 100 aplicados: faltante 2",
        "valor_cuenta_bancaria": [
            {"cuenta_bancaria_caja": cuenta.id, "valor_recibido": "98"}
        ],
        "facturas_pagadas": [{"factura": doc_cxc.id, "valor_pagado": "100"}],
    }
    with patch(
        "ewoa.cxc.services.recibo_cxc_service.ConfiguracionCxcService.get_ajuste_al_peso",
        return_value=Decimal("5"),
    ):
        out = ReciboCxcService().create_recibo(user, payload)
    assert Decimal(str(out["data"]["valor_excedente"])) == Decimal("0")
    recibo = ReciboCaja.objects.get(pk=out["data"]["id"])
    assert recibo.ajuste_al_peso == Decimal("2")


@pytest.mark.django_db
def test_create_recibo_ajuste_falta_mismo_monto_caja_y_valor_pagado_cierra_factura():
    """Saldo 100k, caja 99k, valor_pagado 99k, tope 1k → línea 100k y ajuste 1k (no queda saldo 1k)."""
    user = UserFactory()
    _grant_perm(user, "add_recibocaja", "recibocaja")
    PeriodoFactory(anio=2026, mes=4, estado=EstadoPeriodoChoices.ABIERTO)
    bodega = BodegaFactory(activo=True)
    tercero = TerceroFactory(activo=True)
    banco = BancoCaja.objects.create(descripcion="Caja falta", activo=True)
    cuenta = CuentaBancariaCaja.objects.create(
        banco_caja=banco, numero_cuenta="FAL-01", activo=True
    )
    documento = DocumentoFactory(
        tercero=tercero,
        fecha=date(2026, 4, 6),
        prefijo="FV",
        numero_documento=801,
        anulado=False,
    )
    doc_cxc = DocumentoCxc.objects.create(
        documento=documento,
        forma_de_pago=documento.forma_de_pago,
        fecha_vencimiento=date(2026, 4, 30),
        valor_factura=Decimal("100000"),
        saldo=Decimal("100000"),
    )
    payload = {
        "tipo_documento": "recibo",
        "bodega": bodega.id,
        "fecha": "2026-04-10",
        "tercero": tercero.id,
        "descripcion": "99k caja y 99k aplicado",
        "valor_cuenta_bancaria": [
            {"cuenta_bancaria_caja": cuenta.id, "valor_recibido": "99000"}
        ],
        "facturas_pagadas": [{"factura": doc_cxc.id, "valor_pagado": "99000"}],
    }
    with patch(
        "ewoa.cxc.services.recibo_cxc_service.ConfiguracionCxcService.get_ajuste_al_peso",
        return_value=Decimal("1000"),
    ):
        out = ReciboCxcService().create_recibo(user, payload)
    assert Decimal(str(out["data"]["valor_excedente"])) == Decimal("0")
    recibo = ReciboCaja.objects.get(pk=out["data"]["id"])
    assert recibo.ajuste_al_peso == Decimal("1000")
    det = ReciboFacturaPagada.objects.get(recibo_caja=recibo, documento=documento)
    assert det.valor_pagado == Decimal("100000")
    assert det.ajuste_al_peso == Decimal("1000")
    doc_cxc.refresh_from_db()
    assert doc_cxc.saldo == Decimal("0")


@pytest.mark.django_db
def test_create_recibo_ajuste_sobra_caja_sin_excedente_ni_anticipo():
    """Saldo 100k, aplicado 100k, caja 101k, tope 1k → ajuste 1k en cabecera y línea, excedente 0."""
    user = UserFactory()
    _grant_perm(user, "add_recibocaja", "recibocaja")
    PeriodoFactory(anio=2026, mes=4, estado=EstadoPeriodoChoices.ABIERTO)
    bodega = BodegaFactory(activo=True)
    tercero = TerceroFactory(activo=True)
    banco = BancoCaja.objects.create(descripcion="Caja sobra", activo=True)
    cuenta = CuentaBancariaCaja.objects.create(
        banco_caja=banco, numero_cuenta="SOB-01", activo=True
    )
    documento = DocumentoFactory(
        tercero=tercero,
        fecha=date(2026, 4, 6),
        prefijo="FV",
        numero_documento=802,
        anulado=False,
    )
    doc_cxc = DocumentoCxc.objects.create(
        documento=documento,
        forma_de_pago=documento.forma_de_pago,
        fecha_vencimiento=date(2026, 4, 30),
        valor_factura=Decimal("100000"),
        saldo=Decimal("100000"),
    )
    payload = {
        "tipo_documento": "recibo",
        "bodega": bodega.id,
        "fecha": "2026-04-10",
        "tercero": tercero.id,
        "descripcion": "101k en caja, 100k a factura",
        "valor_cuenta_bancaria": [
            {"cuenta_bancaria_caja": cuenta.id, "valor_recibido": "101000"}
        ],
        "facturas_pagadas": [{"factura": doc_cxc.id, "valor_pagado": "100000"}],
    }
    with patch(
        "ewoa.cxc.services.recibo_cxc_service.ConfiguracionCxcService.get_ajuste_al_peso",
        return_value=Decimal("1000"),
    ):
        out = ReciboCxcService().create_recibo(user, payload)
    assert Decimal(str(out["data"]["valor_excedente"])) == Decimal("0")
    recibo = ReciboCaja.objects.get(pk=out["data"]["id"])
    assert recibo.ajuste_al_peso == Decimal("1000")
    det = ReciboFacturaPagada.objects.get(recibo_caja=recibo, documento=documento)
    assert det.valor_pagado == Decimal("100000")
    assert det.ajuste_al_peso == Decimal("1000")
    doc_cxc.refresh_from_db()
    assert doc_cxc.saldo == Decimal("0")


@pytest.mark.django_db
def test_create_recibo_error_si_faltante_supera_ajuste_al_peso():
    """Falta de fondeo mayor que el ajuste configurado: se rechaza aunque exista algo de tolerancia."""
    user = UserFactory()
    _grant_perm(user, "add_recibocaja", "recibocaja")
    PeriodoFactory(anio=2026, mes=4, estado=EstadoPeriodoChoices.ABIERTO)
    bodega = BodegaFactory(activo=True)
    tercero = TerceroFactory(activo=True)
    banco = BancoCaja.objects.create(descripcion="Caja tope ajuste", activo=True)
    cuenta = CuentaBancariaCaja.objects.create(
        banco_caja=banco,
        numero_cuenta="AJ-02",
        activo=True,
    )
    documento = DocumentoFactory(
        tercero=tercero,
        fecha=date(2026, 4, 6),
        prefijo="FV",
        numero_documento=705,
        anulado=False,
    )
    doc_cxc = DocumentoCxc.objects.create(
        documento=documento,
        forma_de_pago=documento.forma_de_pago,
        fecha_vencimiento=date(2026, 4, 30),
        valor_factura=Decimal("100"),
        saldo=Decimal("100"),
    )
    payload = {
        "tipo_documento": "recibo",
        "bodega": bodega.id,
        "fecha": "2026-04-10",
        "tercero": tercero.id,
        "descripcion": "90 en caja, 100 aplicados: faltante 10 > tope 2",
        "valor_cuenta_bancaria": [
            {"cuenta_bancaria_caja": cuenta.id, "valor_recibido": "90"}
        ],
        "facturas_pagadas": [{"factura": doc_cxc.id, "valor_pagado": "100"}],
    }
    with patch(
        "ewoa.cxc.services.recibo_cxc_service.ConfiguracionCxcService.get_ajuste_al_peso",
        return_value=Decimal("2"),
    ):
        with pytest.raises(CxcCatalogoError) as exc_info:
            ReciboCxcService().create_recibo(user, payload)
    assert exc_info.value.detail["errors"][0]["code"] == "CXCREC_006"


@pytest.mark.django_db
def test_create_recibo_ajuste_cabecera_enviado_no_sobrescribe_calculo_interno():
    """El ajuste en payload no debe forzar un valor distinto al calculado por totales (cabecera coherente)."""
    user = UserFactory()
    _grant_perm(user, "add_recibocaja", "recibocaja")
    PeriodoFactory(anio=2026, mes=4, estado=EstadoPeriodoChoices.ABIERTO)
    bodega = BodegaFactory(activo=True)
    tercero = TerceroFactory(activo=True)
    banco = BancoCaja.objects.create(descripcion="Caja payload ajuste", activo=True)
    cuenta = CuentaBancariaCaja.objects.create(
        banco_caja=banco,
        numero_cuenta="PL-AJ",
        activo=True,
    )
    documento = DocumentoFactory(
        tercero=tercero,
        fecha=date(2026, 4, 7),
        prefijo="FV",
        numero_documento=706,
        anulado=False,
    )
    doc_cxc = DocumentoCxc.objects.create(
        documento=documento,
        forma_de_pago=documento.forma_de_pago,
        fecha_vencimiento=date(2026, 4, 30),
        valor_factura=Decimal("100"),
        saldo=Decimal("100"),
    )
    payload = {
        "tipo_documento": "recibo",
        "bodega": bodega.id,
        "fecha": "2026-04-10",
        "tercero": tercero.id,
        "descripcion": "Front envía ajuste_al_peso alto pero no hay diferencia",
        "ajuste_al_peso": "999",
        "valor_cuenta_bancaria": [
            {"cuenta_bancaria_caja": cuenta.id, "valor_recibido": "100"}
        ],
        "facturas_pagadas": [{"factura": doc_cxc.id, "valor_pagado": "100"}],
    }
    out = ReciboCxcService().create_recibo(user, payload)
    recibo = ReciboCaja.objects.get(pk=out["data"]["id"])
    assert recibo.ajuste_al_peso == Decimal("0")


@pytest.mark.django_db
def test_update_recibo_solo_descripcion_mantiene_facturas_y_totales():
    """Actualización parcial: solo descripción; no se reenvían facturas ni cuentas y sigue balanceado."""
    user = UserFactory()
    _grant_perm(user, "add_recibocaja", "recibocaja")
    _grant_perm(user, "change_recibocaja", "recibocaja")
    PeriodoFactory(anio=2026, mes=4, estado=EstadoPeriodoChoices.ABIERTO)
    bodega = BodegaFactory(activo=True)
    tercero = TerceroFactory(activo=True)
    banco = BancoCaja.objects.create(descripcion="Caja parcial", activo=True)
    cuenta = CuentaBancariaCaja.objects.create(
        banco_caja=banco,
        numero_cuenta="PAR-01",
        activo=True,
    )
    documento = DocumentoFactory(
        tercero=tercero,
        fecha=date(2026, 4, 8),
        prefijo="FV",
        numero_documento=707,
        anulado=False,
    )
    doc_cxc = DocumentoCxc.objects.create(
        documento=documento,
        forma_de_pago=documento.forma_de_pago,
        fecha_vencimiento=date(2026, 4, 30),
        valor_factura=Decimal("50"),
        saldo=Decimal("50"),
    )
    created = ReciboCxcService().create_recibo(
        user,
        {
            "tipo_documento": "recibo",
            "bodega": bodega.id,
            "fecha": "2026-04-10",
            "tercero": tercero.id,
            "descripcion": "Original",
            "valor_cuenta_bancaria": [
                {"cuenta_bancaria_caja": cuenta.id, "valor_recibido": "50"}
            ],
            "facturas_pagadas": [{"factura": doc_cxc.id, "valor_pagado": "50"}],
        },
    )
    rid = created["data"]["id"]
    out = ReciboCxcService().update_recibo(
        user,
        rid,
        {"descripcion": "Solo cambio de texto"},
    )
    assert out["message"] == "Recibo modificado exitosamente"
    assert out["data"]["descripcion"] == "Solo cambio de texto"
    assert ReciboFacturaPagada.objects.filter(recibo_caja_id=rid).count() == 1


@pytest.mark.django_db
def test_update_recibo_error_si_no_se_envia_ningun_campo_editable():
    """Sin fecha, tercero, descripción, facturas, cuentas ni anticipo: no hay nada que aplicar al recibo."""
    user = UserFactory()
    _grant_perm(user, "add_recibocaja", "recibocaja")
    _grant_perm(user, "change_recibocaja", "recibocaja")
    PeriodoFactory(anio=2026, mes=4, estado=EstadoPeriodoChoices.ABIERTO)
    bodega = BodegaFactory(activo=True)
    tercero = TerceroFactory(activo=True)
    banco = BancoCaja.objects.create(descripcion="Caja vacío", activo=True)
    cuenta = CuentaBancariaCaja.objects.create(
        banco_caja=banco,
        numero_cuenta="VAC-01",
        activo=True,
    )
    created = ReciboCxcService().create_recibo(
        user,
        {
            "tipo_documento": "recibo",
            "bodega": bodega.id,
            "fecha": "2026-04-10",
            "tercero": tercero.id,
            "descripcion": "Base",
            "valor_cuenta_bancaria": [
                {"cuenta_bancaria_caja": cuenta.id, "valor_recibido": "10"}
            ],
        },
    )
    with pytest.raises(CxcCatalogoError) as exc_info:
        ReciboCxcService().update_recibo(user, created["data"]["id"], {})
    assert exc_info.value.detail["errors"][0]["code"] == "CXCREC_006"


@pytest.mark.django_db
def test_create_recibo_aplica_anticipo_segun_valor_pagado_y_no_descuentos():
    """El anticipo cubre faltante real por valor_pagado; descuentos no deben ocultar saldo pendiente."""
    user = UserFactory()
    _grant_perm(user, "add_recibocaja", "recibocaja")
    PeriodoFactory(anio=2026, mes=4, estado=EstadoPeriodoChoices.ABIERTO)
    bodega = BodegaFactory(activo=True)
    tercero = TerceroFactory(activo=True)
    SaldoAnticipoTercero.objects.create(
        anio=2026,
        mes=4,
        tercero=tercero,
        saldo=Decimal("20"),
    )
    banco = BancoCaja.objects.create(
        descripcion="Caja consistencia create", activo=True
    )
    cuenta = CuentaBancariaCaja.objects.create(
        banco_caja=banco,
        numero_cuenta="CONS-CREATE",
        activo=True,
    )
    documento = DocumentoFactory(
        tercero=tercero,
        fecha=date(2026, 4, 10),
        prefijo="FV",
        numero_documento=708,
        anulado=False,
    )
    doc_cxc = DocumentoCxc.objects.create(
        documento=documento,
        forma_de_pago=documento.forma_de_pago,
        fecha_vencimiento=date(2026, 4, 30),
        valor_factura=Decimal("100"),
        saldo=Decimal("100"),
    )
    out = ReciboCxcService().create_recibo(
        user,
        {
            "tipo_documento": "recibo",
            "bodega": bodega.id,
            "fecha": "2026-04-10",
            "tercero": tercero.id,
            "descripcion": "Pago 80 + descuento 20 + anticipo 20",
            "valor_anticipo_aplicado": "20",
            "valor_cuenta_bancaria": [
                {"cuenta_bancaria_caja": cuenta.id, "valor_recibido": "40"}
            ],
            "facturas_pagadas": [
                {
                    "factura": doc_cxc.id,
                    "valor_pagado": "80",
                    "valor_descuento": "20",
                    "valor_retefuente": "0",
                    "valor_reteica": "0",
                    "ajuste_al_peso": "0",
                }
            ],
        },
    )
    detalle = ReciboFacturaPagada.objects.get(recibo_caja_id=out["data"]["id"])
    assert detalle.valor_pagado == Decimal("80")


@pytest.mark.django_db
def test_update_recibo_aplica_anticipo_segun_valor_pagado_y_no_descuentos():
    """En update, el faltante también se calcula con valor_pagado para que anticipo sí complete la factura."""
    user = UserFactory()
    _grant_perm(user, "add_recibocaja", "recibocaja")
    _grant_perm(user, "change_recibocaja", "recibocaja")
    PeriodoFactory(anio=2026, mes=4, estado=EstadoPeriodoChoices.ABIERTO)
    bodega = BodegaFactory(activo=True)
    tercero = TerceroFactory(activo=True)
    SaldoAnticipoTercero.objects.create(
        anio=2026,
        mes=4,
        tercero=tercero,
        saldo=Decimal("20"),
    )
    banco = BancoCaja.objects.create(
        descripcion="Caja consistencia update", activo=True
    )
    cuenta = CuentaBancariaCaja.objects.create(
        banco_caja=banco,
        numero_cuenta="CONS-UPDATE",
        activo=True,
    )
    documento = DocumentoFactory(
        tercero=tercero,
        fecha=date(2026, 4, 10),
        prefijo="FV",
        numero_documento=709,
        anulado=False,
    )
    doc_cxc = DocumentoCxc.objects.create(
        documento=documento,
        forma_de_pago=documento.forma_de_pago,
        fecha_vencimiento=date(2026, 4, 30),
        valor_factura=Decimal("100"),
        saldo=Decimal("100"),
    )
    created = ReciboCxcService().create_recibo(
        user,
        {
            "tipo_documento": "recibo",
            "bodega": bodega.id,
            "fecha": "2026-04-10",
            "tercero": tercero.id,
            "descripcion": "Base sin facturas",
            "valor_cuenta_bancaria": [
                {"cuenta_bancaria_caja": cuenta.id, "valor_recibido": "40"}
            ],
        },
    )
    rid = created["data"]["id"]
    ReciboCxcService().update_recibo(
        user,
        rid,
        {
            "descripcion": "Update con descuento y anticipo",
            "valor_anticipo_aplicado": "20",
            "facturas_pagadas": [
                {
                    "factura": doc_cxc.id,
                    "valor_pagado": "80",
                    "valor_descuento": "20",
                    "valor_retefuente": "0",
                    "valor_reteica": "0",
                    "ajuste_al_peso": "0",
                }
            ],
        },
    )
    detalle = ReciboFacturaPagada.objects.get(recibo_caja_id=rid)
    assert detalle.valor_pagado == Decimal("80")


@pytest.mark.django_db
def test_create_recibo_pagando_abonando_factura_en_un_solo_recibo():
    """Valida un abono parcial en un solo recibo dejando saldo pendiente en la factura."""
    user = UserFactory()
    _grant_perm(user, "add_recibocaja", "recibocaja")
    PeriodoFactory(anio=2026, mes=4, estado=EstadoPeriodoChoices.ABIERTO)
    bodega = BodegaFactory(activo=True)
    tercero = TerceroFactory(activo=True)
    banco = BancoCaja.objects.create(descripcion="Caja abono único", activo=True)
    cuenta = CuentaBancariaCaja.objects.create(
        banco_caja=banco, numero_cuenta="AB-01", activo=True
    )
    documento = DocumentoFactory(
        tercero=tercero,
        fecha=date(2026, 4, 12),
        prefijo="FV",
        numero_documento=710,
        anulado=False,
    )
    doc_cxc = DocumentoCxc.objects.create(
        documento=documento,
        forma_de_pago=documento.forma_de_pago,
        fecha_vencimiento=date(2026, 4, 30),
        valor_factura=Decimal("100"),
        saldo=Decimal("100"),
    )

    out = ReciboCxcService().create_recibo(
        user,
        {
            "tipo_documento": "recibo",
            "bodega": bodega.id,
            "fecha": "2026-04-12",
            "tercero": tercero.id,
            "descripcion": "Abono parcial",
            "valor_cuenta_bancaria": [
                {"cuenta_bancaria_caja": cuenta.id, "valor_recibido": "40"}
            ],
            "facturas_pagadas": [{"factura": doc_cxc.id, "valor_pagado": "40"}],
        },
    )
    assert out["message"] == MSG_CXC_RECIBO_PAGO_A_FACTURAS
    assert out["data"]["naturaleza_creacion"] == NAT_CXC_RECIBO_PAGO_FACTURAS
    detalle = ReciboFacturaPagada.objects.get(
        recibo_caja_id=out["data"]["id"], documento=documento
    )
    assert detalle.valor_pagado == Decimal("40")


@pytest.mark.django_db
def test_create_recibo_pagando_factura_total_sin_excedente():
    """Pago total de factura: la cartera queda en cero y sin excedente."""
    user = UserFactory()
    _grant_perm(user, "add_recibocaja", "recibocaja")
    PeriodoFactory(anio=2026, mes=4, estado=EstadoPeriodoChoices.ABIERTO)
    bodega = BodegaFactory(activo=True)
    tercero = TerceroFactory(activo=True)
    banco = BancoCaja.objects.create(descripcion="Caja pago total", activo=True)
    cuenta = CuentaBancariaCaja.objects.create(
        banco_caja=banco, numero_cuenta="FULL-01", activo=True
    )
    documento = DocumentoFactory(
        tercero=tercero,
        fecha=date(2026, 4, 12),
        prefijo="FV",
        numero_documento=711,
        anulado=False,
    )
    doc_cxc = DocumentoCxc.objects.create(
        documento=documento,
        forma_de_pago=documento.forma_de_pago,
        fecha_vencimiento=date(2026, 4, 30),
        valor_factura=Decimal("80"),
        saldo=Decimal("80"),
    )
    out = ReciboCxcService().create_recibo(
        user,
        {
            "tipo_documento": "recibo",
            "bodega": bodega.id,
            "fecha": "2026-04-12",
            "tercero": tercero.id,
            "descripcion": "Pago total factura",
            "valor_cuenta_bancaria": [
                {"cuenta_bancaria_caja": cuenta.id, "valor_recibido": "80"}
            ],
            "facturas_pagadas": [{"factura": doc_cxc.id, "valor_pagado": "80"}],
        },
    )
    assert out["message"] == MSG_CXC_RECIBO_PAGO_A_FACTURAS
    assert out["data"]["naturaleza_creacion"] == NAT_CXC_RECIBO_PAGO_FACTURAS
    assert Decimal(str(out["data"]["valor_excedente"])) == Decimal("0")
    detalle = ReciboFacturaPagada.objects.get(
        recibo_caja_id=out["data"]["id"], documento=documento
    )
    assert detalle.valor_pagado == Decimal("80")


@pytest.mark.django_db
def test_create_recibo_factura_con_descuento_retefuente_y_reteica():
    """Cubre un pago con descuentos y retenciones verificando persistencia del detalle."""
    user = UserFactory()
    _grant_perm(user, "add_recibocaja", "recibocaja")
    PeriodoFactory(anio=2026, mes=4, estado=EstadoPeriodoChoices.ABIERTO)
    bodega = BodegaFactory(activo=True)
    tercero = TerceroFactory(activo=True)
    banco = BancoCaja.objects.create(descripcion="Caja retenciones", activo=True)
    cuenta = CuentaBancariaCaja.objects.create(
        banco_caja=banco, numero_cuenta="RET-01", activo=True
    )
    documento = DocumentoFactory(
        tercero=tercero,
        fecha=date(2026, 4, 12),
        prefijo="FV",
        numero_documento=712,
        anulado=False,
    )
    doc_cxc = DocumentoCxc.objects.create(
        documento=documento,
        forma_de_pago=documento.forma_de_pago,
        fecha_vencimiento=date(2026, 4, 30),
        valor_factura=Decimal("200"),
        saldo=Decimal("200"),
    )
    out = ReciboCxcService().create_recibo(
        user,
        {
            "tipo_documento": "recibo",
            "bodega": bodega.id,
            "fecha": "2026-04-12",
            "tercero": tercero.id,
            "descripcion": "Pago con descuento y retenciones",
            "valor_cuenta_bancaria": [
                {"cuenta_bancaria_caja": cuenta.id, "valor_recibido": "160"}
            ],
            "facturas_pagadas": [
                {
                    "factura": doc_cxc.id,
                    "valor_pagado": "200",
                    "valor_descuento": "20",
                    "valor_retefuente": "10",
                    "valor_reteica": "10",
                }
            ],
        },
    )
    detalle = ReciboFacturaPagada.objects.get(recibo_caja_id=out["data"]["id"])
    assert detalle.valor_descuento == Decimal("20")
    assert detalle.valor_retefuente == Decimal("10")
    assert detalle.valor_reteica == Decimal("10")


@pytest.mark.django_db
def test_create_recibo_error_si_descuentos_y_retenciones_son_mayor_o_igual_valor_pagado():
    """No debe permitir líneas con aplicado neto cero o negativo."""
    user = UserFactory()
    _grant_perm(user, "add_recibocaja", "recibocaja")
    PeriodoFactory(anio=2026, mes=4, estado=EstadoPeriodoChoices.ABIERTO)
    bodega = BodegaFactory(activo=True)
    tercero = TerceroFactory(activo=True)
    banco = BancoCaja.objects.create(descripcion="Caja caso 18", activo=True)
    cuenta = CuentaBancariaCaja.objects.create(
        banco_caja=banco, numero_cuenta="CASO18-01", activo=True
    )
    documento = DocumentoFactory(
        tercero=tercero,
        fecha=date(2026, 4, 12),
        prefijo="FE",
        numero_documento=97,
        anulado=False,
    )
    doc_cxc = DocumentoCxc.objects.create(
        documento=documento,
        forma_de_pago=documento.forma_de_pago,
        fecha_vencimiento=date(2026, 4, 30),
        valor_factura=Decimal("100000"),
        saldo=Decimal("100000"),
    )

    payload = {
        "tipo_documento": "recibo",
        "bodega": bodega.id,
        "fecha": "2026-04-12",
        "tercero": tercero.id,
        "descripcion": "Caso 18: neto inválido",
        "valor_cuenta_bancaria": [
            {"cuenta_bancaria_caja": cuenta.id, "valor_recibido": "100000"}
        ],
        "facturas_pagadas": [
            {
                "factura": doc_cxc.id,
                "valor_pagado": "100000",
                "valor_descuento": "50000",
                "valor_retefuente": "30000",
                "valor_reteica": "20000",
            }
        ],
    }

    with pytest.raises(CxcCatalogoError) as exc_info:
        ReciboCxcService().create_recibo(user, payload)
    err = exc_info.value.detail["errors"][0]
    assert err["code"] == "CXCREC_006"
    assert err["field"] == "valor_pagado"
    assert "no puede ser mayor o igual" in err["message"]


@pytest.mark.django_db
def test_create_recibo_error_con_ajuste_al_peso_negativo_en_detalle():
    """El ajuste al peso negativo en factura debe rechazarse por validación de no negativos."""
    user = UserFactory()
    _grant_perm(user, "add_recibocaja", "recibocaja")
    PeriodoFactory(anio=2026, mes=4, estado=EstadoPeriodoChoices.ABIERTO)
    bodega = BodegaFactory(activo=True)
    tercero = TerceroFactory(activo=True)
    banco = BancoCaja.objects.create(descripcion="Caja ajuste negativo", activo=True)
    cuenta = CuentaBancariaCaja.objects.create(
        banco_caja=banco, numero_cuenta="AJNEG-01", activo=True
    )
    documento = DocumentoFactory(
        tercero=tercero,
        fecha=date(2026, 4, 12),
        prefijo="FV",
        numero_documento=713,
        anulado=False,
    )
    doc_cxc = DocumentoCxc.objects.create(
        documento=documento,
        forma_de_pago=documento.forma_de_pago,
        fecha_vencimiento=date(2026, 4, 30),
        valor_factura=Decimal("100"),
        saldo=Decimal("100"),
    )
    with pytest.raises(CxcCatalogoError) as exc_info:
        ReciboCxcService().create_recibo(
            user,
            {
                "tipo_documento": "recibo",
                "bodega": bodega.id,
                "fecha": "2026-04-12",
                "tercero": tercero.id,
                "descripcion": "Ajuste negativo no permitido",
                "valor_cuenta_bancaria": [
                    {"cuenta_bancaria_caja": cuenta.id, "valor_recibido": "100"}
                ],
                "facturas_pagadas": [
                    {
                        "factura": doc_cxc.id,
                        "valor_pagado": "100",
                        "ajuste_al_peso": "-1",
                    }
                ],
            },
        )
    assert exc_info.value.detail["errors"][0]["code"] == "CXCREC_006"


@pytest.mark.django_db
def test_create_recibo_error_con_ajuste_al_peso_detalle():
    """El ajuste al peso negativo en factura debe rechazarse por validación de no negativos."""
    user = UserFactory()
    _grant_perm(user, "add_recibocaja", "recibocaja")
    PeriodoFactory(anio=2026, mes=4, estado=EstadoPeriodoChoices.ABIERTO)
    bodega = BodegaFactory(activo=True)
    tercero = TerceroFactory(activo=True)
    banco = BancoCaja.objects.create(descripcion="Caja ajuste negativo", activo=True)
    cuenta = CuentaBancariaCaja.objects.create(
        banco_caja=banco, numero_cuenta="AJNEG-01", activo=True
    )
    documento = DocumentoFactory(
        tercero=tercero,
        fecha=date(2026, 4, 12),
        prefijo="FV",
        numero_documento=713,
        anulado=False,
    )
    doc_cxc = DocumentoCxc.objects.create(
        documento=documento,
        forma_de_pago=documento.forma_de_pago,
        fecha_vencimiento=date(2026, 4, 30),
        valor_factura=Decimal("100"),
        saldo=Decimal("100"),
    )
    _grant_perm(user, "change_recibocaja", "recibocaja")
    with patch(
        "ewoa.cxc.services.recibo_cxc_service.ConfiguracionCxcService.get_ajuste_al_peso",
        return_value=Decimal("100"),
    ):
        out = ReciboCxcService().create_recibo(
            user,
            {
                "tipo_documento": "recibo",
                "bodega": bodega.id,
                "fecha": "2026-04-12",
                "tercero": tercero.id,
                "descripcion": "Ajuste negativo no permitido",
                "valor_cuenta_bancaria": [
                    {"cuenta_bancaria_caja": cuenta.id, "valor_recibido": "95"}
                ],
                "facturas_pagadas": [
                    {
                        "factura": doc_cxc.id,
                        "valor_pagado": "100",
                        "ajuste_al_peso": "5",
                    }
                ],
            },
        )
    detalle = ReciboFacturaPagada.objects.get(
        recibo_caja_id=out["data"]["id"], documento=doc_cxc.documento
    )
    assert detalle.ajuste_al_peso == Decimal("0")


@pytest.mark.django_db
def test_create_recibo_error_con_ajuste_al_peso_cabecera():
    """El ajuste al peso negativo en factura debe rechazarse por validación de no negativos."""
    user = UserFactory()
    _grant_perm(user, "add_recibocaja", "recibocaja")
    PeriodoFactory(anio=2026, mes=4, estado=EstadoPeriodoChoices.ABIERTO)
    bodega = BodegaFactory(activo=True)
    tercero = TerceroFactory(activo=True)
    banco = BancoCaja.objects.create(descripcion="Caja ajuste negativo", activo=True)
    cuenta = CuentaBancariaCaja.objects.create(
        banco_caja=banco, numero_cuenta="AJNEG-01", activo=True
    )
    documento = DocumentoFactory(
        tercero=tercero,
        fecha=date(2026, 4, 12),
        prefijo="FV",
        numero_documento=713,
        anulado=False,
    )
    doc_cxc = DocumentoCxc.objects.create(
        documento=documento,
        forma_de_pago=documento.forma_de_pago,
        fecha_vencimiento=date(2026, 4, 30),
        valor_factura=Decimal("100"),
        saldo=Decimal("100"),
    )
    _grant_perm(user, "change_recibocaja", "recibocaja")
    with patch(
        "ewoa.cxc.services.recibo_cxc_service.ConfiguracionCxcService.get_ajuste_al_peso",
        return_value=Decimal("100"),
    ):
        out = ReciboCxcService().create_recibo(
            user,
            {
                "tipo_documento": "recibo",
                "bodega": bodega.id,
                "fecha": "2026-04-12",
                "tercero": tercero.id,
                "descripcion": "Ajuste negativo no permitido",
                "valor_cuenta_bancaria": [
                    {"cuenta_bancaria_caja": cuenta.id, "valor_recibido": "105"}
                ],
                "facturas_pagadas": [{"factura": doc_cxc.id, "valor_pagado": "100"}],
            },
        )
    recibo = ReciboCaja.objects.get(id=out["data"]["id"])
    assert recibo.ajuste_al_peso == Decimal("5")


@pytest.mark.django_db
def test_create_recibo_con_transferencia_y_anticipo_disponible():
    """Permite pagar factura combinando cuenta bancaria (transferencia) y anticipo aplicado."""
    user = UserFactory()
    _grant_perm(user, "add_recibocaja", "recibocaja")
    PeriodoFactory(anio=2026, mes=4, estado=EstadoPeriodoChoices.ABIERTO)
    bodega = BodegaFactory(activo=True)
    tercero = TerceroFactory(activo=True)
    banco = BancoCaja.objects.create(descripcion="Banco transferencia", activo=True)
    cuenta = CuentaBancariaCaja.objects.create(
        banco_caja=banco, numero_cuenta="TRF-01", activo=True
    )

    out_2 = ReciboCxcService().create_recibo(
        user,
        {
            "tipo_documento": "recibo",
            "bodega": bodega.id,
            "fecha": "2026-04-12",
            "tercero": tercero.id,
            "descripcion": "anticipo",
            "valor_cuenta_bancaria": [
                {"cuenta_bancaria_caja": cuenta.id, "valor_recibido": "50"}
            ],
        },
    )
    assert Decimal(str(out_2["data"]["valor_excedente"])) == Decimal("50")
    assert Decimal(str(out_2["data"]["valor_anticipo_aplicado"])) == Decimal("0")
    assert Decimal(str(out_2["data"]["ajuste_al_peso"])) == Decimal("0")

    documento = DocumentoFactory(
        tercero=tercero,
        fecha=date(2026, 4, 12),
        prefijo="FV",
        numero_documento=714,
        anulado=False,
    )
    doc_cxc = DocumentoCxc.objects.create(
        documento=documento,
        forma_de_pago=documento.forma_de_pago,
        fecha_vencimiento=date(2026, 4, 30),
        valor_factura=Decimal("100"),
        saldo=Decimal("100"),
    )

    out = ReciboCxcService().create_recibo(
        user,
        {
            "tipo_documento": "recibo",
            "bodega": bodega.id,
            "fecha": "2026-04-12",
            "tercero": tercero.id,
            "descripcion": "Transferencia + anticipo",
            "valor_anticipo_aplicado": "30",
            "valor_cuenta_bancaria": [
                {"cuenta_bancaria_caja": cuenta.id, "valor_recibido": "70"}
            ],
            "facturas_pagadas": [{"factura": doc_cxc.id, "valor_pagado": "100"}],
        },
    )
    assert Decimal(str(out["data"]["valor_excedente"])) == Decimal("0")
    assert Decimal(str(out["data"]["valor_anticipo_aplicado"])) == Decimal("30")
    assert Decimal(str(out["data"]["ajuste_al_peso"])) == Decimal("0")
    saldo_anticipo = SaldoAnticipoTercero.objects.get(
        tercero_id=tercero.id, anio=2026, mes=4
    )
    assert saldo_anticipo.saldo == Decimal("20")


@pytest.mark.django_db
def test_create_nota_credito_pagando_abonando_factura():
    """Nota crédito también soporta abono parcial dejando saldo pendiente."""
    user = UserFactory()
    _grant_perm(user, "add_recibocaja", "recibocaja")
    PeriodoFactory(anio=2026, mes=4, estado=EstadoPeriodoChoices.ABIERTO)
    bodega = BodegaFactory(activo=True)
    tercero = TerceroFactory(activo=True)
    documento = DocumentoFactory(
        tercero=tercero,
        fecha=date(2026, 4, 12),
        prefijo="FV",
        numero_documento=716,
        anulado=False,
    )
    doc_cxc = DocumentoCxc.objects.create(
        documento=documento,
        forma_de_pago=documento.forma_de_pago,
        fecha_vencimiento=date(2026, 4, 30),
        valor_factura=Decimal("120"),
        saldo=Decimal("120"),
    )
    ReciboCxcService().create_recibo(
        user,
        {
            "tipo_documento": "nota_credito",
            "bodega": bodega.id,
            "fecha": "2026-04-12",
            "tercero": tercero.id,
            "descripcion": "NC con abono parcial",
            "facturas_pagadas": [{"factura": doc_cxc.id, "valor_pagado": "50"}],
        },
    )
    detalle = ReciboFacturaPagada.objects.get(
        recibo_caja__tercero=tercero, documento=documento
    )
    assert detalle.valor_pagado == Decimal("50")


@pytest.mark.django_db
def test_create_recibo_sin_factura_ni_anticipo_queda_como_excedente():
    """Caso de recibo sin facturas ni anticipo: registra ingreso y lo deja como excedente."""
    user = UserFactory()
    _grant_perm(user, "add_recibocaja", "recibocaja")
    PeriodoFactory(anio=2026, mes=4, estado=EstadoPeriodoChoices.ABIERTO)
    bodega = BodegaFactory(activo=True)
    tercero = TerceroFactory(activo=True)
    banco = BancoCaja.objects.create(descripcion="Caja ingreso libre", activo=True)
    cuenta = CuentaBancariaCaja.objects.create(
        banco_caja=banco, numero_cuenta="FREE-01", activo=True
    )
    out = ReciboCxcService().create_recibo(
        user,
        {
            "tipo_documento": "recibo",
            "bodega": bodega.id,
            "fecha": "2026-04-12",
            "tercero": tercero.id,
            "descripcion": "Ingreso sin aplicación",
            "valor_cuenta_bancaria": [
                {"cuenta_bancaria_caja": cuenta.id, "valor_recibido": "55"}
            ],
        },
    )
    assert out["message"] == MSG_CXC_RECIBO_SOLO_EXCEDENTE
    assert out["data"]["naturaleza_creacion"] == NAT_CXC_RECIBO_SOLO_EXCEDENTE
    assert Decimal(str(out["data"]["valor_excedente"])) == Decimal("55")


@pytest.mark.django_db
def test_create_nota_credito_sin_factura_ni_anticipo_permitida_segun_regla_actual():
    """Documenta regla vigente: nota crédito puede crearse sin facturas ni valor_anticipo_aplicado."""
    user = UserFactory()
    _grant_perm(user, "add_recibocaja", "recibocaja")
    PeriodoFactory(anio=2026, mes=4, estado=EstadoPeriodoChoices.ABIERTO)
    bodega = BodegaFactory(activo=True)
    tercero = TerceroFactory(activo=True)

    out = ReciboCxcService().create_recibo(
        user,
        {
            "tipo_documento": "nota_credito",
            "bodega": bodega.id,
            "fecha": "2026-04-12",
            "tercero": tercero.id,
            "descripcion": "NC sin aplicación directa",
        },
    )

    assert out["message"] == MSG_CXC_RECIBO_OTRO_DOC_CREADO
    assert out["data"]["naturaleza_creacion"] == NAT_CXC_OTRO_DOC
    assert Decimal(str(out["data"]["valor_excedente"])) == Decimal("0")
