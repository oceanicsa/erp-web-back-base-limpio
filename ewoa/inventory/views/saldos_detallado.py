"""
Views para el informe de Saldos Detallados.

Endpoints:
    GET /api/inventario/saldos-detallado-export/pdf
    GET /api/inventario/saldos-detallado-export/excel
"""

from django.utils.translation import gettext as _

import logging

from rest_framework import status, viewsets
from rest_framework.decorators import action
from rest_framework.permissions import DjangoModelPermissions
from rest_framework.response import Response

from ewoa.inventory.services.saldos_detallado_excel_service import (
    SaldosDetalladoExcelService,
)
from ewoa.inventory.services.saldos_detallado_service import (
    SaldosDetalladoParamsDTO,
    SaldosDetalladoService,
)
from ewoa.users.utils import resolve_tenant_bodega_id_for_user
from ewoa.utils.permissions import get_dynamic_permissions
from ewoa.utils.request_parsers import (
    parse_bool_param,
    parse_bodegas_ids_param,
    parse_int_list_param,
    parse_int_param,
    parse_str_param,
)

logger = logging.getLogger(__name__)

# Métodos de valorización válidos para el informe
METODOS_VALORIZACION = ("costo_promedio", "costo_ultimo")


def _usuario_puede_elegir_bodegas(user) -> bool:
    return bool(
        getattr(user, "is_superuser", False) or getattr(user, "is_staff", False)
    )


def _resolver_bodegas_ids_informe(user, bodegas_ids: list) -> list:
    if _usuario_puede_elegir_bodegas(user):
        return bodegas_ids or []
    bodega_id = resolve_tenant_bodega_id_for_user(user)
    if not bodega_id:
        raise ValueError(
            "No tiene un punto de venta asignado para consultar saldos detallados."
        )
    return [bodega_id]


def _parse_saldos_detallado_params(request) -> dict:
    """
    Parsea los query params del request para Saldos Detallados.

    Returns:
        Diccionario con todos los parámetros parseados y tipados.
    """
    q = request.query_params

    incluir_costos = parse_bool_param(q, "incluir_costos", True)
    if incluir_costos is None:
        incluir_costos = True

    return {
        "option_key": parse_str_param(q, "option-key", ""),
        "fecha_corte": parse_str_param(q, "fecha_corte"),
        "bodegas_ids": parse_bodegas_ids_param(q),
        "metodo_valorizacion": parse_str_param(
            q, "metodo_valorizacion", "costo_promedio"
        ),
        "producto_id": parse_int_param(q, "producto_id"),
        "grupos_ids": parse_int_list_param(q, "grupo_ids"),
        "subgrupos_ids": parse_int_list_param(q, "subgrupo_ids"),
        "tipos_inventarios_ids": parse_int_list_param(q, "tipo_inventario_ids"),
        "unidades_medida_ids": parse_int_list_param(q, "unidad_medida_ids"),
        "incluir_sin_existencias": bool(
            parse_bool_param(q, "incluir_sin_existencias", False)
        ),
        "incluir_separado": bool(parse_bool_param(q, "incluir_separado", False)),
        "incluir_costos": bool(incluir_costos),
    }


def _build_params_dto(request) -> SaldosDetalladoParamsDTO:
    params = _parse_saldos_detallado_params(request)

    if not params["fecha_corte"]:
        raise ValueError(_("El parámetro 'fecha_corte' es requerido"))

    params["bodegas_ids"] = _resolver_bodegas_ids_informe(
        request.user, params["bodegas_ids"]
    )
    if not params["bodegas_ids"]:
        raise ValueError(_("Debe seleccionar al menos un punto de venta"))

    metodo = params["metodo_valorizacion"]
    if params["incluir_costos"]:
        if metodo not in METODOS_VALORIZACION:
            raise ValueError(
                "Método de valorización no válido. Opciones: "
                f"{', '.join(METODOS_VALORIZACION)}"
            )
    else:
        metodo = metodo if metodo in METODOS_VALORIZACION else "costo_ultimo"

    return SaldosDetalladoParamsDTO(
        fecha_corte=params["fecha_corte"],
        bodegas_ids=params["bodegas_ids"],
        metodo_valorizacion=metodo,
        producto_id=params["producto_id"],
        grupos_ids=params["grupos_ids"],
        subgrupos_ids=params["subgrupos_ids"],
        tipos_inventarios_ids=params["tipos_inventarios_ids"],
        unidades_medida_ids=params["unidades_medida_ids"],
        incluir_sin_existencias=params["incluir_sin_existencias"],
        incluir_costos=params["incluir_costos"],
        incluir_separado=params["incluir_separado"],
        option_key=params["option_key"],
    )


class SaldosDetalladoExportView(viewsets.GenericViewSet):
    """
    Endpoint para exportar el informe de Saldos Detallados a PDF y Excel.

    GET /api/inventario/saldos-detallado-export/pdf
    GET /api/inventario/saldos-detallado-export/excel
    """

    permission_classes = [DjangoModelPermissions]

    @action(
        detail=False,
        methods=["get"],
        permission_classes=[
            get_dynamic_permissions(["inventory.view_producto"], methods=["GET"])
        ],
    )
    def pdf(self, request):
        """Genera y retorna el PDF del informe de Saldos Detallados."""
        try:
            params_dto = _build_params_dto(request)
            return SaldosDetalladoService.export_saldos_detallado_pdf(
                request=request,
                params=params_dto,
            )
        except ValueError as e:
            logger.warning("Error de validación en Saldos Detallados: %s", e)
            return Response({"error": str(e)}, status=status.HTTP_400_BAD_REQUEST)
        except Exception as e:
            logger.exception("Error generando Saldos Detallados PDF: %s", e)
            return Response(
                {"error": "Error interno al generar el reporte"},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR,
            )

    @action(
        detail=False,
        methods=["get"],
        permission_classes=[
            get_dynamic_permissions(["inventory.view_producto"], methods=["GET"])
        ],
    )
    def excel(self, request):
        """Genera y retorna el Excel del informe de Saldos Detallados."""
        try:
            params_dto = _build_params_dto(request)
            return SaldosDetalladoExcelService.export_saldos_detallado_excel(
                request=request,
                params=params_dto,
            )
        except ValueError as e:
            logger.warning("Error de validación en Saldos Detallados Excel: %s", e)
            return Response({"error": str(e)}, status=status.HTTP_400_BAD_REQUEST)
        except Exception as e:
            logger.exception("Error generando Saldos Detallados Excel: %s", e)
            return Response(
                {"error": "Error interno al generar el reporte"},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR,
            )
