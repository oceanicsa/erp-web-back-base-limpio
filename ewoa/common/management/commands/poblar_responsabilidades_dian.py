"""
Django management command para poblar la tabla DianResponsabilidad con datos maestros.

Uso:
    python manage.py poblar_responsabilidades_dian
"""

import os

from django.core.management.base import BaseCommand
from django.db import connection

from ewoa.common.models.tercero import DianResponsabilidad


class Command(BaseCommand):
    """Management command para poblar DianResponsabilidad con datos maestros."""

    help = "Pobla la tabla DianResponsabilidad con datos maestros de responsabilidades DIAN"

    def handle(self, *args, **options):
        """Ejecutar el comando."""
        # Verificar si ya existen los datos (solo carga la primera vez)
        count = DianResponsabilidad.objects.count()
        if count >= 5:
            self.stdout.write(
                self.style.SUCCESS(
                    f"✅ Los datos de Responsabilidades DIAN ya están cargados ({count} registros). Saltando..."
                )
            )
            return

        sql_file_path = os.path.join(
            os.path.dirname(__file__),
            "..",
            "..",
            "sql",
            "poblar_dian_responsabilidad.sql",
        )

        # Verificar que el archivo existe
        if not os.path.exists(sql_file_path):
            self.stdout.write(
                self.style.ERROR(f"❌ No se encontró el archivo SQL: {sql_file_path}")
            )
            return

        self.stdout.write("🚀 Cargando datos maestros de Responsabilidades DIAN...")

        # Leer el archivo SQL
        with open(sql_file_path, encoding="utf-8") as f:
            sql_script = f.read()

        # Ejecutar el script SQL
        try:
            with connection.cursor() as cursor:
                cursor.execute(sql_script)

            # Verificar cuántos registros se insertaron
            count_after = DianResponsabilidad.objects.count()
            self.stdout.write(
                self.style.SUCCESS(
                    f"✅ Datos de Responsabilidades DIAN cargados exitosamente ({count_after} registros)"
                )
            )

        except Exception as e:
            self.stdout.write(
                self.style.ERROR(
                    f"❌ Error al cargar datos de Responsabilidades DIAN: {e}"
                )
            )
            raise
