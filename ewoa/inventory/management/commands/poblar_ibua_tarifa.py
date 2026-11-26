"""
Django management command para poblar la tabla DianIbuaTarifa con datos maestros.

Uso:
    python manage.py poblar_ibua_tarifa
"""

import os

from django.core.management.base import BaseCommand
from django.db import connection

from ewoa.inventory.models.tasa_impuestos import DianIbuaTarifa


class Command(BaseCommand):
    """Management command para poblar DianIbuaTarifa con datos maestros."""

    help = "Pobla la tabla DianIbuaTarifa con datos maestros de tarifas IBUA DIAN"

    def handle(self, *args, **options):
        """Ejecutar el comando."""
        # Verificar si ya existen los datos (solo carga la primera vez)
        count = DianIbuaTarifa.objects.count()
        if count >= 9:
            self.stdout.write(
                self.style.SUCCESS(
                    f"✅ Los datos de Tarifas IBUA DIAN ya están cargados ({count} registros). Saltando..."
                )
            )
            return

        sql_file_path = os.path.join(
            os.path.dirname(__file__),
            "..",
            "..",
            "sql",
            "poblar_ibua_tarifa.sql",
        )

        # Verificar que el archivo existe
        if not os.path.exists(sql_file_path):
            self.stdout.write(
                self.style.ERROR(f"❌ No se encontró el archivo SQL: {sql_file_path}")
            )
            return

        self.stdout.write(
            "🚀 Cargando datos maestros de Tarifas IBUA DIAN (9 registros)..."
        )

        # Leer el archivo SQL
        with open(sql_file_path, encoding="utf-8") as f:
            sql_script = f.read()

        # Ejecutar el script SQL
        try:
            with connection.cursor() as cursor:
                cursor.execute(sql_script)

            final_count = DianIbuaTarifa.objects.count()
            self.stdout.write(
                self.style.SUCCESS(
                    f"✅ Datos de Tarifas IBUA DIAN cargados exitosamente ({final_count} registros)"
                )
            )

        except Exception as e:
            self.stdout.write(
                self.style.ERROR(f"❌ Error al cargar datos de Tarifas IBUA DIAN: {e}")
            )
            raise
