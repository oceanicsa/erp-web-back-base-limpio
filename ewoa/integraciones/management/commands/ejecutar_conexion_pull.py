"""Ejecuta una conexión pull (entrada) contra API externa."""

from __future__ import annotations

import uuid

from django.core.management.base import BaseCommand

from ewoa.integraciones.errors.errores_integracion import IntegracionError
from ewoa.integraciones.services.conexion_admin_service import (
    IntegracionConexionAdminService,
)


class Command(BaseCommand):
    help = "Pull manual: lee API externa y aplica registros en el tenant."

    def add_arguments(self, parser):
        parser.add_argument("--empresa", type=int, required=True)
        parser.add_argument("--conexion", type=str, required=True)

    def handle(self, *args, **options):
        empresa_id = options["empresa"]
        conexion_id = uuid.UUID(str(options["conexion"]))
        try:
            data = IntegracionConexionAdminService.ejecutar_pull_manual(
                empresa_id=empresa_id,
                conexion_id=conexion_id,
                usuario_id=None,
            )
        except IntegracionError as exc:
            self.stderr.write(f"{exc.code}: {exc.message}")
            raise SystemExit(1) from exc
        self.stdout.write(
            self.style.SUCCESS(
                f"{data['codigo']} resultado={data['resultado']} "
                f"ok={data['exitosos']}/{data['total']}"
            )
        )
