"""
Propaga agenda_recordatorios_cron_activo del catálogo al espejo tenant.
"""

from django.core.management.base import BaseCommand

from ewoa.core.models.suscriptor import SuscriptorEmpresa
from ewoa.core.services.company_db_resolver import resolve_company_db_alias
from ewoa.users.utils import sync_suscriptorempresa_mirror_to_tenant


class Command(BaseCommand):
    help = (
        "Sincroniza core_suscriptorempresa en cada BD tenant "
        "(flag agenda_recordatorios_cron_activo desde catálogo)."
    )

    def add_arguments(self, parser):
        parser.add_argument(
            "--empresa-id",
            type=int,
            default=None,
            help="Solo una empresa (SuscriptorEmpresa id)",
        )

    def handle(self, *args, **options):
        empresa_id = options.get("empresa_id")
        qs = SuscriptorEmpresa.objects.using("default").filter(activo=True)
        if empresa_id:
            qs = qs.filter(id=empresa_id)
        ok = 0
        for empresa in qs.only("id"):
            db_alias = resolve_company_db_alias(empresa.id)
            if not db_alias:
                continue
            if sync_suscriptorempresa_mirror_to_tenant(db_alias, empresa.id):
                ok += 1
        self.stdout.write(f"Espejos alineados: {ok}")
