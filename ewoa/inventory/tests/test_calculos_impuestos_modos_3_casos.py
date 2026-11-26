from decimal import Decimal

import pytest

from ewoa.core.models.configuracion_general import ConfiguracionGeneral
from ewoa.inventory.services.documento_item_services import DocumentoItemService
from ewoa.inventory.tests.factories import (
    DianTarifaIncFactory,
    DianTarifaIvaFactory,
    DocumentoFactory,
    ProductoFactory,
)


@pytest.mark.django_db
@pytest.mark.unit
class TestCalculosImpuestosTresCasos:
    def test_iva_ico_no_incluido_en_precio(self) -> None:
        """
        CUANDO EL IVA NO ESTA INCLUIDO EN EL PRECIO

        Descuento      10,000.00
        Total          90,000.00
        Base IVA       90,000.00
        IVA (19%)      17,100.00
        Base ICO       90,000.00
        ICO (8%)       7,200.00
        Gran Total     114,300.00
        """
        ConfiguracionGeneral.objects.update_or_create(
            configuracion="empresa_impuesto_incluido_en_precio",
            defaults={"valor_booleano": False},
        )

        iva = DianTarifaIvaFactory(porcentaje=Decimal("19.00"))
        inc = DianTarifaIncFactory(porcentaje=Decimal("8.00"))
        documento = DocumentoFactory()
        producto = ProductoFactory(icui_aplica=False, contenido_mililitros=Decimal("0"))

        data = {
            "precio_unitario": "100000",
            "cantidad": "1",
            "descuento_porcentaje": "10",
            "descuento_valor": "0",
            "impuesto_iva": int(iva.id),
            "impuesto_inc": int(inc.id),
        }

        res = DocumentoItemService._calcular_totales_venta(
            data=data,
            cantidad=Decimal("1"),
            documento=documento,
            producto=producto,
        )

        assert res["tot_descuento"] == Decimal("10000.00")
        assert res["tot_valor_total"] == Decimal("90000.00")
        assert res["tot_base"] == Decimal("90000.00")
        assert res["tot_valor_iva"] == Decimal("17100.00")
        assert res["tot_base_inc"] == Decimal("90000.00")
        assert res["tot_valor_inc"] == Decimal("7200.00")
        assert res["tot_gran_total"] == Decimal("114300.00")

    def test_iva_ico_incluido_en_precio_modalidad_2(self) -> None:
        """
        Caso verificado:

        Modo 2 (IVA/ICO incluido, modalidad 2)
        Total          78,740.16
        Descuento      8,937.01
        Base IVA       69,803.15
        IVA            13,262.60
        Base ICO       69,803.15
        ICO            5,584.25
        Gran Total     88,650.00
        """
        ConfiguracionGeneral.objects.update_or_create(
            configuracion="empresa_impuesto_incluido_en_precio",
            defaults={"valor_booleano": True},
        )
        ConfiguracionGeneral.objects.update_or_create(
            configuracion="empresa_impuesto_descuento_modo",
            defaults={"valor_numero": 2},
        )

        iva = DianTarifaIvaFactory(porcentaje=Decimal("19.00"))
        inc = DianTarifaIncFactory(porcentaje=Decimal("8.00"))
        documento = DocumentoFactory()
        producto = ProductoFactory(icui_aplica=False, contenido_mililitros=Decimal("0"))

        data = {
            "precio_unitario": "100000",
            "cantidad": "1",
            "descuento_porcentaje": "11.35",
            "descuento_valor": "0",
            "impuesto_iva": int(iva.id),
            "impuesto_inc": int(inc.id),
        }

        res = DocumentoItemService._calcular_totales_venta(
            data=data,
            cantidad=Decimal("1"),
            documento=documento,
            producto=producto,
        )

        assert res["tot_valor_total"] == Decimal("78740.16")
        assert res["tot_descuento"] == Decimal("8937.01")
        assert res["tot_base"] == Decimal("69803.15")
        assert res["tot_valor_iva"] == Decimal("13262.60")
        assert res["tot_base_inc"] == Decimal("69803.15")
        assert res["tot_valor_inc"] == Decimal("5584.25")
        assert res["tot_gran_total"] == Decimal("88650.00")

    def test_descuento_adicional_con_iva_ico_incluido(self) -> None:
        """
        CUANDO SE DA DESCUENTO ADICIONAL E IVA/ICO INCLUIDO EN PRECIO
        * No se usa el %Dscto

        Total          95,000.00
        Descuento      5,000.00
        Base IVA       74,803.15
        IVA            14,212.60
        Base ICO       74,803.15
        ICO            5,984.25
        Gran Total     95,000.00
        """
        ConfiguracionGeneral.objects.update_or_create(
            configuracion="empresa_impuesto_incluido_en_precio",
            defaults={"valor_booleano": True},
        )
        # No importa la modalidad cuando aplica descuento en dinero
        ConfiguracionGeneral.objects.update_or_create(
            configuracion="empresa_impuesto_descuento_modo",
            defaults={"valor_numero": 2},
        )

        iva = DianTarifaIvaFactory(porcentaje=Decimal("19.00"))
        inc = DianTarifaIncFactory(porcentaje=Decimal("8.00"))
        documento = DocumentoFactory()
        producto = ProductoFactory(icui_aplica=False, contenido_mililitros=Decimal("0"))

        data = {
            "precio_unitario": "100000",
            "cantidad": "1",
            "descuento_porcentaje": "0",
            "descuento_valor": "5000",
            "impuesto_iva": int(iva.id),
            "impuesto_inc": int(inc.id),
        }

        res = DocumentoItemService._calcular_totales_venta(
            data=data,
            cantidad=Decimal("1"),
            documento=documento,
            producto=producto,
        )

        assert res["tot_valor_total"] == Decimal("95000.00")
        assert res["tot_descuento"] == Decimal("5000")
        assert res["tot_base"] == Decimal("74803.15")
        assert res["tot_valor_iva"] == Decimal("14212.60")
        assert res["tot_base_inc"] == Decimal("74803.15")
        assert res["tot_valor_inc"] == Decimal("5984.25")
        assert res["tot_gran_total"] == Decimal("95000.00")
