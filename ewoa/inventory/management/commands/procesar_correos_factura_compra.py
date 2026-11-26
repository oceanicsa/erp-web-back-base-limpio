"""
Procesa correos entrantes con facturas de compra por tenant.

Cron sugerido (cada 30 min vía script, con COMPOSE_FILE/COMPOSE_PROJECT por servidor):
  */30 * * * * COMPOSE_FILE=testing_2.yml COMPOSE_PROJECT=ewoa_testing2 \\
    /home/ubuntu/apps/erp-web-back/scripts/cron-procesar-correos-factura-compra.sh \\
    >> /var/log/erp-correo-fc.log 2>&1

Tras desplegar el índice correo_fc_buzon_activo, ejecutar una vez:
  python manage.py sync_correo_fc_buzon_catalog
"""

from django.core.management.base import BaseCommand

from ewoa.inventory.services.correo_factura_compra.cron_runner import (
    CorreoFacturaCompraCronBusy,
    CorreoFacturaCompraCronRunner,
    correo_fc_cron_lock,
)


class Command(BaseCommand):
    help = "Procesa buzones configurados buscando facturas de compra por correo."

    def add_arguments(self, parser):
        parser.add_argument(
            "--empresa-id",
            type=int,
            default=None,
            help="Solo una empresa (SuscriptorEmpresa id)",
        )
        parser.add_argument(
            "--todas-las-empresas-activas",
            action="store_true",
            help="Ignora índice correo_fc_buzon_activo (modo legado).",
        )
        parser.add_argument(
            "--sin-candado",
            action="store_true",
            help="No usar flock local (el cron debe usar flock externo).",
        )

    def handle(self, *args, **options):
        empresa_id = options.get("empresa_id")
        legacy = options.get("todas_las_empresas_activas", False)
        sin_candado = options.get("sin_candado", False)

        try:
            if sin_candado:
                total = CorreoFacturaCompraCronRunner.procesar(
                    empresa_id=empresa_id,
                    legacy_all_active=legacy,
                )
            else:
                with correo_fc_cron_lock():
                    total = CorreoFacturaCompraCronRunner.procesar(
                        empresa_id=empresa_id,
                        legacy_all_active=legacy,
                    )
        except CorreoFacturaCompraCronBusy:
            self.stdout.write(
                self.style.WARNING("Otra instancia en ejecución; se omite este ciclo.")
            )
            return

        self.stdout.write(f"Total: {total}")
