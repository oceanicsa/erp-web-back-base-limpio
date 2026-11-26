"""Ejecución del cron de correo factura compra (candado + recorrido)."""

from __future__ import annotations

import fcntl
import logging
from contextlib import contextmanager
from pathlib import Path
from typing import Dict, Iterator, Optional

from django.contrib.auth import get_user_model

from ewoa.core.middleware import clear_current_db_name, set_current_db_name
from ewoa.core.models.suscriptor import SuscriptorEmpresa
from ewoa.core.services.company_db_resolver import CompanyDbResolver
from ewoa.inventory.models.correo_factura_compra import CorreoFacturaCompraConfig
from ewoa.inventory.services.correo_factura_compra.procesador_service import (
    CorreoFacturaProcesadorService,
)

logger = logging.getLogger(__name__)
User = get_user_model()

CRON_LOCK_PATH = Path("/tmp/erp-procesar-correos-fc.lock")


class CorreoFacturaCompraCronBusy(Exception):
    """Otra instancia del cron ya está en ejecución."""


@contextmanager
def correo_fc_cron_lock():
    CRON_LOCK_PATH.parent.mkdir(parents=True, exist_ok=True)
    lock_file = open(CRON_LOCK_PATH, "w", encoding="utf-8")
    try:
        fcntl.flock(lock_file.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        lock_file.close()
        raise CorreoFacturaCompraCronBusy()
    try:
        yield
    finally:
        fcntl.flock(lock_file.fileno(), fcntl.LOCK_UN)
        lock_file.close()


class CorreoFacturaCompraCronRunner:
    @staticmethod
    def iter_empresas_candidatas(
        empresa_id: Optional[int],
        legacy_all_active: bool,
    ) -> Iterator[SuscriptorEmpresa]:
        qs = SuscriptorEmpresa.objects.using("default").filter(activo=True)
        if empresa_id is not None:
            qs = qs.filter(id=empresa_id)
        elif not legacy_all_active:
            qs = qs.filter(correo_fc_buzon_activo=True)
        return qs.only("id").iterator()

    @staticmethod
    def _superusuario_tenant() -> Optional[User]:
        return (
            User.objects.filter(is_superuser=True, is_active=True)
            .order_by("id")
            .first()
        )

    @classmethod
    def procesar(
        cls,
        empresa_id: Optional[int] = None,
        legacy_all_active: bool = False,
    ) -> Dict[str, int]:
        total = {"procesados": 0, "descartados": 0, "errores": 0}
        for empresa in cls.iter_empresas_candidatas(empresa_id, legacy_all_active):
            try:
                CompanyDbResolver.resolve_company_db(empresa.id)
                set_current_db_name(f"empresa_{empresa.id}")

                if not CorreoFacturaCompraConfig.objects.filter(activo=True).exists():
                    continue

                user = cls._superusuario_tenant()
                if not user:
                    logger.warning(
                        "Correo FC: empresa %s sin superusuario activo.", empresa.id
                    )
                    continue

                resumen = CorreoFacturaProcesadorService.procesar_tenant(
                    empresa_id=empresa.id,
                    user=user,
                )
                for key in total:
                    total[key] += resumen.get(key, 0)
            except Exception:
                logger.exception("Correo FC falló empresa=%s", empresa.id)
            finally:
                clear_current_db_name()
        return total
