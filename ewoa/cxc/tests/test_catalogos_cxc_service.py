from datetime import date
from decimal import Decimal

import pytest
from django.contrib.auth.models import Permission
from rest_framework.exceptions import ValidationError

from ewoa.common.tests.factories import PeriodoFactory, TerceroFactory
from ewoa.cxc.errors.errores_catalogos_cxc import CxcCatalogoError
from ewoa.cxc.models import (
    BancoCaja,
    ConsecutivoReciboCxc,
    CuentaBancariaCaja,
    DocumentoCxc,
    SaldoAnticipoTercero,
    SaldoCxc,
)
from ewoa.cxc.serializers.catalogos_cxc import (
    BancoCajaSerializer,
    ConsecutivoReciboCxcSerializer,
    CuentaBancariaCajaSerializer,
)
from ewoa.cxc.services.catalogos_cxc_service import (
    BancoCajaService,
    ConsecutivoReciboCxcService,
    CuentaBancariaCajaService,
    FacturasConSaldoService,
    SaldoAnticipoTerceroService,
)
from ewoa.inventory.constants.tipo_documento_constants import TipoDocumentoConstants
from ewoa.inventory.tests.factories import (
    BodegaFactory,
    DocumentoFactory,
    FormaDePagoFactory,
    TipoDocumentoFactory,
)
from ewoa.users.tests.factories import UserFactory


def _grant_perm(user, codename, model):
    perm = Permission.objects.get(
        codename=codename,
        content_type__app_label=(
            "cxc" if model.startswith("consecutivo") else "inventory"
        ),
        content_type__model=model,
    )
    user.user_permissions.add(perm)


@pytest.mark.django_db
def test_consecutivo_recibo_create_ok():
    user = UserFactory()
    _grant_perm(user, "add_consecutivorecibocxc", "consecutivorecibocxc")
    bodega = BodegaFactory(activo=True)
    serializer = ConsecutivoReciboCxcSerializer(
        data={"bodega": bodega.id, "consecutivo": 10}
    )
    out = ConsecutivoReciboCxcService.create(user, serializer)
    assert out["message"] == "Consecutivo creado exitosamente"
    assert out["data"]["bodega"] == bodega.id
    assert out["data"]["consecutivo"] == 10
    assert ConsecutivoReciboCxc.objects.filter(bodega=bodega).exists()


@pytest.mark.django_db
def test_consecutivo_recibo_create_duplica_bodega_error():
    user = UserFactory()
    _grant_perm(user, "add_consecutivorecibocxc", "consecutivorecibocxc")
    bodega = BodegaFactory(activo=True)
    ConsecutivoReciboCxc.objects.create(bodega=bodega, consecutivo=1)
    serializer = ConsecutivoReciboCxcSerializer(
        data={"bodega": bodega.id, "consecutivo": 2}
    )
    with pytest.raises(ValidationError) as exc_info:
        ConsecutivoReciboCxcService.create(user, serializer)
    assert "bodega" in exc_info.value.detail


@pytest.mark.django_db
def test_facturas_con_saldo_filtra_por_saldo_fecha_tercero():
    user = UserFactory()
    _grant_perm(user, "view_documento", "documento")
    tercero = TerceroFactory(activo=True)
    otro_tercero = TerceroFactory(activo=True)
    tipo = TipoDocumentoFactory()
    forma = FormaDePagoFactory()

    doc_ok = DocumentoFactory(
        tipo_de_documento=tipo,
        tercero=tercero,
        forma_de_pago=forma,
        fecha=date(2026, 4, 1),
        prefijo="FV",
        numero_documento=10,
        anulado=False,
    )
    DocumentoCxc.objects.create(
        documento=doc_ok,
        forma_de_pago=forma,
        fecha_vencimiento=date(2026, 4, 5),
        valor_factura=Decimal("120"),
        saldo=Decimal("30"),
    )

    doc_sin_saldo = DocumentoFactory(
        tipo_de_documento=tipo,
        tercero=tercero,
        forma_de_pago=forma,
        fecha=date(2026, 4, 1),
        anulado=False,
    )
    DocumentoCxc.objects.create(
        documento=doc_sin_saldo,
        forma_de_pago=forma,
        fecha_vencimiento=date(2026, 4, 5),
        valor_factura=Decimal("120"),
        saldo=Decimal("0"),
    )

    doc_otro = DocumentoFactory(
        tipo_de_documento=tipo,
        tercero=otro_tercero,
        forma_de_pago=forma,
        fecha=date(2026, 4, 1),
        anulado=False,
    )
    DocumentoCxc.objects.create(
        documento=doc_otro,
        forma_de_pago=forma,
        fecha_vencimiento=date(2026, 4, 5),
        valor_factura=Decimal("120"),
        saldo=Decimal("50"),
    )

    SaldoCxc.objects.create(anio=2026, mes=4, documento=doc_ok, saldo=Decimal("30"))
    SaldoCxc.objects.create(
        anio=2026, mes=4, documento=doc_sin_saldo, saldo=Decimal("0")
    )
    SaldoCxc.objects.create(anio=2026, mes=4, documento=doc_otro, saldo=Decimal("50"))

    out = FacturasConSaldoService.consultar(
        user, fecha="2026-04-15", tercero_id=tercero.id
    )
    assert out["message"] == "Facturas con saldo"
    assert len(out["data"]) == 1
    assert out["data"][0]["prefijo"] == "FV"
    assert out["data"][0]["documento_id"] == doc_ok.id
    assert out["data"][0]["saldo"] == Decimal("30")

    out_todos = FacturasConSaldoService.consultar(
        user, fecha="2026-04-15", tercero_id=None
    )
    assert len(out_todos["data"]) == 2
    terceros_ids = {row["tercero"] for row in out_todos["data"]}
    assert tercero.id in terceros_ids
    assert otro_tercero.id in terceros_ids


@pytest.mark.django_db
def test_facturas_con_saldo_nc_historica_no_sale_y_anula_factura():
    user = UserFactory()
    _grant_perm(user, "view_documento", "documento")
    tercero = TerceroFactory(activo=True)
    tipo_fv = TipoDocumentoFactory(
        clase_documento=TipoDocumentoConstants.CLASE_FACTURA_VENTA
    )
    tipo_nc = TipoDocumentoFactory(
        clase_documento=TipoDocumentoConstants.CLASE_NC_FACTURA_VENTA
    )
    forma = FormaDePagoFactory()

    fv = DocumentoFactory(
        tipo_de_documento=tipo_fv,
        tercero=tercero,
        forma_de_pago=forma,
        fecha=date(2026, 4, 1),
        prefijo="01",
        numero_documento=5,
        anulado=False,
    )
    nc = DocumentoFactory(
        tipo_de_documento=tipo_nc,
        tercero=tercero,
        forma_de_pago=forma,
        fecha=date(2026, 4, 2),
        prefijo="01",
        numero_documento=2,
        anulado=False,
        factura_origen=fv,
    )
    fv_otra = DocumentoFactory(
        tipo_de_documento=tipo_fv,
        tercero=tercero,
        forma_de_pago=forma,
        fecha=date(2026, 4, 3),
        prefijo="01",
        numero_documento=6,
        anulado=False,
    )
    DocumentoCxc.objects.create(
        documento=fv,
        forma_de_pago=forma,
        fecha_vencimiento=date(2026, 5, 1),
        valor_factura=Decimal("1165000"),
        saldo=Decimal("1165000"),
    )
    DocumentoCxc.objects.create(
        documento=nc,
        forma_de_pago=forma,
        fecha_vencimiento=date(2026, 5, 2),
        valor_notas_credito=Decimal("1165000"),
        saldo=Decimal("1165000"),
    )
    DocumentoCxc.objects.create(
        documento=fv_otra,
        forma_de_pago=forma,
        fecha_vencimiento=date(2026, 5, 3),
        valor_factura=Decimal("1400000"),
        saldo=Decimal("1400000"),
    )
    SaldoCxc.objects.create(anio=2026, mes=4, documento=fv, saldo=Decimal("1165000"))
    SaldoCxc.objects.create(anio=2026, mes=4, documento=nc, saldo=Decimal("1165000"))
    SaldoCxc.objects.create(
        anio=2026, mes=4, documento=fv_otra, saldo=Decimal("1400000")
    )

    out = FacturasConSaldoService.consultar(
        user, fecha="2026-04-15", tercero_id=tercero.id
    )
    assert len(out["data"]) == 1
    assert out["data"][0]["numero_documento"] == 6
    assert out["data"][0]["saldo"] == Decimal("1400000")
    assert out["data"][0]["notas"] == []


@pytest.mark.django_db
def test_facturas_con_saldo_incluye_notas_en_tooltip():
    user = UserFactory()
    _grant_perm(user, "view_documento", "documento")
    tercero = TerceroFactory(activo=True)
    tipo_fv = TipoDocumentoFactory(
        clase_documento=TipoDocumentoConstants.CLASE_FACTURA_VENTA
    )
    tipo_nc = TipoDocumentoFactory(
        clase_documento=TipoDocumentoConstants.CLASE_NC_FACTURA_VENTA
    )
    forma = FormaDePagoFactory()
    fv = DocumentoFactory(
        tipo_de_documento=tipo_fv,
        tercero=tercero,
        forma_de_pago=forma,
        fecha=date(2026, 4, 1),
        prefijo="FV",
        numero_documento=1,
        anulado=False,
    )
    nc = DocumentoFactory(
        tipo_de_documento=tipo_nc,
        tercero=tercero,
        forma_de_pago=forma,
        fecha=date(2026, 4, 2),
        prefijo="NC",
        numero_documento=9,
        anulado=False,
        factura_origen=fv,
        tot_gran_total=Decimal("30"),
    )
    DocumentoCxc.objects.create(
        documento=fv,
        forma_de_pago=forma,
        fecha_vencimiento=date(2026, 5, 1),
        valor_factura=Decimal("100"),
        valor_notas_credito=Decimal("30"),
        saldo=Decimal("70"),
    )
    DocumentoCxc.objects.create(
        documento=nc,
        forma_de_pago=forma,
        fecha_vencimiento=date(2026, 5, 2),
        saldo=Decimal("0"),
    )
    SaldoCxc.objects.create(anio=2026, mes=4, documento=fv, saldo=Decimal("70"))
    SaldoCxc.objects.create(anio=2026, mes=4, documento=nc, saldo=Decimal("0"))

    out = FacturasConSaldoService.consultar(
        user, fecha="2026-04-15", tercero_id=tercero.id
    )
    assert len(out["data"]) == 1
    assert out["data"][0]["saldo"] == Decimal("70")
    assert out["data"][0]["notas"][0]["tipo"] == "nota_credito"
    assert out["data"][0]["notas"][0]["numero_documento"] == 9
    assert out["data"][0]["notas"][0]["valor"] == Decimal("30")


@pytest.mark.django_db
def test_facturas_con_saldo_usa_corte_historico_y_fecha_referencia():
    user = UserFactory()
    _grant_perm(user, "view_documento", "documento")
    tercero = TerceroFactory(activo=True)
    tipo = TipoDocumentoFactory()
    forma = FormaDePagoFactory()

    doc = DocumentoFactory(
        tipo_de_documento=tipo,
        tercero=tercero,
        forma_de_pago=forma,
        fecha=date(2026, 4, 1),
        prefijo="FV",
        numero_documento=20,
        anulado=False,
    )
    DocumentoCxc.objects.create(
        documento=doc,
        forma_de_pago=forma,
        fecha_vencimiento=date(2026, 4, 10),
        valor_factura=Decimal("120"),
        saldo=Decimal("0"),
    )
    SaldoCxc.objects.create(anio=2026, mes=4, documento=doc, saldo=Decimal("80"))
    SaldoCxc.objects.create(anio=2026, mes=5, documento=doc, saldo=Decimal("0"))

    out = FacturasConSaldoService.consultar(
        user, fecha="2026-04-12", tercero_id=tercero.id
    )

    assert len(out["data"]) == 1
    assert out["data"][0]["saldo"] == Decimal("80")
    assert out["data"][0]["dias_vencidos"] == 2
    assert out["data"][0]["vence_en_dias"] == 0


@pytest.mark.django_db
def test_cuenta_bancaria_update_rechaza_banco_inactivo():
    user = UserFactory()
    perm = Permission.objects.get(
        codename="change_cuentabancariacaja",
        content_type__app_label="cxc",
        content_type__model="cuentabancariacaja",
    )
    user.user_permissions.add(perm)
    banco_activo = BancoCaja.objects.create(descripcion="Banco A", activo=True)
    banco_inactivo = BancoCaja.objects.create(descripcion="Banco B", activo=False)
    cuenta = CuentaBancariaCaja.objects.create(
        banco_caja=banco_activo,
        numero_cuenta="1234567890",
        activo=True,
    )
    serializer = CuentaBancariaCajaSerializer(
        instance=cuenta,
        data={"banco_caja": banco_inactivo.id, "numero_cuenta": "1234567890"},
    )

    with pytest.raises(CxcCatalogoError) as exc_info:
        CuentaBancariaCajaService.update(user, serializer)
    assert exc_info.value.detail["errors"][0]["code"] == "BAN_007"


@pytest.mark.django_db
def test_saldo_anticipo_tercero_consultar_ok():
    user = UserFactory()
    perm = Permission.objects.get(
        codename="view_recibocaja",
        content_type__app_label="cxc",
        content_type__model="recibocaja",
    )
    user.user_permissions.add(perm)
    tercero = TerceroFactory(activo=True)
    PeriodoFactory(anio=2026, mes=4)
    SaldoAnticipoTercero.objects.create(
        anio=2026,
        mes=4,
        tercero=tercero,
        saldo=Decimal("25"),
    )

    out = SaldoAnticipoTerceroService.consultar(
        user,
        fecha="2026-04-20",
        tercero_id=tercero.id,
    )

    assert out["message"] == "Saldo de anticipo consultado exitosamente"
    assert out["data"]["saldo"] == Decimal("25")
    assert out["data"]["tercero"] == tercero.id


@pytest.mark.django_db
def test_saldo_anticipo_tercero_consultar_sin_registro_devuelve_saldo_decimal_cero():
    user = UserFactory()
    perm = Permission.objects.get(
        codename="view_recibocaja",
        content_type__app_label="cxc",
        content_type__model="recibocaja",
    )
    user.user_permissions.add(perm)
    tercero = TerceroFactory(activo=True)
    PeriodoFactory(anio=2026, mes=4)

    out = SaldoAnticipoTerceroService.consultar(
        user,
        fecha="2026-04-20",
        tercero_id=tercero.id,
    )

    assert out["data"]["saldo"] == Decimal("0")


@pytest.mark.django_db
def test_saldo_anticipo_tercero_consultar_error_si_tercero_no_numerico():
    user = UserFactory()
    perm = Permission.objects.get(
        codename="view_recibocaja",
        content_type__app_label="cxc",
        content_type__model="recibocaja",
    )
    user.user_permissions.add(perm)
    PeriodoFactory(anio=2026, mes=4)

    with pytest.raises(CxcCatalogoError) as exc_info:
        SaldoAnticipoTerceroService.consultar(
            user,
            fecha="2026-04-20",
            tercero_id="no-es-numero",
        )
    assert exc_info.value.detail["errors"][0]["code"] == "TER_003"


@pytest.mark.django_db
def test_saldo_anticipo_tercero_consultar_error_si_periodo_no_existe():
    user = UserFactory()
    perm = Permission.objects.get(
        codename="view_recibocaja",
        content_type__app_label="cxc",
        content_type__model="recibocaja",
    )
    user.user_permissions.add(perm)
    tercero = TerceroFactory(activo=True)

    with pytest.raises(CxcCatalogoError) as exc_info:
        SaldoAnticipoTerceroService.consultar(
            user,
            fecha="2026-04-20",
            tercero_id=tercero.id,
        )
    assert exc_info.value.detail["errors"][0]["code"] == "PER_003"


def _user_con_perms_cuenta(*codenames: str):
    user = UserFactory()
    for codename in codenames:
        model = "bancocaja" if "bancocaja" in codename else "cuentabancariacaja"
        perm = Permission.objects.get(
            codename=codename,
            content_type__app_label="cxc",
            content_type__model=model,
        )
        user.user_permissions.add(perm)
    return user


@pytest.mark.django_db
def test_cuenta_bancaria_create_rechaza_numero_vacio():
    user = _user_con_perms_cuenta("add_cuentabancariacaja")
    banco = BancoCaja.objects.create(descripcion="Banco Req", activo=True)
    serializer = CuentaBancariaCajaSerializer(
        data={"banco_caja": banco.id, "numero_cuenta": "  "}
    )
    with pytest.raises(CxcCatalogoError) as exc_info:
        CuentaBancariaCajaService.create(user, serializer)
    err = exc_info.value.detail["errors"][0]
    assert err["code"] == "CTABAN_004"
    assert err["field"] == "numero_cuenta"


@pytest.mark.django_db
def test_cuenta_bancaria_update_rechaza_numero_vacio():
    user = _user_con_perms_cuenta("change_cuentabancariacaja")
    banco = BancoCaja.objects.create(descripcion="Banco Upd", activo=True)
    cuenta = CuentaBancariaCaja.objects.create(
        banco_caja=banco, numero_cuenta="999", activo=True
    )
    serializer = CuentaBancariaCajaSerializer(
        instance=cuenta,
        data={"banco_caja": banco.id, "numero_cuenta": ""},
    )
    with pytest.raises(CxcCatalogoError) as exc_info:
        CuentaBancariaCajaService.update(user, serializer)
    assert exc_info.value.detail["errors"][0]["code"] == "CTABAN_004"


@pytest.mark.django_db
def test_cuenta_bancaria_create_duplicada_mensaje_claro():
    user = _user_con_perms_cuenta("add_cuentabancariacaja")
    banco = BancoCaja.objects.create(descripcion="Banco Dup", activo=True)
    CuentaBancariaCaja.objects.create(
        banco_caja=banco, numero_cuenta="123", activo=True
    )
    serializer = CuentaBancariaCajaSerializer(
        data={"banco_caja": banco.id, "numero_cuenta": "123"}
    )
    with pytest.raises(CxcCatalogoError) as exc_info:
        CuentaBancariaCajaService.create(user, serializer)
    err = exc_info.value.detail["errors"][0]
    assert err["code"] == "CTABAN_002"
    assert "ya existe" in err["message"].lower()
    assert "número" in err["message"].lower() or "numero" in err["message"].lower()


@pytest.mark.django_db
def test_banco_create_duplicado_mensaje_claro():
    user = _user_con_perms_cuenta("add_bancocaja")
    BancoCaja.objects.create(descripcion="Bancolombia", activo=True)
    serializer = BancoCajaSerializer(
        data={"descripcion": "Bancolombia", "activo": True}
    )
    with pytest.raises(CxcCatalogoError) as exc_info:
        BancoCajaService.create(user, serializer)
    err = exc_info.value.detail["errors"][0]
    assert err["code"] == "BAN_002"
    assert "ya existe" in err["message"].lower()
    assert "verifique la información del banco/caja" not in err["solution"].lower()


def test_es_error_descripcion_duplicada_no_mapea_otros_errores_descripcion():
    """Errores de descripción que no son unicidad no deben mapear a BAN_002."""
    err_largo = ValidationError(
        {"descripcion": ["Asegúrese de que este campo no tenga más de 250 caracteres."]}
    )
    assert BancoCajaService._es_error_descripcion_duplicada(err_largo) is False

    err_unique = ValidationError(
        {"descripcion": ["Ya existe banco/caja con esta descripción."]}
    )
    assert BancoCajaService._es_error_descripcion_duplicada(err_unique) is True

    err_unique_en = ValidationError({"descripcion": ["This field must be unique."]})
    assert BancoCajaService._es_error_descripcion_duplicada(err_unique_en) is True


@pytest.mark.django_db
def test_cuenta_bancaria_no_elimina_si_tiene_movimiento_contable():
    from ewoa.contabilidad.models.cuenta_bancaria_caja_cuenta_contable import (
        CuentaBancariaCajaCuentaContable,
    )
    from ewoa.contabilidad.tests.factories import (
        DocumentoCtFactory,
        DocumentoCtItemFactory,
        PlanDeCuentasFactory,
    )

    user = _user_con_perms_cuenta("delete_cuentabancariacaja")
    banco = BancoCaja.objects.create(descripcion="Banco CT", activo=True)
    cuenta = CuentaBancariaCaja.objects.create(
        banco_caja=banco, numero_cuenta="999", activo=True
    )
    puc = PlanDeCuentasFactory(cuenta_contable="111005", tipo_cuenta="D")
    CuentaBancariaCajaCuentaContable.objects.create(
        cuenta_bancaria_caja=cuenta, cuenta_contable=puc
    )
    doc = DocumentoCtFactory(anulado=False)
    DocumentoCtItemFactory(documento=doc, cuenta_contable=puc)

    with pytest.raises(CxcCatalogoError) as exc_info:
        CuentaBancariaCajaService.delete(user, cuenta.id)
    assert exc_info.value.detail["errors"][0]["code"] == "CTABAN_005"
    assert "movimientos contables" in exc_info.value.detail["errors"][0]["message"]
    assert CuentaBancariaCaja.objects.filter(id=cuenta.id).exists()


@pytest.mark.django_db
def test_banco_no_elimina_si_cuenta_tiene_movimiento_contable():
    from ewoa.contabilidad.models.cuenta_bancaria_caja_cuenta_contable import (
        CuentaBancariaCajaCuentaContable,
    )
    from ewoa.contabilidad.tests.factories import (
        DocumentoCtFactory,
        DocumentoCtItemFactory,
        PlanDeCuentasFactory,
    )

    user = _user_con_perms_cuenta("delete_bancocaja")
    banco = BancoCaja.objects.create(descripcion="Banco Padre CT", activo=True)
    cuenta = CuentaBancariaCaja.objects.create(
        banco_caja=banco, numero_cuenta="888", activo=True
    )
    puc = PlanDeCuentasFactory(cuenta_contable="111010", tipo_cuenta="D")
    CuentaBancariaCajaCuentaContable.objects.create(
        cuenta_bancaria_caja=cuenta, cuenta_contable=puc
    )
    doc = DocumentoCtFactory(anulado=False)
    DocumentoCtItemFactory(documento=doc, cuenta_contable=puc)

    with pytest.raises(CxcCatalogoError) as exc_info:
        BancoCajaService.delete(user, banco.id)
    assert exc_info.value.detail["errors"][0]["code"] == "BAN_005"
    assert BancoCaja.objects.filter(id=banco.id).exists()


@pytest.mark.django_db
def test_cuenta_bancaria_si_elimina_sin_uso():
    user = _user_con_perms_cuenta("delete_cuentabancariacaja")
    banco = BancoCaja.objects.create(descripcion="Banco Libre", activo=True)
    cuenta = CuentaBancariaCaja.objects.create(
        banco_caja=banco, numero_cuenta="777", activo=True
    )
    out = CuentaBancariaCajaService.delete(user, cuenta.id)
    assert "exitosamente" in out["message"].lower()
    assert not CuentaBancariaCaja.objects.filter(id=cuenta.id).exists()
