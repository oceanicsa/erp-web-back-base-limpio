import pytest
from django.core.management import call_command

from ewoa.contabilidad.models.forma_pago_cuenta_contable import FormaPagoCuentaContable
from ewoa.contabilidad.services.poblar_forma_pago_cuenta_contable_loader import (
    formas_pago_cuenta_ya_cargadas,
    poblar_forma_pago_cuenta_contable,
)
from ewoa.inventory.constants.tipo_documento_constants import TipoDocumentoConstants
from ewoa.inventory.models.forma_pago import FormaDePago


@pytest.fixture
def catalogos_forma_pago(db):
    call_command("poblar_plan_de_cuentas")
    call_command("poblar_formas_pago")
    FormaDePago.objects.get_or_create(
        descripcion="Nequi",
        defaults={
            "para_compras": True,
            "para_ventas": True,
            "activo": True,
        },
    )
    FormaDePago.objects.get_or_create(
        descripcion="QR",
        defaults={
            "para_compras": True,
            "para_ventas": True,
            "activo": True,
        },
    )


@pytest.mark.django_db
def test_poblar_forma_pago_cuenta_crea_16_registros(catalogos_forma_pago):
    resultado = poblar_forma_pago_cuenta_contable()

    assert resultado.creadas == 16
    assert not resultado.advertencias
    assert FormaPagoCuentaContable.objects.count() == 16

    efectivo_fv = FormaPagoCuentaContable.objects.get(
        forma_pago__descripcion="Efectivo",
        clase_documento=TipoDocumentoConstants.CLASE_FACTURA_VENTA,
    )
    assert efectivo_fv.cuenta_contable.cuenta_contable == "110505"

    credito_fc = FormaPagoCuentaContable.objects.get(
        forma_pago__descripcion="Crédito",
        clase_documento=TipoDocumentoConstants.CLASE_FACTURA_COMPRA,
    )
    assert credito_fc.cuenta_contable.cuenta_contable == "220505"

    credito_fv = FormaPagoCuentaContable.objects.get(
        forma_pago__descripcion="Crédito",
        clase_documento=TipoDocumentoConstants.CLASE_FACTURA_VENTA,
    )
    assert credito_fv.cuenta_contable.cuenta_contable == "130505"

    nequi_fv = FormaPagoCuentaContable.objects.get(
        forma_pago__descripcion="Nequi",
        clase_documento=TipoDocumentoConstants.CLASE_FACTURA_VENTA,
    )
    assert nequi_fv.cuenta_contable.cuenta_contable == "112005"

    transferencia_fv = FormaPagoCuentaContable.objects.get(
        forma_pago__descripcion="Transferencia",
        clase_documento=TipoDocumentoConstants.CLASE_FACTURA_VENTA,
    )
    assert transferencia_fv.cuenta_contable.cuenta_contable == "112005"

    transferencia_fc = FormaPagoCuentaContable.objects.get(
        forma_pago__descripcion="Transferencia",
        clase_documento=TipoDocumentoConstants.CLASE_FACTURA_COMPRA,
    )
    assert transferencia_fc.cuenta_contable.cuenta_contable == "112005"


@pytest.mark.django_db
def test_poblar_forma_pago_cuenta_idempotente(catalogos_forma_pago):
    poblar_forma_pago_cuenta_contable()
    resultado = poblar_forma_pago_cuenta_contable()

    assert resultado.creadas == 0
    assert resultado.omitidas == 16
    assert formas_pago_cuenta_ya_cargadas()


@pytest.mark.django_db
def test_comando_poblar_forma_pago_cuenta_contable(catalogos_forma_pago):
    call_command("poblar_forma_pago_cuenta_contable")
    assert formas_pago_cuenta_ya_cargadas()
