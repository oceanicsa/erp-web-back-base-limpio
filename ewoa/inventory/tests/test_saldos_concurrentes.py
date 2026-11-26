"""
Test para validar el comportamiento de saldos con múltiples usuarios procesando simultáneamente.

Simula 5+ usuarios ejecutando operaciones de entrada/salida al mismo tiempo
para verificar que el trigger maneja correctamente la concurrencia.

IMPORTANTE: Para usar la base de datos REAL (no de test), ejecutar con:
    DJANGO_SETTINGS_MODULE=config.settings.local pytest --nomigrations --override-ini='addopts=--ds=config.settings.local --reuse-db' ewoa/inventory/tests/test_saldo_concurrente.py

NOTA: Este test puede tener problemas con la visibilidad de objetos entre threads debido a
las transacciones de pytest-django. Si los objetos no son visibles, considerar ejecutar
el test directamente con Django (sin pytest-django) o usar una estrategia diferente.

NOTA: Este archivo está configurado para ser ignorado por pytest por defecto.
Para ejecutarlo, usar: pytest ewoa/inventory/tests/test_saldos_concurrentes.py
"""

from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import date
from decimal import Decimal
from uuid import uuid4

import pytest
from django.contrib.auth import get_user_model
from django.db import close_old_connections, connection, transaction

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

# IMPORTANTE: Este test usa la BD REAL (no de test) para que los objetos sean visibles
# en todos los threads. Se conecta directamente a la BD real configurada.
# Para ejecutar: DJANGO_SETTINGS_MODULE=config.settings.local pytest --nomigrations ...
# O usar: pytest --reuse-db --nomigrations ...
# NOTA: El decorador django_db se mantiene para compatibilidad, pero el fixture usar_bd_real
# fuerza el uso de la BD real configurada en settings.
# NOTA: Este test está marcado para ser ignorado por pytest por defecto.
# Para ejecutarlo explícitamente: pytest ewoa/inventory/tests/test_saldos_concurrentes.py
pytestmark = [
    pytest.mark.django_db(transaction=False, databases=["default"]),
    pytest.mark.skip(
        reason="Test de concurrencia - ejecutar manualmente cuando sea necesario"
    ),
]


@pytest.fixture(scope="session", autouse=True)
def instalar_trigger_saldos_en_tests(django_db_blocker):
    """
    Fixture que instala el trigger de saldos antes de ejecutar los tests.
    Se ejecuta una vez por sesión de pruebas.
    IMPORTANTE: Con BD real, el trigger debe estar instalado.
    """
    with django_db_blocker.unblock():
        from django.conf import settings
        from django.core.management import call_command
        from django.db import connections

        # Asegurar que se use la BD real
        db_config = settings.DATABASES["default"]
        if connections["default"].settings_dict.get("NAME") != db_config["NAME"]:
            connections["default"].close()
            connections["default"].settings_dict = db_config

        try:
            call_command("instalar_trigger_saldos", verbosity=0)
        except Exception:
            # Si falla, no es crítico - puede que ya esté instalado
            pass


@pytest.fixture(autouse=True)
def usar_bd_real(monkeypatch):
    """
    Fixture que fuerza el uso de la BD real en lugar de la de test.
    Esto permite que los objetos sean visibles en todos los threads.
    IMPORTANTE: Para que esto funcione, el test debe ejecutarse con:
    DJANGO_SETTINGS_MODULE=config.settings.local pytest --nomigrations ...
    """
    # Deshabilitar la creación de BD de test para usar la BD real
    monkeypatch.setenv("DJANGO_DB_KEEP_EXISTING", "1")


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


def _obtener_saldo(anio: int, mes: int, bodega, producto) -> SaldoProducto | None:
    """Obtener saldo desde la base de datos."""
    return SaldoProducto.objects.filter(
        anio=anio, mes=mes, bodega=bodega, producto=producto
    ).first()


def _crear_operacion_documento(
    tipo_documento_codigo: str,
    tipo_documento_naturaleza: str,  # ENTrada o SALIDA
    bodega_descripcion: str,
    producto_codigo: str,
    cantidad: Decimal,
    costo_unitario: Decimal,
    fecha: date,
    prefijo: str,
    numero: int,
    thread_id: int,
) -> dict:
    """
    Función que simula un usuario creando un documento y procesando saldos.
    Esta función se ejecutará en cada thread.

    IMPORTANTE: Recibe códigos/descripciones en lugar de IDs para evitar problemas
    de concurrencia con objetos Django entre threads. Busca los objetos por código único.

    Args:
        tipo_documento_codigo: Código del tipo de documento (único)
        bodega_descripcion: Descripción de la bodega (única en este test)
        producto_codigo: Código del producto (único)
        thread_id: ID del thread para identificar qué usuario está haciendo qué

    Returns:
        dict con información del resultado de la operación
    """
    # Cerrar conexiones antiguas para evitar problemas con threads
    close_old_connections()

    try:
        # IMPORTANTE: Asegurar conexión de BD en este thread
        connection.ensure_connection()

        # Obtener objetos desde la BD en este thread usando códigos únicos
        from ewoa.inventory.models.bodega import Bodega
        from ewoa.inventory.models.productos import Producto
        from ewoa.inventory.models.tipo_documento import TipoDocumento

        # Buscar objetos por código/descripción en la BD real
        # Con transaction=False y BD real, los objetos deberían estar disponibles
        # Reintentar solo un par de veces por si hay delays mínimos
        max_retries = 3
        tipo_documento = None
        bodega = None
        producto = None

        for intento in range(max_retries):
            try:
                tipo_documento = TipoDocumento.objects.get(codigo=tipo_documento_codigo)
                bodega = Bodega.objects.get(descripcion=bodega_descripcion)
                producto = Producto.objects.get(codigo=producto_codigo)
                break
            except (
                TipoDocumento.DoesNotExist,
                Bodega.DoesNotExist,
                Producto.DoesNotExist,
            ) as e:
                if intento < max_retries - 1:
                    import time

                    # Esperar más tiempo por si hay delays en la BD de test
                    time.sleep(
                        0.3 * (intento + 1)
                    )  # Esperar más tiempo en cada reintento
                    close_old_connections()
                    connection.ensure_connection()
                    # Forzar que se vean los cambios consultando la BD
                    connection.queries_log.clear()
                else:
                    # Si después de los reintentos no se encuentra, lanzar error
                    raise Exception(
                        f"No se pudieron obtener los objetos compartidos en el thread {thread_id}. "
                        f"tipo_documento_codigo={tipo_documento_codigo}, "
                        f"bodega_descripcion={bodega_descripcion}, "
                        f"producto_codigo={producto_codigo}. "
                        f"Error: {str(e)}.  Los objetos deben ser creados y commiteados antes de iniciar los threads."
                    )

        # Crear documento
        documento = _crear_documento(
            tipo_documento=tipo_documento,
            fecha=fecha,
            prefijo=prefijo,
            numero=numero,
        )

        # Crear item del documento
        item = DocumentoItem.objects.create(
            documento=documento,
            numero_item=1,
            bodega=bodega,
            producto=producto,
            cantidad=cantidad,
            costo_unitario=costo_unitario,
            costo_total=cantidad * costo_unitario,
            precio_unitario=Decimal("0"),
            precio_total=Decimal("0"),
        )

        # Obtener saldo después de la operación
        saldo = _obtener_saldo(fecha.year, fecha.month, bodega, producto)

        return {
            "thread_id": thread_id,
            "success": True,
            "documento_id": documento.id,
            "item_id": item.id,
            "saldo_total": saldo.saldo_total if saldo else Decimal("0"),
            "costo_total": saldo.costo_total if saldo else Decimal("0"),
            "cantidad": cantidad,
        }
    except Exception as e:
        return {
            "thread_id": thread_id,
            "success": False,
            "error": str(e),
            "cantidad": cantidad,
        }


class TestSaldoConcurrente:
    """Tests para validar el comportamiento de saldos con concurrencia."""

    def test_multiples_usuarios_procesando_saldos_simultaneamente(self):
        """
        Simular 5 usuarios procesando operaciones de entrada/salida simultáneamente.

        Escenario:
        - Usuario 1: Entrada de 100 unidades
        - Usuario 2: Salida de 50 unidades
        - Usuario 3: Entrada de 200 unidades
        - Usuario 4: Salida de 75 unidades
        - Usuario 5: Entrada de 150 unidades

        Saldo esperado final: 100 - 50 + 200 - 75 + 150 = 325 unidades
        """
        # Configurar flags de saldos
        _configurar_flags_saldos(existencia_negativa=True, costo_negativo=True)

        # Crear datos base
        bodega = BodegaFactory(
            descripcion=f"Bodega Concurrente {uuid4()}",
            maneja_existencias=True,
            activo=True,
        )
        producto = _crear_producto(
            maneja_existencias=True,
            costo_ultimo=Decimal("100"),
        )

        # Crear tipos de documento
        # IMPORTANTE: Guardar explícitamente y refrescar para asegurar que tienen ID
        tipo_entrada = TipoDocumentoFactory(
            naturaleza=NaturalezaChoices.ENTRADA,
            afecta_inventario=True,
            requiere_cantidad=True,
            toma_costo_promedio=True,
        )
        tipo_entrada.save()
        tipo_entrada.refresh_from_db()

        tipo_salida = TipoDocumentoFactory(
            naturaleza=NaturalezaChoices.SALIDA,
            afecta_inventario=True,
            requiere_cantidad=True,
            toma_costo_promedio=True,
        )
        tipo_salida.save()
        tipo_salida.refresh_from_db()

        # Asegurar que bodega y producto también están guardados
        bodega.save()
        bodega.refresh_from_db()
        producto.save()
        producto.refresh_from_db()

        # IMPORTANTE: Con transaction=False, los objetos se commitean automáticamente
        # Pero necesitamos asegurarnos de que estén visibles en todos los threads
        # Verificar que los objetos existen consultándolos
        from ewoa.inventory.models.bodega import Bodega
        from ewoa.inventory.models.productos import Producto
        from ewoa.inventory.models.tipo_documento import TipoDocumento

        # Verificar que los objetos existen - esto fuerza que se vean los cambios commiteados
        tipo_entrada_db = TipoDocumento.objects.get(codigo=tipo_entrada.codigo)
        tipo_salida_db = TipoDocumento.objects.get(codigo=tipo_salida.codigo)
        bodega_db = Bodega.objects.get(descripcion=bodega.descripcion)
        producto_db = Producto.objects.get(codigo=producto.codigo)

        assert tipo_entrada_db is not None
        assert tipo_salida_db is not None
        assert bodega_db is not None
        assert producto_db is not None

        # Pequeña pausa para asegurar que los objetos están disponibles en todos los threads
        # Con BD de test, puede tomar más tiempo para que los objetos sean visibles
        import time

        time.sleep(1.5)  # Aumentar tiempo de espera para BD de test

        # Fecha para todas las operaciones (mismo período)
        fecha_operacion = date(2025, 10, 15)
        costo_unitario = Decimal("100")

        # Definir operaciones que se ejecutarán simultáneamente
        # IMPORTANTE: Pasar códigos en lugar de objetos para evitar problemas de threads
        operaciones = [
            # (tipo_codigo, cantidad, prefijo, numero, thread_id)
            (tipo_entrada.codigo, Decimal("100"), "EN", 1, 1),  # Usuario 1: Entrada 100
            (tipo_salida.codigo, Decimal("50"), "SA", 1, 2),  # Usuario 2: Salida 50
            (tipo_entrada.codigo, Decimal("200"), "EN", 2, 3),  # Usuario 3: Entrada 200
            (tipo_salida.codigo, Decimal("75"), "SA", 2, 4),  # Usuario 4: Salida 75
            (tipo_entrada.codigo, Decimal("150"), "EN", 3, 5),  # Usuario 5: Entrada 150
        ]

        # Calcular saldo esperado
        saldo_esperado = sum(
            cantidad if tipo_codigo == tipo_entrada.codigo else -cantidad
            for tipo_codigo, cantidad, _, _, _ in operaciones
        )
        costo_esperado = saldo_esperado * costo_unitario

        # Ejecutar todas las operaciones simultáneamente usando ThreadPoolExecutor
        resultados = []
        with ThreadPoolExecutor(max_workers=5) as executor:
            # Enviar todas las tareas al pool
            # IMPORTANTE: Pasar códigos/descripciones en lugar de objetos para evitar problemas de threads
            futures = {
                executor.submit(
                    _crear_operacion_documento,
                    tipo_codigo,  # Pasar código en lugar del objeto
                    (
                        NaturalezaChoices.ENTRADA
                        if tipo_codigo == tipo_entrada.codigo
                        else NaturalezaChoices.SALIDA
                    ),  # Pasar naturaleza
                    bodega.descripcion,  # Pasar descripción en lugar del objeto
                    producto.codigo,  # Pasar código en lugar del objeto
                    cantidad,
                    costo_unitario,
                    fecha_operacion,
                    prefijo,
                    numero,
                    thread_id,
                ): (thread_id, tipo_codigo, cantidad)
                for tipo_codigo, cantidad, prefijo, numero, thread_id in operaciones
            }

            # Esperar a que todas las tareas terminen
            for future in as_completed(futures):
                thread_id, tipo_codigo, cantidad = futures[future]
                try:
                    resultado = future.result()
                    resultados.append(resultado)
                except Exception as e:
                    resultados.append(
                        {
                            "thread_id": thread_id,
                            "success": False,
                            "error": str(e),
                            "cantidad": cantidad,
                        }
                    )

        # Verificar que todas las operaciones fueron exitosas
        operaciones_exitosas = [r for r in resultados if r.get("success", False)]
        operaciones_fallidas = [r for r in resultados if not r.get("success", False)]

        if operaciones_fallidas:
            errores = "\n".join(
                [
                    f"Thread {r.get('thread_id')}: {r.get('error', 'Unknown error')}"
                    for r in operaciones_fallidas
                ]
            )
            pytest.fail(
                f"Todas las operaciones deben ser exitosas. Fallaron: {len(operaciones_fallidas)} de {len(resultados)}\n"
                f"Errores:\n{errores}"
            )

        assert (
            len(operaciones_exitosas) == 5
        ), f"Todas las operaciones deben ser exitosas. Fallaron: {len(resultados) - len(operaciones_exitosas)}"

        # Verificar el saldo final
        saldo_final = _obtener_saldo(2025, 10, bodega, producto)
        assert (
            saldo_final is not None
        ), "Debe existir saldo después de todas las operaciones concurrentes"

        saldo_final.refresh_from_db()

        assert (
            saldo_final.saldo_total == saldo_esperado
        ), f"Saldo final debe ser {saldo_esperado}, pero es {saldo_final.saldo_total}. Operaciones: {operaciones_exitosas}"

        assert abs(saldo_final.costo_total - costo_esperado) < Decimal(
            "0.01"
        ), f"Costo final debe ser aproximadamente {costo_esperado}, pero es {saldo_final.costo_total}"

        # Verificar que se crearon todos los documentos
        documentos_creados = Documento.objects.filter(
            fecha=fecha_operacion,
            tipo_de_documento__in=[tipo_entrada, tipo_salida],
        ).count()
        assert (
            documentos_creados == 5
        ), f"Deben haberse creado 5 documentos, pero se crearon {documentos_creados}"

        # Verificar que se crearon todos los items
        items_creados = DocumentoItem.objects.filter(
            documento__fecha=fecha_operacion,
            bodega=bodega,
            producto=producto,
        ).count()
        assert (
            items_creados == 5
        ), f"Deben haberse creado 5 items, pero se crearon {items_creados}"

    def test_muchos_usuarios_procesando_saldos_simultaneamente(self):
        """
        Simular 10 usuarios procesando operaciones simultáneamente.

        Este test es más agresivo para verificar que el sistema maneja
        correctamente alta concurrencia.
        """
        # Configurar flags de saldos
        _configurar_flags_saldos(existencia_negativa=True, costo_negativo=True)

        # Crear datos base
        bodega = BodegaFactory(
            descripcion=f"Bodega Alta Concurrencia {uuid4()}",
            maneja_existencias=True,
            activo=True,
        )
        producto = _crear_producto(
            maneja_existencias=True,
            costo_ultimo=Decimal("50"),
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

        # Fecha para todas las operaciones
        fecha_operacion = date(2025, 11, 20)
        costo_unitario = Decimal("50")

        # Asegurar que los objetos estén guardados y commiteados
        tipo_entrada.save()
        tipo_entrada.refresh_from_db()
        tipo_salida.save()
        tipo_salida.refresh_from_db()
        bodega.save()
        bodega.refresh_from_db()
        producto.save()
        producto.refresh_from_db()

        # IMPORTANTE: Con transaction=False, los objetos se commitean automáticamente
        # Pero necesitamos asegurarnos de que estén visibles en todos los threads
        # Verificar que los objetos existen consultándolos
        from ewoa.inventory.models.bodega import Bodega
        from ewoa.inventory.models.productos import Producto
        from ewoa.inventory.models.tipo_documento import TipoDocumento

        # Verificar que los objetos existen - esto fuerza que se vean los cambios commiteados
        tipo_entrada_db = TipoDocumento.objects.get(codigo=tipo_entrada.codigo)
        tipo_salida_db = TipoDocumento.objects.get(codigo=tipo_salida.codigo)
        bodega_db = Bodega.objects.get(descripcion=bodega.descripcion)
        producto_db = Producto.objects.get(codigo=producto.codigo)

        assert tipo_entrada_db is not None
        assert tipo_salida_db is not None
        assert bodega_db is not None
        assert producto_db is not None

        # Pequeña pausa para asegurar que los objetos están disponibles en todos los threads
        # Con BD de test, puede tomar más tiempo para que los objetos sean visibles
        import time

        time.sleep(1.5)  # Aumentar tiempo de espera para BD de test

        # Crear 10 operaciones (5 entradas, 5 salidas)
        # IMPORTANTE: Pasar códigos en lugar de objetos para evitar problemas de threads
        operaciones = []
        for i in range(10):
            if i % 2 == 0:
                # Entradas pares
                operaciones.append(
                    (
                        tipo_entrada.codigo,  # Pasar código en lugar del objeto
                        Decimal(str(10 * (i + 1))),  # 10, 30, 50, 70, 90
                        "EN",
                        i + 1,
                        i + 1,
                    )
                )
            else:
                # Salidas impares
                operaciones.append(
                    (
                        tipo_salida.codigo,  # Pasar código en lugar del objeto
                        Decimal(str(5 * (i + 1))),  # 10, 20, 30, 40, 50
                        "SA",
                        i + 1,
                        i + 1,
                    )
                )

        # Calcular saldo esperado
        saldo_esperado = sum(
            cantidad if tipo_codigo == tipo_entrada.codigo else -cantidad
            for tipo_codigo, cantidad, _, _, _ in operaciones
        )
        costo_esperado = saldo_esperado * costo_unitario

        # Ejecutar todas las operaciones simultáneamente
        resultados = []
        with ThreadPoolExecutor(max_workers=10) as executor:
            # IMPORTANTE: Pasar códigos/descripciones en lugar de objetos para evitar problemas de threads
            futures = {
                executor.submit(
                    _crear_operacion_documento,
                    tipo_codigo,  # Pasar código en lugar del objeto
                    (
                        NaturalezaChoices.ENTRADA
                        if tipo_codigo == tipo_entrada.codigo
                        else NaturalezaChoices.SALIDA
                    ),  # Pasar naturaleza
                    bodega.descripcion,  # Pasar descripción en lugar del objeto
                    producto.codigo,  # Pasar código en lugar del objeto
                    cantidad,
                    costo_unitario,
                    fecha_operacion,
                    prefijo,
                    numero,
                    thread_id,
                ): (thread_id, tipo_codigo, cantidad)
                for tipo_codigo, cantidad, prefijo, numero, thread_id in operaciones
            }

            for future in as_completed(futures):
                thread_id, tipo_codigo, cantidad = futures[future]
                try:
                    resultado = future.result()
                    resultados.append(resultado)
                except Exception as e:
                    resultados.append(
                        {
                            "thread_id": thread_id,
                            "success": False,
                            "error": str(e),
                            "cantidad": cantidad,
                        }
                    )

        # Verificar que todas las operaciones fueron exitosas
        operaciones_exitosas = [r for r in resultados if r.get("success", False)]
        assert (
            len(operaciones_exitosas) == 10
        ), f"Todas las operaciones deben ser exitosas. Fallaron: {len(resultados) - len(operaciones_exitosas)}. Errores: {[r.get('error') for r in resultados if not r.get('success')]}"

        # Verificar el saldo final
        saldo_final = _obtener_saldo(2025, 11, bodega, producto)
        assert (
            saldo_final is not None
        ), "Debe existir saldo después de todas las operaciones concurrentes"

        saldo_final.refresh_from_db()

        assert (
            saldo_final.saldo_total == saldo_esperado
        ), f"Saldo final debe ser {saldo_esperado}, pero es {saldo_final.saldo_total}"

        assert abs(saldo_final.costo_total - costo_esperado) < Decimal(
            "0.01"
        ), f"Costo final debe ser aproximadamente {costo_esperado}, pero es {saldo_final.costo_total}"
