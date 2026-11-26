"""
Django management command para poblar la tabla TipoDeIdentificacion con datos oficiales DIAN.

Uso:
    python manage.py poblar_tipos_identificacion
"""

import os

from django.core.management.base import BaseCommand
from django.db import connection

from ewoa.common.models.tercero import TipoDeIdentificacion


class Command(BaseCommand):
    """Management command para poblar TipoDeIdentificacion con datos oficiales DIAN."""

    help = "Pobla la tabla TipoDeIdentificacion con datos oficiales de la DIAN Colombia"

    def handle(self, *args, **options):
        """Ejecutar el comando."""
        # Verificar si ya existen los datos (solo carga la primera vez)
        count = TipoDeIdentificacion.objects.count()
        if count >= 12:
            self.stdout.write(
                self.style.SUCCESS(
                    f"✅ Los datos de Tipos de Identificación DIAN ya están cargados ({count} registros). Saltando..."
                )
            )
            return

        sql_file_path = os.path.join(
            os.path.dirname(__file__),
            "..",
            "..",
            "sql",
            "poblar_tipo_identificacion.sql",
        )

        # Verificar que el archivo existe
        if not os.path.exists(sql_file_path):
            self.stdout.write(
                self.style.ERROR(f"❌ No se encontró el archivo SQL: {sql_file_path}")
            )
            return

        self.stdout.write(
            "🚀 Cargando datos maestros de Tipos de Identificación DIAN (12 registros)..."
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
                    "✅ Datos de Tipos de Identificación DIAN cargados exitosamente (12 registros)"
                )
            )

        except Exception as e:
            self.stdout.write(
                self.style.ERROR(
                    f"❌ Error al cargar datos de Tipos de Identificación DIAN: {e}"
                )
            )
            raise
