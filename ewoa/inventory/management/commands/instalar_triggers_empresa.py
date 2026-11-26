"""
Instala todos los triggers y procedimientos almacenados en la BD de una empresa.
Para usar cuando el admin crea la BD: así la empresa queda con los mismos objetos
que cuando el ERP arranca (fn_verificar_totales_documentos_detalle, triggers de saldos, etc.).

Uso:
    python manage.py instalar_triggers_empresa 10
    python manage.py instalar_triggers_empresa
"""

from django.core.management import call_command
from django.core.management.base import BaseCommand, CommandError
from django.db import connections

from ewoa.core.models.suscriptor import SuscriptorEmpresa
from ewoa.core.services.company_db_resolver import get_company_db_name


class Command(BaseCommand):
    help = (
        "Instala triggers y procedimientos en la BD de empresas. "
        "Sin argumentos: todas las empresas (desde SuscriptorEmpresa). "
        "Con ID: solo esa empresa. "
        "Requiere que default sea la BD del admin (ADMIN_POSTGRES_* o similar)."
    )

    def add_arguments(self, parser):
        parser.add_argument(
            "empresa_id",
            nargs="?",
            type=int,
            default=None,
            help="ID de SuscriptorEmpresa (ej.: 10). Si no se pasa, procesa todas.",
        )

    def _obtener_ids_empresas(self):
        return list(
            SuscriptorEmpresa.objects.using("default").values_list("id", flat=True)
        )

    def _instalar_triggers_en_empresa(self, empresa_id, verbosity):
        db_alias = get_company_db_name(empresa_id)
        if not db_alias:
            self.stderr.write(
                self.style.ERROR(
                    f"No existe SuscriptorEmpresa con id={empresa_id} o no se pudo resolver la BD"
                )
            )
            return False

        self.stdout.write(
            f"Instalando triggers en BD: {db_alias} (empresa {empresa_id})"
        )

        for cmd_name in [
            "instalar_trigger_saldos",
            "instalar_trigger_saldos_cxc",
            "instalar_trigger_saldos_cxp",
            "instalar_trigger_saldos_contables",
            "instalar_trigger_verificacion_saldos_contables",
            "instalar_trigger_verificacion_saldos",
            "instalar_trigger_verificar_totales",
            "instalar_trigger_verificar_saldos_cxc",
            "instalar_trigger_verificar_saldos_cxp",
        ]:
            self.stdout.write(f"  - {cmd_name}...")
            try:
                call_command(cmd_name, database=db_alias, verbosity=verbosity)
            except Exception as exc:  # noqa: BLE001
                raise CommandError(
                    f"Falló {cmd_name} para la empresa {empresa_id} ({db_alias}): {exc}"
                ) from exc
            finally:
                if db_alias in connections:
                    connections[db_alias].close()

        self.stdout.write(
            self.style.SUCCESS(f"Triggers y procedimientos instalados en {db_alias}.")
        )
        return True

    def handle(self, *args, **options):
        empresa_id = options["empresa_id"]
        verbosity = options["verbosity"]

        if empresa_id is not None:
            if not self._instalar_triggers_en_empresa(empresa_id, verbosity):
                raise CommandError(
                    f"No se pudieron instalar los triggers para la empresa {empresa_id}."
                )
            return

        ids = self._obtener_ids_empresas()
        if not ids:
            self.stdout.write(
                self.style.WARNING("No hay empresas en SuscriptorEmpresa (BD default).")
            )
            return

        self.stdout.write(f"Instalando triggers en {len(ids)} empresa(s): {ids}")
        ok_count = 0
        fail_count = 0
        for eid in ids:
            self.stdout.write(f"--- Empresa {eid} ---")
            try:
                if self._instalar_triggers_en_empresa(eid, verbosity):
                    ok_count += 1
                else:
                    fail_count += 1
            except Exception as exc:  # noqa: BLE001
                fail_count += 1
                self.stderr.write(
                    self.style.ERROR(
                        f"Error instalando triggers en empresa {eid}: {exc}"
                    )
                )

        self.stdout.write(
            self.style.SUCCESS(
                f"Triggers instalados en {ok_count}/{len(ids)} empresa(s)."
            )
        )
        if fail_count:
            self.stdout.write(
                self.style.ERROR(
                    f"Falló la instalación en {fail_count} empresa(s). Revise el log."
                )
            )
            raise CommandError(
                f"Instalación incompleta: {fail_count} de {len(ids)} empresa(s) con error."
            )
