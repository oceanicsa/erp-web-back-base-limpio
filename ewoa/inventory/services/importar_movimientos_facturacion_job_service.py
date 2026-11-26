"""Ejecución en segundo plano de importación movimientos de facturación."""

from __future__ import annotations

import logging
import threading
from typing import Any, Dict, Optional

from django.contrib.auth import get_user_model
from django.db import transaction
from django.utils import timezone

from ewoa.core.middleware import clear_current_db_name, set_current_db_name
from ewoa.core.services.company_db_resolver import get_company_db_name
from ewoa.core.services.notification_service import enviar_notificacion_usuario
from ewoa.core.tenant_transaction import resolve_tenant_db_alias
from ewoa.inventory.models.importar_movimientos_job import (
    EstadoImportarMovimientosJob,
    ImportarMovimientosFacturacionJob,
)
from ewoa.inventory.services.documento_services import DocumentoService
from ewoa.inventory.services.importar_movimientos_facturacion_service import (
    ImportarMovimientosFacturacionError,
    ImportarMovimientosFacturacionService,
)

logger = logging.getLogger(__name__)

EVENTO_WS_IMPORTACION = "importacion_movimientos_facturacion"


def _serializar_job(job: ImportarMovimientosFacturacionJob) -> Dict[str, Any]:
    payload: Dict[str, Any] = {
        "job_id": str(job.id),
        "estado": job.estado,
        "tipo_documento_id": job.tipo_documento_id,
        "nombre_archivo": job.nombre_archivo_original,
        "creado_en": job.creado_en.isoformat() if job.creado_en else None,
        "finalizado_en": job.finalizado_en.isoformat() if job.finalizado_en else None,
    }
    if job.estado == EstadoImportarMovimientosJob.COMPLETADO and job.resultado:
        payload["resultado"] = job.resultado
    if job.estado == EstadoImportarMovimientosJob.ERROR:
        payload["mensaje_error"] = job.mensaje_error
    return payload


def _mensaje_notificacion(resultado: Dict[str, Any]) -> tuple[str, str, str]:
    creados = int(resultado.get("cant_creados") or 0)
    errores = int(resultado.get("cant_con_error") or 0)
    total = int(resultado.get("cant_documentos") or 0)
    if creados > 0 and errores == 0:
        return (
            "success",
            "Importación de movimientos finalizada",
            f"Se importaron {creados} de {total} documento(s).",
        )
    if creados > 0:
        return (
            "warning",
            "Importación de movimientos con advertencias",
            f"Importados {creados}; {errores} con error. Revise el Excel de errores.",
        )
    return (
        "error",
        "Importación de movimientos sin documentos creados",
        "Ningún documento se importó. Descargue el Excel de errores si está disponible.",
    )


def _notificar_usuario_fin(
    user_id: int,
    job_id: str,
    resultado: Optional[Dict[str, Any]],
    mensaje_error: str,
) -> None:
    if resultado is not None:
        nivel, titulo, mensaje = _mensaje_notificacion(resultado)
        archivo_errores = resultado.get("archivo_errores")
    else:
        nivel, titulo, mensaje = (
            "error",
            "Error en importación de movimientos",
            mensaje_error or "No fue posible completar la importación.",
        )
        archivo_errores = None

    enviar_notificacion_usuario(
        user_id,
        titulo,
        mensaje,
        nivel=nivel,
        evento=EVENTO_WS_IMPORTACION,
        job_id=job_id,
        archivo_errores=archivo_errores,
    )


def ejecutar_importacion_job(job_id: str, db_name: str, user_id: int) -> None:
    """Procesa el Excel del job (hilo en background)."""
    User = get_user_model()
    try:
        set_current_db_name(db_name)
        job = ImportarMovimientosFacturacionJob.objects.using(db_name).get(pk=job_id)
        if job.estado not in (
            EstadoImportarMovimientosJob.PENDIENTE,
            EstadoImportarMovimientosJob.PROCESANDO,
        ):
            return

        job.estado = EstadoImportarMovimientosJob.PROCESANDO
        job.save(update_fields=["estado", "actualizado_en"])

        user = User.objects.using(db_name).get(pk=user_id)
        with job.archivo.open("rb") as archivo_bin:
            resultado = ImportarMovimientosFacturacionService.procesar_archivo(
                user,
                job.tipo_documento_id,
                archivo_bin,
            )

        job.estado = EstadoImportarMovimientosJob.COMPLETADO
        job.resultado = resultado
        job.finalizado_en = timezone.now()
        job.save(
            update_fields=[
                "estado",
                "resultado",
                "finalizado_en",
                "actualizado_en",
            ]
        )
        _notificar_usuario_fin(user_id, str(job.id), resultado, "")
    except ImportarMovimientosFacturacionError as exc:
        detalle = exc.detail if hasattr(exc, "detail") else {}
        mensaje = detalle.get("message") if isinstance(detalle, dict) else str(exc)
        _marcar_job_error(job_id, db_name, mensaje or str(exc), user_id)
    except Exception as exc:
        logger.exception("Fallo job importación movimientos %s", job_id)
        _marcar_job_error(job_id, db_name, str(exc), user_id)
    finally:
        clear_current_db_name()


def _marcar_job_error(
    job_id: str, db_name: str, mensaje: str, user_id: int
) -> None:
    try:
        set_current_db_name(db_name)
        job = ImportarMovimientosFacturacionJob.objects.using(db_name).get(pk=job_id)
        job.estado = EstadoImportarMovimientosJob.ERROR
        job.mensaje_error = mensaje[:2000]
        job.finalizado_en = timezone.now()
        job.save(
            update_fields=[
                "estado",
                "mensaje_error",
                "finalizado_en",
                "actualizado_en",
            ]
        )
        _notificar_usuario_fin(user_id, str(job.id), None, mensaje)
    except Exception:
        logger.exception("No se pudo marcar error en job %s", job_id)
    finally:
        clear_current_db_name()


def _programar_ejecucion(job_id: str, db_name: str, user_id: int) -> None:
    def _lanzar() -> None:
        threading.Thread(
            target=ejecutar_importacion_job,
            kwargs={
                "job_id": job_id,
                "db_name": db_name,
                "user_id": user_id,
            },
            daemon=True,
            name=f"import-mov-fact-{job_id[:8]}",
        ).start()

    transaction.on_commit(_lanzar)


class ImportarMovimientosFacturacionJobService:
    @classmethod
    def iniciar(
        cls,
        user,
        tipo_documento_id: int,
        archivo,
        nombre_archivo: str,
    ) -> ImportarMovimientosFacturacionJob:
        DocumentoService.validate_permissions(user, "create")
        ImportarMovimientosFacturacionService.obtener_tipo_documento(
            user, tipo_documento_id
        )
        db_alias = resolve_tenant_db_alias(user)
        empresa_id = getattr(user, "empresa_id", None)
        db_name = get_company_db_name(empresa_id) or db_alias or "default"

        if (
            ImportarMovimientosFacturacionJob.objects.using(db_alias)
            .filter(
                usuario_id=user.id,
                estado__in=(
                    EstadoImportarMovimientosJob.PENDIENTE,
                    EstadoImportarMovimientosJob.PROCESANDO,
                ),
            )
            .exists()
        ):
            raise ImportarMovimientosFacturacionError(
                message="Ya tiene una importación en curso.",
                solution="Espere a que termine o consulte el estado antes de enviar otro archivo.",
                error_field="archivo",
            )

        job = ImportarMovimientosFacturacionJob(
            usuario_id=user.id,
            tipo_documento_id=tipo_documento_id,
            nombre_archivo_original=nombre_archivo or "",
            estado=EstadoImportarMovimientosJob.PENDIENTE,
        )
        job.archivo.save(nombre_archivo or "import.xlsx", archivo, save=False)
        job.save(using=db_alias)

        _programar_ejecucion(str(job.id), db_name, user.id)
        return job

    @classmethod
    def obtener_estado(cls, user, job_id: str) -> Dict[str, Any]:
        db_alias = resolve_tenant_db_alias(user)
        job = ImportarMovimientosFacturacionJob.objects.using(db_alias).get(pk=job_id)
        if job.usuario_id != user.id:
            raise ImportarMovimientosFacturacionError(
                message="No tiene permiso para consultar esta importación.",
                error_field="job_id",
            )
        return _serializar_job(job)
