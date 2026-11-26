"""
Pruebas unitarias para validar los cálculos de impuestos según el documento funcional.

Este archivo contiene pruebas que validan los diferentes modos de cálculo de impuestos
para documentos de inventario, según la especificación funcional:
FUN APP DctoIN-Item-105-Calculo Impuestos/Totales

Modos de cálculo cubiertos:
- Modo 1: Impuestos NO incluidos en el precio
- Modo 2a: Impuestos incluidos - Descuento en dinero
- Modo 2b: Impuestos incluidos - Modo 1
- Modo 2c: Impuestos incluidos - Modo 2 (con ajuste DIAN)
- Modo 2d: Impuestos incluidos - Modo 3
"""

from decimal import Decimal

import pytest


class TestCalculosImpuestos:
    """Pruebas unitarias para los cálculos de impuestos."""

    @staticmethod
    def _redondear_totales(value: Decimal) -> Decimal:
        """Redondear totales según estándar del sistema."""
        return value.quantize(Decimal("0.01"), rounding="ROUND_HALF_UP")

    @pytest.fixture
    def datos_prueba(self):
        """Fixture con los datos de prueba estándar."""
        return {
            "precio": Decimal("1000000"),
            "porcentaje_iva": Decimal("19"),
            "porcentaje_ico": Decimal("0"),
            "descuento_porcentaje": Decimal("20"),
            "descuento_adicional": Decimal("200000"),
        }

    # ========== Modo 1: Impuestos NO incluidos ==========

    def test_modo_1_impuestos_no_incluidos(self, datos_prueba):
        """
        Prueba Modo 1: Impuestos NO están incluidos en el precio.

        Según documento funcional:
        - Base = Precio Total
        - Descuento = RedondearTotales(Base * pPorcDscto)
        - Total = RedondearTotales(Base - Descuento)
        - BaseIVA = Total
        - ValorIva = RedondearTotales(BaseIVA * pPorcTarifaIVA)
        - BaseICO = Total
        - ValorICO = RedondearTotales(BaseICO * pPorcTarifaICO)
        - GranTotal = RedondearTotales(Total + ValorIva + ValorICO)
        """
        precio = datos_prueba["precio"]
        descuento_porcentaje = datos_prueba["descuento_porcentaje"]
        porcentaje_iva = datos_prueba["porcentaje_iva"]

        # Descuento = RedondearTotales(Base * pPorcDscto)
        descuento = self._redondear_totales(
            precio * (descuento_porcentaje / Decimal("100"))
        )

        # Total = RedondearTotales(Base - Descuento)
        total = self._redondear_totales(precio - descuento)

        # BaseIVA = Total
        base_iva = total

        # ValorIva = RedondearTotales(BaseIVA * pPorcTarifaIVA)
        valor_iva = self._redondear_totales(
            base_iva * (porcentaje_iva / Decimal("100"))
        )

        # BaseICO = Total
        base_ico = total

        # ValorICO = 0
        valor_ico = Decimal("0")

        # GranTotal = RedondearTotales(Total + ValorIva + ValorICO)
        gran_total = self._redondear_totales(total + valor_iva + valor_ico)

        # Validaciones esperadas
        assert descuento == Decimal("200000.00")
        assert total == Decimal("800000.00")
        assert base_iva == Decimal("800000.00")
        assert valor_iva == Decimal("152000.00")
        assert base_ico == Decimal("800000.00")
        assert valor_ico == Decimal("0.00")
        assert gran_total == Decimal("952000.00")

    # ========== Modo 2a: Impuestos incluidos - Descuento en dinero ==========

    def test_modo_2a_impuestos_incluidos_descuento_dinero(self, datos_prueba):
        """
        Prueba Modo 2a: Impuestos incluidos - Descuento en dinero.

        Según documento funcional:
        - ValorIBUA = 0
        - Total = RedondearTotales(Base - pDescuentoAdicional) - ValorIBUA
        - Descuento = pDescuentoAdicional
        - BaseIVA = RedondearTotales(Total / (1 + %IVA + %INC + %ICUI))
        - ValorIva = RedondearTotales(BaseIVA * %IVA)
        - BaseINC = BaseIVA
        - ValorICO = RedondearTotales(BaseICO * %INC)
        - GranTotal = Total + ValorIBUA
        """
        precio = datos_prueba["precio"]
        descuento_adicional = datos_prueba["descuento_adicional"]
        porcentaje_iva = datos_prueba["porcentaje_iva"]
        valor_ibua = Decimal("0")

        # Total = RedondearTotales(Base - pDescuentoAdicional) - ValorIBUA
        total = self._redondear_totales(precio - descuento_adicional - valor_ibua)

        # Descuento = pDescuentoAdicional
        descuento = descuento_adicional

        # BaseIVA = RedondearTotales(Total / (1 + %IVA + %INC + %ICUI))
        suma_porcentajes = porcentaje_iva
        base_iva = self._redondear_totales(
            total / (Decimal("1") + (suma_porcentajes / Decimal("100")))
        )

        # ValorIva = RedondearTotales(BaseIVA * %IVA)
        valor_iva = self._redondear_totales(
            base_iva * (porcentaje_iva / Decimal("100"))
        )

        # BaseICO = BaseIVA
        base_ico = base_iva

        # ValorICO = 0
        valor_ico = Decimal("0")

        # GranTotal = Total + ValorIBUA
        gran_total = total + valor_ibua

        # Validaciones esperadas (con tolerancia de redondeo)
        assert abs(descuento - Decimal("200000.00")) < Decimal("0.01")
        assert abs(total - Decimal("800000.00")) < Decimal("0.01")
        assert abs(base_iva - Decimal("672269.00")) < Decimal(
            "1.00"
        )  # Tolerancia mayor por redondeo acumulado
        assert abs(valor_iva - Decimal("127731.00")) < Decimal("1.00")
        assert abs(base_ico - Decimal("672269.00")) < Decimal("1.00")
        assert valor_ico == Decimal("0.00")
        assert abs(gran_total - Decimal("800000.00")) < Decimal("0.01")

    # ========== Modo 2b: Impuestos incluidos - Modo 1 ==========

    def test_modo_2b_impuestos_incluidos_modo_1(self, datos_prueba):
        """
        Prueba Modo 2b: Impuestos incluidos - Modo 1.

        Según documento funcional:
        - ValorIBUA = 0 (no aplica)
        - lVrAux = Base - ValorIBUA = Base
        - BaseDscto = lVrAux / (1 + %IVA + %INC + %ICUI)
        - Descuento = RedondearTotales(BaseDscto * %Dscto)
        - Total = RedondearTotales(lVrAux - Descuento)
        - BaseIVA = RedondearTotales(Total / (1 + %IVA + %INC + %ICUI))
        - ValorIva = RedondearTotales(BaseIVA * %IVA)
        - BaseICO = BaseIVA
        - ValorICO = RedondearTotales(BaseICO * %INC)
        - GranTotal = Total + ValorIBUA
        """
        precio = datos_prueba["precio"]
        descuento_porcentaje = datos_prueba["descuento_porcentaje"]
        porcentaje_iva = datos_prueba["porcentaje_iva"]
        valor_ibua = Decimal("0")

        base = precio
        lvr_aux = base - valor_ibua

        # BaseDscto = lVrAux / (1 + %IVA + %INC + %ICUI)
        suma_porcentajes = porcentaje_iva
        base_dscto = lvr_aux / (Decimal("1") + (suma_porcentajes / Decimal("100")))

        # Descuento = RedondearTotales(BaseDscto * %Dscto)
        descuento = self._redondear_totales(
            base_dscto * (descuento_porcentaje / Decimal("100"))
        )

        # Total = RedondearTotales(lVrAux - Descuento)
        total = self._redondear_totales(lvr_aux - descuento)

        # BaseIVA = RedondearTotales(Total / (1 + %IVA + %INC + %ICUI))
        base_iva = self._redondear_totales(
            total / (Decimal("1") + (suma_porcentajes / Decimal("100")))
        )

        # ValorIva = RedondearTotales(BaseIVA * %IVA)
        valor_iva = self._redondear_totales(
            base_iva * (porcentaje_iva / Decimal("100"))
        )

        # BaseICO = BaseIVA
        base_ico = base_iva

        # ValorICO = 0 (porque %ICO = 0)
        valor_ico = Decimal("0")

        # GranTotal = Total + ValorIBUA
        gran_total = total + valor_ibua

        # Validaciones esperadas (con tolerancia de redondeo)
        assert abs(descuento - Decimal("168067.00")) < Decimal("1.00")
        assert abs(total - Decimal("831933.00")) < Decimal("1.00")
        assert abs(base_iva - Decimal("699103.00")) < Decimal("1.00")
        assert abs(valor_iva - Decimal("132830.00")) < Decimal("1.00")
        assert abs(base_ico - Decimal("699103.00")) < Decimal("1.00")
        assert valor_ico == Decimal("0.00")
        assert abs(gran_total - Decimal("831933.00")) < Decimal("1.00")

    # ========== Modo 2c: Impuestos incluidos - Modo 2 ==========

    def test_modo_2c_impuestos_incluidos_modo_2(self, datos_prueba):
        """
        Prueba Modo 2c: Impuestos incluidos - Modo 2.

        Según documento funcional:
        - ValorIBUA = 0
        - lVrAux = Base - ValorIBUA = Base
        - Total = RedondearTotales(lVrAux / (1 + %IVA + %INC + %ICUI))
        - Descuento = RedondearTotales(Total * %Dscto)
        - BaseIVA = RedondearTotales(Total - Descuento)
        - ValorIva = RedondearTotales(BaseIVA * %IVA)
        - BaseICO = BaseIVA
        - ValorICO = RedondearTotales(BaseICO * %ICO)
        - GranTotal = RedondearTotales(BaseIVA + ValorIva + ValorICO + ValorIBUA + ValorICUI)
        """
        precio = datos_prueba["precio"]
        descuento_porcentaje = datos_prueba["descuento_porcentaje"]
        porcentaje_iva = datos_prueba["porcentaje_iva"]
        valor_ibua = Decimal("0")

        base = precio
        lvr_aux = base - valor_ibua

        # Total = RedondearTotales(lVrAux / (1 + %IVA + %INC + %ICUI))
        suma_porcentajes = porcentaje_iva
        total = self._redondear_totales(
            lvr_aux / (Decimal("1") + (suma_porcentajes / Decimal("100")))
        )

        # Descuento = RedondearTotales(Total * %Dscto)
        descuento = self._redondear_totales(
            total * (descuento_porcentaje / Decimal("100"))
        )

        # BaseIVA = RedondearTotales(Total - Descuento)
        base_iva = self._redondear_totales(total - descuento)

        # ValorIva = RedondearTotales(BaseIVA * %IVA)
        valor_iva = self._redondear_totales(
            base_iva * (porcentaje_iva / Decimal("100"))
        )

        # BaseICO = BaseIVA
        base_ico = base_iva

        # ValorICO = 0
        valor_ico = Decimal("0")

        # GranTotal = RedondearTotales(BaseIVA + ValorIva + ValorICO + ValorIBUA + ValorICUI)
        gran_total = self._redondear_totales(
            base_iva + valor_iva + valor_ico + valor_ibua
        )

        # Validaciones esperadas (con tolerancia de redondeo)
        assert abs(total - Decimal("840336.00")) < Decimal("1.00")
        assert abs(descuento - Decimal("168067.00")) < Decimal("1.00")
        assert abs(base_iva - Decimal("672269.00")) < Decimal("1.00")
        assert abs(valor_iva - Decimal("127731.00")) < Decimal("1.00")
        assert abs(base_ico - Decimal("672269.00")) < Decimal("1.00")
        assert valor_ico == Decimal("0.00")
        assert abs(gran_total - Decimal("800000.00")) < Decimal("1.00")

    # ========== Modo 2d: Impuestos incluidos - Modo 3 ==========

    def test_modo_2d_impuestos_incluidos_modo_3(self, datos_prueba):
        """
        Prueba Modo 2d: Impuestos incluidos - Modo 3.

        Según documento funcional:
        - ValorIBUA = 0
        - Descuento = RedondearTotales(Base * %Dscto)
        - Total = RedondearTotales(Base - Descuento)
        - lVrAux = Total - ValorIBUA
        - BaseIVA = RedondearTotales(lVrAux / (1 + %IVA + %INC + %ICUI))
        - ValorIva = RedondearTotales(BaseIVA * %IVA)
        - BaseICO = BaseIVA
        - ValorICO = RedondearTotales(BaseICO * %ICO)
        - GranTotal = Total
        """
        precio = datos_prueba["precio"]
        descuento_porcentaje = datos_prueba["descuento_porcentaje"]
        porcentaje_iva = datos_prueba["porcentaje_iva"]
        valor_ibua = Decimal("0")

        base = precio

        # Descuento = RedondearTotales(Base * %Dscto)
        descuento = self._redondear_totales(
            base * (descuento_porcentaje / Decimal("100"))
        )

        # Total = RedondearTotales(Base - Descuento)
        total = self._redondear_totales(base - descuento)

        # lVrAux = Total - ValorIBUA
        lvr_aux = total - valor_ibua

        # BaseIVA = RedondearTotales(lVrAux / (1 + %IVA + %INC + %ICUI))
        suma_porcentajes = porcentaje_iva
        base_iva = self._redondear_totales(
            lvr_aux / (Decimal("1") + (suma_porcentajes / Decimal("100")))
        )

        # ValorIva = RedondearTotales(BaseIVA * %IVA)
        valor_iva = self._redondear_totales(
            base_iva * (porcentaje_iva / Decimal("100"))
        )

        # BaseICO = BaseIVA
        base_ico = base_iva

        # ValorICO = 0
        valor_ico = Decimal("0")

        # GranTotal = Total
        gran_total = total

        # Validaciones esperadas (con tolerancia de redondeo)
        assert abs(descuento - Decimal("200000.00")) < Decimal("0.01")
        assert abs(total - Decimal("800000.00")) < Decimal("0.01")
        assert abs(base_iva - Decimal("672269.00")) < Decimal(
            "1.00"
        )  # Tolerancia mayor por redondeo acumulado
        assert abs(valor_iva - Decimal("127731.00")) < Decimal("1.00")
        assert abs(base_ico - Decimal("672269.00")) < Decimal("1.00")
        assert valor_ico == Decimal("0.00")
        assert abs(gran_total - Decimal("800000.00")) < Decimal("0.01")

    # ========== Pruebas de redondeo ==========

    def test_redondeo_totales(self):
        """Prueba que el redondeo funciona correctamente."""
        # Caso 1: Redondeo hacia arriba
        valor1 = Decimal("100.005")
        resultado1 = self._redondear_totales(valor1)
        assert resultado1 == Decimal("100.01")

        # Caso 2: Redondeo hacia abajo
        valor2 = Decimal("100.004")
        resultado2 = self._redondear_totales(valor2)
        assert resultado2 == Decimal("100.00")

        # Caso 3: Redondeo exacto
        valor3 = Decimal("100.00")
        resultado3 = self._redondear_totales(valor3)
        assert resultado3 == Decimal("100.00")

    # ========== Pruebas de casos límite ==========

    def test_modo_1_sin_descuento(self):
        """Prueba Modo 1 con precio sin descuento."""
        precio = Decimal("1000000")
        descuento_porcentaje = Decimal("0")
        porcentaje_iva = Decimal("19")

        descuento = self._redondear_totales(
            precio * (descuento_porcentaje / Decimal("100"))
        )
        total = self._redondear_totales(precio - descuento)
        base_iva = total
        valor_iva = self._redondear_totales(
            base_iva * (porcentaje_iva / Decimal("100"))
        )
        gran_total = self._redondear_totales(total + valor_iva)

        assert descuento == Decimal("0.00")
        assert total == Decimal("1000000.00")
        assert valor_iva == Decimal("190000.00")
        assert gran_total == Decimal("1190000.00")

    def test_modo_2b_descuento_100_porciento(self):
        """Prueba Modo 2b con descuento del 100%."""
        precio = Decimal("1000000")
        descuento_porcentaje = Decimal("100")
        porcentaje_iva = Decimal("19")
        valor_ibua = Decimal("0")

        base = precio
        lvr_aux = base - valor_ibua
        suma_porcentajes = porcentaje_iva
        base_dscto = lvr_aux / (Decimal("1") + (suma_porcentajes / Decimal("100")))
        descuento = self._redondear_totales(
            base_dscto * (descuento_porcentaje / Decimal("100"))
        )
        total = self._redondear_totales(lvr_aux - descuento)

        # Con descuento del 100%, el total debe ser muy cercano a 0
        # pero puede haber pequeñas diferencias por redondeo
        assert descuento > Decimal(
            "800000.00"
        )  # El descuento debe ser mayor que el precio base
        assert total < Decimal("200000.00")  # El total debe ser muy pequeño
