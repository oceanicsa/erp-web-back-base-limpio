"""
Informes Varios Service
=======================
Genera informes PDF de documentos de inventario con análisis estadístico.

Este servicio proporciona:
- Informe Totalizado por Documento: Resumen de documentos con totales por tipo.
- Informe Detallado por Documento: Detalle de items con análisis de entradas/salidas.
- Filtrado avanzado por cabecera, items y productos.
- Gráficos de distribución tipo pastel (SVG embebido).
- Exportación a PDF con datos de empresa y filtros aplicados.

Fórmulas de Cálculo:
--------------------
1. **Informe Totalizado**:
   - Fórmula: Valor Documento = tot_gran_total del documento
   - Fórmula: Total General = Σ(Valor de todos los documentos filtrados)
   - Fórmula: Valor Promedio = Total General / Cantidad de Documentos
   - Fórmula: % Por Tipo = (Cantidad Tipo / Total Documentos) × 100

2. **Informe Detallado**:
   - Fórmula: Valor Item = Cantidad × Costo Unitario
   - Fórmula: Total General = Σ(Valor de todos los items filtrados)
   - Fórmula: Valor Promedio = Total General / Cantidad de Items
   - Fórmula: % Entradas = (Total Entradas / Total Movimientos) × 100
   - Fórmula: % Salidas = (Total Salidas / Total Movimientos) × 100

3. **Filtrado de Documentos**:
   - Filtros de cabecera se aplican directamente al documento
   - Filtros de items requieren subconsulta (IN) para encontrar documentos
     que contienen items que cumplan los criterios
   - Optimización: Una sola query con prefetch_related para evitar N+1

4. **Gráficos de Pastel (SVG)**:
   - Fórmula: Ángulo del Segmento = (Porcentaje / 100) × 360°
   - Fórmula: Path SVG = Arco desde ángulo_inicio hasta ángulo_fin

Utilidades reutilizadas:
- formatters.formato_colombiano: Para formatear números en formato colombiano.
- date_utils.validar_rango_fechas: Para validación robusta de fechas.
- DocumentoImpresionService: Para logo y datos de empresa.

Mejoras aplicadas:
- Dataclasses para estructuras de datos tipadas.
- Optimización de queries con .only() y select_related.
- Logging comprehensivo para depuración y auditoría.
- Validación de registros inactivos con warnings.
- Uso de métodos del modelo TipoDocumento para clasificación de movimientos.
- Lógica de "Todos/Todas" en filtros para mejor UX.
"""
from django.utils.translation import gettext as _

import logging
import math
from collections import defaultdict
from dataclasses import asdict, dataclass
from datetime import date, datetime
from decimal import Decimal
from io import BytesIO
from typing import Any, Dict, List, Optional, Tuple

from django.db.models import Prefetch, Q, Sum
from django.http import FileResponse
from django.template.loader import render_to_string
from weasyprint import HTML

from ewoa.common.models.tercero import Tercero
from ewoa.common.models.vendedor import Vendedores
from ewoa.core.constants.informe_chart_colors import INFORME_DONA_PALETTE
from ewoa.core.models.unidad_medida import UnidadDeMedida
from ewoa.inventory.mensajes_informes import MENSAJE_INFORME_SIN_DATOS
from ewoa.inventory.models.bodega import Bodega
from ewoa.inventory.models.documentos import Documento, DocumentoItem
from ewoa.inventory.models.forma_pago import FormaDePago
from ewoa.inventory.models.productos import Grupo, Producto, Subgrupo, TipoDeInventario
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

REPORTE_TOTALIZADO_POR_DOCUMENTO = 1
REPORTE_DETALLADO_POR_DOCUMENTO = 2

# Constantes para SVG
SVG_RADIO_DEFAULT = 40
SVG_CENTRO_X_DEFAULT = 50
SVG_CENTRO_Y_DEFAULT = 50
SVG_ANGULO_MAXIMO = 359.9  # Evita círculos completos (SVG no renderiza 360°)


def _a_json_seguro(valor: Any) -> Any:
    """
    Decimal y fechas a tipos que DRF puede serializar.
    """
    if isinstance(valor, Decimal):
        return float(valor)
    if isinstance(valor, (date, datetime)):
        return valor.isoformat()
    if isinstance(valor, dict):
        return {clave: _a_json_seguro(item) for clave, item in valor.items()}
    if isinstance(valor, list):
        return [_a_json_seguro(item) for item in valor]
    return valor


# =============================================================================
# ESTRUCTURAS DE DATOS: Dataclasses para tipado fuerte
# =============================================================================


@dataclass
class DocumentoTotalizadoDTO:
    """Información resumida de un documento (Data Transfer Object).

    Attributes:
        tipo_documento: Código del tipo de documento.
        prefijo: Prefijo del documento.
        numero: Número del documento.
        fecha: Fecha del documento.
        documento_externo: Documento externo asociado.
        tercero_nit: NIT del tercero.
        tercero_nombre: Nombre del tercero.
        valor_documento: Valor formateado del documento.
        valor_documento_raw: Valor raw para cálculos.
    """

    tipo_documento: str
    prefijo: str
    numero: int
    fecha: date
    documento_externo: str
    tercero_nit: str
    tercero_nombre: str
    valor_documento: str
    valor_documento_raw: Decimal


@dataclass
class DocumentoItemDetalladoDTO:
    """Información detallada de un item de documento (Data Transfer Object).

    Attributes:
        tipo_documento: Código del tipo de documento.
        prefijo: Prefijo del documento.
        numero: Número del documento.
        fecha: Fecha del documento.
        tercero: Nombre del tercero.
        bodega: Nombre de la bodega origen.
        bodega_destino: Nombre de la bodega destino (traslados).
        producto_codigo: Código del producto.
        producto_descripcion: Descripción del producto.
        cantidad: Cantidad formateada.
        valor_unitario: Valor unitario formateado.
        valor_total: Valor total formateado.
        valor_total_raw: Valor total raw para cálculos.
    """

    tipo_documento: str
    prefijo: str
    numero: int
    fecha: date
    tercero: str
    bodega: str
    bodega_destino: str
    producto_codigo: str
    producto_descripcion: str
    cantidad: str
    valor_unitario: str
    valor_total: str
    valor_total_raw: Decimal


@dataclass
class InformesVariosParamsDTO:
    """Parámetros de entrada para generar Informes Varios (Data Transfer Object).

    Attributes:
        reporte: Tipo de reporte (1=totalizado, 2=detallado).
        fecha_desde: Fecha inicial en formato 'YYYY-MM-DD'.
        fecha_hasta: Fecha final en formato 'YYYY-MM-DD'.
        numero_desde: Número de documento inicial (opcional).
        numero_hasta: Número de documento final (opcional).
        prefijo: Prefijo del documento (opcional).
        tipos_documento_ids: Lista de IDs de tipos de documento (opcional).
        tercero_id: ID del tercero (opcional).
        vendedores_ids: Lista de IDs de vendedores (opcional).
        formas_pago_ids: Lista de IDs de formas de pago (opcional).
        bodegas_ids: Lista de IDs de bodegas (opcional).
        bodegas_destino_ids: Lista de IDs de bodegas destino (opcional).
        producto_id: ID del producto (opcional).
        grupos_ids: Lista de IDs de grupos (opcional).
        subgrupos_ids: Lista de IDs de subgrupos (opcional).
        tipos_inventarios_ids: Lista de IDs de tipos de inventario (opcional).
        unidades_medida_ids: Lista de IDs de unidades de medida (opcional).
        referencia: Texto de referencia (opcional).
        option_key: Clave de opción para estadísticas (opcional).
    """

    reporte: int
    fecha_desde: str
    fecha_hasta: str
    numero_desde: Optional[int] = None
    numero_hasta: Optional[int] = None
    prefijo: Optional[str] = None
    prefijos: Optional[List[str]] = None
    tipos_documento_ids: Optional[List[int]] = None
    tercero_id: Optional[int] = None
    vendedores_ids: Optional[List[int]] = None
    formas_pago_ids: Optional[List[int]] = None
    bodegas_ids: Optional[List[int]] = None
    bodegas_destino_ids: Optional[List[int]] = None
    producto_id: Optional[int] = None
    grupos_ids: Optional[List[int]] = None
    subgrupos_ids: Optional[List[int]] = None
    tipos_inventarios_ids: Optional[List[int]] = None
    unidades_medida_ids: Optional[List[int]] = None
    referencia: Optional[str] = None
    option_key: str = ""


@dataclass
class DatosTotalizadoDTO:
    """Resultado calculado del informe totalizado.

    Contiene todos los datos necesarios para generar la salida (PDF o Excel).
    """

    documentos_data: List[Dict]
    total_valor: Decimal
    total_entradas: Decimal
    total_salidas: Decimal
    valor_promedio: Decimal
    documento_mayor_valor: Optional[Dict]
    grafico_distribucion: List[Dict]
    pct_entradas: float
    pct_salidas: float


@dataclass
class DatosDetalladoDTO:
    """Resultado calculado del informe detallado.

    Contiene todos los datos necesarios para generar la salida (PDF o Excel).
    """

    items_data: List[Dict]
    total_valor: Decimal
    total_entradas: Decimal
    total_salidas: Decimal
    valor_promedio: Decimal
    item_mayor_valor: Optional[Dict]
    grafico_distribucion: List[Dict]
    pct_entradas: float
    pct_salidas: float


class InformesVariosService:
    """Servicio para generar informes varios de documentos de inventario.

    Soporta dos tipos de informes:
    1. Totalizado por Documento: Información resumida de cada documento
    2. Detallado por Documento: Detalle de items de cada documento
    """

    # =========================================================================
    # HELPERS: Mensajes descriptivos para el usuario
    # =========================================================================

    @staticmethod
    def _construir_mensaje_sin_datos(params: "InformesVariosParamsDTO") -> str:
        """Construye un mensaje corto y claro cuando no se encontraron documentos.

        El detalle completo de los filtros se registra en el log para depuración,
        pero al usuario se le muestra solo un mensaje simple con las fechas.

        Args:
            params: DTO con los parámetros de filtrado utilizados.

        Returns:
            Mensaje corto y legible para el usuario.
        """
        # Log detallado para depuración (no visible al usuario)
        filtros_activos = []
        if params.prefijos:
            filtros_activos.append(f"prefijos={params.prefijos}")
        elif params.prefijo:
            filtros_activos.append(f"prefijo={params.prefijo}")
        if params.numero_desde is not None:
            filtros_activos.append(f"num_desde={params.numero_desde}")
        if params.numero_hasta is not None:
            filtros_activos.append(f"num_hasta={params.numero_hasta}")
        if params.tercero_id:
            filtros_activos.append(f"tercero_id={params.tercero_id}")
        if params.tipos_documento_ids:
            filtros_activos.append(f"tipos_doc={params.tipos_documento_ids}")
        if params.vendedores_ids:
            filtros_activos.append(f"vendedores={params.vendedores_ids}")
        if params.formas_pago_ids:
            filtros_activos.append(f"formas_pago={params.formas_pago_ids}")
        if params.bodegas_ids:
            filtros_activos.append(f"bodegas={params.bodegas_ids}")
        if params.producto_id:
            filtros_activos.append(f"producto_id={params.producto_id}")
        if params.grupos_ids:
            filtros_activos.append(f"grupos={params.grupos_ids}")
        if params.subgrupos_ids:
            filtros_activos.append(f"subgrupos={params.subgrupos_ids}")
        if params.tipos_inventarios_ids:
            filtros_activos.append(f"tipos_inv={params.tipos_inventarios_ids}")
        if params.unidades_medida_ids:
            filtros_activos.append(f"unidades={params.unidades_medida_ids}")
        if params.referencia:
            filtros_activos.append(f"referencia={params.referencia}")

        logger.info(
            "Sin resultados para Informes Varios: fechas=%s a %s, filtros: %s",
            params.fecha_desde,
            params.fecha_hasta,
            ", ".join(filtros_activos) if filtros_activos else "ninguno adicional",
        )

        # Mensaje simple para el usuario
        return MENSAJE_INFORME_SIN_DATOS

    # =========================================================================
    # CONSTANTES: Paleta de colores para gráficos
    # =========================================================================

    PALETA_COLORES = INFORME_DONA_PALETTE

    # =========================================================================
    # MÉTODO PRINCIPAL: Exportación a PDF
    # =========================================================================

    @classmethod
    def generar_informe_pdf(
        cls,
        request,
        params: InformesVariosParamsDTO,
    ) -> FileResponse:
        """Genera el PDF del informe varios según el tipo seleccionado.

        Args:
            request: HttpRequest con datos de sesión y empresa.
            params: DTO con todos los parámetros de filtrado y configuración.

        Returns:
            FileResponse con el PDF generado.

        Raises:
            ValueError: Si las fechas son inválidas, el tipo de reporte no es válido
                       o no hay datos para el informe.
        """
        # --- Validar fechas ---
        fecha_desde, fecha_hasta = validar_rango_fechas(
            params.fecha_desde, params.fecha_hasta
        )

        # --- Validar tipo de reporte ---
        if params.reporte not in [
            REPORTE_TOTALIZADO_POR_DOCUMENTO,
            REPORTE_DETALLADO_POR_DOCUMENTO,
        ]:
            logger.error(f"Tipo de reporte inválido: {params.reporte}")
            raise ValueError(f"Tipo de reporte inválido: {params.reporte}")

        # --- Obtener documentos filtrados ---
        documentos_qs = cls._obtener_documentos_filtrados(
            fecha_desde=fecha_desde,
            fecha_hasta=fecha_hasta,
            params=params,
        )

        if not documentos_qs.exists():
            logger.info(
                "Informe Varios PDF sin documentos: %s",
                cls._construir_mensaje_sin_datos(params),
            )

        # --- Generar informe según tipo ---
        if params.reporte == REPORTE_TOTALIZADO_POR_DOCUMENTO:
            return cls._generar_informe_totalizado(
                request, documentos_qs, fecha_desde, fecha_hasta, params
            )
        else:  # REPORTE_DETALLADO_POR_DOCUMENTO
            return cls._generar_informe_detallado(
                request, documentos_qs, fecha_desde, fecha_hasta, params
            )

    @classmethod
    def generar_informe_json(cls, params: InformesVariosParamsDTO) -> Dict[str, Any]:
        """
        Filas y totales del informe, para análisis IA.
        """
        fecha_desde, fecha_hasta = validar_rango_fechas(
            params.fecha_desde, params.fecha_hasta
        )
        if params.reporte not in (
            REPORTE_TOTALIZADO_POR_DOCUMENTO,
            REPORTE_DETALLADO_POR_DOCUMENTO,
        ):
            raise ValueError(f"Tipo de reporte inválido: {params.reporte}")

        documentos_qs = cls._obtener_documentos_filtrados(
            fecha_desde=fecha_desde,
            fecha_hasta=fecha_hasta,
            params=params,
        )
        if params.reporte == REPORTE_TOTALIZADO_POR_DOCUMENTO:
            datos = cls.calcular_datos_totalizado(documentos_qs)
            filas = datos.documentos_data
        else:
            datos = cls.calcular_datos_detallado(documentos_qs, params)
            filas = datos.items_data

        payload: Dict[str, Any] = {
            "filas": filas,
            "total_filas": len(filas),
        }
        if filas:
            payload["totales"] = {
                "total_valor": datos.total_valor,
                "total_entradas": datos.total_entradas,
                "total_salidas": datos.total_salidas,
                "valor_promedio": datos.valor_promedio,
                "pct_entradas": datos.pct_entradas,
                "pct_salidas": datos.pct_salidas,
            }
        return _a_json_seguro(payload)

    # =========================================================================
    # MÉTODOS DE CÁLCULO DE DATOS (compartidos por PDF y Excel)
    # =========================================================================

    @classmethod
    def calcular_datos_totalizado(
        cls,
        documentos_qs,
    ) -> "DatosTotalizadoDTO":
        """Calcula todos los datos necesarios para el informe totalizado.

        Este método centraliza la lógica de negocio (iteración de documentos,
        acumulación de totales, distribución por tipo) para que tanto PDF
        como Excel lo reutilicen sin duplicar código.

        Args:
            documentos_qs: QuerySet de documentos ya filtrados.

        Returns:
            DatosTotalizadoDTO con todos los datos calculados.
        """
        documentos_data = []
        total_valor = Decimal("0.00")
        total_entradas = Decimal("0.00")
        total_salidas = Decimal("0.00")

        for doc in documentos_qs:
            valor_documento = doc.tot_gran_total or Decimal("0.00")
            total_valor += valor_documento

            es_entrada = (
                doc.tipo_de_documento.es_entrada() if doc.tipo_de_documento else False
            )
            cantidad_doc = doc.cantidad_total or Decimal("0.00")

            if es_entrada:
                total_entradas += cantidad_doc
            else:
                total_salidas += cantidad_doc

            doc_info = DocumentoTotalizadoDTO(
                tipo_documento=(
                    doc.tipo_de_documento.descripcion if doc.tipo_de_documento else ""
                ),
                prefijo=doc.prefijo or "",
                numero=doc.numero_documento,
                fecha=doc.fecha,
                documento_externo=doc.documento_externo or "",
                tercero_nit=doc.tercero.identificacion if doc.tercero else "",
                tercero_nombre=doc.tercero.nombre_completo if doc.tercero else "",
                valor_documento=formato_colombiano(float(valor_documento)),
                valor_documento_raw=valor_documento,
            )
            documentos_data.append(asdict(doc_info))

        # Estadísticas
        valor_promedio = (
            total_valor / len(documentos_data) if documentos_data else Decimal("0.00")
        )

        documento_mayor_valor = None
        if documentos_data:
            documento_mayor_valor = max(
                documentos_data, key=lambda d: d["valor_documento_raw"]
            )

        # Distribución por tipo de documento
        distribucion_tipo_doc = {}
        for doc in documentos_data:
            tipo = doc["tipo_documento"]
            if tipo not in distribucion_tipo_doc:
                distribucion_tipo_doc[tipo] = {
                    "tipo": tipo,
                    "cantidad": 0,
                    "valor": Decimal("0.00"),
                }
            distribucion_tipo_doc[tipo]["cantidad"] += 1
            distribucion_tipo_doc[tipo]["valor"] += doc["valor_documento_raw"]

        grafico_distribucion = list(distribucion_tipo_doc.values())
        grafico_distribucion.sort(key=lambda x: x["cantidad"], reverse=True)

        # Porcentajes
        pct_entradas, pct_salidas = cls._calcular_porcentajes_movimientos(
            total_entradas, total_salidas
        )

        return DatosTotalizadoDTO(
            documentos_data=documentos_data,
            total_valor=total_valor,
            total_entradas=total_entradas,
            total_salidas=total_salidas,
            valor_promedio=valor_promedio,
            documento_mayor_valor=documento_mayor_valor,
            grafico_distribucion=grafico_distribucion,
            pct_entradas=pct_entradas,
            pct_salidas=pct_salidas,
        )

    @staticmethod
    def _valor_item_informe_detallado(item, es_entrada: bool) -> tuple[Decimal, Decimal]:
        """
        Entradas: costo. Salidas/ventas: precio de venta (tot_gran_total del ítem).
        """
        if es_entrada:
            total = item.costo_total or Decimal("0.00")
            unit = item.costo_unitario or Decimal("0.00")
            return unit, total
        total = item.tot_gran_total or item.precio_total or Decimal("0.00")
        unit = item.precio_unitario or Decimal("0.00")
        if total == 0 and unit != 0:
            total = unit * (item.cantidad or Decimal("0.00"))
        return unit, total

    @classmethod
    def calcular_datos_detallado(
        cls,
        documentos_qs,
        params: InformesVariosParamsDTO,
    ) -> "DatosDetalladoDTO":
        """Calcula todos los datos necesarios para el informe detallado.

        Este método centraliza la lógica de negocio (prefetch de items,
        iteración, acumulación de totales, distribución por tipo) para que
        tanto PDF como Excel lo reutilicen sin duplicar código.

        Args:
            documentos_qs: QuerySet de documentos ya filtrados.
            params: DTO con parámetros de filtrado (necesarios para filtros de items).

        Returns:
            DatosDetalladoDTO con todos los datos calculados.
        """
        # Preparar queryset de items optimizado
        items_filters = cls._construir_filtros_items(params)

        items_qs_optimized = (
            DocumentoItem.objects.filter(items_filters)
            .select_related("bodega", "bodega_destino", "producto")
            .only(
                "id",
                "cantidad",
                "costo_unitario",
                "costo_total",
                "precio_unitario",
                "precio_total",
                "tot_gran_total",
                "documento_id",
                "bodega__descripcion",
                "bodega_destino__descripcion",
                "producto__codigo",
                "producto__descripcion",
            )
        )

        documentos_qs = documentos_qs.prefetch_related(
            Prefetch(
                "documentos_items",
                queryset=items_qs_optimized,
                to_attr="items_filtrados",
            )
        )

        # Preparar datos de items
        items_data = []
        total_valor = Decimal("0.00")
        total_entradas = Decimal("0.00")
        total_salidas = Decimal("0.00")

        for doc in documentos_qs:
            items = doc.items_filtrados if hasattr(doc, "items_filtrados") else []
            es_entrada = (
                doc.tipo_de_documento.es_entrada() if doc.tipo_de_documento else False
            )

            for item in items:
                valor_unitario_item, valor_total_item = (
                    cls._valor_item_informe_detallado(item, es_entrada)
                )
                total_valor += valor_total_item

                cantidad_item = item.cantidad or Decimal("0.00")
                if es_entrada:
                    total_entradas += cantidad_item
                else:
                    total_salidas += cantidad_item

                item_info = DocumentoItemDetalladoDTO(
                    tipo_documento=(
                        doc.tipo_de_documento.descripcion
                        if doc.tipo_de_documento
                        else ""
                    ),
                    prefijo=doc.prefijo or "",
                    numero=doc.numero_documento,
                    fecha=doc.fecha,
                    tercero=doc.tercero.nombre_completo if doc.tercero else "",
                    bodega=item.bodega.descripcion if item.bodega else "",
                    bodega_destino=(
                        item.bodega_destino.descripcion if item.bodega_destino else ""
                    ),
                    producto_codigo=item.producto.codigo if item.producto else "",
                    producto_descripcion=(
                        item.producto.descripcion if item.producto else ""
                    ),
                    cantidad=formato_colombiano(float(item.cantidad or 0)),
                    valor_unitario=formato_colombiano(float(valor_unitario_item)),
                    valor_total=formato_colombiano(float(valor_total_item)),
                    valor_total_raw=valor_total_item,
                )
                items_data.append(asdict(item_info))

        # Estadísticas
        valor_promedio = Decimal("0.00")
        item_mayor_valor = None

        if items_data:
            valor_promedio = total_valor / len(items_data)
            item_mayor = max(items_data, key=lambda x: x["valor_total_raw"])
            item_mayor_valor = {
                "producto_codigo": item_mayor["producto_codigo"],
                "producto_descripcion": item_mayor["producto_descripcion"],
                "valor_total": item_mayor["valor_total"],
                "valor_total_raw": item_mayor["valor_total_raw"],
            }

        # Distribución por tipo de documento
        distribucion = defaultdict(int)
        for item in items_data:
            distribucion[item["tipo_documento"]] += 1

        grafico_distribucion = [
            {"tipo": tipo, "cantidad": cantidad}
            for tipo, cantidad in sorted(
                distribucion.items(), key=lambda x: x[1], reverse=True
            )
        ]

        # Porcentajes
        pct_entradas, pct_salidas = cls._calcular_porcentajes_movimientos(
            total_entradas, total_salidas
        )

        return DatosDetalladoDTO(
            items_data=items_data,
            total_valor=total_valor,
            total_entradas=total_entradas,
            total_salidas=total_salidas,
            valor_promedio=valor_promedio,
            item_mayor_valor=item_mayor_valor,
            grafico_distribucion=grafico_distribucion,
            pct_entradas=pct_entradas,
            pct_salidas=pct_salidas,
        )

    # =========================================================================
    # MÉTODOS DE FILTRADO
    # =========================================================================

    @staticmethod
    def _filtros_q_cabecera_informes_varios(
        fecha_desde: date,
        fecha_hasta: date,
        params: InformesVariosParamsDTO,
    ) -> Q:
        filters = Q(fecha__range=[fecha_desde, fecha_hasta])
        if params.numero_desde is not None:
            filters &= Q(numero_documento__gte=params.numero_desde)
        if params.numero_hasta is not None:
            filters &= Q(numero_documento__lte=params.numero_hasta)
        if params.prefijos:
            filters &= Q(prefijo__in=params.prefijos)
        elif params.prefijo:
            filters &= Q(prefijo__iexact=params.prefijo)
        if params.tipos_documento_ids:
            filters &= Q(tipo_de_documento_id__in=params.tipos_documento_ids)
        if params.tercero_id:
            filters &= Q(tercero_id=params.tercero_id)
        if params.vendedores_ids:
            filters &= Q(vendedor_id__in=params.vendedores_ids)
        if params.formas_pago_ids:
            filters &= Q(forma_de_pago_id__in=params.formas_pago_ids)
        return filters

    @staticmethod
    def _hay_filtros_items_informes_varios(params: InformesVariosParamsDTO) -> bool:
        return bool(
            params.bodegas_ids
            or params.bodegas_destino_ids
            or params.producto_id
            or params.grupos_ids
            or params.subgrupos_ids
            or params.tipos_inventarios_ids
            or params.unidades_medida_ids
            or params.referencia
        )

    @classmethod
    def _aplicar_filtro_items_a_documentos_qs(
        cls, documentos_qs, params: InformesVariosParamsDTO
    ):
        if not cls._hay_filtros_items_informes_varios(params):
            return documentos_qs
        items_filters = cls._construir_filtros_items(params)
        documentos_con_items = (
            DocumentoItem.objects.filter(items_filters)
            .values_list("documento_id", flat=True)
            .distinct()
        )
        documentos_qs = documentos_qs.filter(id__in=documentos_con_items)
        logger.debug(
            "Filtros de items aplicados: %s documentos encontrados",
            len(documentos_con_items),
        )
        return documentos_qs

    @classmethod
    def _queryset_documentos_cabecera_informes_varios(cls, filters):
        return (
            Documento.objects.filter(filters)
            .select_related("tipo_de_documento", "tercero", "vendedor", "forma_de_pago")
            .annotate(cantidad_total=Sum("documentos_items__cantidad"))
            .only(
                "id",
                "fecha",
                "numero_documento",
                "prefijo",
                "documento_externo",
                "tot_gran_total",
                "tipo_de_documento__id",
                "tipo_de_documento__descripcion",
                "tipo_de_documento__naturaleza",
                "tercero__identificacion",
                "tercero__nombre_1",
                "tercero__nombre_2",
                "tercero__apellido_1",
                "tercero__apellido_2",
                "tercero__descripcion",
                "vendedor__nombre",
                "forma_de_pago__descripcion",
            )
            .order_by("fecha", "prefijo", "numero_documento")
        )

    @classmethod
    def _obtener_documentos_filtrados(
        cls,
        fecha_desde: date,
        fecha_hasta: date,
        params: InformesVariosParamsDTO,
    ):
        """Obtiene los documentos filtrados según los parámetros.

        Aplica filtros de cabecera directamente al documento y filtros de items
        mediante subconsulta para evitar duplicados.

        Optimización: Un solo query con select_related para relaciones necesarias.

        Args:
            fecha_desde: Fecha inicial del rango (date).
            fecha_hasta: Fecha final del rango (date).
            params: DTO con todos los parámetros de filtrado.

        Returns:
            QuerySet de Documento filtrado y optimizado.
        """
        filters = cls._filtros_q_cabecera_informes_varios(
            fecha_desde, fecha_hasta, params
        )

        # Optimización: select_related para evitar N+1 queries en relaciones
        # Optimización: annotate con Sum para obtener cantidad_total sin queries adicionales
        # Optimización: .only() para cargar solo campos necesarios
        documentos_qs = cls._queryset_documentos_cabecera_informes_varios(filters)

        # Filtros de items (requieren subconsulta para evitar duplicados)
        # Esto es necesario porque los filtros de items pueden generar múltiples
        # coincidencias por documento, causando duplicados en el resultado
        return cls._aplicar_filtro_items_a_documentos_qs(documentos_qs, params)

    @classmethod
    def _construir_filtros_items(
        cls,
        params: InformesVariosParamsDTO,
    ) -> Q:
        """
        Construye los filtros Q para items de documentos (DRY - Don't Repeat Yourself).

        Este método centraliza la lógica de filtrado de items para reutilización
        en diferentes partes del servicio.

        NOTA: Para campos que pueden ser NULL (bodega_destino, grupo, subgrupo,
        unidad_medida), se incluyen los NULL junto con la lista de IDs para no
        excluir registros que no tienen valor asignado cuando el usuario
        selecciona "todos".

        Args:
            params: DTO con parámetros de filtrado de items.

        Returns:
            Objeto Q con los filtros combinados usando operador AND (&).
        """
        items_filters = Q()

        if params.bodegas_ids:
            items_filters &= Q(bodega_id__in=params.bodegas_ids)
        if params.bodegas_destino_ids:
            # NOTA: Se incluyen items sin bodega destino (NULL) para evitar exclusiones
            # inesperadas. Esto significa que el filtro es inclusivo: muestra los items
            # con bodega_destino en la lista Y los que no tienen bodega destino asignada.
            # Si se requiere comportamiento estricto (solo las bodegas seleccionadas),
            # considerar agregar un parámetro explícito incluir_sin_bodega_destino.
            items_filters &= Q(bodega_destino_id__in=params.bodegas_destino_ids) | Q(
                bodega_destino_id__isnull=True
            )
        if params.producto_id:
            items_filters &= Q(producto_id=params.producto_id)
        if params.grupos_ids:
            # NOTA: Se incluyen productos sin grupo (NULL) para evitar exclusiones
            # inesperadas. Similar al comportamiento de bodega_destino, esto hace
            # que el filtro sea inclusivo.
            items_filters &= Q(producto__grupo_id__in=params.grupos_ids) | Q(
                producto__grupo_id__isnull=True
            )
        if params.subgrupos_ids:
            # NOTA: Se incluyen productos sin subgrupo (NULL) para comportamiento
            # inclusivo consistente con otros filtros.
            items_filters &= Q(producto__subgrupo_id__in=params.subgrupos_ids) | Q(
                producto__subgrupo_id__isnull=True
            )
        if params.tipos_inventarios_ids:
            # Incluir NULL para no excluir productos sin tipo inventario
            items_filters &= Q(
                producto__tipo_inventario_id__in=params.tipos_inventarios_ids
            ) | Q(producto__tipo_inventario_id__isnull=True)
        if params.unidades_medida_ids:
            # Incluir NULL para no excluir productos sin unidad de medida
            items_filters &= Q(
                producto__unidad_medida_id__in=params.unidades_medida_ids
            ) | Q(producto__unidad_medida_id__isnull=True)
        if params.referencia:
            items_filters &= Q(producto__referencia__icontains=params.referencia)

        return items_filters

    # =========================================================================
    # INFORME TOTALIZADO POR DOCUMENTO
    # =========================================================================

    @classmethod
    def _generar_informe_totalizado(
        cls,
        request,
        documentos_qs,
        fecha_desde: date,
        fecha_hasta: date,
        params: InformesVariosParamsDTO,
    ) -> FileResponse:
        """Genera el informe totalizado por documento en PDF.

        Delega el cálculo de datos a `calcular_datos_totalizado` y se limita
        a construir el contexto del template y renderizar el PDF.

        Args:
            request: HttpRequest con datos de sesión y empresa.
            documentos_qs: QuerySet de documentos filtrados.
            fecha_desde: Fecha inicial del periodo (date).
            fecha_hasta: Fecha final del periodo (date).
            params: DTO con todos los parámetros de filtrado.

        Returns:
            FileResponse con el PDF generado.
        """
        # --- Calcular datos (lógica centralizada) ---
        datos = cls.calcular_datos_totalizado(documentos_qs)

        # --- Agregar datos de gráfico SVG (específico de PDF) ---
        cls._agregar_datos_grafico(
            datos.grafico_distribucion, len(datos.documentos_data), "cantidad"
        )

        # Formatear valores monetarios para el template
        for item in datos.grafico_distribucion:
            if "valor" in item:
                item["valor_fmt"] = formato_colombiano(float(item["valor"]))

        # --- Construir contexto base y específico ---
        context = cls._construir_contexto_base(
            request,
            fecha_desde,
            fecha_hasta,
            params,
            datos.total_entradas,
            datos.total_salidas,
        )

        # Agregar datos específicos del informe totalizado
        context.update(
            {
                "tipo_reporte": "Totalizado por Documento",
                "documentos": datos.documentos_data,
                "total_documentos": len(datos.documentos_data),
                "total_valor": formato_colombiano(float(datos.total_valor)),
                "total_valor_fmt": f"$ {formato_colombiano(float(datos.total_valor))}",
                "valor_promedio": formato_colombiano(float(datos.valor_promedio)),
                "documento_mayor_valor": datos.documento_mayor_valor,
                "grafico_distribucion": datos.grafico_distribucion,
            }
        )

        logger.info(
            f"Informe totalizado generado: {len(datos.documentos_data)} documentos "
            f"({fecha_desde:%Y-%m-%d} a {fecha_hasta:%Y-%m-%d}), "
            f"Total: ${datos.total_valor}, Promedio: ${datos.valor_promedio}, "
            f"Entradas: {context['porcentaje_entradas']}%, Salidas: {context['porcentaje_salidas']}%"
        )

        # --- Generar PDF ---
        html = render_to_string(
            "pdf_templates/informes_varios_totalizado.html", context
        )
        pdf_bytes = HTML(string=html, base_url=".").write_pdf()

        # Validar que se generó contenido
        if not pdf_bytes:
            raise ValueError(_("El PDF generado está vacío"))

        response = FileResponse(BytesIO(pdf_bytes), content_type="application/pdf")
        filename = f"informe_totalizado_{fecha_desde:%Y%m%d}_{fecha_hasta:%Y%m%d}.pdf"
        response["Content-Disposition"] = f'inline; filename="{filename}"'
        return response

    # =========================================================================
    # INFORME DETALLADO POR DOCUMENTO
    # =========================================================================

    @classmethod
    def _generar_informe_detallado(
        cls,
        request,
        documentos_qs,
        fecha_desde: date,
        fecha_hasta: date,
        params: InformesVariosParamsDTO,
    ) -> FileResponse:
        """Genera el informe detallado por documento en PDF.

        Delega el cálculo de datos a `calcular_datos_detallado` y se limita
        a construir el contexto del template y renderizar el PDF.

        Args:
            request: HttpRequest con datos de sesión y empresa.
            documentos_qs: QuerySet de documentos filtrados.
            fecha_desde: Fecha inicial del periodo (date).
            fecha_hasta: Fecha final del periodo (date).
            params: DTO con todos los parámetros de filtrado.

        Returns:
            FileResponse con el PDF generado.
        """
        # --- Calcular datos (lógica centralizada) ---
        datos = cls.calcular_datos_detallado(documentos_qs, params)

        # --- Agregar datos de gráfico SVG (específico de PDF) ---
        if datos.grafico_distribucion:
            cls._agregar_datos_grafico(
                datos.grafico_distribucion, len(datos.items_data), "cantidad"
            )

        # --- Construir contexto base y específico ---
        context = cls._construir_contexto_base(
            request,
            fecha_desde,
            fecha_hasta,
            params,
            datos.total_entradas,
            datos.total_salidas,
        )

        # Agregar datos específicos del informe detallado
        context.update(
            {
                "tipo_reporte": "Detallado por Documento",
                "items": datos.items_data,
                "total_items": len(datos.items_data),
                "total_valor": formato_colombiano(float(datos.total_valor)),
                "total_valor_fmt": f"$ {formato_colombiano(float(datos.total_valor))}",
                "valor_promedio": formato_colombiano(float(datos.valor_promedio)),
                "item_mayor_valor": datos.item_mayor_valor,
                "grafico_distribucion": datos.grafico_distribucion,
            }
        )

        logger.info(
            f"Informe detallado generado: {len(datos.items_data)} items "
            f"({fecha_desde:%Y-%m-%d} a {fecha_hasta:%Y-%m-%d}), "
            f"Total: ${datos.total_valor}, Promedio: ${datos.valor_promedio}, "
            f"Entradas: {context['porcentaje_entradas']}%, Salidas: {context['porcentaje_salidas']}%"
        )

        # --- Generar PDF ---
        html = render_to_string("pdf_templates/informes_varios_detallado.html", context)
        pdf_bytes = HTML(string=html, base_url=".").write_pdf()

        # Validar que se generó contenido
        if not pdf_bytes:
            raise ValueError(_("El PDF generado está vacío"))

        response = FileResponse(BytesIO(pdf_bytes), content_type="application/pdf")
        filename = f"informe_detallado_{fecha_desde:%Y%m%d}_{fecha_hasta:%Y%m%d}.pdf"
        response["Content-Disposition"] = f'inline; filename="{filename}"'
        return response

    # =========================================================================
    # MÉTODOS DE UTILIDAD
    # =========================================================================

    @classmethod
    def _construir_filtros_display(
        cls,
        fecha_desde: date,
        fecha_hasta: date,
        params: InformesVariosParamsDTO,
    ) -> Dict[str, Any]:
        """Construye el diccionario de filtros aplicados para mostrar en el PDF.

        Args:
            fecha_desde: Fecha inicial ya parseada (date).
            fecha_hasta: Fecha final ya parseada (date).
            params: DTO con todos los parámetros de filtrado.

        Returns:
            Diccionario con los filtros aplicados.
        """
        filtros = {
            "fecha_desde": fecha_desde.strftime("%Y/%m/%d"),
            "fecha_hasta": fecha_hasta.strftime("%Y/%m/%d"),
            "numero_desde": params.numero_desde,
            "numero_hasta": params.numero_hasta,
            "prefijo": (
                ", ".join(params.prefijos)
                if params.prefijos
                else (params.prefijo or "")
            ),
            "tipos_documento_nombres": [],
            "tercero_nit": "",
            "tercero_nombre": "",
            "vendedores_nombres": [],
            "formas_pago_nombres": [],
            "bodegas_nombres": [],
            "bodegas_destino_nombres": [],
            "producto_codigo": "",
            "producto_nombre": "",
            # Información adicional del producto (cuando se selecciona uno específico)
            "producto_grupo": "",
            "producto_subgrupo": "",
            "producto_tipo_inventario": "",
            "producto_unidad_medida": "",
            "producto_referencia": "",
            # Filtros individuales (cuando NO se selecciona producto específico)
            "grupos_nombres": [],
            "subgrupos_nombres": [],
            "tipos_inventario_nombres": [],
            "unidades_medida_nombres": [],
            "referencia": params.referencia or "",
        }

        # Tipos de documento
        if params.tipos_documento_ids:
            tipos_docs = (
                TipoDocumento.objects.filter(id__in=params.tipos_documento_ids)
                .only("descripcion")
                .values_list("descripcion", flat=True)
            )
            filtros["tipos_documento_nombres"] = list(tipos_docs)

        # Tercero
        if params.tercero_id:
            tercero = (
                Tercero.objects.filter(id=params.tercero_id)
                .only(
                    "identificacion",
                    "nombre_1",
                    "nombre_2",
                    "apellido_1",
                    "apellido_2",
                    "descripcion",
                    "activo",
                )
                .first()
            )
            if tercero:
                # Mejora: Advertir si el tercero está inactivo (reportes históricos permitidos)
                if not tercero.activo:
                    logger.warning(
                        f"Generando informe con tercero inactivo: "
                        f"NIT={tercero.identificacion}, Nombre={tercero.nombre_completo}"
                    )
                filtros["tercero_nit"] = tercero.identificacion
                filtros["tercero_nombre"] = tercero.nombre_completo

        # Vendedores
        if params.vendedores_ids:
            vendedores = (
                Vendedores.objects.filter(id__in=params.vendedores_ids)
                .only("nombre")
                .values_list("nombre", flat=True)
            )
            filtros["vendedores_nombres"] = list(vendedores)

        # Formas de pago
        if params.formas_pago_ids:
            formas_pago = (
                FormaDePago.objects.filter(id__in=params.formas_pago_ids)
                .only("descripcion")
                .values_list("descripcion", flat=True)
            )
            filtros["formas_pago_nombres"] = list(formas_pago)

        # Bodegas
        if params.bodegas_ids:
            bodegas = (
                Bodega.objects.filter(id__in=params.bodegas_ids)
                .only("descripcion")
                .values_list("descripcion", flat=True)
            )
            filtros["bodegas_nombres"] = list(bodegas)

        # Bodegas destino
        if params.bodegas_destino_ids:
            bodegas_destino = (
                Bodega.objects.filter(id__in=params.bodegas_destino_ids)
                .only("descripcion")
                .values_list("descripcion", flat=True)
            )
            filtros["bodegas_destino_nombres"] = list(bodegas_destino)

        # Producto - Si hay producto seleccionado, obtener TODA su información
        if params.producto_id:
            # Optimización: select_related para cargar relaciones en una sola query
            # Optimización: .only() para cargar solo campos necesarios
            producto = (
                Producto.objects.filter(id=params.producto_id)
                .select_related("grupo", "subgrupo", "tipo_inventario", "unidad_medida")
                .only(
                    "codigo",
                    "descripcion",
                    "referencia",
                    "activo",
                    "grupo__descripcion",
                    "subgrupo__descripcion",
                    "tipo_inventario__descripcion",
                    "unidad_medida__descripcion",
                )
                .first()
            )
            if producto:
                # Mejora: Advertir si el producto está inactivo (reportes históricos permitidos)
                if not producto.activo:
                    logger.warning(
                        f"Generando informe con producto inactivo: "
                        f"Código={producto.codigo}, Descripción={producto.descripcion}"
                    )

                filtros["producto_codigo"] = producto.codigo
                filtros["producto_nombre"] = producto.descripcion
                # Información adicional del producto
                filtros["producto_grupo"] = (
                    producto.grupo.descripcion if producto.grupo else ""
                )
                filtros["producto_subgrupo"] = (
                    producto.subgrupo.descripcion if producto.subgrupo else ""
                )
                filtros["producto_tipo_inventario"] = (
                    producto.tipo_inventario.descripcion
                    if producto.tipo_inventario
                    else ""
                )
                filtros["producto_unidad_medida"] = (
                    producto.unidad_medida.descripcion if producto.unidad_medida else ""
                )
                filtros["producto_referencia"] = producto.referencia or ""
        else:
            # Si NO hay producto seleccionado, mostrar filtros individuales
            # Grupos
            if params.grupos_ids:
                grupos = (
                    Grupo.objects.filter(id__in=params.grupos_ids)
                    .only("descripcion")
                    .values_list("descripcion", flat=True)
                )
                filtros["grupos_nombres"] = list(grupos)

            # Subgrupos
            if params.subgrupos_ids:
                subgrupos = (
                    Subgrupo.objects.filter(id__in=params.subgrupos_ids)
                    .only("descripcion")
                    .values_list("descripcion", flat=True)
                )
                filtros["subgrupos_nombres"] = list(subgrupos)

            # Tipos de inventario
            if params.tipos_inventarios_ids:
                tipos_inv = (
                    TipoDeInventario.objects.filter(id__in=params.tipos_inventarios_ids)
                    .only("descripcion")
                    .values_list("descripcion", flat=True)
                )
                filtros["tipos_inventario_nombres"] = list(tipos_inv)

            # Unidades de medida
            if params.unidades_medida_ids:
                unidades = (
                    UnidadDeMedida.objects.filter(id__in=params.unidades_medida_ids)
                    .only("descripcion")
                    .values_list("descripcion", flat=True)
                )
                filtros["unidades_medida_nombres"] = list(unidades)

        return filtros

    # =========================================================================
    # MÉTODOS DE GRÁFICOS: Generación de datos para visualización
    # =========================================================================

    @classmethod
    def _calcular_porcentajes_movimientos(
        cls, total_entradas: Decimal, total_salidas: Decimal
    ) -> Tuple[float, float]:
        """
        Calcula los porcentajes de entradas y salidas sobre el total de movimientos.

        Fórmulas aplicadas:
        - Fórmula: Total Movimientos = Total Entradas + Total Salidas
        - Fórmula: % Entradas = (Total Entradas / Total Movimientos) × 100
        - Fórmula: % Salidas = (Total Salidas / Total Movimientos) × 100

        Args:
            total_entradas: Total de entradas (Decimal).
            total_salidas: Total de salidas (Decimal).

        Returns:
            Tupla (porcentaje_entradas, porcentaje_salidas) como floats redondeados a 1 decimal.
        """
        # Fórmula: Total Movimientos = Total Entradas + Total Salidas
        total_movimientos = total_entradas + total_salidas

        # Fórmula: % Entradas = (Total Entradas / Total Movimientos) × 100
        pct_entradas = (
            round(float(total_entradas / total_movimientos * 100), 1)
            if total_movimientos > 0
            else 0
        )

        # Fórmula: % Salidas = (Total Salidas / Total Movimientos) × 100
        pct_salidas = (
            round(float(total_salidas / total_movimientos * 100), 1)
            if total_movimientos > 0
            else 0
        )

        return pct_entradas, pct_salidas

    @classmethod
    def _formatear_cantidad(cls, cantidad: Decimal) -> str:
        """Formatea una cantidad numérica al estilo colombiano (con punto como separador
        de miles).

        Args:
            cantidad: Cantidad a formatear (Decimal).

        Returns:
            String formateado (ejemplo: "1.234" para 1234).
        """
        return f"{int(cantidad):,}".replace(",", ".")

    @classmethod
    def _obtener_datos_empresa_logo(cls, request) -> Tuple[Dict, Dict[str, str]]:
        """Obtiene los datos de la empresa y el logo para PDF.

        Args:
            request: HttpRequest con datos de sesión.

        Returns:
            Tupla (datos_empresa, logo_context).
        """
        empresa = DocumentoImpresionService.get_datos_empresa(request)
        logo_ctx = DocumentoImpresionService.get_logo_context(request)
        return empresa, logo_ctx

    @classmethod
    def _construir_contexto_base(
        cls,
        request,
        fecha_desde: date,
        fecha_hasta: date,
        params: InformesVariosParamsDTO,
        total_entradas: Decimal,
        total_salidas: Decimal,
    ) -> Dict[str, Any]:
        """Construye el contexto base común para ambos tipos de informes.

        Args:
            request: HttpRequest con datos de sesión.
            fecha_desde: Fecha inicial del periodo (date).
            fecha_hasta: Fecha final del periodo (date).
            params: DTO con parámetros de filtrado.
            total_entradas: Total de entradas del periodo.
            total_salidas: Total de salidas del periodo.

        Returns:
            Diccionario con campos comunes del contexto.
        """
        # Obtener datos de empresa y logo
        empresa, logo_ctx = cls._obtener_datos_empresa_logo(request)

        # Calcular porcentajes de movimientos
        pct_entradas, pct_salidas = cls._calcular_porcentajes_movimientos(
            total_entradas, total_salidas
        )

        return {
            "empresa": empresa,
            **logo_ctx,
            "fecha_generacion": datetime.now(),
            "filtros": cls._construir_filtros_display(fecha_desde, fecha_hasta, params),
            # Estadísticas de entradas y salidas (son cantidades, no valores monetarios)
            "total_entradas": cls._formatear_cantidad(total_entradas),
            "total_salidas": cls._formatear_cantidad(total_salidas),
            "porcentaje_entradas": pct_entradas,
            "porcentaje_salidas": pct_salidas,
        }

    @classmethod
    def _calcular_arc_path(
        cls,
        angulo_inicio: float,
        angulo_fin: float,
        radio: int = SVG_RADIO_DEFAULT,
        cx: int = SVG_CENTRO_X_DEFAULT,
        cy: int = SVG_CENTRO_Y_DEFAULT,
    ) -> str:
        """
        Genera el path SVG para un arco de dona (gráfico de pastel).

        Convierte ángulos en grados a coordenadas cartesianas para dibujar
        el arco en formato SVG.

        Fórmulas aplicadas:
        - Conversión a radianes: rad = (grados - 90) × π / 180
        - Punto en círculo: x = cx + radio × cos(rad), y = cy + radio × sin(rad)
        - Large arc flag: 1 si ángulo > 180°, 0 si ángulo <= 180°

        Args:
            angulo_inicio: Ángulo de inicio en grados (0° = arriba).
            angulo_fin: Ángulo final en grados.
            radio: Radio del arco en unidades SVG (default SVG_RADIO_DEFAULT).
            cx, cy: Centro del círculo en unidades SVG (default SVG_CENTRO_X_DEFAULT, SVG_CENTRO_Y_DEFAULT).

        Returns:
            String con el path SVG del arco en formato:
            "M x1 y1 A radio radio 0 large_arc 1 x2 y2"
        """
        # Convertir grados a radianes (restar 90° para iniciar en la parte superior)
        start_rad = math.radians(angulo_inicio - 90)
        end_rad = math.radians(angulo_fin - 90)

        # Calcular coordenadas de inicio y fin del arco
        x1, y1 = cx + radio * math.cos(start_rad), cy + radio * math.sin(start_rad)
        x2, y2 = cx + radio * math.cos(end_rad), cy + radio * math.sin(end_rad)

        # Determinar si el arco es mayor a 180° (large arc flag)
        large_arc = 1 if (angulo_fin - angulo_inicio) > 180 else 0

        # Retornar path SVG en formato estándar
        return (
            f"M {x1:.2f} {y1:.2f} A {radio} {radio} 0 {large_arc} 1 {x2:.2f} {y2:.2f}"
        )

    @classmethod
    def _agregar_datos_grafico(
        cls, items: List[Dict], total: int, campo_valor: str = "cantidad"
    ):
        """
        Agrega datos de gráfico (porcentaje, arc_path, colores) a cada item.

        Este método modifica in-place la lista de items, agregando campos necesarios
        para renderizar el gráfico de pastel en SVG.

        Fórmulas aplicadas:
        - Fórmula: Porcentaje = (Valor / Total) × 100
        - Fórmula: Ángulo del Segmento = (Porcentaje / 100) × 360°
        - Nota: Se limita a 359.9° para evitar círculos completos

        Args:
            items: Lista de items a procesar (modificada in-place).
            total: Total para calcular porcentajes.
            campo_valor: Nombre del campo con el valor numérico (default 'cantidad').

        Side Effects:
            Agrega los siguientes campos a cada item:
            - porcentaje: Porcentaje del total (float).
            - arc_path: Path SVG del arco (string).
            - color, color_oscuro, color_claro: Colores de la paleta.
            - color_gradiente, bg_light, bg_dark: Colores adicionales.
        """
        angulo_acumulado = 0

        for i, item in enumerate(items):
            valor = item.get(campo_valor, 0)

            # Fórmula: Porcentaje = (Valor / Total) × 100
            porcentaje = (valor / float(total) * 100) if total > 0 else 0

            # Fórmula: Ángulo del Segmento = (Porcentaje / 100) × 360°
            # Limitar a SVG_ANGULO_MAXIMO para evitar círculos completos (SVG no renderiza 360°)
            angulo_segmento = min((porcentaje / 100) * 360, SVG_ANGULO_MAXIMO)
            angulo_fin = angulo_acumulado + angulo_segmento

            # Agregar datos calculados al item
            item["porcentaje"] = round(porcentaje, 1)
            item["arc_path"] = cls._calcular_arc_path(angulo_acumulado, angulo_fin)

            # Asignar colores de la paleta (rotar si hay más items que colores)
            paleta = cls.PALETA_COLORES[i % len(cls.PALETA_COLORES)]
            item["color"] = paleta["principal"]
            item["color_oscuro"] = paleta["oscuro"]
            item["color_claro"] = paleta["claro"]
            item["color_gradiente"] = paleta["gradiente"]
            item["bg_light"] = paleta["bg_light"]
            item["bg_dark"] = paleta["bg_dark"]

            # Acumular ángulo para el siguiente segmento
            angulo_acumulado = angulo_fin
