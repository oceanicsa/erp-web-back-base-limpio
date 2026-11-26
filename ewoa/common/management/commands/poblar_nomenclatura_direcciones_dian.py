"""
Django management command para poblar la tabla NomenclaturaDireccionesDian con datos maestros.

Uso:
    python manage.py poblar_nomenclatura_direcciones_dian
"""

import os

from django.core.management.base import BaseCommand
from django.db import connection

from ewoa.common.models.tercero import NomenclaturaDireccionesDian


class Command(BaseCommand):
    """Management command para poblar NomenclaturaDireccionesDian con datos maestros."""

    help = "Pobla la tabla NomenclaturaDireccionesDian con datos maestros de nomenclatura de direcciones DIAN"

    def handle(self, *args, **options):
        """Ejecutar el comando."""
        # Verificar si ya existen los datos (solo carga la primera vez)
        count = NomenclaturaDireccionesDian.objects.count()
        if count >= 100:
            self.stdout.write(
                self.style.SUCCESS(
                    f"✅ Los datos de Nomenclatura de Direcciones DIAN ya están cargados ({count} registros). Saltando..."
                )
            )
            return

        sql_file_path = os.path.join(
            os.path.dirname(__file__),
            "..",
            "..",
            "sql",
            "poblar_nomenclatura_direcciones_dian.sql",
        )

        # Verificar que el archivo existe
        if not os.path.exists(sql_file_path):
            self.stdout.write(
                self.style.ERROR(f"❌ No se encontró el archivo SQL: {sql_file_path}")
            )
            return

        self.stdout.write(
            "🚀 Cargando datos maestros de Nomenclatura de Direcciones DIAN (100 registros)..."
        )

        # Leer el archivo SQL
        with open(sql_file_path, encoding="utf-8") as f:
            sql_script = f.read()

        # Ejecutar el script SQL
        try:
            with connection.cursor() as cursor:
                cursor.execute(sql_script)

            final_count = NomenclaturaDireccionesDian.objects.count()
            self.stdout.write(
                self.style.SUCCESS(
                    f"✅ Datos de Nomenclatura de Direcciones DIAN cargados exitosamente ({final_count} registros)"
                )
            )

        except Exception as e:
            self.stdout.write(
                self.style.ERROR(
                    f"❌ Error al cargar datos de Nomenclatura de Direcciones DIAN: {e}"
                )
            )
            raise
