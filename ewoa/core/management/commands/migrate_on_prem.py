"""Migrate + catálogos en una sola BD (sustituto on-prem de migrate_empresa + sync admin)."""

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from ewoa.core.services.on_prem_catalog_seed import (
    ON_PREM_CATALOG_COMMANDS,
    ON_PREM_TRIGGER_COMMANDS,
    run_on_prem_migrate_and_catalogs,
)


class Command(BaseCommand):
    help = (
        "Aplica migraciones pendientes en la BD default y llena catálogos maestros "
        "(poblar_*). Pensado para ERP_SINGLE_TENANT / on-prem sin admin SaaS."
    )

    def add_arguments(self, parser):
        parser.add_argument(
            "--skip-migrate",
            action="store_true",
            help="No ejecuta migrate (solo triggers y/o catálogos).",
        )
        parser.add_argument(
            "--skip-triggers",
            action="store_true",
            help="Omite instalar_trigger_*.",
        )
        parser.add_argument(
            "--skip-catalogs",
            action="store_true",
            help="Omite poblar_* (solo migrate/triggers).",
        )
        parser.add_argument(
            "--empresa-id",
            type=int,
            default=None,
            help="ID SuscriptorEmpresa (opcional; mismos datos en single-tenant).",
        )
        parser.add_argument(
            "--strict",
            action="store_true",
            help="Aborta si un poblar_* o trigger falla.",
        )
        parser.add_argument(
            "--force",
            action="store_true",
            help="Permite ejecutar aunque ERP_SINGLE_TENANT sea false.",
        )
        parser.add_argument(
            "--list-catalogs",
            action="store_true",
            help="Lista comandos poblar_* y sale.",
        )

    def handle(self, *args, **options):
        if options["list_catalogs"]:
            self.stdout.write("Triggers:")
            for name in ON_PREM_TRIGGER_COMMANDS:
                self.stdout.write(f"  - {name}")
            self.stdout.write("Catálogos:")
            for name in ON_PREM_CATALOG_COMMANDS:
                self.stdout.write(f"  - {name}")
            return

        if not getattr(settings, "ERP_SINGLE_TENANT", False) and not options["force"]:
            raise CommandError(
                "migrate_on_prem es para instalación on-prem (ERP_SINGLE_TENANT). "
                "Usa migrate_empresa en multi-tenant o añade --force."
            )

        continue_on_error = not options["strict"]

        def writer(text: str) -> None:
            self.stdout.write(text)

        def warn_writer(text: str) -> None:
            self.stdout.write(self.style.WARNING(text))

        run_on_prem_migrate_and_catalogs(
            run_migrate=not options["skip_migrate"],
            run_triggers=not options["skip_triggers"],
            run_catalogs=not options["skip_catalogs"],
            empresa_id=options["empresa_id"],
            continue_on_error=continue_on_error,
            writer=writer,
            warn_writer=warn_writer,
        )
        self.stdout.write(self.style.SUCCESS("migrate_on_prem completado."))