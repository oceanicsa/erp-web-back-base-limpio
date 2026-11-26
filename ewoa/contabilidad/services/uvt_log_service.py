"""Registro de logs manuales para operaciones UVT."""

from __future__ import annotations

from typing import Any, Dict, Optional

from django.contrib.auth.models import AbstractUser

from ewoa.audit.utils import create_log_manual


class UvtLogService:
    ORIGEN = "UVTs"

    @staticmethod
    def _payload_base(user: AbstractUser, id_uvt: int) -> Dict[str, Any]:
        return {
            "origen": UvtLogService.ORIGEN,
            "usuario_id": getattr(user, "id", None),
            "id_uvt": id_uvt,
        }

    @staticmethod
    def registrar_creacion(
        request,
        *,
        id_uvt: int,
        valores: Dict[str, Any],
    ) -> None:
        if request is None:
            return
        additional_data = UvtLogService._payload_base(request.user, id_uvt)
        additional_data["valores_creados"] = valores
        create_log_manual(
            request,
            f"Crear UVT (id={id_uvt})",
            additional_data=additional_data,
        )

    @staticmethod
    def registrar_modificacion(
        request,
        *,
        id_uvt: int,
        valores_anteriores: Dict[str, Any],
        valores_nuevos: Dict[str, Any],
    ) -> None:
        if request is None:
            return
        additional_data = UvtLogService._payload_base(request.user, id_uvt)
        additional_data["valores_anteriores"] = valores_anteriores
        additional_data["valores_nuevos"] = valores_nuevos
        create_log_manual(
            request,
            f"Modificar UVT (id={id_uvt})",
            additional_data=additional_data,
        )

    @staticmethod
    def registrar_eliminacion(
        request,
        *,
        id_uvt: int,
        valores_eliminados: Dict[str, Any],
    ) -> None:
        if request is None:
            return
        additional_data = UvtLogService._payload_base(request.user, id_uvt)
        additional_data["valores_eliminados"] = valores_eliminados
        create_log_manual(
            request,
            f"Eliminar UVT (id={id_uvt})",
            additional_data=additional_data,
        )
