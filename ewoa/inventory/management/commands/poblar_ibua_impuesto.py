"""
Django management command para poblar la tabla DianIbuaImpuesto con datos maestros.

Uso:
    python manage.py poblar_ibua_impuesto
"""

import os

from django.core.management.base import BaseCommand
from django.db import connection

from ewoa.inventory.models.tasa_impuestos import DianIbuaImpuesto


class Command(BaseCommand):
    """Management command para poblar DianIbuaImpuesto con datos maestros."""

    help = "Pobla la tabla DianIbuaImpuesto con datos maestros de rangos de gramos IBUA DIAN"

    def handle(self, *args, **options):
        """Ejecutar el comando."""
        # Verificar si ya existen los datos (solo carga la primera vez)
        count = DianIbuaImpuesto.objects.count()
        if count >= 3:
            self.stdout.write(
                self.style.SUCCESS(
                    f"✅ Los datos de Rangos IBUA DIAN ya están cargados ({count} registros). Saltando..."
                )
            )
            return

        sql_file_path = os.path.join(
            os.path.dirname(__file__),
            "..",
            "..",
            "sql",
            "poblar_ibua_impuesto.sql",
        )

        # Verificar que el archivo existe
        if not os.path.exists(sql_file_path):
            self.stdout.write(
                self.style.ERROR(f"❌ No se encontró el archivo SQL: {sql_file_path}")
            )
            return

        self.stdout.write(
            "🚀 Cargando datos maestros de Rangos IBUA DIAN (3 registros)..."
        )

        # Leer el archivo SQL
        with open(sql_file_path, encoding="utf-8") as f:
            sql_script = f.read()

        # Ejecutar el script SQL
        try:
            with connection.cursor() as cursor:
                cursor.execute(sql_script)

            final_count = DianIbuaImpuesto.objects.count()
            self.stdout.write(
                self.style.SUCCESS(
                    f"✅ Datos de Rangos IBUA DIAN cargados exitosamente ({final_count} registros)"
                )
            )

        except Exception as e:
            self.stdout.write(
                self.style.ERROR(f"❌ Error al cargar datos de Rangos IBUA DIAN: {e}")
            )
            raise
