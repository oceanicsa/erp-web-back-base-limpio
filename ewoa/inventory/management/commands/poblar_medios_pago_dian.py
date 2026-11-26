"""
Django management command para poblar la tabla MedioPagoDian con datos oficiales DIAN.

Uso:
    python manage.py poblar_medios_pago_dian
"""

import os

from django.core.management.base import BaseCommand
from django.db import connection

from ewoa.inventory.models.forma_pago import MedioPagoDian


class Command(BaseCommand):
    """Management command para poblar MedioPagoDian con datos oficiales DIAN."""

    help = "Pobla la tabla MedioPagoDian con datos oficiales de la DIAN Colombia"

    def handle(self, *args, **options):
        """Ejecutar el comando."""

        # Verificar si ya existen los datos (solo carga la primera vez)
        count = MedioPagoDian.objects.count()
        if count >= 75:
            self.stdout.write(
                self.style.SUCCESS(
                    f"✅ Los datos de Medios de Pago DIAN ya están cargados ({count} registros). Saltando..."
                )
            )
            return

        sql_file_path = os.path.join(
            os.path.dirname(__file__),
            "..",
            "..",
            "sql",
            "poblar_medio_pago_dian.sql",
        )

        # Verificar que el archivo existe
        if not os.path.exists(sql_file_path):
            self.stdout.write(
                self.style.ERROR(f"❌ No se encontró el archivo SQL: {sql_file_path}")
            )
            return

        self.stdout.write(
            "🚀 Cargando datos maestros de Medios de Pago DIAN (75 registros)..."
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
                    "✅ Datos de Medios de Pago DIAN cargados exitosamente (75 registros)"
                )
            )

        except Exception as e:
            self.stdout.write(
                self.style.ERROR(
                    f"❌ Error al cargar datos de Medios de Pago DIAN: {e}"
                )
            )
            raise
