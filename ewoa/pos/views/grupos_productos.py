from rest_framework import status
from rest_framework.response import Response
from rest_framework.viewsets import ViewSet

from ewoa.inventory.errors.errores_grupo import GrupoPermissionError
from ewoa.pos.services.grupos_productos_services import GruposProductosService
from ewoa.utils.permissions import get_dynamic_permissions


def _limite_por_grupo_desde_query(request) -> int | None:
    raw = request.query_params.get("limite_por_grupo")
    if raw is None or str(raw).strip() == "":
        return None
    try:
        n = int(str(raw).strip())
    except (ValueError, TypeError):
        return None
    return n if n > 0 else None


def _tipo_documento_id_desde_query(request) -> int | None:
    raw = request.query_params.get("tipo_documento_id")
    if raw is None or str(raw).strip() == "":
        return None
    try:
        n = int(str(raw).strip())
    except (ValueError, TypeError):
        return None
    return n if n > 0 else None


def _bodega_id_desde_query(request) -> int | None:
    raw = request.query_params.get("bodega_id")
    if raw is None or str(raw).strip() == "":
        return None
    try:
        n = int(str(raw).strip())
    except (ValueError, TypeError):
        return None
    return n if n > 0 else None


class GruposProductosViewSet(ViewSet):
    """
    GET /api/pos/grupos-productos

    Query opcional: ``limite_por_grupo`` (entero > 0) limita productos por grupo.
    Query opcional: ``tipo_documento_id`` — si la clase es compra (4, 5 o 6),
    el campo ``precio`` de cada producto usa ``costo_ultimo``, salvo factura de
    compra (clase 4) con ``pedir_precios_compras`` activo, donde el precio es 0.
    Cada producto incluye siempre ``costo_ultimo`` (además de ``precio``).
    Query opcional: ``bodega_id`` — si se envía, cada producto con
    ``maneja_existencias`` incluye ``saldo_bodega`` a la fecha actual.
    Query opcional: ``search`` — búsqueda global (código, nombre, barras);
    devuelve ``data.productos`` sin paginar grupos (máx. 50).
    Sin el parámetro se devuelven todos los productos (comportamiento POS).
    """

    permission_classes = [
        get_dynamic_permissions(
            ["inventory.view_grupo", "inventory.view_producto"],
            methods=["GET"],
        )
    ]

    def list(self, request, *_args, **_kwargs):
        # El usuario autenticado es validado por permission_classes.
        try:
            busqueda = (request.query_params.get("search") or "").strip()
            if busqueda:
                result = GruposProductosService.buscar_productos_catalogo(
                    request.user,
                    search=busqueda,
                    tipo_documento_id=_tipo_documento_id_desde_query(request),
                    bodega_id=_bodega_id_desde_query(request),
                )
                return Response(
                    {"message": "Busqueda-Productos", "data": result},
                    status=status.HTTP_200_OK,
                )

            result = GruposProductosService.get_grupos_con_productos(
                request.user,
                limite_por_grupo=_limite_por_grupo_desde_query(request),
                tipo_documento_id=_tipo_documento_id_desde_query(request),
                bodega_id=_bodega_id_desde_query(request),
            )
            return Response(
                {"message": "Grupos-Productos", "data": result},
                status=status.HTTP_200_OK,
            )
        except GrupoPermissionError as e:
            # Seguridad por si el servicio decide validar también permisos.
            return Response(e.detail, status=e.status_code)
