#!/usr/bin/env python
"""
Script para ejecutar el test de verificación de saldos.
Ejecuta el script SQL y muestra los resultados.
"""
import os
import sys

import django

# Configurar Django
sys.path.insert(
    0,
    os.path.dirname(
        os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    ),
)
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings.local")
django.setup()

from django.db import connection


def ejecutar_test_verificacion():
    """Ejecuta el script SQL de prueba de verificación."""
    script_path = os.path.join(
        os.path.dirname(__file__), "test_verificacion_saldos.sql"
    )

    print("=" * 80)
    print("EJECUTANDO TEST DE VERIFICACIÓN DE SALDOS")
    print("=" * 80)
    print()

    # Leer el script SQL
    with open(script_path, "r", encoding="utf-8") as f:
        sql_script = f.read()

    # Ejecutar el script
    with connection.cursor() as cursor:
        try:
            # Ejecutar el script completo
            cursor.execute(sql_script)

            # Si hay resultados, mostrarlos
            if cursor.description:
                results = cursor.fetchall()
                columns = [desc[0] for desc in cursor.description]

                print("\n" + "=" * 80)
                print("RESULTADOS:")
                print("=" * 80)
                print()

                # Mostrar columnas
                print(" | ".join(str(col).ljust(20) for col in columns))
                print("-" * 80)

                # Mostrar filas
                for row in results:
                    print(" | ".join(str(val).ljust(20) for val in row))

            print("\n" + "=" * 80)
            print("SCRIPT EJECUTADO EXITOSAMENTE")
            print("=" * 80)

        except Exception as e:
            print(f"\nERROR al ejecutar el script: {e}")
            import traceback

            traceback.print_exc()
            return False

    # Consultar resultados de verificación
    print("\n" + "=" * 80)
    print("CONSULTANDO RESULTADOS DE VERIFICACIÓN")
    print("=" * 80)
    print()

    with connection.cursor() as cursor:
        # Mostrar saldos actuales
        cursor.execute(
            """
            SELECT 
                sp.anio,
                sp.mes,
                b.prefijo AS bodega_prefijo,
                b.descripcion AS bodega_desc,
                p.codigo AS producto_codigo,
                sp.saldo_total,
                sp.costo_total,
                CASE 
                    WHEN sp.saldo_total <> 0 THEN sp.costo_total / sp.saldo_total 
                    ELSE 0 
                END AS costo_unitario_calculado,
                sp.ultimo_costo
            FROM ine_saldo_producto sp
            JOIN inp_bodega b ON b.id = sp.bodega_id
            JOIN inp_producto p ON p.id = sp.producto_id
            WHERE p.codigo = 'PROD-TEST-VERIF'
              AND sp.anio = 2024
              AND sp.mes = 1
            ORDER BY b.prefijo;
        """
        )

        if cursor.description:
            results = cursor.fetchall()
            columns = [desc[0] for desc in cursor.description]

            print("SALDOS ACTUALES:")
            print("-" * 80)
            print(" | ".join(str(col).ljust(15) for col in columns))
            print("-" * 80)

            for row in results:
                print(" | ".join(str(val).ljust(15) for val in row))

        print()

        # Mostrar resultados de verificación
        cursor.execute(
            """
            SELECT 
                tsv.anio,
                tsv.mes,
                b.descripcion AS bodega,
                p.descripcion AS producto,
                tsv.saldo_sistema,
                tsv.saldo_calculado,
                tsv.saldo_ajuste,
                tsv.costo_sistema,
                tsv.costo_calculado,
                tsv.costo_ajuste,
                CASE 
                    WHEN ABS(tsv.saldo_ajuste) <= 0.000001 AND ABS(tsv.costo_ajuste) <= 0.000001 
                    THEN 'CORRECTO' 
                    ELSE 'INCONSISTENCIA' 
                END AS estado
            FROM tmp_saldo_verificacion tsv
            JOIN inp_bodega b ON b.id = tsv.bodega_id
            JOIN inp_producto p ON p.id = tsv.producto_id
            WHERE p.codigo = 'PROD-TEST-VERIF'
              AND tsv.anio = 2024
              AND tsv.mes = 1
            ORDER BY tsv.created_at DESC
            LIMIT 20;
        """
        )

        if cursor.description:
            results = cursor.fetchall()
            columns = [desc[0] for desc in cursor.description]

            print("\nRESULTADOS DE VERIFICACIÓN:")
            print("-" * 120)
            print(" | ".join(str(col).ljust(12) for col in columns))
            print("-" * 120)

            for row in results:
                print(" | ".join(str(val).ljust(12) for val in row))

    return True


if __name__ == "__main__":
    ejecutar_test_verificacion()
