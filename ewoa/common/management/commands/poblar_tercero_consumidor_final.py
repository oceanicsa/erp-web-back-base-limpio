"""
Management command para crear el tercero Consumidor Final en la BD actual.

Uso:
    python manage.py poblar_tercero_consumidor_final
"""

import os

from django.core.management.base import BaseCommand
from django.db import connection

from ewoa.common.models.tercero import Tercero, TipoDeIdentificacion


class Command(BaseCommand):
    """Crea el tercero Consumidor Final si no existe."""

    help = (
        "Crea el tercero Consumidor Final (identificación 222222222222) "
        "usando TipoDeIdentificacion con codigo_dian 13"
    )

    def handle(self, *args, **options):
        if Tercero.objects.filter(identificacion="222222222222").exists():
            self.stdout.write(
                self.style.SUCCESS(
                    "✅ El tercero Consumidor Final ya existe. Saltando..."
                )
            )
            return

        if not TipoDeIdentificacion.objects.filter(codigo_dian="13").exists():
            self.stdout.write(
                self.style.ERROR(
                    "❌ No existe TipoDeIdentificacion con codigo_dian 13. "
                    "Ejecute primero la sincronización de catálogos desde admin "
                    "o poblar_tipos_identificacion."
                )
            )
            return

        sql_file_path = os.path.join(
            os.path.dirname(__file__),
            "..",
            "..",
            "sql",
            "poblar_tercero_consumidor_final.sql",
        )

        if not os.path.exists(sql_file_path):
            self.stdout.write(
                self.style.ERROR(f"❌ No se encontró el archivo SQL: {sql_file_path}")
            )
            return

        self.stdout.write("🚀 Creando tercero Consumidor Final...")

        with open(sql_file_path, encoding="utf-8") as f:
            sql_script = f.read()

        try:
            with connection.cursor() as cursor:
                cursor.execute(sql_script)

            self.stdout.write(
                self.style.SUCCESS("✅ Tercero Consumidor Final creado exitosamente")
            )
        except Exception as e:
            self.stdout.write(
                self.style.ERROR(f"❌ Error al crear tercero Consumidor Final: {e}")
            )
            raise
