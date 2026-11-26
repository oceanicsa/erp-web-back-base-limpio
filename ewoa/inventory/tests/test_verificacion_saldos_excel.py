"""
Pruebas de verificación de saldos basadas en el Excel de prueba proporcionado.

Este test valida que la lógica de cálculo de saldos funcione correctamente
con los datos del Excel que incluye:
- Bodega 1: Entradas y salidas con diferentes configuraciones de "Afecta Costo"
- Bodega 2: Entradas, salidas y traslados
"""

from datetime import date
from decimal import Decimal
from uuid import uuid4

import pytest
from django.db import connection

from ewoa.audit.models import LogEntry
from ewoa.core.models.configuracion_general import ConfiguracionGeneral
from ewoa.inventory.models.documentos import Documento, DocumentoItem, SaldoProducto
from ewoa.inventory.models.productos import Producto
from ewoa.inventory.models.tipo_documento import NaturalezaChoices, TipoDocumento
from ewoa.inventory.tests.factories import (
    BodegaFactory,
    DianIbuaImpuestoFactory,
    DianIbuaTarifaFactory,
    DianTarifaIncFactory,
    DianTarifaIvaFactory,
    ProductoFactory,
    TipoDocumentoFactory,
)


def _crear_producto(
    *,
    maneja_existencias: bool,
    costo_ultimo: Decimal,
    activo: bool = True,
) -> Producto:
    """Helper para crear producto con todas las dependencias necesarias."""
    tarifa_iva = DianTarifaIvaFactory(descripcion=f"IVA {uuid4()}")
    ibua_impuesto = DianIbuaImpuestoFactory(descripcion=f"Rango {uuid4()} gramos")
    tarifa_ibua = DianIbuaTarifaFactory(ibua_rango_gramo=ibua_impuesto)
    return ProductoFactory(
        maneja_existencias=maneja_existencias,
        costo_ultimo=costo_ultimo,
        activo=activo,
        tarifa_iva=tarifa_iva,
        tarifa_inc=DianTarifaIncFactory(descripcion=f"Tarifa INC {uuid4()}"),
        tarifa_ibua=tarifa_ibua,
    )


def _crear_documento(
    *,
    tipo_documento: TipoDocumento,
    fecha: date,
    prefijo: str,
    numero: int,
    anulado: bool = False,
) -> Documento:
    """Helper para crear documento."""
    return Documento.objects.create(
        tipo_de_documento=tipo_documento,
        fecha=fecha,
        prefijo=prefijo,
        numero_documento=numero,
        anulado=anulado,
    )


def _obtener_saldo(
    *,
    anio: int,
    mes: int,
    bodega,
    producto,
) -> SaldoProducto:
    """Helper para obtener saldo."""
    return SaldoProducto.objects.filter(
        anio=anio, mes=mes, bodega=bodega, producto=producto
    ).first()


def _configurar_flags_saldos(
    *, existencia_negativa: bool, costo_negativo: bool
) -> None:
    """Helper para configurar los flags de manejo de saldos negativos."""
    ConfiguracionGeneral.objects.update_or_create(
        configuracion="empresa_saldos_inv_maneja_existencia_negativa",
        defaults={"valor_texto": "true" if existencia_negativa else "false"},
    )
    ConfiguracionGeneral.objects.update_or_create(
        configuracion="empresa_saldos_inv_maneja_costo_negativo",
        defaults={"valor_texto": "true" if costo_negativo else "false"},
    )


pytestmark = pytest.mark.django_db


@pytest.fixture(scope="session", autouse=True)
def instalar_trigger_saldos_en_tests(django_db_setup, django_db_blocker):
    """
    Fixture que instala el trigger de saldos antes de ejecutar los tests.
    Se ejecuta una vez por sesión de pruebas.
    """
    with django_db_blocker.unblock():
        from django.core.management import call_command

        try:
            call_command("instalar_trigger_saldos", verbosity=0)
        except Exception:
            # Si falla, no es crítico - puede que ya esté instalado
            pass


class TestVerificacionSaldosExcel:
    """
    Pruebas basadas en el Excel de prueba proporcionado.

    Escenario del Excel:
    - Bodega 1: Saldo anterior 1,000 unidades, 100,000 costo, 100 costo unitario
    - Bodega 2: Saldo anterior 0 unidades, 0 costo, 0 costo unitario
    """

    def test_calculo_saldos_bodega_1(self):
        """
        Prueba el cálculo de saldos para Bodega 1 según el Excel.

        Movimientos:
        1. Entrada 1 (Afecta Costo=SI): 100 unidades, 12,000 costo, 120 costo unitario
           Resultado esperado: 1,100 unidades, 112,000 costo, 101.82 costo unitario
        2. Entrada 2 (Afecta Costo=NO): 50 unidades, 5,091 costo, 101.82 costo unitario
           Resultado esperado: 1,150 unidades, 117,091 costo, 101.82 costo unitario
        3. Salida 1: 20 unidades, 2,036 costo, 102 costo unitario
           Resultado esperado: 1,130 unidades, 115,055 costo, 101.82 costo unitario
        4. Salida 2 (Afecta Costo=SI): 10 unidades, 1,018 costo, 102 costo unitario
           Resultado esperado: 1,120 unidades, 114,036 costo, 101.82 costo unitario
        """

        _configurar_flags_saldos(existencia_negativa=True, costo_negativo=True)

        # Crear producto
        producto = _crear_producto(
            maneja_existencias=True,
            costo_ultimo=Decimal("100"),  # Costo inicial
        )

        # Crear bodega 1
        bodega1 = BodegaFactory(
            descripcion="Bodega 1",
            maneja_existencias=True,
            activo=True,
        )

        # Crear tipos de documento
        tipo_entrada_afecta_costo = TipoDocumentoFactory(
            naturaleza=NaturalezaChoices.ENTRADA,
            afecta_inventario=True,
            requiere_cantidad=True,
            toma_costo_promedio=True,  # Afecta Costo=SI
        )

        tipo_entrada_no_afecta_costo = TipoDocumentoFactory(
            naturaleza=NaturalezaChoices.ENTRADA,
            afecta_inventario=True,
            requiere_cantidad=True,
            toma_costo_promedio=False,  # Afecta Costo=NO
        )

        tipo_salida_afecta_costo = TipoDocumentoFactory(
            naturaleza=NaturalezaChoices.SALIDA,
            afecta_inventario=True,
            requiere_cantidad=True,
            toma_costo_promedio=True,  # Afecta Costo=SI
        )

        tipo_salida_normal = TipoDocumentoFactory(
            naturaleza=NaturalezaChoices.SALIDA,
            afecta_inventario=True,
            requiere_cantidad=True,
            toma_costo_promedio=False,
        )

        # Crear saldo anterior para Bodega 1
        # Saldo anterior: 1,000 unidades, 100,000 costo, 100 costo unitario
        # Necesitamos crear un saldo del período anterior (diciembre 2024)
        saldo_anterior = SaldoProducto.objects.create(
            anio=2024,
            mes=12,
            bodega=bodega1,
            producto=producto,
            saldo_total=Decimal("1000"),
            costo_total=Decimal("100000"),
            ultimo_costo=Decimal("100"),
        )

        # Actualizar costo último del producto
        producto.costo_ultimo = Decimal("100")
        producto.save()

        # Período de prueba: Enero 2025
        fecha_base = date(2025, 1, 15)

        # 1. Entrada 1 (Afecta Costo=SI): 100 unidades, 12,000 costo, 120 costo unitario
        doc1 = _crear_documento(
            tipo_documento=tipo_entrada_afecta_costo,
            fecha=fecha_base,
            prefijo="EN",
            numero=1,
        )
        item1 = DocumentoItem.objects.create(
            documento=doc1,
            numero_item=1,
            bodega=bodega1,
            producto=producto,
            cantidad=Decimal("100"),
            costo_unitario=Decimal("120"),
            costo_total=Decimal("12000"),
            precio_unitario=Decimal("0"),
            precio_total=Decimal("0"),
        )

        # Verificar saldo después de entrada 1
        saldo1 = _obtener_saldo(anio=2025, mes=1, bodega=bodega1, producto=producto)
        assert saldo1 is not None, "El saldo debe existir después de la entrada 1"
        # Resultado esperado: 1,100 unidades, 112,000 costo, 101.82 costo unitario
        assert abs(saldo1.saldo_total - Decimal("1100")) < Decimal(
            "0.01"
        ), f"Saldo total esperado: 1100, obtenido: {saldo1.saldo_total}"
        assert abs(saldo1.costo_total - Decimal("112000")) < Decimal(
            "0.01"
        ), f"Costo total esperado: 112000, obtenido: {saldo1.costo_total}"
        costo_unitario_esperado_1 = Decimal("112000") / Decimal("1100")
        assert abs(
            saldo1.costo_total / saldo1.saldo_total - costo_unitario_esperado_1
        ) < Decimal("0.01"), (
            f"Costo unitario esperado: {costo_unitario_esperado_1}, "
            f"obtenido: {saldo1.costo_total / saldo1.saldo_total}"
        )

        # 2. Entrada 2 (Afecta Costo=NO): 50 unidades, 5,091 costo, 101.82 costo unitario
        # Nota: El costo unitario del item debe ser el mismo que el costo unitario actual del saldo
        costo_unitario_actual = saldo1.costo_total / saldo1.saldo_total
        doc2 = _crear_documento(
            tipo_documento=tipo_entrada_no_afecta_costo,
            fecha=date(2025, 1, 16),
            prefijo="EN",
            numero=2,
        )
        item2 = DocumentoItem.objects.create(
            documento=doc2,
            numero_item=1,
            bodega=bodega1,
            producto=producto,
            cantidad=Decimal("50"),
            costo_unitario=costo_unitario_actual,  # Usar costo unitario actual
            costo_total=Decimal("50") * costo_unitario_actual,
            precio_unitario=Decimal("0"),
            precio_total=Decimal("0"),
        )

        # Verificar saldo después de entrada 2
        saldo2 = _obtener_saldo(anio=2025, mes=1, bodega=bodega1, producto=producto)
        assert saldo2 is not None, "El saldo debe existir después de la entrada 2"
        # Resultado esperado: 1,150 unidades, 117,091 costo, 101.82 costo unitario
        assert abs(saldo2.saldo_total - Decimal("1150")) < Decimal(
            "0.01"
        ), f"Saldo total esperado: 1150, obtenido: {saldo2.saldo_total}"
        assert abs(saldo2.costo_total - Decimal("117091")) < Decimal(
            "1"
        ), f"Costo total esperado: 117091, obtenido: {saldo2.costo_total}"
        costo_unitario_esperado_2 = Decimal("117091") / Decimal("1150")
        assert abs(
            saldo2.costo_total / saldo2.saldo_total - costo_unitario_esperado_2
        ) < Decimal("0.01"), (
            f"Costo unitario esperado: {costo_unitario_esperado_2}, "
            f"obtenido: {saldo2.costo_total / saldo2.saldo_total}"
        )

        # 3. Salida 1: 20 unidades
        costo_unitario_actual_2 = saldo2.costo_total / saldo2.saldo_total
        doc3 = _crear_documento(
            tipo_documento=tipo_salida_normal,
            fecha=date(2025, 1, 17),
            prefijo="SA",
            numero=1,
        )
        item3 = DocumentoItem.objects.create(
            documento=doc3,
            numero_item=1,
            bodega=bodega1,
            producto=producto,
            cantidad=Decimal("20"),
            costo_unitario=costo_unitario_actual_2,
            costo_total=Decimal("20") * costo_unitario_actual_2,
            precio_unitario=Decimal("0"),
            precio_total=Decimal("0"),
        )

        # Verificar saldo después de salida 1
        saldo3 = _obtener_saldo(anio=2025, mes=1, bodega=bodega1, producto=producto)
        assert saldo3 is not None, "El saldo debe existir después de la salida 1"
        # Resultado esperado: 1,130 unidades, 115,055 costo, 101.82 costo unitario
        assert abs(saldo3.saldo_total - Decimal("1130")) < Decimal(
            "0.01"
        ), f"Saldo total esperado: 1130, obtenido: {saldo3.saldo_total}"
        assert abs(saldo3.costo_total - Decimal("115055")) < Decimal(
            "1"
        ), f"Costo total esperado: 115055, obtenido: {saldo3.costo_total}"

        # 4. Salida 2 (Afecta Costo=SI): 10 unidades
        costo_unitario_actual_3 = saldo3.costo_total / saldo3.saldo_total
        doc4 = _crear_documento(
            tipo_documento=tipo_salida_afecta_costo,
            fecha=date(2025, 1, 18),
            prefijo="SA",
            numero=2,
        )
        item4 = DocumentoItem.objects.create(
            documento=doc4,
            numero_item=1,
            bodega=bodega1,
            producto=producto,
            cantidad=Decimal("10"),
            costo_unitario=costo_unitario_actual_3,
            costo_total=Decimal("10") * costo_unitario_actual_3,
            precio_unitario=Decimal("0"),
            precio_total=Decimal("0"),
        )

        # Verificar saldo final
        saldo_final = _obtener_saldo(
            anio=2025, mes=1, bodega=bodega1, producto=producto
        )
        assert saldo_final is not None, "El saldo debe existir después de la salida 2"
        # Resultado esperado: 1,120 unidades, 114,036 costo, 101.82 costo unitario
        assert abs(saldo_final.saldo_total - Decimal("1120")) < Decimal(
            "0.01"
        ), f"Saldo total esperado: 1120, obtenido: {saldo_final.saldo_total}"
        assert abs(saldo_final.costo_total - Decimal("114036")) < Decimal(
            "1"
        ), f"Costo total esperado: 114036, obtenido: {saldo_final.costo_total}"
        costo_unitario_final = Decimal("114036") / Decimal("1120")
        assert abs(
            saldo_final.costo_total / saldo_final.saldo_total - costo_unitario_final
        ) < Decimal("0.01"), (
            f"Costo unitario esperado: {costo_unitario_final}, "
            f"obtenido: {saldo_final.costo_total / saldo_final.saldo_total}"
        )

    def test_calculo_saldos_bodega_2(self):
        """
        Prueba el cálculo de saldos para Bodega 2 según el Excel.

        Movimientos:
        1. Entrada 1 (Afecta Costo=SI): 10 unidades, 1,600 costo, 160 costo unitario
           Resultado esperado: 10 unidades, 1,600 costo, 160 costo unitario
        2. Salida 1: 5 unidades, 800 costo, 160 costo unitario
           Resultado esperado: 5 unidades, 800 costo, 160 costo unitario
        3. Traslado desde bodega 1: 10 unidades, 1,018 costo, 101.8181818 costo unitario
           Resultado esperado: 15 unidades, 1,818 costo, 121.21 costo unitario
        4. Entrada 2 (Afecta Costo=SI): 20 unidades, 2,424.242424 costo, 121.21 costo unitario
           Resultado esperado: 35 unidades, 4,242.242424 costo, 121.21 costo unitario
        5. Salida 2: 15 unidades, 1,818.181818 costo, 121.21 costo unitario
           Resultado esperado: 20 unidades, 2,424.242424 costo, 121.21 costo unitario
        """

        _configurar_flags_saldos(existencia_negativa=True, costo_negativo=True)

        # Crear producto
        producto = _crear_producto(
            maneja_existencias=True,
            costo_ultimo=Decimal("160"),  # Costo inicial para bodega 2
        )

        # Crear bodegas
        bodega1 = BodegaFactory(
            descripcion="Bodega 1",
            maneja_existencias=True,
            activo=True,
        )
        bodega2 = BodegaFactory(
            descripcion="Bodega 2",
            maneja_existencias=True,
            activo=True,
        )

        # Crear tipos de documento
        tipo_entrada_afecta_costo = TipoDocumentoFactory(
            naturaleza=NaturalezaChoices.ENTRADA,
            afecta_inventario=True,
            requiere_cantidad=True,
            toma_costo_promedio=True,  # Afecta Costo=SI
        )

        tipo_salida = TipoDocumentoFactory(
            naturaleza=NaturalezaChoices.SALIDA,
            afecta_inventario=True,
            requiere_cantidad=True,
            toma_costo_promedio=False,
        )

        tipo_traslado = TipoDocumentoFactory(
            naturaleza=NaturalezaChoices.TRASLADO,
            afecta_inventario=True,
            requiere_cantidad=True,
            toma_costo_promedio=True,
        )

        # Período de prueba: Enero 2025
        fecha_base = date(2025, 1, 15)

        # 1. Entrada 1 (Afecta Costo=SI): 10 unidades, 1,600 costo, 160 costo unitario
        doc1 = _crear_documento(
            tipo_documento=tipo_entrada_afecta_costo,
            fecha=fecha_base,
            prefijo="EN",
            numero=1,
        )
        item1 = DocumentoItem.objects.create(
            documento=doc1,
            numero_item=1,
            bodega=bodega2,
            producto=producto,
            cantidad=Decimal("10"),
            costo_unitario=Decimal("160"),
            costo_total=Decimal("1600"),
            precio_unitario=Decimal("0"),
            precio_total=Decimal("0"),
        )

        # Verificar saldo después de entrada 1
        saldo1 = _obtener_saldo(anio=2025, mes=1, bodega=bodega2, producto=producto)
        assert saldo1 is not None, "El saldo debe existir después de la entrada 1"
        assert abs(saldo1.saldo_total - Decimal("10")) < Decimal(
            "0.01"
        ), f"Saldo total esperado: 10, obtenido: {saldo1.saldo_total}"
        assert abs(saldo1.costo_total - Decimal("1600")) < Decimal(
            "0.01"
        ), f"Costo total esperado: 1600, obtenido: {saldo1.costo_total}"

        # 2. Salida 1: 5 unidades
        costo_unitario_actual = saldo1.costo_total / saldo1.saldo_total
        doc2 = _crear_documento(
            tipo_documento=tipo_salida,
            fecha=date(2025, 1, 16),
            prefijo="SA",
            numero=1,
        )
        item2 = DocumentoItem.objects.create(
            documento=doc2,
            numero_item=1,
            bodega=bodega2,
            producto=producto,
            cantidad=Decimal("5"),
            costo_unitario=costo_unitario_actual,
            costo_total=Decimal("5") * costo_unitario_actual,
            precio_unitario=Decimal("0"),
            precio_total=Decimal("0"),
        )

        # Verificar saldo después de salida 1
        saldo2 = _obtener_saldo(anio=2025, mes=1, bodega=bodega2, producto=producto)
        assert saldo2 is not None, "El saldo debe existir después de la salida 1"
        assert abs(saldo2.saldo_total - Decimal("5")) < Decimal(
            "0.01"
        ), f"Saldo total esperado: 5, obtenido: {saldo2.saldo_total}"
        assert abs(saldo2.costo_total - Decimal("800")) < Decimal(
            "0.01"
        ), f"Costo total esperado: 800, obtenido: {saldo2.costo_total}"

        # 3. Traslado desde bodega 1: 10 unidades
        # Primero necesitamos tener saldo en bodega 1 para el traslado
        # Crear saldo anterior en bodega 1
        saldo_bodega1_anterior = SaldoProducto.objects.create(
            anio=2024,
            mes=12,
            bodega=bodega1,
            producto=producto,
            saldo_total=Decimal("1000"),
            costo_total=Decimal("100000"),
            ultimo_costo=Decimal("100"),
        )

        # Crear entrada en bodega 1 para tener saldo suficiente
        doc_b1 = _crear_documento(
            tipo_documento=tipo_entrada_afecta_costo,
            fecha=date(2025, 1, 10),
            prefijo="EN",
            numero=10,
        )
        item_b1 = DocumentoItem.objects.create(
            documento=doc_b1,
            numero_item=1,
            bodega=bodega1,
            producto=producto,
            cantidad=Decimal("100"),
            costo_unitario=Decimal("120"),
            costo_total=Decimal("12000"),
            precio_unitario=Decimal("0"),
            precio_total=Decimal("0"),
        )

        # Obtener saldo de bodega 1 para calcular costo unitario del traslado
        saldo_b1 = _obtener_saldo(anio=2025, mes=1, bodega=bodega1, producto=producto)
        costo_unitario_traslado = saldo_b1.costo_total / saldo_b1.saldo_total

        # Crear traslado
        doc3 = _crear_documento(
            tipo_documento=tipo_traslado,
            fecha=date(2025, 1, 17),
            prefijo="TR",
            numero=1,
        )
        item3 = DocumentoItem.objects.create(
            documento=doc3,
            numero_item=1,
            bodega=bodega1,  # Bodega origen
            bodega_destino=bodega2,  # Bodega destino
            producto=producto,
            cantidad=Decimal("10"),
            costo_unitario=costo_unitario_traslado,
            costo_total=Decimal("10") * costo_unitario_traslado,
            precio_unitario=Decimal("0"),
            precio_total=Decimal("0"),
        )

        # Verificar saldo después de traslado
        saldo3 = _obtener_saldo(anio=2025, mes=1, bodega=bodega2, producto=producto)
        assert saldo3 is not None, "El saldo debe existir después del traslado"
        assert abs(saldo3.saldo_total - Decimal("15")) < Decimal(
            "0.01"
        ), f"Saldo total esperado: 15, obtenido: {saldo3.saldo_total}"
        # El costo total debe ser aproximadamente 1,818 (5*160 + 10*costo_traslado)
        assert abs(saldo3.costo_total - Decimal("1818")) < Decimal(
            "1"
        ), f"Costo total esperado: ~1818, obtenido: {saldo3.costo_total}"

        # 4. Entrada 2 (Afecta Costo=SI): 20 unidades, 2,424.242424 costo, 121.21 costo unitario
        costo_unitario_actual_2 = saldo3.costo_total / saldo3.saldo_total
        doc4 = _crear_documento(
            tipo_documento=tipo_entrada_afecta_costo,
            fecha=date(2025, 1, 18),
            prefijo="EN",
            numero=2,
        )
        item4 = DocumentoItem.objects.create(
            documento=doc4,
            numero_item=1,
            bodega=bodega2,
            producto=producto,
            cantidad=Decimal("20"),
            costo_unitario=costo_unitario_actual_2,  # Usar costo unitario actual para promediar
            costo_total=Decimal("20") * costo_unitario_actual_2,
            precio_unitario=Decimal("0"),
            precio_total=Decimal("0"),
        )

        # Verificar saldo después de entrada 2
        saldo4 = _obtener_saldo(anio=2025, mes=1, bodega=bodega2, producto=producto)
        assert saldo4 is not None, "El saldo debe existir después de la entrada 2"
        assert abs(saldo4.saldo_total - Decimal("35")) < Decimal(
            "0.01"
        ), f"Saldo total esperado: 35, obtenido: {saldo4.saldo_total}"
        # El costo total debe ser aproximadamente 4,242.242424
        assert abs(saldo4.costo_total - Decimal("4242.242424")) < Decimal(
            "1"
        ), f"Costo total esperado: ~4242.242424, obtenido: {saldo4.costo_total}"

        # 5. Salida 2: 15 unidades
        costo_unitario_actual_3 = saldo4.costo_total / saldo4.saldo_total
        doc5 = _crear_documento(
            tipo_documento=tipo_salida,
            fecha=date(2025, 1, 19),
            prefijo="SA",
            numero=2,
        )
        item5 = DocumentoItem.objects.create(
            documento=doc5,
            numero_item=1,
            bodega=bodega2,
            producto=producto,
            cantidad=Decimal("15"),
            costo_unitario=costo_unitario_actual_3,
            costo_total=Decimal("15") * costo_unitario_actual_3,
            precio_unitario=Decimal("0"),
            precio_total=Decimal("0"),
        )

        # Verificar saldo final
        saldo_final = _obtener_saldo(
            anio=2025, mes=1, bodega=bodega2, producto=producto
        )
        assert saldo_final is not None, "El saldo debe existir después de la salida 2"
        assert abs(saldo_final.saldo_total - Decimal("20")) < Decimal(
            "0.01"
        ), f"Saldo total esperado: 20, obtenido: {saldo_final.saldo_total}"
        # El costo total debe ser aproximadamente 2,424.242424
        assert abs(saldo_final.costo_total - Decimal("2424.242424")) < Decimal(
            "1"
        ), f"Costo total esperado: ~2424.242424, obtenido: {saldo_final.costo_total}"
