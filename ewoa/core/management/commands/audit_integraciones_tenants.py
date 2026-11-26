"""Audita tablas de integraciones en BDs tenant (Conexiones / mensajes).

Uso:
    python manage_prod.py audit_integraciones_tenants
    python manage_prod.py audit_integraciones_tenants 516
"""

from __future__ import annotations

from django.core.management.base import BaseCommand
from django.db import connections
from django.db.utils import OperationalError

from ewoa.core.models.suscriptor import SuscriptorEmpresa
from ewoa.core.services.company_db_resolver import get_company_db_name

TABLAS_CRITICAS = (
    "integracion_mensaje",
    "integracion_evento",
    "integracion_conexion",
)
TABLAS_FASE2 = (
    "integracion_conexion_destino",
    "integracion_conexion_campo",
)


class Command(BaseCommand):
    help = "Lista empresas cuyo tenant no tiene tablas de integraciones esperadas."

    def add_arguments(self, parser):
        parser.add_argument(
            "empresa_id",
            nargs="?",
            type=int,
            default=None,
            help="ID empresa; sin ID revisa todas las del catálogo.",
        )

    @staticmethod
    def _table_exists(db_alias: str, table_name: str) -> bool:
        with connections[db_alias].cursor() as cursor:
            cursor.execute(
                """
                SELECT EXISTS (
                    SELECT 1 FROM information_schema.tables
                    WHERE table_schema = current_schema()
                      AND table_name = %s
                )
                """,
                [table_name],
            )
            return bool(cursor.fetchone()[0])

    @staticmethod
    def _ensure_alias(empresa_id: int) -> str | None:
        db_alias = f"empresa_{empresa_id}"
        from django.conf import settings

        if db_alias not in settings.DATABASES:
            if not get_company_db_name(empresa_id):
                return None
        return db_alias

    def _missing_tables(self, db_alias: str) -> list[str]:
        todas = TABLAS_CRITICAS + TABLAS_FASE2
        return [t for t in todas if not self._table_exists(db_alias, t)]

    def _audit_one(self, empresa_id: int) -> dict:
        db_alias = self._ensure_alias(empresa_id)
        if not db_alias:
            return {
                "empresa_id": empresa_id,
                "ok": False,
                "error": "sin_bd",
                "missing": [],
            }
        try:
            missing = self._missing_tables(db_alias)
        except OperationalError as exc:
            return {
                "empresa_id": empresa_id,
                "ok": False,
                "error": str(exc)[:120],
                "missing": [],
            }
        critico = [t for t in missing if t in TABLAS_CRITICAS]
        return {
            "empresa_id": empresa_id,
            "ok": len(critico) == 0,
            "missing": missing,
            "error": None,
        }

    def handle(self, *args, **options):
        empresa_id = options["empresa_id"]
        if empresa_id is not None:
            ids = [empresa_id]
        else:
            ids = list(
                SuscriptorEmpresa.objects.using("default")
                .order_by("id")
                .values_list("id", flat=True)
            )

        ok_count = 0
        fail: list[dict] = []

        for eid in ids:
            row = self._audit_one(eid)
            if row.get("error") == "sin_bd":
                self.stdout.write(
                    self.style.WARNING(f"empresa {eid}: omitida (sin BD)")
                )
                continue
            if row.get("error"):
                self.stdout.write(
                    self.style.ERROR(f"empresa {eid}: conexión falló — {row['error']}")
                )
                fail.append(row)
                continue
            if row["ok"]:
                ok_count += 1
                if options["verbosity"] >= 2:
                    self.stdout.write(self.style.SUCCESS(f"empresa {eid}: OK"))
            else:
                miss = ", ".join(row["missing"]) or "?"
                self.stdout.write(self.style.ERROR(f"empresa {eid}: FALTA {miss}"))
                fail.append(row)

        self.stdout.write(
            f"Resumen: {ok_count} OK con tablas críticas, "
            f"{len(fail)} con problemas, {len(ids)} revisadas."
        )
        if fail:
            sin_conexion = [
                r["empresa_id"]
                for r in fail
                if "integracion_conexion" in r.get("missing", [])
            ]
            if sin_conexion:
                self.stdout.write(
                    self.style.WARNING(
                        "Sin integracion_conexion: "
                        + ", ".join(str(x) for x in sin_conexion)
                    )
                )
            raise SystemExit(1)
