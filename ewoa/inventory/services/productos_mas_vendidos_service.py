"""
Productos Más Vendidos Service
==============================
Genera el informe de Productos Más Vendidos con métricas de ventas, costos y rentabilidad.

Este servicio proporciona:
- Análisis de productos más vendidos por diferentes criterios.
- Métricas de cantidad, valor, utilidad y rentabilidad.
- Exportación a PDF con datos de empresa y filtros aplicados.

Fórmulas de Cálculo:
--------------------
1. **Cantidad vendida**: Sumatoria de la cantidad de los items del producto.
2. **Valor venta**: Sumatoria del valor de venta de los items del producto.
3. **Valor costo**: Sumatoria del valor de costo de los items del producto.
4. **Utilidad**: Calculado: valor de venta menos valor de costo.
5. **%Rentabilidad**: Calculado: (Utilidad / valor costo) * 100

Utilidades reutilizadas:
- formatters.formato_colombiano: Para formatear números en formato colombiano.
- date_utils.validar_rango_fechas: Para validación robusta de fechas.
- DocumentoImpresionService: Para logo y datos de empresa.

Mejoras aplicadas:
- Dataclasses con método to_dict() para conversión a template.
- Optimización de queries con .only().
- Logging comprehensivo para depuración y auditoría.
- Eliminación de código/imports no utilizados.
"""

import logging
from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import Decimal
from io import BytesIO
from typing import Dict, List, Optional

from django.db.models import DateField, Q, Sum
from django.db.models.functions import Coalesce
from django.http import FileResponse
from django.template.loader import render_to_string
from weasyprint import HTML

from ewoa.core.constants.informe_chart_colors import INFORME_TOP5_BAR_COLORS
from ewoa.inventory.constants.tipo_documento_constants import TipoDocumentoConstants
from ewoa.inventory.models.bodega import Bodega
from ewoa.inventory.models.documentos import DocumentoItem, EstadoEdicionChoices
from ewoa.inventory.models.grupo import Grupo
from ewoa.inventory.models.tipo_documento import TipoDocumento
from ewoa.inventory.services.documento_impresion_service import (
    DocumentoImpresionService,
)
from ewoa.utils.date_utils import validar_rango_fechas
from ewoa.utils.formatters import formato_colombiano

logger = logging.getLogger(__name__)


# =============================================================================
# CONSTANTES
# =============================================================================

# Límite máximo defensivo para evitar cargar todos los productos en memoria
# cuando se ordena por rentabilidad (que requiere procesamiento en Python)
LIMITE_MAXIMO_RENTABILIDAD = 500

ORDEN_MAP = {
    "cantidad": "-cantidad_vendida",
    "valor": "-valor_venta",
    "rentabilidad": "-cantidad_vendida",  # Temporal, se reordena después del cálculo
}

COLORES_TOP5 = INFORME_TOP5_BAR_COLORS


# =============================================================================
# DATACLASSES: Estructuras de datos tipadas (DTOs)
# =============================================================================


@dataclass
class ProductoVendidoDTO:
    """
    Representa un producto vendido con todas sus métricas (Data Transfer Object).

    Attributes:
        orden: Número de orden (1..n).
        producto_id: ID del producto.
        codigo: Código del producto.
        descripcion: Descripción del producto.
        referencia: Referencia del producto.
        cantidad_vendida: Cantidad total vendida en el periodo.
        valor_venta: Valor de venta neto.
        valor_costo: Costo total de los productos vendidos.
        utilidad: Utilidad (valor_venta - valor_costo).
        rentabilidad: Rentabilidad % ((utilidad/costo) * 100).
    """

    orden: int
    producto_id: int
    codigo: str
    descripcion: str
    referencia: Optional[str]
    cantidad_vendida: Decimal
    valor_venta: Decimal
    valor_costo: Decimal
    utilidad: Decimal
    rentabilidad: Decimal

    def to_dict(self) -> Dict:
        """Convierte la dataclass a diccionario para el template."""
        return {
            "orden": self.orden,
            "producto_id": self.producto_id,
            "codigo": self.codigo,
            "descripcion": self.descripcion,
            "referencia": self.referencia or "-",
            "cantidad_vendida": float(self.cantidad_vendida),
            "valor_venta": float(self.valor_venta),
            "valor_costo": float(self.valor_costo),
            "utilidad": float(self.utilidad),
            "rentabilidad": float(self.rentabilidad),
        }


@dataclass
class TotalesProductosDTO:
    """
    Totales generales del informe (Data Transfer Object).

    Attributes:
        total_cantidad: Suma total de cantidades vendidas.
        total_valor_venta: Suma total de valor de venta.
        total_valor_costo: Suma total de costos.
        total_utilidad: Suma total de utilidad.
        rentabilidad_general: Rentabilidad general %.
        total_productos: Número de productos en el reporte.
    """

    total_cantidad: Decimal = field(default_factory=lambda: Decimal("0"))
    total_valor_venta: Decimal = field(default_factory=lambda: Decimal("0"))
    total_valor_costo: Decimal = field(default_factory=lambda: Decimal("0"))
    total_utilidad: Decimal = field(default_factory=lambda: Decimal("0"))
    rentabilidad_general: Decimal = field(default_factory=lambda: Decimal("0"))
    total_productos: int = 0

    def to_dict(self) -> Dict:
        """Convierte la dataclass a diccionario para el template."""
        return {
            "total_cantidad": float(self.total_cantidad),
            "total_valor_venta": float(self.total_valor_venta),
            "total_valor_costo": float(self.total_valor_costo),
            "total_utilidad": float(self.total_utilidad),
            "rentabilidad_general": float(self.rentabilidad_general),
            "total_productos": self.total_productos,
        }


@dataclass
class ProductosMasVendidosParamsDTO:
    """
    Parámetros de entrada para generar el reporte de Productos Más Vendidos (Data Transfer Object).

    Attributes:
        fecha_desde: Fecha inicial en formato 'YYYY-MM-DD'. **Requerido**.
        fecha_hasta: Fecha final en formato 'YYYY-MM-DD'. **Requerido**.
        referencia: Texto de referencia para filtrar (opcional).
        grupos_ids: Lista de IDs de grupos (opcional).
        producto_id: ID del producto (opcional).
        bodegas_ids: Lista de IDs de bodegas (opcional).
        limite: Límite de resultados a retornar (opcional).
        ordenar_por: Campo por el cual ordenar ('cantidad', 'valor', 'rentabilidad') (opcional).
        option_key: Identificador de la opción del front (para estadísticas).
    """

    fecha_desde: str
    fecha_hasta: str
    referencia: Optional[str] = None
    grupos_ids: Optional[List[int]] = None
    producto_id: Optional[int] = None
    bodegas_ids: Optional[List[int]] = None
    limite: Optional[int] = None
    ordenar_por: str = "cantidad"
    option_key: str = ""


@dataclass
class DatosReporteProductosDTO:
    """
    Resultado calculado del informe de productos más vendidos.

    Contiene todos los datos necesarios para generar la salida (PDF o Excel).
    """

    productos: List["ProductoVendidoDTO"]
    totales: "TotalesProductosDTO"
    fecha_desde: date
    fecha_hasta: date
    grupos_nombres: Optional[List[str]]
    bodegas_nombres: Optional[List[str]]


# =============================================================================
# SERVICIO
# =============================================================================


class ProductosMasVendidosService:
    """
    Servicio para generar el informe de Productos Más Vendidos.

    Muestra los productos más vendidos ordenados según el criterio especificado
    (cantidad, valor o rentabilidad), con análisis de cantidad, valor, costo,
    utilidad y rentabilidad. Permite limitar el número de resultados.
    """

    # =========================================================================
    # MÉTODO DE CÁLCULO DE DATOS (compartido por PDF y Excel)
    # =========================================================================

    @classmethod
    def calcular_datos_reporte(
        cls,
        params: ProductosMasVendidosParamsDTO,
    ) -> DatosReporteProductosDTO:
        """
        Calcula todos los datos necesarios para el informe de productos más vendidos.

        Este método centraliza la lógica de negocio (query, conversión a DTOs,
        ordenamiento, totales, nombres de filtros) para que tanto PDF como Excel
        lo reutilicen sin duplicar código.

        Args:
            params: DTO con todos los parámetros de filtrado.

        Returns:
            DatosReporteProductosDTO con todos los datos calculados.

        Raises:
            ValueError: Si las fechas son inválidas o no hay datos.
        """
        # --- Validar fechas ---
        fecha_desde, fecha_hasta = validar_rango_fechas(
            params.fecha_desde, params.fecha_hasta
        )

        logger.info(
            f"Calculando datos de Productos Más Vendidos desde {fecha_desde} hasta {fecha_hasta}, "
            f"ordenar_por: {params.ordenar_por}, limite: {params.limite}"
        )

        # --- Obtener tipos de documento de venta ---
        tipos_documento_ids = cls._obtener_tipos_documento_venta()
        if not tipos_documento_ids:
            raise ValueError(
                "No se encontraron tipos de documento de venta configurados"
            )

        # --- Ejecutar query principal ---
        productos_raw = cls._ejecutar_query_productos(
            fecha_desde=fecha_desde,
            fecha_hasta=fecha_hasta,
            tipos_documento_ids=tipos_documento_ids,
            grupos_ids=params.grupos_ids,
            referencia=params.referencia,
            producto_id=params.producto_id,
            bodegas_ids=params.bodegas_ids,
            limite=params.limite,
            ordenar_por=params.ordenar_por,
        )

        # --- Convertir a DTOs con métricas calculadas ---
        productos_dto = cls._convertir_a_dto_productos(productos_raw)

        # --- Aplicar ordenamiento post-procesamiento si es por rentabilidad ---
        if params.ordenar_por == "rentabilidad":
            productos_dto = sorted(
                productos_dto, key=lambda p: p.rentabilidad, reverse=True
            )
            if params.limite and params.limite > 0:
                productos_dto = productos_dto[: params.limite]

        # --- Calcular totales generales ---
        totales_dto = cls._calcular_totales_generales(productos_dto)

        # --- Obtener nombres de filtros ---
        grupos_nombres = cls._obtener_nombres_grupos(params.grupos_ids)
        bodegas_nombres = cls._obtener_nombres_bodegas(params.bodegas_ids)

        return DatosReporteProductosDTO(
            productos=productos_dto,
            totales=totales_dto,
            fecha_desde=fecha_desde,
            fecha_hasta=fecha_hasta,
            grupos_nombres=grupos_nombres,
            bodegas_nombres=bodegas_nombres,
        )

    # =========================================================================
    # MÉTODO PRINCIPAL: Exportación a PDF
    # =========================================================================

    @classmethod
    def respuesta_json_datos(cls, params: ProductosMasVendidosParamsDTO) -> Dict:
        """
        Payload JSON para pantalla / análisis IA (misma lógica que PDF/Excel).
        """
        datos = cls.calcular_datos_reporte(params)
        total_venta = float(datos.totales.total_valor_venta)
        productos: List[Dict] = []
        for prod in datos.productos:
            valor_neto = float(prod.valor_venta)
            participacion = (
                (valor_neto / total_venta * 100.0) if total_venta > 0 else 0.0
            )
            productos.append(
                {
                    "producto__codigo": prod.codigo,
                    "producto__descripcion": prod.descripcion,
                    "cantidad_total_vendida": float(prod.cantidad_vendida),
                    "valor_venta_neto": valor_neto,
                    "utilidad_total": float(prod.utilidad),
                    "rentabilidad": float(prod.rentabilidad),
                    "participacion_valor": participacion,
                    "numero_transacciones": 0,
                }
            )
        tot = datos.totales
        totales = {
            "total_valor_venta_neto": float(tot.total_valor_venta),
            "total_cantidad_vendida": float(tot.total_cantidad),
            "total_utilidad": float(tot.total_utilidad),
            "rentabilidad_general": float(tot.rentabilidad_general),
            "total_costo": float(tot.total_valor_costo),
            "margen_bruto_general": float(tot.rentabilidad_general),
            "total_transacciones": 0,
            "total_productos": tot.total_productos,
        }
        return {"totales": totales, "productos": productos}

    @classmethod
    def export_productos_mas_vendidos_pdf(
        cls,
        request,
        params: ProductosMasVendidosParamsDTO,
    ) -> FileResponse:
        """
        Exporta el reporte de Productos Más Vendidos a PDF.

        Delega el cálculo de datos a `calcular_datos_reporte` y se limita
        a construir el contexto del template y renderizar el PDF.

        Args:
            request: HttpRequest con datos de sesión y empresa.
            params: DTO con todos los parámetros de filtrado.

        Returns:
            FileResponse con el PDF generado.

        Raises:
            ValueError: Si las fechas son inválidas o no hay datos.
        """
        # --- Calcular datos (lógica centralizada) ---
        datos = cls.calcular_datos_reporte(params)

        # --- Generar PDF ---
        pdf_bytes = cls._generar_pdf(
            productos=datos.productos,
            totales=datos.totales,
            fecha_desde=datos.fecha_desde,
            fecha_hasta=datos.fecha_hasta,
            referencia=params.referencia,
            grupos_nombres=datos.grupos_nombres,
            bodegas_nombres=datos.bodegas_nombres,
            request=request,
        )

        # --- Crear nombre de archivo ---
        nombre_archivo = f"productos_mas_vendidos_{datos.fecha_desde:%Y%m%d}_{datos.fecha_hasta:%Y%m%d}.pdf"

        logger.info(
            f"PDF generado exitosamente: {nombre_archivo}, "
            f"{len(datos.productos)} productos"
        )

        # --- Retornar como FileResponse ---
        response = FileResponse(BytesIO(pdf_bytes), content_type="application/pdf")
        response["Content-Disposition"] = f'inline; filename="{nombre_archivo}"'
        return response

    # =========================================================================
    # MÉTODOS AUXILIARES: Obtención de datos comunes
    # =========================================================================

    @classmethod
    def _obtener_logo(cls, request) -> str:
        """Obtiene el logo de la empresa en formato base64."""
        return DocumentoImpresionService.get_logo(request)

    @classmethod
    def _obtener_datos_empresa(cls, request) -> Dict:
        """Obtiene los datos de la empresa desde la sesión."""
        return DocumentoImpresionService.get_datos_empresa(request)

    @staticmethod
    def _obtener_tipos_documento_venta() -> List[int]:
        """
        Obtiene los IDs de los tipos de documento que representan ventas efectivas.

        Criterios:
        - Clase de documento en clases de venta (Factura, NC, ND de venta)
        - Naturaleza 'S' (Salida) para excluir NC de venta que son devoluciones
        - Afecta inventario
        - Activo

        Nota: Se filtra por naturaleza='S' para evitar incluir NC de venta
        (naturaleza='E') que representan devoluciones/entradas y distorsionarían
        los valores de cantidad_vendida y valor_venta.

        Returns:
            Lista de IDs de tipos de documento de venta con naturaleza salida.
        """
        clases_venta = TipoDocumentoConstants.get_clases_venta()
        return list(
            TipoDocumento.objects.filter(
                clase_documento__in=clases_venta,
                naturaleza=TipoDocumentoConstants.NATURALEZA_SALIDA,
                afecta_inventario=True,
                activo=True,
            )
            .only("id")
            .values_list("id", flat=True)
        )

    @staticmethod
    def _obtener_nombres_grupos(grupos_ids: Optional[List[int]]) -> Optional[List[str]]:
        """
        Obtiene los nombres de los grupos por sus IDs.

        Si no se especificaron grupos (se seleccionaron todos) pero solo existe
        1 grupo en el sistema, retorna su nombre real en vez de None.

        Args:
            grupos_ids: Lista de IDs de grupos (opcional).

        Returns:
            Lista de nombres de grupos, o None si hay más de 1 y no se filtró.
        """
        if not grupos_ids:
            # No se especificó filtro → verificar si solo existe 1 grupo
            total_grupos = Grupo.objects.filter(activo=True).count()
            if total_grupos == 1:
                return list(
                    Grupo.objects.filter(activo=True)
                    .only("descripcion")
                    .values_list("descripcion", flat=True)
                )
            return None

        # Se seleccionaron grupos específicos
        total_grupos = Grupo.objects.filter(activo=True).count()
        if len(grupos_ids) >= total_grupos and total_grupos == 1:
            # Solo existe 1 grupo y se seleccionó → mostrar su nombre
            return list(
                Grupo.objects.filter(id__in=grupos_ids)
                .only("descripcion")
                .values_list("descripcion", flat=True)
            )
        elif len(grupos_ids) >= total_grupos:
            # Se seleccionaron todos los grupos (más de 1) → no mostrar filtro
            return None
        else:
            # Solo algunos grupos seleccionados → mostrar nombres
            return list(
                Grupo.objects.filter(id__in=grupos_ids)
                .only("descripcion")
                .values_list("descripcion", flat=True)
            )

    @staticmethod
    def _obtener_nombres_bodegas(
        bodegas_ids: Optional[List[int]],
    ) -> Optional[List[str]]:
        """
        Obtiene los nombres de las bodegas por sus IDs.

        Si no se especificaron bodegas (se seleccionaron todas) pero solo existe
        1 bodega en el sistema, retorna su nombre real en vez de None.

        Args:
            bodegas_ids: Lista de IDs de bodegas (opcional).

        Returns:
            Lista de nombres de bodegas, o None si hay más de 1 y no se filtró.
        """
        if not bodegas_ids:
            # No se especificó filtro → verificar si solo existe 1 bodega
            total_bodegas = Bodega.objects.filter(
                activo=True, maneja_existencias=True
            ).count()
            if total_bodegas == 1:
                return list(
                    Bodega.objects.filter(activo=True, maneja_existencias=True)
                    .only("descripcion")
                    .values_list("descripcion", flat=True)
                )
            return None

        # Se seleccionaron bodegas específicas
        total_bodegas = Bodega.objects.filter(
            activo=True, maneja_existencias=True
        ).count()
        if len(bodegas_ids) >= total_bodegas and total_bodegas == 1:
            # Solo existe 1 bodega y se seleccionó → mostrar su nombre
            return list(
                Bodega.objects.filter(id__in=bodegas_ids)
                .only("descripcion")
                .values_list("descripcion", flat=True)
            )
        elif len(bodegas_ids) >= total_bodegas:
            # Se seleccionaron todas las bodegas (más de 1) → no mostrar filtro
            return None
        else:
            # Solo algunas bodegas seleccionadas → mostrar nombres
            return list(
                Bodega.objects.filter(id__in=bodegas_ids)
                .only("descripcion")
                .values_list("descripcion", flat=True)
            )

    # =========================================================================
    # MÉTODOS DE QUERY
    # =========================================================================

    @staticmethod
    def _ejecutar_query_productos(
        fecha_desde: date,
        fecha_hasta: date,
        tipos_documento_ids: List[int],
        grupos_ids: Optional[List[int]],
        referencia: Optional[str],
        producto_id: Optional[int] = None,
        bodegas_ids: Optional[List[int]] = None,
        limite: Optional[int] = None,
        ordenar_por: str = "cantidad",
    ) -> List[Dict]:
        """
        Ejecuta la query principal para obtener productos vendidos con agregaciones.

        Args:
            fecha_desde: Fecha inicial del periodo.
            fecha_hasta: Fecha final del periodo.
            tipos_documento_ids: IDs de tipos de documento de venta.
            grupos_ids: IDs de grupos a filtrar (opcional).
            referencia: Texto de referencia para filtrar (opcional).
            producto_id: ID del producto específico a filtrar (opcional).
            bodegas_ids: IDs de bodegas a filtrar (opcional).
            limite: Límite de resultados a retornar (opcional).
            ordenar_por: Campo por el cual ordenar: 'cantidad', 'valor', 'rentabilidad'.

        Returns:
            Lista de dicts con datos agregados de productos.
        """
        # Construir filtros base (fecha vía fecha_ref más abajo)
        filtros = Q(
            documento__tipo_de_documento_id__in=tipos_documento_ids,
            documento__estado_edicion=EstadoEdicionChoices.EDICION_CERRADA,
            documento__anulado=False,
        )

        # Filtros opcionales
        if grupos_ids:
            filtros &= Q(producto__grupo_id__in=grupos_ids)

        if referencia:
            filtros &= Q(producto__referencia__icontains=referencia)

        if producto_id:
            filtros &= Q(producto_id=producto_id)

        if bodegas_ids:
            filtros &= Q(bodega_id__in=bodegas_ids)

        # Fecha operativa: en POS puede diferir ``fecha`` de ``fecha_cierre`` (turno).
        # Coalesce alinea el informe con el día contable del documento (día completo).
        queryset = (
            DocumentoItem.objects.filter(filtros)
            .annotate(
                fecha_ref=Coalesce(
                    "documento__fecha_cierre",
                    "documento__fecha",
                    output_field=DateField(),
                )
            )
            .filter(
                fecha_ref__gte=fecha_desde,
                fecha_ref__lte=fecha_hasta,
            )
        )

        # Ejecutar query con agregaciones
        queryset = queryset.values(
            "producto_id",
            "producto__codigo",
            "producto__descripcion",
            "producto__referencia",
        ).annotate(
            cantidad_vendida=Coalesce(Sum("cantidad"), Decimal("0")),
            valor_venta=Coalesce(Sum("tot_gran_total"), Decimal("0")),
            valor_costo=Coalesce(Sum("costo_total"), Decimal("0")),
        )

        # Aplicar ordenamiento
        campo_orden = ORDEN_MAP.get(ordenar_por, "-cantidad_vendida")
        queryset = queryset.order_by(campo_orden)

        # Aplicar límite
        if ordenar_por == "rentabilidad":
            # Para rentabilidad, aplicar límite defensivo para evitar cargar
            # todos los productos en memoria (el reordenamiento se hace en Python)
            limite_efectivo = min(
                limite if limite and limite > 0 else LIMITE_MAXIMO_RENTABILIDAD,
                LIMITE_MAXIMO_RENTABILIDAD,
            )
            queryset = queryset[:limite_efectivo]
        elif limite and limite > 0:
            queryset = queryset[:limite]

        return list(queryset)

    # =========================================================================
    # MÉTODOS DE CONVERSIÓN Y CÁLCULO
    # =========================================================================

    @staticmethod
    def _convertir_a_dto_productos(
        productos_raw: List[Dict],
    ) -> List[ProductoVendidoDTO]:
        """
        Convierte la lista de dicts de productos a lista de DTOs,
        calculando las métricas derivadas.

        Cálculos:
        - Utilidad = valor_venta - valor_costo
        - Rentabilidad = (utilidad / valor_costo) * 100

        Args:
            productos_raw: Lista de productos con datos agregados (dicts).

        Returns:
            Lista de ProductoVendidoDTO con métricas calculadas.
        """
        productos_dto = []

        for idx, prod in enumerate(productos_raw, start=1):
            valor_venta = prod["valor_venta"] or Decimal("0")
            valor_costo = prod["valor_costo"] or Decimal("0")
            utilidad = valor_venta - valor_costo
            rentabilidad = (
                (utilidad / valor_costo * 100) if valor_costo > 0 else Decimal("0")
            )

            productos_dto.append(
                ProductoVendidoDTO(
                    orden=idx,
                    producto_id=prod["producto_id"],
                    codigo=prod["producto__codigo"],
                    descripcion=prod["producto__descripcion"],
                    referencia=prod.get("producto__referencia"),
                    cantidad_vendida=prod["cantidad_vendida"],
                    valor_venta=valor_venta,
                    valor_costo=valor_costo,
                    utilidad=utilidad,
                    rentabilidad=rentabilidad,
                )
            )

        return productos_dto

    @staticmethod
    def _calcular_totales_generales(
        productos: List[ProductoVendidoDTO],
    ) -> TotalesProductosDTO:
        """
        Calcula los totales generales sumando todos los productos.

        Args:
            productos: Lista de ProductoVendidoDTO con métricas calculadas.

        Returns:
            TotalesProductosDTO con totales generales.
        """
        if not productos:
            return TotalesProductosDTO()

        total_cantidad = sum(p.cantidad_vendida for p in productos)
        total_valor_venta = sum(p.valor_venta for p in productos)
        total_valor_costo = sum(p.valor_costo for p in productos)
        total_utilidad = sum(p.utilidad for p in productos)

        rentabilidad_general = (
            (total_utilidad / total_valor_costo * 100)
            if total_valor_costo > 0
            else Decimal("0")
        )

        return TotalesProductosDTO(
            total_cantidad=total_cantidad,
            total_valor_venta=total_valor_venta,
            total_valor_costo=total_valor_costo,
            total_utilidad=total_utilidad,
            rentabilidad_general=rentabilidad_general,
            total_productos=len(productos),
        )

    # =========================================================================
    # MÉTODOS DE GENERACIÓN PDF
    # =========================================================================

    @classmethod
    def _generar_pdf(
        cls,
        productos: List[ProductoVendidoDTO],
        totales: TotalesProductosDTO,
        fecha_desde: date,
        fecha_hasta: date,
        referencia: Optional[str],
        grupos_nombres: Optional[List[str]],
        bodegas_nombres: Optional[List[str]],
        request,
    ) -> bytes:
        """
        Genera el PDF del informe de Productos Más Vendidos.

        Args:
            productos: Lista de ProductoVendidoDTO.
            totales: TotalesProductosDTO con totales generales.
            fecha_desde: Fecha inicial del periodo.
            fecha_hasta: Fecha final del periodo.
            referencia: Filtro de referencia aplicado.
            grupos_nombres: Nombres de grupos filtrados.
            bodegas_nombres: Nombres de bodegas filtradas.
            request: Request de Django para obtener logo y datos de empresa.

        Returns:
            Bytes del PDF generado.
        """
        # Obtener datos de empresa y logo
        empresa_info = cls._obtener_datos_empresa(request)
        logo_ctx = DocumentoImpresionService.get_logo_context(request)

        # Formatear productos para el template
        productos_formateados = cls._formatear_productos_para_template(
            productos, totales
        )

        # Calcular Top 5 productos
        top_5_productos, otros_info = cls._calcular_top5(productos, totales)

        # Formatear totales
        totales_formateados = {
            "total_cantidad": formato_colombiano(totales.total_cantidad, decimales=2),
            "total_valor_venta": formato_colombiano(
                totales.total_valor_venta, decimales=2
            ),
            "total_valor_costo": formato_colombiano(
                totales.total_valor_costo, decimales=2
            ),
            "total_utilidad": formato_colombiano(totales.total_utilidad, decimales=2),
            "rentabilidad_general": formato_colombiano(
                totales.rentabilidad_general, decimales=2
            ),
            "total_productos": totales.total_productos,
        }

        # Contexto para el template
        contexto = {
            "empresa": empresa_info,
            **logo_ctx,
            "productos": productos_formateados,
            "totales": totales_formateados,
            "filtros": {
                "fecha_desde": fecha_desde.strftime("%Y/%m/%d"),
                "fecha_hasta": fecha_hasta.strftime("%Y/%m/%d"),
                "referencia": referencia,
                "grupos": ", ".join(grupos_nombres) if grupos_nombres else None,
                "bodegas": ", ".join(bodegas_nombres) if bodegas_nombres else None,
            },
            "fecha_generacion": datetime.now(),
            "total_productos": len(productos),
            "top_5_productos": top_5_productos,
            "otros_productos_valor": otros_info.get("valor"),
            "otros_productos_participacion": otros_info.get("participacion"),
            "otros_productos_participacion_num": otros_info.get("participacion_num"),
        }

        # Renderizar template HTML y generar PDF
        html_content = render_to_string(
            "pdf_templates/productos_mas_vendidos.html", contexto
        )
        return HTML(string=html_content).write_pdf()

    @staticmethod
    def _formatear_productos_para_template(
        productos: List[ProductoVendidoDTO], totales: TotalesProductosDTO
    ) -> List[Dict]:
        """Formatea los productos para el template PDF."""
        productos_formateados = []

        for prod in productos:
            porcentaje_cantidad = (
                (prod.cantidad_vendida / totales.total_cantidad * 100)
                if totales.total_cantidad > 0
                else Decimal("0")
            )

            productos_formateados.append(
                {
                    "orden": prod.orden,
                    "codigo": prod.codigo,
                    "descripcion": prod.descripcion,
                    "referencia": prod.referencia or "-",
                    "cantidad_vendida": formato_colombiano(
                        prod.cantidad_vendida, decimales=2
                    ),
                    "porcentaje_cantidad": formato_colombiano(
                        porcentaje_cantidad, decimales=2
                    ),
                    "valor_venta": formato_colombiano(prod.valor_venta, decimales=2),
                    "valor_costo": formato_colombiano(prod.valor_costo, decimales=2),
                    "utilidad": formato_colombiano(prod.utilidad, decimales=2),
                    "rentabilidad": formato_colombiano(prod.rentabilidad, decimales=2),
                }
            )

        return productos_formateados

    @staticmethod
    def _calcular_top5(
        productos: List[ProductoVendidoDTO], totales: TotalesProductosDTO
    ) -> tuple[List[Dict], Dict]:
        """
        Calcula el Top 5 de productos y la información de "Otros".

        Args:
            productos: Lista de productos.
            totales: Totales generales.

        Returns:
            Tupla con (lista top 5 formateada, dict con info de otros).
        """
        top_5_productos = []

        for idx, prod in enumerate(productos[:5]):
            participacion = (
                (prod.cantidad_vendida / totales.total_cantidad * 100)
                if totales.total_cantidad > 0
                else Decimal("0")
            )

            top_5_productos.append(
                {
                    "codigo": prod.codigo,
                    "descripcion": prod.descripcion,
                    "valor_venta": formato_colombiano(prod.valor_venta, decimales=2),
                    "cantidad": formato_colombiano(prod.cantidad_vendida, decimales=2),
                    "participacion": formato_colombiano(participacion, decimales=2),
                    "participacion_num": float(participacion),
                    **COLORES_TOP5[idx],
                }
            )

        # Calcular "Otros" si hay más de 5 productos
        otros_info = {}
        if len(productos) > 5:
            cantidad_otros = sum(p.cantidad_vendida for p in productos[5:])
            valor_otros = sum(p.valor_venta for p in productos[5:])
            participacion_otros = (
                (cantidad_otros / totales.total_cantidad * 100)
                if totales.total_cantidad > 0
                else Decimal("0")
            )

            otros_info = {
                "valor": formato_colombiano(valor_otros, decimales=2),
                "participacion": formato_colombiano(participacion_otros, decimales=2),
                "participacion_num": float(participacion_otros),  # Para CSS width
            }

        return top_5_productos, otros_info
