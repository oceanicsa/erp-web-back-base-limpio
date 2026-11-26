"""
Django management command para poblar la tabla Pais con datos maestros.

Uso:
    python manage.py poblar_paises
"""

import os

from django.core.management.base import BaseCommand
from django.db import connection

from ewoa.common.models.pais import Pais


class Command(BaseCommand):
    """Management command para poblar Pais con datos maestros."""

    help = "Pobla la tabla Pais con datos maestros de países"

    def handle(self, *args, **options):
        """Ejecutar el comando."""
        # Verificar si ya existen los datos (solo carga la primera vez)
        count = Pais.objects.count()
        if count >= 11:
            self.stdout.write(
                self.style.SUCCESS(
                    f"✅ Los datos de Países ya están cargados ({count} registros). Saltando..."
                )
            )
            return

        sql_file_path = os.path.join(
            os.path.dirname(__file__),
            "..",
            "..",
            "sql",
            "poblar_pais.sql",
        )

        # Verificar que el archivo existe
        if not os.path.exists(sql_file_path):
            self.stdout.write(
                self.style.ERROR(f"❌ No se encontró el archivo SQL: {sql_file_path}")
            )
            return

        self.stdout.write("🚀 Cargando datos maestros de Países (11 registros)...")

        # Leer el archivo SQL
        with open(sql_file_path, encoding="utf-8") as f:
            sql_script = f.read()

        # Ejecutar el script SQL
        try:
            with connection.cursor() as cursor:
                cursor.execute(sql_script)

            self.stdout.write(
                self.style.SUCCESS(
                    "✅ Datos de Países cargados exitosamente (11 registros)"
                )
            )

        except Exception as e:
            self.stdout.write(
                self.style.ERROR(f"❌ Error al cargar datos de Países: {e}")
            )
            raise
