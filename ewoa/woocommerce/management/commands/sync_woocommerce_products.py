"""Sincroniza productos ERP → WooCommerce desde línea de comandos (por tenant/BD activa)."""

import json

from django.core.management.base import BaseCommand

from ewoa.woocommerce.services.product_sync_service import ProductSyncService


class Command(BaseCommand):
    help = "Sincroniza catálogo de productos con WooCommerce usando la BD configurada en DJANGO_SETTINGS_MODULE."

    def add_arguments(self, parser):
        parser.add_argument(
            "--filtros",
            type=str,
            default="{}",
            help='JSON con filtros (ej. \'{"grupos":[1,2],"codigos":["A01"]}\')',
        )

    def handle(self, *args, **options):
        filtros = json.loads(options["filtros"])
        result = ProductSyncService().sincronizar(
            filtros=filtros, usuario_username="management_command"
        )
        self.stdout.write(
            self.style.SUCCESS(json.dumps(result, ensure_ascii=False, indent=2))
        )
