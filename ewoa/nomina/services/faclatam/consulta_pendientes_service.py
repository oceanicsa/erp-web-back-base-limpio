"""
Reconsulta DIAN por zipkey (paridad IPC 6 intentos vía cola).
"""

from __future__ import annotations

from typing import Any, Dict, Optional

from ewoa.nomina.models import NominaElectronicaLog
from ewoa.nomina.models.nomina_electronica import (
    EstadoEnvioNelChoices,
    NominaElectronica,
)
from ewoa.nomina.services.faclatam.consulta_service import NominaFaclatamConsultaService
from ewoa.nomina.services.faclatam.cune_scraper import scrap_cune_catalogo_dian

MAX_CONSULTAS_ZIP = 6
LOG_PREFIJO_CONSULTA_ZIP = "Consulta zipkey encolada"
LOG_PREFIJO_CONSULTA_CUNE = "Consulta CUNE encolada"


def _contar_logs(doc: NominaElectronica, *, prefijo: str, using_db: str) -> int:
    return (
        NominaElectronicaLog.objects.using(using_db)
        .filter(nomina_electronica=doc, observaciones__startswith=prefijo)
        .count()
    )


def encolar_consulta_zip_si_aplica(
    doc: NominaElectronica,
    *,
    company_id: int,
    using_db: str,
) -> Optional[Dict[str, Any]]:
    if doc.estado_envio != EstadoEnvioNelChoices.PENDIENTE_AUTORIZACION:
        return None
    if not (doc.trackid or "").strip():
        return None
    if _contar_logs(doc, prefijo=LOG_PREFIJO_CONSULTA_ZIP, using_db=using_db) >= (
        MAX_CONSULTAS_ZIP
    ):
        return None
    svc = NominaFaclatamConsultaService(company_id=company_id, using_db=using_db)
    result = svc.encolar_consulta_zipkey(doc, doc.trackid.strip())
    NominaElectronicaLog.objects.using(using_db).create(
        nomina_electronica=doc,
        observaciones=f"{LOG_PREFIJO_CONSULTA_ZIP} ({doc.trackid})",
    )
    return result


def encolar_consulta_cune_si_aplica(
    doc: NominaElectronica,
    *,
    company_id: int,
    using_db: str,
) -> Optional[Dict[str, Any]]:
    if not (doc.cune or "").strip():
        return None
    if _contar_logs(doc, prefijo=LOG_PREFIJO_CONSULTA_CUNE, using_db=using_db) >= (
        MAX_CONSULTAS_ZIP
    ):
        return None
    svc = NominaFaclatamConsultaService(company_id=company_id, using_db=using_db)
    result = svc.encolar_consulta_cune(doc, doc.cune.strip())
    NominaElectronicaLog.objects.using(using_db).create(
        nomina_electronica=doc,
        observaciones=f"{LOG_PREFIJO_CONSULTA_CUNE} ({doc.cune})",
    )
    return result


def _actualizar_cune_desde_scrap_dian(
    doc: NominaElectronica,
    *,
    using_db: str,
) -> None:
    token = (doc.cune or "").strip()
    if not token:
        return
    real = scrap_cune_catalogo_dian(token)
    if not real or real == token:
        return
    doc.cune = real
    doc.save(using=using_db, update_fields=["cune", "updated_at"])


def encolar_seguimiento_dian_tras_callback(
    doc: NominaElectronica,
    *,
    company_id: int,
    using_db: str,
    procesado_anteriormente: bool,
) -> None:
    if doc.estado_envio == EstadoEnvioNelChoices.ENVIADO_OK:
        return
    if procesado_anteriormente and doc.cune:
        _actualizar_cune_desde_scrap_dian(doc, using_db=using_db)
        encolar_consulta_cune_si_aplica(doc, company_id=company_id, using_db=using_db)
        return
    if doc.estado_envio == EstadoEnvioNelChoices.PENDIENTE_AUTORIZACION:
        encolar_consulta_zip_si_aplica(doc, company_id=company_id, using_db=using_db)


def listar_pendientes_autorizacion(*, using_db: str):
    return (
        NominaElectronica.objects.using(using_db)
        .filter(estado_envio=EstadoEnvioNelChoices.PENDIENTE_AUTORIZACION)
        .exclude(trackid="")
        .order_by("id")
    )


def procesar_lote_consultas_pendientes(
    *,
    company_id: int,
    using_db: str,
    limite: int = 50,
) -> int:
    encoladas = 0
    for doc in listar_pendientes_autorizacion(using_db=using_db)[:limite]:
        if encolar_consulta_zip_si_aplica(
            doc, company_id=company_id, using_db=using_db
        ):
            encoladas += 1
    return encoladas
