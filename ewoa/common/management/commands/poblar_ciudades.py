"""
Django management command para poblar la tabla Ciudad con datos maestros.

Uso:
    python manage.py poblar_ciudades
"""

import os

from django.core.management.base import BaseCommand
from django.db import connection

from ewoa.common.models.pais import Ciudad


class Command(BaseCommand):
    """Management command para poblar Ciudad con datos maestros."""

    help = "Pobla la tabla Ciudad con datos maestros de ciudades de Colombia (1123 ciudades)"

    def handle(self, *args, **options):
        """Ejecutar el comando."""
        # Verificar si ya existen los datos (solo carga la primera vez)
        count = Ciudad.objects.count()
        if count >= 1123:
            self.stdout.write(
                self.style.SUCCESS(
                    f"✅ Los datos de Ciudades ya están cargados ({count} registros). Saltando..."
                )
            )
            return

        sql_file_path = os.path.join(
            os.path.dirname(__file__),
            "..",
            "..",
            "sql",
            "poblar_ciudad.sql",
        )

        # Verificar que el archivo existe
        if not os.path.exists(sql_file_path):
            self.stdout.write(
                self.style.ERROR(f"❌ No se encontró el archivo SQL: {sql_file_path}")
            )
            return

        self.stdout.write(
            "🚀 Cargando datos maestros de Ciudades (1123 ciudades de Colombia)..."
        )

        # Leer el archivo SQL
        with open(sql_file_path, encoding="utf-8") as f:
            sql_script = f.read()

        # Ejecutar el script SQL
        try:
            with connection.cursor() as cursor:
                cursor.execute(sql_script)

            # Verificar cuántos registros se insertaron
            count_after = Ciudad.objects.count()
            self.stdout.write(
                self.style.SUCCESS(
                    f"✅ Datos de Ciudades cargados exitosamente ({count_after} registros)"
                )
            )

        except Exception as e:
            self.stdout.write(
                self.style.ERROR(f"❌ Error al cargar datos de Ciudades: {e}")
            )
            raise
