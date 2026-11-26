"""
Limpia marcas ``dead_db_schema`` en Redis/memoria que bloquean login sin que la BD exista.

Uso típico (soporte / cron semanal en testing):

    python manage.py clear_tenant_db_dead_marks --list
    python manage.py clear_tenant_db_dead_marks --empresa-id 431 --verify
    python manage.py clear_tenant_db_dead_marks --schema s90203754620260922
    python manage.py clear_tenant_db_dead_marks --all --verify

Tras eliminar una empresa en admin, **no** usar --all a ciegas en producción: preferir
``--empresa-id`` o ``--schema`` de la BD que sigue activa en RDS.
"""

from django.core.management.base import BaseCommand, CommandError

from ewoa.core.dead_db_registry import (
    clear_all_dead_db_schema_marks,
    clear_db_schema_dead,
    is_db_schema_dead,
    iter_dead_db_schemas_from_cache,
)
from ewoa.core.models.suscriptor import SuscriptorEmpresa


class Command(BaseCommand):
    help = (
        "Quita marcas dead_db_schema en Redis que impiden resolve_company_db / login. "
        "Opcionalmente verifica conexión tenant."
    )

    def add_arguments(self, parser):
        parser.add_argument(
            "--list",
            action="store_true",
            help="Lista esquemas marcados en Redis/proceso.",
        )
        parser.add_argument(
            "--all",
            action="store_true",
            help="Limpia todas las marcas (usar con cuidado en prod).",
        )
        parser.add_argument(
            "--empresa-id",
            type=int,
            help="ID SuscriptorEmpresa; limpia su bd_schema.",
        )
        parser.add_argument(
            "--schema",
            type=str,
            help="Nombre físico PostgreSQL (bd_schema).",
        )
        parser.add_argument(
            "--verify",
            action="store_true",
            help="Tras limpiar, llama resolve_company_db_alias y SELECT 1.",
        )

    def handle(self, *args, **options):
        if options["list"]:
            schemas = list(iter_dead_db_schemas_from_cache())
            if not schemas:
                self.stdout.write("No hay marcas dead_db_schema en cache.")
                return
            for name in schemas:
                self.stdout.write(name)
            return

        targets: list[str] = []

        if options["all"]:
            cleared = clear_all_dead_db_schema_marks()
            self.stdout.write(
                self.style.SUCCESS(
                    f"Marcas retiradas (memoria): {len(cleared)} esquema(s)."
                )
            )
            if options["empresa_id"] or options["schema"]:
                raise CommandError("No combine --all con --empresa-id o --schema.")
            if options["verify"]:
                self.stdout.write(
                    self.style.WARNING(
                        "--verify con --all omitido (sin lista fija de empresas)."
                    )
                )
            return

        if options["schema"]:
            targets.append(options["schema"].strip())
        if options["empresa_id"]:
            empresa = (
                SuscriptorEmpresa.objects.using("default")
                .filter(pk=options["empresa_id"])
                .only("id", "bd_schema")
                .first()
            )
            if not empresa or not (empresa.bd_schema or "").strip():
                raise CommandError(
                    f"Empresa id={options['empresa_id']} sin bd_schema en default."
                )
            targets.append(empresa.bd_schema.strip())

        if not targets:
            raise CommandError("Indique --list, --all, --empresa-id o --schema.")

        for schema in dict.fromkeys(targets):
            was_dead = is_db_schema_dead(schema)
            clear_db_schema_dead(schema)
            self.stdout.write(
                f"Limpiado dead_db_schema:{schema} (estaba marcado: {was_dead})"
            )
            if options["verify"]:
                self._verify_empresa_schema(schema, options.get("empresa_id"))

    def _verify_empresa_schema(self, schema: str, empresa_id: int | None) -> None:
        from ewoa.core.services.company_db_resolver import resolve_company_db_alias

        eid = empresa_id
        if not eid:
            empresa = (
                SuscriptorEmpresa.objects.using("default")
                .filter(bd_schema=schema)
                .only("id")
                .first()
            )
            eid = empresa.id if empresa else None
        if not eid:
            self.stdout.write(
                self.style.WARNING(
                    f"Sin verify: no hay empresa con bd_schema={schema} en default."
                )
            )
            return
        alias = resolve_company_db_alias(int(eid))
        if not alias:
            raise CommandError(
                f"verify falló: resolve_company_db_alias({eid}) sin alias."
            )
        from django.db import connections

        with connections[alias].cursor() as cursor:
            cursor.execute("SELECT 1;")
        self.stdout.write(
            self.style.SUCCESS(
                f"verify OK empresa_id={eid} alias={alias} schema={schema}"
            )
        )
