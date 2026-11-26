"""Lógica de consulta UVT (réplica admin → tenant)."""

from __future__ import annotations

from decimal import Decimal
from typing import TYPE_CHECKING, Any, Dict, Optional

from django.contrib.auth import get_user_model

from ewoa.common.errors.errores_generales import AccionInvalidaError
from ewoa.contabilidad.errors.errores_uvt import (
    UvtNotFoundError,
    UvtPermissionError,
    UvtValidationError,
)
from ewoa.contabilidad.models.uvt import Uvt
from ewoa.contabilidad.serializers.uvt import UvtReadSerializer

if TYPE_CHECKING:
    from django.contrib.auth.models import AbstractUser

User = get_user_model()

PERMISO_CONSULTAR = "contabilidad.view_uvt"
PERMISO_EXPORTAR = "contabilidad.uvt_export"
PERMISO_IMPRIMIR = "contabilidad.uvt_print"


class UvtService:
    """Servicio de consulta de UVTs (solo lectura en tenant)."""

    @staticmethod
    def validar_permisos(usuario: "AbstractUser", accion: str) -> None:
        if not usuario.is_authenticated:
            raise UvtPermissionError()

        mapa = {
            "leer": PERMISO_CONSULTAR,
            "exportar": PERMISO_EXPORTAR,
            "imprimir": PERMISO_IMPRIMIR,
        }
        permiso = mapa.get(accion)
        if not permiso:
            raise AccionInvalidaError(accion)
        if not usuario.has_perm(permiso):
            raise UvtPermissionError()

    @staticmethod
    def _serializar(uvt: Uvt) -> Dict[str, Any]:
        return UvtReadSerializer(uvt).data

    @staticmethod
    def listar(
        usuario: "AbstractUser",
        *,
        anio: Optional[int] = None,
    ) -> Dict[str, Any]:
        UvtService.validar_permisos(usuario, "leer")
        qs = Uvt.objects.all().order_by("-anio")
        if anio is not None:
            qs = qs.filter(anio=anio)
        return {
            "message": "UVTs",
            "data": UvtReadSerializer(qs, many=True).data,
        }

    @staticmethod
    def obtener_por_id(usuario: "AbstractUser", uvt_id: int) -> Dict[str, Any]:
        UvtService.validar_permisos(usuario, "leer")
        try:
            uvt = Uvt.objects.get(id=uvt_id)
        except Uvt.DoesNotExist:
            raise UvtNotFoundError()
        return {
            "message": "UVT",
            "data": UvtService._serializar(uvt),
        }

    @staticmethod
    def obtener_valor_por_anio(anio: int) -> Optional[Decimal]:
        """
        Valor UVT del año fiscal. Sin fallback a otro año.
        None si no existe registro.
        """
        try:
            return Uvt.objects.get(anio=anio).valor
        except Uvt.DoesNotExist:
            return None

    @staticmethod
    def _parsear_anio(valor: Any) -> int:
        try:
            anio = int(valor)
        except (TypeError, ValueError):
            raise UvtValidationError() from None
        if anio < 1990 or anio > 2100:
            raise UvtValidationError()
        return anio
