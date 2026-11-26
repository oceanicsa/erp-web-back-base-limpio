"""
Django management command para poblar la tabla UnidadDeMedidaDian con datos oficiales DIAN.

Uso:
    python manage.py poblar_unidades_dian
"""

import os

from django.core.management.base import BaseCommand
from django.db import connection


class Command(BaseCommand):
    """Management command para poblar UnidadDeMedidaDian con datos oficiales DIAN."""

    help = "Pobla la tabla UnidadDeMedidaDian con datos oficiales de la DIAN Colombia"

    def handle(self, *args, **options):
        """Ejecutar el comando."""
        from ewoa.core.models import UnidadDeMedidaDian

        # Verificar si ya existen los datos (solo carga la primera vez)
        count = UnidadDeMedidaDian.objects.count()
        if count >= 1093:
            self.stdout.write(
                self.style.SUCCESS(
                    f"✅ Los datos DIAN ya están cargados ({count} registros). Saltando..."
                )
            )
            return

        sql_file_path = os.path.join(
            os.path.dirname(__file__),
            "..",
            "..",
            "sql",
            "poblar_unidad_medida_dian.sql",
        )

        # Verificar que el archivo existe
        if not os.path.exists(sql_file_path):
            self.stdout.write(
                self.style.ERROR(f"❌ No se encontró el archivo SQL: {sql_file_path}")
            )
            return

        self.stdout.write("🚀 Cargando datos maestros DIAN (1093 registros)...")

        # Leer el archivo SQL
        with open(sql_file_path, encoding="utf-8") as f:
            sql_script = f.read()

        # Ejecutar el script SQL
        try:
            with connection.cursor() as cursor:
                cursor.execute(sql_script)

            self.stdout.write(
                self.style.SUCCESS(
                    "✅ Datos de Unidad de Medida DIAN cargados exitosamente (1093 registros)"
                )
            )

        except Exception as e:
            self.stdout.write(self.style.ERROR(f"❌ Error al cargar datos DIAN: {e}"))
            raise
