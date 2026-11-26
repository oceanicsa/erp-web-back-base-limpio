"""Consulta de conceptos de retención (réplica admin → tenant, solo lectura)."""

from __future__ import annotations

from decimal import Decimal
from typing import TYPE_CHECKING, Any, Dict, Optional

from django.contrib.auth import get_user_model
from django.db.models import QuerySet

from ewoa.common.errors.errores_generales import AccionInvalidaError
from ewoa.contabilidad.errors.errores_concepto_retencion import (
    ConceptoRetencionNotFoundError,
    ConceptoRetencionPermissionError,
)
from ewoa.contabilidad.models.concepto_retencion import ConceptoRetencion
from ewoa.contabilidad.models.uvt import Uvt
from ewoa.contabilidad.serializers.concepto_retencion import (
    ConceptoRetencionReadSerializer,
)

if TYPE_CHECKING:
    from django.contrib.auth.models import AbstractUser

User = get_user_model()

PERMISO_CONSULTAR = "contabilidad.view_conceptoretencion"
PERMISO_EXPORTAR = "contabilidad.conceptoretencion_export"
PERMISO_IMPRIMIR = "contabilidad.conceptoretencion_print"


class ConceptoRetencionService:
    """Servicio de consulta del catálogo oficial de retenciones."""

    @staticmethod
    def validar_permisos(usuario: "AbstractUser", accion: str) -> None:
        if not usuario.is_authenticated:
            raise ConceptoRetencionPermissionError()

        mapa = {
            "leer": PERMISO_CONSULTAR,
            "exportar": PERMISO_EXPORTAR,
            "imprimir": PERMISO_IMPRIMIR,
        }
        permiso = mapa.get(accion)
        if not permiso:
            raise AccionInvalidaError(accion)
        if not usuario.has_perm(permiso):
            raise ConceptoRetencionPermissionError()

    @staticmethod
    def queryset_filtrado(
        *,
        anio: Optional[int] = None,
        concepto: Optional[str] = None,
    ) -> QuerySet:
        qs = ConceptoRetencion.objects.all().order_by("-anio", "concepto")
        if anio is not None:
            qs = qs.filter(anio=anio)
        if concepto and concepto.strip():
            qs = qs.filter(concepto__icontains=concepto.strip())
        return qs

    @staticmethod
    def _uvt_por_anio(qs: QuerySet) -> Dict[int, Decimal]:
        """Batch UVT para listados (una query por los años del queryset)."""
        anios = {a for a in qs.values_list("anio", flat=True) if a is not None}
        if not anios:
            return {}
        return {
            int(row.anio): row.valor
            for row in Uvt.objects.filter(anio__in=anios).only("anio", "valor")
        }

    @staticmethod
    def _uvt_map_de_anio(anio: int) -> Dict[int, Decimal]:
        """Una lectura UVT para detalle por id."""
        try:
            valor = Uvt.objects.only("anio", "valor").get(anio=anio).valor
        except Uvt.DoesNotExist:
            return {}
        return {int(anio): valor}

    @staticmethod
    def listar(
        usuario: "AbstractUser",
        *,
        anio: Optional[int] = None,
        concepto: Optional[str] = None,
    ) -> Dict[str, Any]:
        ConceptoRetencionService.validar_permisos(usuario, "leer")
        qs = ConceptoRetencionService.queryset_filtrado(anio=anio, concepto=concepto)
        uvt_map = ConceptoRetencionService._uvt_por_anio(qs)
        return {
            "message": "Conceptos de retención",
            "data": ConceptoRetencionReadSerializer(
                qs, many=True, context={"uvt_por_anio": uvt_map}
            ).data,
        }

    @staticmethod
    def obtener_por_id(usuario: "AbstractUser", concepto_id: int) -> Dict[str, Any]:
        ConceptoRetencionService.validar_permisos(usuario, "leer")
        try:
            obj = ConceptoRetencion.objects.get(id=concepto_id)
        except ConceptoRetencion.DoesNotExist:
            raise ConceptoRetencionNotFoundError()
        uvt_map = ConceptoRetencionService._uvt_map_de_anio(obj.anio)
        return {
            "message": "Concepto de retención",
            "data": ConceptoRetencionReadSerializer(
                obj, context={"uvt_por_anio": uvt_map}
            ).data,
        }
