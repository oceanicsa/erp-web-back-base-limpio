"""
GET /api/pos/informe/kds-informe/       — JSON
GET /api/pos/informe/kds-informe/pdf/   — PDF (WeasyPrint)

Informe analítico de tiempos KDS (resumen por orden + tiempos por producto agrupados).
Parámetros vía query string (equivalente funcional al body descrito en especificación).
"""

from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView

from ewoa.pos.errors.errores_informe_kds import InformeKdsDatosError
from ewoa.pos.services.informe_kds_tiempos_service import (
    InformeKdsParams,
    InformeKdsTiemposService,
)
from ewoa.utils.permissions import get_dynamic_permissions
from ewoa.utils.request_parsers import (
    parse_int_list_param,
    parse_int_param,
    parse_str_param,
)


def parse_informe_kds_params(query_params) -> InformeKdsParams:
    """
    Construye ``InformeKdsParams`` desde query string.
    Lanza ``InformeKdsDatosError`` si faltan fechas obligatorias.
    """
    q = query_params
    fecha_ini = parse_str_param(q, "fecha_inicial") or parse_str_param(q, "fecha_desde")
    fecha_fin = parse_str_param(q, "fecha_final") or parse_str_param(q, "fecha_hasta")
    secciones = parse_int_list_param(q, "kds_secciones")
    estados = parse_int_list_param(q, "estados_orden")
    if not estados:
        estados = None

    prod_list = parse_int_list_param(q, "productos")
    prod_uno = parse_int_param(q, "producto")
    producto_ids = prod_list[:] if prod_list else []
    if prod_uno is not None and prod_uno not in producto_ids:
        producto_ids.append(prod_uno)
    producto_ids = producto_ids or None

    if not fecha_ini or not fecha_fin:
        if not fecha_ini and not fecha_fin:
            missing_field = "fecha_inicial/fecha_final"
        elif not fecha_ini:
            missing_field = "fecha_inicial"
        else:
            missing_field = "fecha_final"
        raise InformeKdsDatosError(
            message="fecha_inicial y fecha_final son obligatorias.",
            solution="Envíe el rango completo con fecha_inicial/fecha_final o fecha_desde/fecha_hasta.",
            field=missing_field,
        )

    return InformeKdsParams(
        fecha_inicial=fecha_ini,
        fecha_final=fecha_fin,
        kds_secciones=secciones,
        estados_orden=estados,
        producto_ids=producto_ids,
    )


class InformeKdsInformeView(APIView):
    """
    Query (todos pueden ir en la URL):
        - fecha_inicial, fecha_final (YYYY-MM-DD), obligatorios.
          Alias aceptados: fecha_desde, fecha_hasta.
        - kds_secciones: IDs separados por coma (obligatorio, al menos uno).
        - estados_orden: opcional; números ``KdsEstadoItemsDocumentoChoices`` separados por coma.
          Si se omite, solo pedidos con ``kds_pedido_completado`` (completada).
        - producto: ID único opcional; o productos=1,2,3 para varios.
    """

    permission_classes = [
        get_dynamic_permissions(
            [
                "inventory.view_documento",
                "pos.view_poskdsseccion",
            ],
            methods=["GET"],
        )
    ]

    def get(self, request):
        params = parse_informe_kds_params(request.query_params)

        try:
            data = InformeKdsTiemposService.generar_informe(params)
        except ValueError as exc:
            raise InformeKdsDatosError(
                message=str(exc),
                solution="Ajuste los filtros de fecha, secciones y productos para generar el informe.",
            ) from exc

        return Response(
            {"message": "Informe KDS — tiempos de preparación", "data": data},
            status=status.HTTP_200_OK,
        )


class InformeKdsInformePdfView(APIView):
    """Mismos query params que ``InformeKdsInformeView``; respuesta PDF."""

    permission_classes = InformeKdsInformeView.permission_classes

    def get(self, request):
        params = parse_informe_kds_params(request.query_params)
        try:
            return InformeKdsTiemposService.exportar_pdf(request, params)
        except ValueError as exc:
            raise InformeKdsDatosError(
                message=str(exc),
                solution="Ajuste los filtros de fecha, secciones y productos para exportar el PDF.",
            ) from exc
