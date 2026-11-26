"""
Django management command para poblar la tabla DianTipoDeImpuesto con datos maestros.

Uso:
    python manage.py poblar_tipos_impuesto_dian
"""

import os

from django.core.management.base import BaseCommand
from django.db import connection

from ewoa.common.models.tercero import DianTipoDeImpuesto


class Command(BaseCommand):
    """Management command para poblar DianTipoDeImpuesto con datos maestros."""

    help = (
        "Pobla la tabla DianTipoDeImpuesto con datos maestros de tipos de impuesto DIAN"
    )

    def handle(self, *args, **options):
        """Ejecutar el comando."""
        # Verificar si ya existen los datos (solo carga la primera vez)
        count = DianTipoDeImpuesto.objects.count()
        if count >= 23:
            self.stdout.write(
                self.style.SUCCESS(
                    f"✅ Los datos de Tipos de Impuesto DIAN ya están cargados ({count} registros). Saltando..."
                )
            )
            return

        sql_file_path = os.path.join(
            os.path.dirname(__file__),
            "..",
            "..",
            "sql",
            "poblar_dian_tipo_impuesto.sql",
        )

        # Verificar que el archivo existe
        if not os.path.exists(sql_file_path):
            self.stdout.write(
                self.style.ERROR(f"❌ No se encontró el archivo SQL: {sql_file_path}")
            )
            return

        self.stdout.write("🚀 Cargando datos maestros de Tipos de Impuesto DIAN...")

        # Leer el archivo SQL
        with open(sql_file_path, encoding="utf-8") as f:
            sql_script = f.read()

        # Ejecutar el script SQL
        try:
            with connection.cursor() as cursor:
                cursor.execute(sql_script)

            # Verificar cuántos registros se insertaron
            count_after = DianTipoDeImpuesto.objects.count()
            self.stdout.write(
                self.style.SUCCESS(
                    f"✅ Datos de Tipos de Impuesto DIAN cargados exitosamente ({count_after} registros)"
                )
            )

        except Exception as e:
            self.stdout.write(
                self.style.ERROR(
                    f"❌ Error al cargar datos de Tipos de Impuesto DIAN: {e}"
                )
            )
            raise
