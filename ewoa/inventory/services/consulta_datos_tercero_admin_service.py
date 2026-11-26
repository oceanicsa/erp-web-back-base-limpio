"""
Consulta DIAN sync para admin-back (GetAcquirer vía Faclatam).
"""

from __future__ import annotations

import logging
import time
from contextlib import contextmanager
from typing import Any, Iterator

from ewoa.common.models.tercero import TipoDeIdentificacion
from ewoa.core.middleware import (
    _thread_locals,
    clear_current_db_name,
    set_current_db_name,
)
from ewoa.core.services.company_db_resolver import get_company_db_name
from ewoa.inventory.services.faclatam_service import FaclatamService
from ewoa.inventory.views.faclatam import _encolar_consulta_datos_tercero_faclatam

logger = logging.getLogger(__name__)

POLL_INTERVAL_S = 0.4
MAX_POLLS = 40


@contextmanager
def _tenant_operacion_context(using_db: str) -> Iterator[None]:
    prev_force = getattr(_thread_locals, "force_default_db", False)
    _thread_locals.force_default_db = False
    set_current_db_name(using_db)
    try:
        yield
    finally:
        clear_current_db_name()
        _thread_locals.force_default_db = prev_force


class ConsultaDatosTerceroAdminError(Exception):
    def __init__(self, etapa: str, mensaje: str):
        super().__init__(mensaje)
        self.etapa = etapa
        self.mensaje = mensaje


def _resolver_tipo_por_uuid(db_name: str, tipo_uuid: str) -> TipoDeIdentificacion:
    try:
        return TipoDeIdentificacion.objects.using(db_name).get(uuid=tipo_uuid)
    except TipoDeIdentificacion.DoesNotExist as exc:
        raise ConsultaDatosTerceroAdminError(
            "tipo_identificacion", "Tipo de identificación no encontrado en el tenant."
        ) from exc


def consultar_datos_tercero_sync_admin(
    empresa_id: int,
    numero: str,
    tipo_identificacion_uuid: str,
) -> dict[str, Any]:
    db_name = get_company_db_name(empresa_id)
    if not db_name:
        raise ConsultaDatosTerceroAdminError(
            "empresa", f"No hay BD tenant para empresa {empresa_id}."
        )

    with _tenant_operacion_context(db_name):
        tipo = _resolver_tipo_por_uuid(db_name, tipo_identificacion_uuid)
        codigo_dian = (tipo.codigo_dian or "").strip()
        nit = "".join(ch for ch in str(numero) if ch.isdigit())[:10]
        if not nit:
            raise ConsultaDatosTerceroAdminError(
                "numero", "Número de identificación vacío."
            )

        encolado = _encolar_consulta_datos_tercero_faclatam(
            nit=nit,
            codigo_dian=codigo_dian,
            tipo_documento_id=tipo.id,
            company_id=empresa_id,
        )
        peticion_id = int(encolado.get("id") or encolado.get("peticion_id") or 0)
        if peticion_id <= 0:
            raise ConsultaDatosTerceroAdminError(
                "faclatam", "No se pudo encolar la consulta DIAN."
            )

        for _ in range(MAX_POLLS):
            estado = FaclatamService.consultar_estado(peticion_id)
            respuesta = estado.get("respuesta") or {}
            datos = respuesta.get("datos_tercero")
            if isinstance(datos, dict) and datos:
                return {
                    "datos_tercero": datos,
                    "peticion_id": peticion_id,
                    "origen_sugerido": "dian",
                }
            st = estado.get("estado")
            if st in ("ERROR", "TIMEOUT", "COMPLETADO"):
                break
            time.sleep(POLL_INTERVAL_S)

    raise ConsultaDatosTerceroAdminError(
        "timeout",
        "No encontramos datos en la DIAN o la consulta expiró.",
    )
