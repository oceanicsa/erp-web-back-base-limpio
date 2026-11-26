"""
Test para validar el caso de copia de saldos cuando el saldo es cero.

Caso de prueba:
- Crear bodega X y producto Y
- Crear período 2025-10
- Registrar entrada en octubre: 10 unidades
- Crear período 2025-11 (debe copiar saldo del 10 al 11)
- Registrar salida en noviembre: 10 unidades
- Crear período 2025-12 (NO debe copiar saldo del 11 al 12 porque el saldo es cero)
- Registrar entrada en diciembre: 20 unidades
- Verificar que el saldo final sea 20
"""

from datetime import date
from decimal import Decimal
from uuid import uuid4

import pytest
from django.contrib.auth import get_user_model
from django.db import connection

from ewoa.common.models.periodo import EstadoPeriodoChoices
from ewoa.common.services.periodo_services import PeriodoService
from ewoa.common.tests.factories import PeriodoFactory
from ewoa.core.models.configuracion_general import ConfiguracionGeneral
from ewoa.inventory.models.documentos import Documento, DocumentoItem, SaldoProducto
from ewoa.inventory.models.tipo_documento import NaturalezaChoices
from ewoa.inventory.tests.factories import (
    BodegaFactory,
    DianIbuaImpuestoFactory,
    DianIbuaTarifaFactory,
    DianTarifaIncFactory,
    DianTarifaIvaFactory,
    ProductoFactory,
    TipoDocumentoFactory,
)

User = get_user_model()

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


def _configurar_flags_saldos(
    *, existencia_negativa: bool, costo_negativo: bool
) -> None:
    """Configurar flags de saldos en configuración."""
    ConfiguracionGeneral.objects.update_or_create(
        configuracion="empresa_saldos_inv_maneja_existencia_negativa",
        defaults={"valor_texto": "true" if existencia_negativa else "false"},
    )
    ConfiguracionGeneral.objects.update_or_create(
        configuracion="empresa_saldos_inv_maneja_costo_negativo",
        defaults={"valor_texto": "true" if costo_negativo else "false"},
    )


def _crear_producto(*, maneja_existencias: bool, costo_ultimo: Decimal):
    """Helper para crear producto."""
    tarifa_iva = DianTarifaIvaFactory(descripcion=f"IVA {uuid4()}")
    ibua_impuesto = DianIbuaImpuestoFactory(descripcion=f"Rango {uuid4()} gramos")
    tarifa_ibua = DianIbuaTarifaFactory(ibua_rango_gramo=ibua_impuesto)
    return ProductoFactory(
        maneja_existencias=maneja_existencias,
        costo_ultimo=costo_ultimo,
        tarifa_iva=tarifa_iva,
        tarifa_inc=DianTarifaIncFactory(descripcion=f"Tarifa INC {uuid4()}"),
        tarifa_ibua=tarifa_ibua,
    )


def _crear_documento(
    *,
    tipo_documento,
    fecha: date,
    prefijo: str,
    numero: int,
) -> Documento:
    """Helper para crear documento."""
    return Documento.objects.create(
        tipo_de_documento=tipo_documento,
        prefijo=prefijo,
        numero_documento=numero,
        fecha=fecha,
        documento_externo=f"EXT-{numero}",
    )


def _verificar_trigger_activo() -> bool:
    """Verificar si el trigger está activo."""
    with connection.cursor() as cursor:
        cursor.execute(
            """
            SELECT EXISTS (
                SELECT 1
                FROM pg_trigger t
                JOIN pg_class c ON t.tgrelid = c.oid
                JOIN pg_namespace n ON c.relnamespace = n.oid
                WHERE n.nspname = 'public'
                  AND c.relname = 'inm_documento_item'
                  AND t.tgname = 'trg_inm_documento_item_saldos'
                  AND t.tgenabled = 'O'
            );
        """
        )
        resultado = cursor.fetchone()
        return resultado[0] if resultado else False


def _obtener_saldo(anio: int, mes: int, bodega, producto) -> SaldoProducto | None:
    """Obtener saldo desde la base de datos."""
    return SaldoProducto.objects.filter(
        anio=anio, mes=mes, bodega=bodega, producto=producto
    ).first()


def _crear_usuario_con_permisos():
    """Crear usuario con permisos para abrir períodos."""
    user = User.objects.create_user(
        username=f"testuser_{uuid4()}",
        email=f"test_{uuid4()}@test.com",
        password="testpass",
    )
    user.is_superuser = True
    user.save()
    return user


class TestSaldoCopiaPeriodoCero:
    """Test para validar copia de saldos cuando el saldo es cero."""

    def test_saldo_cero_no_se_copia_al_siguiente_periodo(self):
        """
        Validar que cuando un saldo es cero, NO se copia al siguiente período.

        Flujo:
        1. Crear bodega X y producto Y
        2. Crear período 2025-10
        3. Registrar entrada en octubre: 10 unidades
        4. Crear período 2025-11 (debe copiar saldo del 10 al 11)
        5. Registrar salida en noviembre: 10 unidades
        6. Crear período 2025-12 (NO debe copiar saldo del 11 al 12 porque es cero)
        7. Registrar entrada en diciembre: 20 unidades
        8. Verificar que el saldo final sea 20
        """
        # Configurar flags de saldos
        _configurar_flags_saldos(existencia_negativa=True, costo_negativo=True)

        # 1. Crear bodega X y producto Y
        bodega_x = BodegaFactory(
            descripcion=f"Bodega X {uuid4()}",
            maneja_existencias=True,
            activo=True,
        )
        producto_y = _crear_producto(
            maneja_existencias=True,
            costo_ultimo=Decimal("100"),  # Costo unitario
        )

        # Crear tipos de documento
        tipo_entrada = TipoDocumentoFactory(
            naturaleza=NaturalezaChoices.ENTRADA,
            afecta_inventario=True,
            requiere_cantidad=True,
            toma_costo_promedio=True,
        )
        tipo_salida = TipoDocumentoFactory(
            naturaleza=NaturalezaChoices.SALIDA,
            afecta_inventario=True,
            requiere_cantidad=True,
            toma_costo_promedio=True,
        )

        # Crear usuario con permisos
        user = _crear_usuario_con_permisos()

        # 2. Crear período 2025-10
        periodo_10 = PeriodoService.abrir_periodo(user, {"anio": 2025, "mes": 10})
        assert periodo_10["data"]["anio"] == 2025
        assert periodo_10["data"]["mes"] == 10

        # 3. Registrar entrada en octubre: 10 unidades
        documento_entrada_oct = _crear_documento(
            tipo_documento=tipo_entrada,
            fecha=date(2025, 10, 15),
            prefijo="EN",
            numero=1,
        )
        item_entrada_oct = DocumentoItem.objects.create(
            documento=documento_entrada_oct,
            numero_item=1,
            bodega=bodega_x,
            producto=producto_y,
            cantidad=Decimal("10"),
            costo_unitario=Decimal("100"),
            costo_total=Decimal("1000"),
            precio_unitario=Decimal("0"),
            precio_total=Decimal("0"),
        )

        # Verificar saldo en octubre
        # El trigger DEBE crear el saldo automáticamente
        saldo_oct = _obtener_saldo(2025, 10, bodega_x, producto_y)
        assert (
            saldo_oct is not None
        ), "El trigger debe crear el saldo en octubre automáticamente"
        assert saldo_oct.saldo_total == Decimal("10"), "Saldo en octubre debe ser 10"
        assert saldo_oct.costo_total == Decimal(
            "1000"
        ), "Costo en octubre debe ser 1000"

        # 4. Crear período 2025-11 (debe copiar saldo del 10 al 11)
        periodo_11 = PeriodoService.abrir_periodo(user, {})
        assert periodo_11["data"]["anio"] == 2025
        assert periodo_11["data"]["mes"] == 11

        # Verificar que se copió el saldo del 10 al 11
        # La funcionalidad de copiar saldos DEBE estar implementada
        saldo_nov_inicial = _obtener_saldo(2025, 11, bodega_x, producto_y)
        assert (
            saldo_nov_inicial is not None
        ), "El saldo debe copiarse automáticamente al abrir el período 2025-11"
        assert saldo_nov_inicial.saldo_total == Decimal(
            "10"
        ), "Saldo inicial en noviembre debe ser 10 (copiado de octubre)"
        assert saldo_nov_inicial.costo_total == Decimal(
            "1000"
        ), "Costo inicial en noviembre debe ser 1000 (copiado de octubre)"

        # 5. Registrar salida en noviembre: 10 unidades
        documento_salida_nov = _crear_documento(
            tipo_documento=tipo_salida,
            fecha=date(2025, 11, 15),
            prefijo="SA",
            numero=1,
        )
        item_salida_nov = DocumentoItem.objects.create(
            documento=documento_salida_nov,
            numero_item=1,
            bodega=bodega_x,
            producto=producto_y,
            cantidad=Decimal("10"),
            costo_unitario=Decimal("100"),  # Usará costo promedio
            costo_total=Decimal("1000"),
            precio_unitario=Decimal("0"),
            precio_total=Decimal("0"),
        )

        # Verificar saldo en noviembre después de la salida
        # El trigger DEBE actualizar el saldo automáticamente
        saldo_nov_final = _obtener_saldo(2025, 11, bodega_x, producto_y)
        assert (
            saldo_nov_final is not None
        ), "El trigger debe mantener el saldo en noviembre"
        saldo_nov_final.refresh_from_db()

        assert saldo_nov_final.saldo_total == Decimal(
            "0"
        ), f"Saldo en noviembre debe ser 0 después de la salida, pero es {saldo_nov_final.saldo_total}"
        assert saldo_nov_final.costo_total == Decimal(
            "0"
        ), f"Costo en noviembre debe ser 0 después de la salida, pero es {saldo_nov_final.costo_total}"

        # 6. Crear período 2025-12 (NO debe copiar saldo del 11 al 12 porque es cero)
        periodo_12 = PeriodoService.abrir_periodo(user, {})
        assert periodo_12["data"]["anio"] == 2025
        assert periodo_12["data"]["mes"] == 12

        # Verificar que NO se copió el saldo cero del 11 al 12
        saldo_dic_inicial = _obtener_saldo(2025, 12, bodega_x, producto_y)
        # El saldo NO debe existir porque el saldo anterior era cero
        assert (
            saldo_dic_inicial is None
        ), "NO debe existir saldo inicial en diciembre porque el saldo anterior era cero"

        # 7. Registrar entrada en diciembre: 20 unidades
        documento_entrada_dic = _crear_documento(
            tipo_documento=tipo_entrada,
            fecha=date(2025, 12, 15),
            prefijo="EN",
            numero=2,
        )
        item_entrada_dic = DocumentoItem.objects.create(
            documento=documento_entrada_dic,
            numero_item=1,
            bodega=bodega_x,
            producto=producto_y,
            cantidad=Decimal("20"),
            costo_unitario=Decimal("100"),
            costo_total=Decimal("2000"),
            precio_unitario=Decimal("0"),
            precio_total=Decimal("0"),
        )

        # 8. Verificar que el saldo final sea 20
        # El trigger DEBE crear el saldo automáticamente
        saldo_dic_final = _obtener_saldo(2025, 12, bodega_x, producto_y)
        assert (
            saldo_dic_final is not None
        ), "El trigger debe crear el saldo en diciembre después de la entrada"
        saldo_dic_final.refresh_from_db()

        assert saldo_dic_final.saldo_total == Decimal(
            "20"
        ), f"Saldo final en diciembre debe ser 20 (no 20+0), pero es {saldo_dic_final.saldo_total}"
        assert saldo_dic_final.costo_total == Decimal(
            "2000"
        ), f"Costo final en diciembre debe ser 2000, pero es {saldo_dic_final.costo_total}"
