"""
Descarga calendario publicado del admin e importa en la BD tenant.
"""

from __future__ import annotations

import requests
from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from ewoa.calendario_tributario.models import CtuCalendarioAnio
from ewoa.calendario_tributario.services.calendario_json_io import (
    importar_calendario_json,
)
from ewoa.core.middleware import clear_current_db_name, set_current_db_name
from ewoa.core.services.company_db_resolver import get_company_db_name


class Command(BaseCommand):
    help = (
        "GET /api/internal/calendario-tributario/<anio>/ en admin "
        "e importa en ctu_* (publicado=True) en la BD de la empresa."
    )

    def add_arguments(self, parser):
        parser.add_argument("anio", type=int, help="Año del calendario")
        parser.add_argument(
            "empresa_id",
            type=int,
            help="ID SuscriptorEmpresa (BD tenant empresa_<id>).",
        )

    def handle(self, *args, **options):
        anio = int(options["anio"])
        empresa_id = int(options["empresa_id"])
        db_alias = get_company_db_name(empresa_id)
        if not db_alias:
            raise CommandError(
                f"No existe SuscriptorEmpresa id={empresa_id} o sin BD tenant."
            )

        base = (settings.ADMIN_API_BASE_URL or "").rstrip("/")
        token = (settings.ADMIN_SERVICE_TOKEN or "").strip()
        if not base or not token:
            raise CommandError(
                "Configure ADMIN_API_BASE_URL y ADMIN_SERVICE_TOKEN en el entorno."
            )
        url = f"{base}/api/internal/calendario-tributario/{anio}/"
        resp = requests.get(
            url,
            headers={"X-Erp-Service-Token": token},
            timeout=120,
        )
        if resp.status_code != 200:
            raise CommandError(f"Admin respondió HTTP {resp.status_code}: {resp.text}")
        data = resp.json()
        if not isinstance(data, dict):
            raise CommandError("Respuesta del admin no es un objeto JSON.")

        self.stdout.write(
            f"Importando calendario {anio} en {db_alias} (empresa id={empresa_id})…"
        )
        try:
            set_current_db_name(db_alias)
            with transaction.atomic(using=db_alias):
                cal, _ = CtuCalendarioAnio.objects.using(db_alias).get_or_create(
                    anio=anio,
                )
                importar_calendario_json(cal, data, reemplazar=True)
        finally:
            clear_current_db_name()

        self.stdout.write(
            self.style.SUCCESS(
                f"Calendario {anio} importado y publicado en {db_alias}."
            )
        )
