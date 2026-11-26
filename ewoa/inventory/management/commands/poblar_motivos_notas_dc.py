"""
Django management command para poblar la tabla DianMotivosNotasDC con datos maestros.

Uso:
    python manage.py poblar_motivos_notas_dc
"""

import os

from django.core.management.base import BaseCommand
from django.db import connection

from ewoa.inventory.models.tasa_impuestos import DianMotivosNotasDC


class Command(BaseCommand):
    """Management command para poblar DianMotivosNotasDC con datos maestros."""

    help = "Pobla la tabla DianMotivosNotasDC con datos maestros de motivos de notas débito/crédito DIAN"

    def handle(self, *args, **options):
        """Ejecutar el comando."""
        # Verificar si ya existen los datos (solo carga la primera vez)
        count = DianMotivosNotasDC.objects.count()
        if count >= 10:
            self.stdout.write(
                self.style.SUCCESS(
                    f"✅ Los datos de Motivos de Notas D/C DIAN ya están cargados ({count} registros). Saltando..."
                )
            )
            return

        sql_file_path = os.path.join(
            os.path.dirname(__file__),
            "..",
            "..",
            "sql",
            "poblar_dian_motivos_notas_dc.sql",
        )

        # Verificar que el archivo existe
        if not os.path.exists(sql_file_path):
            self.stdout.write(
                self.style.ERROR(f"❌ No se encontró el archivo SQL: {sql_file_path}")
            )
            return

        self.stdout.write("🚀 Cargando datos maestros de Motivos de Notas D/C DIAN...")

        # Leer el archivo SQL
        with open(sql_file_path, encoding="utf-8") as f:
            sql_script = f.read()

        # Ejecutar el script SQL
        try:
            with connection.cursor() as cursor:
                cursor.execute(sql_script)

            # Verificar cuántos registros se insertaron
            count_after = DianMotivosNotasDC.objects.count()
            self.stdout.write(
                self.style.SUCCESS(
                    f"✅ Datos de Motivos de Notas D/C DIAN cargados exitosamente ({count_after} registros)"
                )
            )

        except Exception as e:
            self.stdout.write(
                self.style.ERROR(
                    f"❌ Error al cargar datos de Motivos de Notas D/C DIAN: {e}"
                )
            )
            raise
