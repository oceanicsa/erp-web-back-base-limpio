"""
Django management command para poblar la tabla Region con datos maestros.

Uso:
    python manage.py poblar_regiones
"""

import os

from django.core.management.base import BaseCommand
from django.db import connection

from ewoa.common.models.pais import Region


class Command(BaseCommand):
    """Management command para poblar Region con datos maestros."""

    help = "Pobla la tabla Region con datos maestros de departamentos de Colombia"

    def handle(self, *args, **options):
        """Ejecutar el comando."""
        # Verificar si ya existen los datos (solo carga la primera vez)
        count = Region.objects.count()
        if count >= 33:
            self.stdout.write(
                self.style.SUCCESS(
                    f"✅ Los datos de Regiones ya están cargados ({count} registros). Saltando..."
                )
            )
            return

        sql_file_path = os.path.join(
            os.path.dirname(__file__),
            "..",
            "..",
            "sql",
            "poblar_region.sql",
        )

        # Verificar que el archivo existe
        if not os.path.exists(sql_file_path):
            self.stdout.write(
                self.style.ERROR(f"❌ No se encontró el archivo SQL: {sql_file_path}")
            )
            return

        self.stdout.write(
            "🚀 Cargando datos maestros de Regiones (33 departamentos de Colombia)..."
        )

        # Leer el archivo SQL
        with open(sql_file_path, encoding="utf-8") as f:
            sql_script = f.read()

        # Ejecutar el script SQL
        try:
            with connection.cursor() as cursor:
                cursor.execute(sql_script)

            self.stdout.write(
                self.style.SUCCESS(
                    "✅ Datos de Regiones cargados exitosamente (33 registros)"
                )
            )

        except Exception as e:
            self.stdout.write(
                self.style.ERROR(f"❌ Error al cargar datos de Regiones: {e}")
            )
            raise
