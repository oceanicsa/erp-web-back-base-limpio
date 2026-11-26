"""
Django management command para poblar la tabla DianIcuiTarifa con datos maestros.

Uso:
    python manage.py poblar_icui_tarifa
"""

import os

from django.core.management.base import BaseCommand
from django.db import connection

from ewoa.inventory.models.tasa_impuestos import DianIcuiTarifa


class Command(BaseCommand):
    """Management command para poblar DianIcuiTarifa con datos maestros."""

    help = "Pobla la tabla DianIcuiTarifa con datos maestros de tarifas ICUI DIAN"

    def handle(self, *args, **options):
        """Ejecutar el comando."""
        # Verificar si ya existen los datos (solo carga la primera vez)
        count = DianIcuiTarifa.objects.count()
        if count >= 3:
            self.stdout.write(
                self.style.SUCCESS(
                    f"✅ Los datos de Tarifas ICUI DIAN ya están cargados ({count} registros). Saltando..."
                )
            )
            return

        sql_file_path = os.path.join(
            os.path.dirname(__file__),
            "..",
            "..",
            "sql",
            "poblar_icui_tarifa.sql",
        )

        # Verificar que el archivo existe
        if not os.path.exists(sql_file_path):
            self.stdout.write(
                self.style.ERROR(f"❌ No se encontró el archivo SQL: {sql_file_path}")
            )
            return

        self.stdout.write(
            "🚀 Cargando datos maestros de Tarifas ICUI DIAN (3 registros)..."
        )

        # Leer el archivo SQL
        with open(sql_file_path, encoding="utf-8") as f:
            sql_script = f.read()

        # Ejecutar el script SQL
        try:
            with connection.cursor() as cursor:
                cursor.execute(sql_script)

            final_count = DianIcuiTarifa.objects.count()
            self.stdout.write(
                self.style.SUCCESS(
                    f"✅ Datos de Tarifas ICUI DIAN cargados exitosamente ({final_count} registros)"
                )
            )

        except Exception as e:
            self.stdout.write(
                self.style.ERROR(f"❌ Error al cargar datos de Tarifas ICUI DIAN: {e}")
            )
            raise
