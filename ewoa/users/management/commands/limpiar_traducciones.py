"""
Django management command para limpiar las traducciones de permisos, app labels y modelos.

Uso:
    python manage.py limpiar_traducciones
"""

from django.core.management.base import BaseCommand

from ewoa.users.models import AppLabelEspanol, ModeloEspanol, PermissionEspanol


class Command(BaseCommand):
    """Management command para limpiar traducciones."""

    help = "Elimina todas las traducciones de permisos, app labels y modelos"

    def add_arguments(self, parser):
        parser.add_argument(
            "--confirmar",
            action="store_true",
            help="Confirmar eliminación (requerido para ejecutar)",
        )

    def handle(self, *args, **options):
        """Ejecutar el comando."""
        if not options["confirmar"]:
            self.stdout.write(
                self.style.WARNING(
                    "⚠️  Este comando eliminará TODAS las traducciones.\n"
                    "   Use --confirmar para ejecutar la limpieza."
                )
            )
            return

        self.stdout.write("🗑️  Eliminando traducciones...")

        # Contar registros antes de eliminar
        count_permissions = PermissionEspanol.objects.count()
        count_app_labels = AppLabelEspanol.objects.count()
        count_modelos = ModeloEspanol.objects.count()

        # Eliminar todas las traducciones
        PermissionEspanol.objects.all().delete()
        AppLabelEspanol.objects.all().delete()
        ModeloEspanol.objects.all().delete()

        self.stdout.write(
            self.style.SUCCESS(
                f"✅ Traducciones eliminadas:\n"
                f"   - {count_permissions} traducciones de permisos\n"
                f"   - {count_app_labels} traducciones de app labels\n"
                f"   - {count_modelos} traducciones de modelos"
            )
        )
