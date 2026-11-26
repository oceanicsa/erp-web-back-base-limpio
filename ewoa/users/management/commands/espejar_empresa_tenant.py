"""
Espeja core_suscriptor + core_suscriptorempresa en la BD tenant (ERP).

Uso:
    python manage.py espejar_empresa_tenant --empresa-id=317
    python manage.py espejar_empresa_tenant --todas-activas --dry-run
"""

from django.core.management.base import BaseCommand, CommandError

from ewoa.core.models.suscriptor import SuscriptorEmpresa
from ewoa.core.services.company_db_resolver import get_company_db_name
from ewoa.users.utils import (
    _empresa_row_exists_in_company_db,
    _ensure_empresa_row_in_company_db,
    sync_suscriptorempresa_mirror_to_tenant,
)


class Command(BaseCommand):
    help = (
        "Espeja SuscriptorEmpresa en BD tenant (FK users_user). "
        "Idempotente; no modifica inventario ni documentos."
    )

    def add_arguments(self, parser):
        parser.add_argument(
            "--empresa-id",
            type=int,
            action="append",
            dest="empresa_ids",
            help="ID en core_suscriptorempresa (default). Repetible.",
        )
        parser.add_argument(
            "--todas-activas",
            action="store_true",
            help="Todas las empresas activas del catálogo default.",
        )
        parser.add_argument(
            "--dry-run",
            action="store_true",
            help="Solo lista acciones (INSERT o sync); no escribe en tenant.",
        )
        parser.add_argument(
            "--solo-insert",
            action="store_true",
            help="No actualizar filas ya espejadas (comportamiento antiguo).",
        )

    def handle(self, *args, **options):
        empresa_ids = list(options.get("empresa_ids") or [])
        if options["todas_activas"]:
            empresa_ids = list(
                SuscriptorEmpresa.objects.filter(activo=True)
                .order_by("id")
                .values_list("id", flat=True)
            )
        if not empresa_ids:
            raise CommandError("Indique --empresa-id o --todas-activas.")

        ok_count = 0
        skip_ok = 0
        fail_count = 0
        pendientes = 0

        for eid in empresa_ids:
            db_name = get_company_db_name(int(eid))
            if not db_name:
                self.stdout.write(
                    self.style.WARNING(f"empresa_id={eid}: sin alias tenant")
                )
                fail_count += 1
                continue
            if _empresa_row_exists_in_company_db(db_name, int(eid)):
                if options["solo_insert"]:
                    skip_ok += 1
                    continue
                if options["dry_run"]:
                    self.stdout.write(
                        f"DRY empresa_id={eid} tenant={db_name}: sync UPDATE"
                    )
                    pendientes += 1
                    continue
                if sync_suscriptorempresa_mirror_to_tenant(db_name, int(eid)):
                    ok_count += 1
                    self.stdout.write(
                        self.style.SUCCESS(
                            f"empresa_id={eid} tenant={db_name}: espejo sync OK"
                        )
                    )
                else:
                    fail_count += 1
                continue
            pendientes += 1
            if options["dry_run"]:
                self.stdout.write(
                    f"DRY empresa_id={eid} tenant={db_name}: falta espejo"
                )
                continue
            if _ensure_empresa_row_in_company_db(db_name, int(eid)):
                ok_count += 1
                self.stdout.write(
                    self.style.SUCCESS(f"empresa_id={eid} tenant={db_name}: espejo OK")
                )
            else:
                fail_count += 1
                self.stdout.write(
                    self.style.ERROR(f"empresa_id={eid} tenant={db_name}: espejo falló")
                )

        self.stdout.write(
            f"total={len(empresa_ids)} ya_ok={skip_ok} "
            f"pendientes={pendientes} reparadas={ok_count} fallos={fail_count}"
        )
