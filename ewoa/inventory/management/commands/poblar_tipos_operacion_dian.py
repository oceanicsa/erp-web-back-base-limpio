"""
Django management command para poblar la tabla DianTiposOperaciones con datos maestros.

Uso:
    python manage.py poblar_tipos_operacion_dian
"""

import os

from django.core.management.base import BaseCommand
from django.db import connection

from ewoa.inventory.models.tasa_impuestos import DianTiposOperaciones


class Command(BaseCommand):
    """Management command para poblar DianTiposOperaciones con datos maestros."""

    help = "Pobla la tabla DianTiposOperaciones con datos maestros de tipos de operación DIAN"

    def handle(self, *args, **options):
        """Ejecutar el comando."""
        # Verificar si ya existen los datos (solo carga la primera vez)
        count = DianTiposOperaciones.objects.count()
        if count >= 12:
            self.stdout.write(
                self.style.SUCCESS(
                    f"✅ Los datos de Tipos de Operación DIAN ya están cargados ({count} registros). Saltando..."
                )
            )
            return

        sql_file_path = os.path.join(
            os.path.dirname(__file__),
            "..",
            "..",
            "sql",
            "poblar_dian_tipos_operacion.sql",
        )

        # Verificar que el archivo existe
        if not os.path.exists(sql_file_path):
            self.stdout.write(
                self.style.ERROR(f"❌ No se encontró el archivo SQL: {sql_file_path}")
            )
            return

        self.stdout.write("🚀 Cargando datos maestros de Tipos de Operación DIAN...")

        # Leer el archivo SQL
        with open(sql_file_path, encoding="utf-8") as f:
            sql_script = f.read()

        # Ejecutar el script SQL
        try:
            with connection.cursor() as cursor:
                cursor.execute(sql_script)

            # Verificar cuántos registros se insertaron
            count_after = DianTiposOperaciones.objects.count()
            self.stdout.write(
                self.style.SUCCESS(
                    f"✅ Datos de Tipos de Operación DIAN cargados exitosamente ({count_after} registros)"
                )
            )

        except Exception as e:
            self.stdout.write(
                self.style.ERROR(
                    f"❌ Error al cargar datos de Tipos de Operación DIAN: {e}"
                )
            )
            raise
