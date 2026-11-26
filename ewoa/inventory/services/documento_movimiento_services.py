"""
Servicios para consultar movimientos de documentos de inventario (Auxiliar)
"""

from datetime import date
from decimal import Decimal
from typing import TYPE_CHECKING, Any, Dict, List, Optional

from django.db.models import Q

from ewoa.inventory.errors.errores_documento import (
    DocumentoInvalidDataError,
    DocumentoPermissionError,
    DocumentoRequiredFieldError,
)
from ewoa.inventory.models.documentos import DocumentoItem
from ewoa.inventory.serializers.documentos import DocumentoMovimientoSerializer

if TYPE_CHECKING:
    from django.contrib.auth.models import AbstractUser
    from django.http import HttpRequest


class DocumentoMovimientoService:
    """Servicio para consultar movimientos de documentos de inventario"""

    @staticmethod
    def consultar_movimientos(
        user: "AbstractUser",
        fecha_inicial: date,
        fecha_final: date,
        producto_id: Optional[int] = None,
        bodegas: Optional[List[int]] = None,
        grupos_productos: Optional[List[int]] = None,
        tipos_inventarios: Optional[List[int]] = None,
        referencia: Optional[str] = None,
        cantidad: Optional[Decimal] = None,
        condicional_cantidad: Optional[str] = None,
        tipos_documentos: Optional[List[int]] = None,
        prefijo: Optional[str] = None,
        numero_documento: Optional[int] = None,
        tercero_id: Optional[int] = None,
    ) -> List[Dict[str, Any]]:
        """
        Consultar movimientos de documentos de inventario según filtros.

        Args:
            user: Usuario autenticado
            fecha_inicial: Fecha inicial del rango (requerido)
            fecha_final: Fecha final del rango (requerido)
            producto_id: ID del producto (opcional)
            bodegas: Lista de IDs de bodegas (opcional)
            grupos_productos: Lista de IDs de grupos (opcional)
            tipos_inventarios: Lista de IDs de tipos de inventarios (opcional)
            referencia: Texto de referencia del producto (opcional)
            cantidad: Cantidad para filtrar (opcional)
            condicional_cantidad: Operador condicional (=, <=, >=, <>) (opcional)
            tipos_documentos: Lista de IDs de tipos de documentos (opcional)
            prefijo: Prefijo del documento (opcional)
            numero_documento: Número del documento (opcional)
            tercero_id: ID del tercero (opcional)

        Returns:
            Lista de diccionarios con los movimientos encontrados
        """
        queryset = DocumentoMovimientoService.consultar_movimientos_queryset(
            user=user,
            fecha_inicial=fecha_inicial,
            fecha_final=fecha_final,
            producto_id=producto_id,
            bodegas=bodegas,
            grupos_productos=grupos_productos,
            tipos_inventarios=tipos_inventarios,
            referencia=referencia,
            cantidad=cantidad,
            condicional_cantidad=condicional_cantidad,
            tipos_documentos=tipos_documentos,
            prefijo=prefijo,
            numero_documento=numero_documento,
            tercero_id=tercero_id,
        )
        serializer = DocumentoMovimientoSerializer(queryset, many=True)
        return serializer.data

    @staticmethod
    def consultar_movimientos_queryset(
        user: "AbstractUser",
        fecha_inicial: date,
        fecha_final: date,
        producto_id: Optional[int] = None,
        bodegas: Optional[List[int]] = None,
        grupos_productos: Optional[List[int]] = None,
        tipos_inventarios: Optional[List[int]] = None,
        referencia: Optional[str] = None,
        cantidad: Optional[Decimal] = None,
        condicional_cantidad: Optional[str] = None,
        tipos_documentos: Optional[List[int]] = None,
        prefijo: Optional[str] = None,
        numero_documento: Optional[int] = None,
        tercero_id: Optional[int] = None,
    ):
        """
        Obtener queryset de movimientos filtrado (para paginación u otro uso).

        Mismos parámetros que consultar_movimientos. Retorna el queryset sin serializar.
        """
        DocumentoMovimientoService.validate_permissions(user, "read")
        DocumentoMovimientoService._validar_filtros(
            fecha_inicial=fecha_inicial,
            fecha_final=fecha_final,
            cantidad=cantidad,
            condicional_cantidad=condicional_cantidad,
        )

        queryset = (
            DocumentoItem.objects.select_related(
                "documento",
                "documento__tipo_de_documento",
                "documento__tercero",
                "documento__forma_de_pago",
                "documento__vendedor",
                "documento__usuario",
                "bodega",
                "producto",
                "producto__grupo",
                "producto__tipo_inventario",
                "bodega_destino",
                "tercero",
                "impuesto_iva",
                "impuesto_inc",
            )
            .filter(
                documento__fecha__gte=fecha_inicial, documento__fecha__lte=fecha_final
            )
            .order_by(
                "documento__tipo_de_documento__codigo",
                "documento__prefijo",
                "documento__numero_documento",
            )
        )

        if producto_id:
            queryset = queryset.filter(producto_id=producto_id)
        if bodegas:
            queryset = queryset.filter(bodega_id__in=bodegas)
        if grupos_productos:
            queryset = queryset.filter(producto__grupo_id__in=grupos_productos)
        if tipos_inventarios:
            queryset = queryset.filter(
                producto__tipo_inventario_id__in=tipos_inventarios
            )
        if referencia:
            queryset = queryset.filter(producto__referencia__icontains=referencia)
        if cantidad is not None and condicional_cantidad:
            if condicional_cantidad == "=":
                queryset = queryset.filter(cantidad=cantidad)
            elif condicional_cantidad == "<=":
                queryset = queryset.filter(cantidad__lte=cantidad)
            elif condicional_cantidad == ">=":
                queryset = queryset.filter(cantidad__gte=cantidad)
            elif condicional_cantidad == "<>":
                queryset = queryset.filter(~Q(cantidad=cantidad))
        if tipos_documentos:
            queryset = queryset.filter(
                documento__tipo_de_documento_id__in=tipos_documentos
            )
        if prefijo:
            queryset = queryset.filter(documento__prefijo=prefijo)
        if numero_documento:
            queryset = queryset.filter(documento__numero_documento=numero_documento)
        if tercero_id:
            queryset = queryset.filter(documento__tercero_id=tercero_id)

        return queryset

    @staticmethod
    def validate_permissions(user: "AbstractUser", action: str) -> None:
        """Validar permisos del usuario para la acción especificada"""
        if not user.is_authenticated:
            raise DocumentoPermissionError()

        permission_map = {
            "read": "inventory.view_documento",
        }

        permission = permission_map.get(action)
        if permission and not user.has_perm(permission):
            raise DocumentoPermissionError()

    @staticmethod
    def _validar_y_convertir_parametros(
        request: "HttpRequest",
    ) -> Dict[str, Any]:
        """
        Validar y convertir parámetros del request para consultar movimientos.

        Args:
            request: Request HTTP con los parámetros

        Returns:
            Diccionario con los parámetros validados y convertidos

        Raises:
            DocumentoRequiredFieldError: Si faltan campos requeridos
            DocumentoInvalidDataError: Si los parámetros no son válidos
        """
        # Obtener parámetros requeridos
        fecha_inicial_str = request.query_params.get("fecha_inicial")
        fecha_final_str = request.query_params.get("fecha_final")

        # Validar y convertir fechas
        if not fecha_inicial_str:
            raise DocumentoRequiredFieldError(campo="fecha_inicial")
        if not fecha_final_str:
            raise DocumentoRequiredFieldError(campo="fecha_final")

        try:
            fecha_inicial = date.fromisoformat(fecha_inicial_str)
            fecha_final = date.fromisoformat(fecha_final_str)
        except (ValueError, TypeError):
            raise DocumentoInvalidDataError(
                mensaje="Formato de fecha no válido. Use formato YYYY-MM-DD",
                solucion="Proporcione fechas en formato ISO (YYYY-MM-DD)",
            )

        # Validar fechas
        if fecha_inicial > fecha_final:
            raise DocumentoInvalidDataError(
                mensaje="La fecha inicial no puede ser mayor que la fecha final",
                solucion="Verifique el rango de fechas",
            )

        # Obtener parámetros opcionales - producto
        producto_id = None
        if request.query_params.get("producto"):
            try:
                producto_id = int(request.query_params.get("producto"))
            except (ValueError, TypeError):
                raise DocumentoInvalidDataError(
                    mensaje="ID de producto no válido",
                    solucion="Proporcione un ID numérico válido",
                )

        # Obtener parámetros opcionales - bodegas
        bodegas = None
        if request.query_params.get("bodegas"):
            try:
                bodegas = [
                    int(id.strip())
                    for id in request.query_params.get("bodegas").split(",")
                    if id.strip()
                ]
            except (ValueError, TypeError):
                raise DocumentoInvalidDataError(
                    mensaje="Lista de bodegas no válida",
                    solucion="Proporcione IDs separados por comas (ej: 1,2,3)",
                )

        # Obtener parámetros opcionales - grupos_productos
        grupos_productos = None
        if request.query_params.get("grupos_productos"):
            try:
                grupos_productos = [
                    int(id.strip())
                    for id in request.query_params.get("grupos_productos").split(",")
                    if id.strip()
                ]
            except (ValueError, TypeError):
                raise DocumentoInvalidDataError(
                    mensaje="Lista de grupos de productos no válida",
                    solucion="Proporcione IDs separados por comas (ej: 1,2,3)",
                )

        # Obtener parámetros opcionales - tipos_inventarios
        tipos_inventarios = None
        if request.query_params.get("tipos_inventarios"):
            try:
                tipos_inventarios = [
                    int(id.strip())
                    for id in request.query_params.get("tipos_inventarios").split(",")
                    if id.strip()
                ]
            except (ValueError, TypeError):
                raise DocumentoInvalidDataError(
                    mensaje="Lista de tipos de inventarios no válida",
                    solucion="Proporcione IDs separados por comas (ej: 1,2,3)",
                )

        # Obtener parámetros opcionales - referencia
        referencia = request.query_params.get("referencia")
        if referencia:
            referencia = referencia.strip()

        # Obtener parámetros opcionales - cantidad y condicional
        cantidad = None
        if request.query_params.get("cantidad"):
            try:
                cantidad = Decimal(request.query_params.get("cantidad"))
            except (ValueError, TypeError):
                raise DocumentoInvalidDataError(
                    mensaje="Cantidad no válida",
                    solucion="Proporcione un valor numérico válido",
                )

        condicional_cantidad = request.query_params.get("condicional_cantidad")
        if condicional_cantidad:
            condicional_cantidad = condicional_cantidad.strip()

        # Validar cantidad y condicional
        DocumentoMovimientoService._validar_cantidad_y_condicional(
            cantidad, condicional_cantidad
        )

        # Obtener parámetros opcionales - tipos_documentos
        tipos_documentos = None
        if request.query_params.get("tipos_documentos"):
            try:
                tipos_documentos = [
                    int(id.strip())
                    for id in request.query_params.get("tipos_documentos").split(",")
                    if id.strip()
                ]
            except (ValueError, TypeError):
                raise DocumentoInvalidDataError(
                    mensaje="Lista de tipos de documentos no válida",
                    solucion="Proporcione IDs separados por comas (ej: 1,2,3)",
                )

        # Obtener parámetros opcionales - prefijo
        prefijo = request.query_params.get("prefijo")
        if prefijo:
            prefijo = prefijo.strip()

        # Obtener parámetros opcionales - numero_documento
        numero_documento = None
        if request.query_params.get("numero_documento"):
            try:
                numero_documento = int(request.query_params.get("numero_documento"))
            except (ValueError, TypeError):
                raise DocumentoInvalidDataError(
                    mensaje="Número de documento no válido",
                    solucion="Proporcione un número válido",
                )

        # Obtener parámetros opcionales - tercero
        tercero_id = None
        if request.query_params.get("tercero"):
            try:
                tercero_id = int(request.query_params.get("tercero"))
            except (ValueError, TypeError):
                raise DocumentoInvalidDataError(
                    mensaje="ID de tercero no válido",
                    solucion="Proporcione un ID numérico válido",
                )

        return {
            "fecha_inicial": fecha_inicial,
            "fecha_final": fecha_final,
            "producto_id": producto_id,
            "bodegas": bodegas,
            "grupos_productos": grupos_productos,
            "tipos_inventarios": tipos_inventarios,
            "referencia": referencia,
            "cantidad": cantidad,
            "condicional_cantidad": condicional_cantidad,
            "tipos_documentos": tipos_documentos,
            "prefijo": prefijo,
            "numero_documento": numero_documento,
            "tercero_id": tercero_id,
        }

    @staticmethod
    def _validar_cantidad_y_condicional(
        cantidad: Optional[Decimal],
        condicional_cantidad: Optional[str],
    ) -> None:
        """
        Validar cantidad y condicional de cantidad.

        Args:
            cantidad: Cantidad (opcional)
            condicional_cantidad: Operador condicional (opcional)

        Raises:
            DocumentoInvalidDataError: Si la validación falla
        """
        if cantidad is not None and not condicional_cantidad:
            raise DocumentoInvalidDataError(
                mensaje="Si se proporciona cantidad, debe indicarse el condicional",
                solucion="Proporcione un condicional válido: =, <=, >=, <>",
            )

        if condicional_cantidad and cantidad is None:
            raise DocumentoInvalidDataError(
                mensaje="Si se proporciona condicional de cantidad, debe indicarse la cantidad",
                solucion="Proporcione un valor numérico para la cantidad",
            )

        if condicional_cantidad and condicional_cantidad not in ["=", "<=", ">=", "<>"]:
            raise DocumentoInvalidDataError(
                mensaje=f"Condicional de cantidad no válido: {condicional_cantidad}",
                solucion="Use uno de los siguientes: =, <=, >=, <>",
            )

        if cantidad is not None and cantidad < 0:
            raise DocumentoInvalidDataError(
                mensaje="La cantidad no puede ser negativa",
                solucion="Proporcione un valor positivo para la cantidad",
            )

    @staticmethod
    def _validar_filtros(
        fecha_inicial: date,
        fecha_final: date,
        cantidad: Optional[Decimal] = None,
        condicional_cantidad: Optional[str] = None,
    ) -> None:
        """
        Validar filtros recibidos.

        Args:
            fecha_inicial: Fecha inicial
            fecha_final: Fecha final
            cantidad: Cantidad (opcional)
            condicional_cantidad: Operador condicional (opcional)

        Raises:
            DocumentoInvalidDataError: Si los filtros no son válidos
            DocumentoRequiredFieldError: Si faltan campos requeridos
        """
        # Validar cantidad y condicional usando método común
        DocumentoMovimientoService._validar_cantidad_y_condicional(
            cantidad, condicional_cantidad
        )
