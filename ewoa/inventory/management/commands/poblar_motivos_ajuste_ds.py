"""
Django management command para poblar la tabla DianMotivoNotaAjusteDocSoporte con datos maestros.

Uso:
    python manage.py poblar_motivos_ajuste_ds
"""

import os

from django.core.management.base import BaseCommand
from django.db import connection


class Command(BaseCommand):
    """Management command para poblar DianMotivoNotaAjusteDocSoporte con datos maestros."""

    help = "Pobla la tabla DianMotivoNotaAjusteDocSoporte con datos maestros (solo si está vacía)"

    def handle(self, *args, **options):
        """Ejecutar el comando."""
        from ewoa.inventory.models.tasa_impuestos import DianMotivoNotaAjusteDocSoporte

        # Verificar si ya existen los datos (solo carga si está vacía)
        count = DianMotivoNotaAjusteDocSoporte.objects.count()
        if count > 0:
            self.stdout.write(
                self.style.SUCCESS(
                    f"✅ Los datos de Motivos de Ajuste DS ya están cargados ({count} registros). Saltando..."
                )
            )
            return

        sql_file_path = os.path.join(
            os.path.dirname(__file__),
            "..",
            "..",
            "sql",
            "poblar_motivos_ajuste_ds.sql",
        )

        # Verificar que el archivo existe
        if not os.path.exists(sql_file_path):
            self.stdout.write(
                self.style.ERROR(f"❌ No se encontró el archivo SQL: {sql_file_path}")
            )
            return

        self.stdout.write(
            "🚀 Cargando datos maestros de Motivos de Ajuste DS (5 registros)..."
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
                    "✅ Datos de Motivos de Ajuste DS cargados exitosamente (5 registros)"
                )
            )

        except Exception as e:
            self.stdout.write(self.style.ERROR(f"❌ Error al cargar datos: {e}"))
            raise
