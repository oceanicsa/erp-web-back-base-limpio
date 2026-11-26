"""
Activa usa_proceso_diario para tenants con uso POS (migración unificación §10).

Uso (tenant actual en shell):
  python manage_prod.py migrar_proceso_diario_unificacion
  python manage_prod.py migrar_proceso_diario_unificacion --dry-run
  python manage_prod.py migrar_proceso_diario_unificacion --database <alias>
"""

from __future__ import annotations

from django.core.management.base import BaseCommand

from ewoa.pos.services.migracion_proceso_diario_service import (
    DIAS_VENTANA_USO_POS,
    MigracionProcesoDiarioService,
)


class Command(BaseCommand):
    help = "Migración: flags proceso diario según uso POS (doc técnico §10)."

    def add_arguments(self, parser):
        parser.add_argument(
            "--dry-run",
            action="store_true",
            help="Solo muestra qué haría sin guardar.",
        )
        parser.add_argument(
            "--dias",
            type=int,
            default=DIAS_VENTANA_USO_POS,
            help="Ventana de uso POS en días (default 90).",
        )
        parser.add_argument(
            "--database",
            default="default",
            help="Alias de base de datos del tenant (default: default).",
        )

    def handle(self, *args, **options):
        servicio = MigracionProcesoDiarioService(using=options["database"])
        resultado = servicio.ejecutar(
            dry_run=bool(options["dry_run"]),
            dias=int(options["dias"] or DIAS_VENTANA_USO_POS),
        )
        self.stdout.write(
            f"{resultado.motivo} usa_proceso_diario={resultado.usa_proceso_diario} "
            f"tipo_operacion={resultado.tipo_operacion} "
            f"dia_abierto={resultado.dia_abierto} "
            f"uso_pos_reciente={resultado.uso_pos_reciente}"
        )
        if resultado.aplicado:
            self.stdout.write(self.style.SUCCESS("Migración aplicada."))
        elif options["dry_run"]:
            self.stdout.write("Dry-run: no se guardaron cambios.")
