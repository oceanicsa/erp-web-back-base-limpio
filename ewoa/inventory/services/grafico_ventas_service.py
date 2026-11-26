"""
Gráfico de Ventas Service
=========================
Genera el informe de Gráfico de Ventas con visualización gráfica de las ventas.

Este servicio proporciona:
- Análisis de ventas por diferentes agrupaciones (día, mes, tercero, etc.).
- Datos para renderizar gráficos de barras o líneas.
- Exportación a PDF y Excel.

Agrupaciones Disponibles:
-------------------------
- dia: Total por fecha.
- mes: Total por mes.
- tercero: Total por tercero/cliente.
- grupo_producto: Total por grupo de producto.
- vendedor: Total por vendedor.
- bodega: Total por bodega.
- dia_semana: Total por día de la semana (lun, mar, mie, jue, vie, sab, dom).
- ciudad_tercero: Total por ciudad del tercero.
- tipo_tercero: Total por tipo de tercero.

Utilidades reutilizadas:
- formatters.formato_colombiano: Para formatear números en formato colombiano.
- date_utils.validar_rango_fechas: Para validación robusta de fechas.
- DocumentoImpresionService: Para logo y datos de empresa.

Mejoras aplicadas:
- Dataclasses con método to_dict() para conversión a template.
- Optimización de queries con select_related.
- Logging comprehensivo para depuración y auditoría.
- Eliminación de código/imports no utilizados.
"""
import html
import logging
from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import Decimal
from io import BytesIO
from typing import Any, Dict, List, Optional

from django.db.models import Q, Sum
from django.db.models.functions import (
    Coalesce,
    ExtractMonth,
    ExtractWeekDay,
    ExtractYear,
    TruncDate,
)
from django.http import FileResponse, HttpResponse
from django.template.loader import render_to_string
from django.utils.translation import gettext as _
from weasyprint import HTML

from ewoa.core.constants.informe_chart_colors import (
    BRAND_BLUE,
    BRAND_NAVY,
    informe_chart_color,
)
from ewoa.inventory.models.documentos import DocumentoItem, EstadoEdicionChoices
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

DIAS_SEMANA = {
    1: "Domingo",
    2: "Lunes",
    3: "Martes",
    4: "Miércoles",
    5: "Jueves",
    6: "Viernes",
    7: "Sábado",
}

MESES = {
    1: "Enero",
    2: "Febrero",
    3: "Marzo",
    4: "Abril",
    5: "Mayo",
    6: "Junio",
    7: "Julio",
    8: "Agosto",
    9: "Septiembre",
    10: "Octubre",
    11: "Noviembre",
    12: "Diciembre",
}

AGRUPACIONES_VALIDAS = [
    "dia",
    "mes",
    "tercero",
    "grupo_producto",
    "vendedor",
    "bodega",
    "dia_semana",
    "ciudad_tercero",
    "tipo_tercero",
]

TIPOS_GRAFICO_VALIDOS = ["lineal", "barras"]

SERIES_VALIDAS = ["total", "mes", "año"]

NOMBRES_AGRUPACION = {
    "dia": "Por Día",
    "mes": "Por Mes",
    "tercero": "Por Tercero/Cliente",
    "grupo_producto": "Por Grupo de Producto",
    "vendedor": "Por Vendedor",
    "bodega": "Por Bodega",
    "dia_semana": "Por Día de la Semana",
    "ciudad_tercero": "Por Ciudad del Tercero",
    "tipo_tercero": "Por Tipo de Tercero",
}

NOMBRES_SERIE = {
    "total": "Total",
    "mes": "Por Mes",
    "año": "Por Año",
}

# Constantes para SVG
SVG_ANCHO_DEFAULT = 700
SVG_ALTO_DEFAULT = 300
SVG_MARGEN_IZQ = 80
SVG_MARGEN_DER = 20
SVG_MARGEN_SUP = 30
SVG_MARGEN_INF = 80
SVG_NUM_LINEAS_GRID = 5
SVG_ANCHO_BARRA_MAX = 50
SVG_PROPORCION_BARRA = 0.7
SVG_ROTACION_LABEL_THRESHOLD = 6
SVG_ROTACION_ANGULO = -45
SVG_MAX_LENGTH_LABEL = 15

# Constantes para formateo de números
UMBRAL_MILLONES = 1_000_000
UMBRAL_MILES = 1_000


# =============================================================================
# DATACLASSES: Estructuras de datos tipadas (DTOs)
# =============================================================================


@dataclass
class GraficoVentasParamsDTO:
    """
    Parámetros de entrada para el informe de Gráfico de Ventas (Data Transfer Object).

    Attributes:
        fecha_desde: Fecha inicial en formato 'YYYY-MM-DD'. **Requerido**.
        fecha_hasta: Fecha final en formato 'YYYY-MM-DD'. **Requerido**.
        dato_graficar: Dato a graficar ('valor' o 'cantidad'). **Requerido**.
        incluir_impuestos: Si incluir impuestos en los valores. **Requerido**.
        agrupacion: Tipo de agrupación para el gráfico. **Requerido**.
        tipo_grafico: Tipo de gráfico ('lineal' o 'barras'). **Requerido**.
        serie: Serie de visualización ('total', 'mes', 'año'). **Requerido**.
        documentos_ids: Lista de IDs de documentos (opcional).
        option_key: Identificador de la opción del front (para estadísticas).
    """

    fecha_desde: str
    fecha_hasta: str
    dato_graficar: str  # 'valor' | 'cantidad'
    incluir_impuestos: bool
    agrupacion: str
    tipo_grafico: str  # 'lineal' | 'barras'
    serie: str  # 'total' | 'mes' | 'año'
    documentos_ids: Optional[List[int]] = None
    option_key: str = ""


@dataclass
class DatoGraficoDTO:
    """
    Representa un punto de datos en el gráfico (Data Transfer Object).

    Attributes:
        etiqueta: Etiqueta del eje X (categoría).
        valor: Valor numérico del punto.
    """

    etiqueta: str
    valor: Decimal

    def to_dict(self) -> Dict:
        """Convierte la dataclass a diccionario para el template."""
        return {
            "etiqueta": self.etiqueta,
            "valor": float(self.valor),
        }


@dataclass
class ResumenGraficoDTO:
    """
    Resumen estadístico del gráfico (Data Transfer Object).

    Attributes:
        total: Suma total de valores.
        promedio: Promedio de valores.
        maximo: Valor máximo.
        minimo: Valor mínimo.
        cantidad_registros: Número de registros/puntos.
    """

    total: Decimal = field(default_factory=lambda: Decimal("0"))
    promedio: Decimal = field(default_factory=lambda: Decimal("0"))
    maximo: Decimal = field(default_factory=lambda: Decimal("0"))
    minimo: Decimal = field(default_factory=lambda: Decimal("0"))
    cantidad_registros: int = 0

    def to_dict(self) -> Dict:
        """Convierte la dataclass a diccionario para el template."""
        return {
            "total": float(self.total),
            "promedio": float(self.promedio),
            "maximo": float(self.maximo),
            "minimo": float(self.minimo),
            "cantidad_registros": self.cantidad_registros,
        }


# =============================================================================
# SERVICIO
# =============================================================================


class GraficoVentasService:
    """
    Servicio para generar el informe de Gráfico de Ventas.

    Proporciona análisis visual de las ventas agrupadas por diferentes criterios,
    con soporte para gráficos de barras y líneas, y exportación a PDF y Excel.
    """

    # =========================================================================
    # MÉTODO PRINCIPAL: Obtener datos del informe
    # =========================================================================

    @classmethod
    def obtener_datos_informe(
        cls,
        request,
        params: GraficoVentasParamsDTO,
    ) -> Dict[str, Any]:
        """
        Obtiene los datos del informe de Gráfico de Ventas.

        Args:
            request: HttpRequest con datos de sesión y empresa.
            params: DTO con todos los parámetros de filtrado.

        Returns:
            Dict con los datos del gráfico, resumen y parámetros.

        Raises:
            ValueError: Si los parámetros son inválidos.
        """
        # --- Validar fechas ---
        fecha_desde, fecha_hasta = validar_rango_fechas(
            params.fecha_desde, params.fecha_hasta
        )

        # --- Validar parámetros ---
        cls._validar_parametros(params)

        logger.info(
            f"Generando Gráfico de Ventas desde {fecha_desde} hasta {fecha_hasta}, "
            f"agrupación: {params.agrupacion}, dato: {params.dato_graficar}"
        )

        # --- Obtener tipos de documento ---
        tipos_documento_ids = cls._obtener_tipos_documento(params.documentos_ids)

        if not tipos_documento_ids:
            raise ValueError(_("No se encontraron tipos de documento válidos"))

        # --- Ejecutar query principal ---
        datos_raw = cls._ejecutar_query_ventas(
            fecha_desde=fecha_desde,
            fecha_hasta=fecha_hasta,
            tipos_documento_ids=tipos_documento_ids,
            dato_graficar=params.dato_graficar,
            incluir_impuestos=params.incluir_impuestos,
            agrupacion=params.agrupacion,
        )

        # --- Procesar datos para el gráfico ---
        datos_grafico = cls._procesar_datos_grafico(datos_raw, params.agrupacion)

        # --- Calcular resumen ---
        resumen = cls._calcular_resumen(datos_grafico)

        logger.info(
            f"Gráfico de Ventas generado: {resumen.cantidad_registros} registros, "
            f"total: {resumen.total}"
        )

        return {
            "grafica": cls._formatear_datos_chartjs(datos_grafico),
            "resumen": resumen.to_dict(),
            "parametros": {
                "fecha_desde": fecha_desde,  # Retornar como date object
                "fecha_hasta": fecha_hasta,  # Retornar como date object
                "dato_graficar": params.dato_graficar,
                "agrupacion": params.agrupacion,
                "tipo_grafico": params.tipo_grafico,
                "serie": params.serie,
            },
        }

    # =========================================================================
    # MÉTODO: Exportación a PDF
    # =========================================================================

    @classmethod
    def obtener_contexto_exportacion(
        cls,
        request,
        params: GraficoVentasParamsDTO,
    ) -> Dict[str, Any]:
        """
        Obtiene el contexto completo para exportación (PDF y Excel).

        Centraliza la obtención de datos del informe junto con los nombres
        descriptivos, datos de empresa, labels/valores y resumen, para que
        tanto PDF como Excel reutilicen la misma lógica de negocio sin
        duplicar cálculos ni mapeos.

        Args:
            request: HttpRequest con datos de sesión y empresa.
            params: DTO con todos los parámetros de filtrado.

        Returns:
            Dict con:
                - datos: Resultado de obtener_datos_informe (grafica, resumen, parametros).
                - labels: Lista de etiquetas del eje X.
                - valores: Lista de valores numéricos.
                - resumen: Dict con estadísticas (total, promedio, max, min, registros).
                - fecha_desde: date parseada.
                - fecha_hasta: date parseada.
                - nombre_agrupacion: Nombre descriptivo de la agrupación.
                - nombre_dato: Nombre descriptivo del dato graficado.
                - nombre_serie: Nombre descriptivo de la serie.
                - nombre_tipo_grafico: "Barras" o "Lineal".
                - empresa: Dict con datos de empresa.
        """
        # Obtener datos calculados del informe (ya valida y parsea fechas internamente)
        datos = cls.obtener_datos_informe(request, params)

        # Reutilizar fechas ya validadas (ya son objetos date desde obtener_datos_informe)
        fecha_desde = datos["parametros"]["fecha_desde"]
        fecha_hasta = datos["parametros"]["fecha_hasta"]

        # Extraer labels y valores del gráfico
        grafica = datos["grafica"]
        labels = grafica.get("labels", [])
        valores = grafica.get("datasets", [{}])[0].get("data", [])
        resumen = datos["resumen"]

        # Nombres descriptivos centralizados
        nombre_agrupacion = NOMBRES_AGRUPACION.get(params.agrupacion, params.agrupacion)
        nombre_dato = (
            "Valor de Ventas"
            if params.dato_graficar == "valor"
            else "Cantidad de Ventas"
        )
        nombre_serie = NOMBRES_SERIE.get(params.serie, params.serie)
        nombre_tipo_grafico = "Barras" if params.tipo_grafico == "barras" else "Lineal"

        # Datos de empresa
        empresa = DocumentoImpresionService.get_datos_empresa(request)

        return {
            "datos": datos,
            "labels": labels,
            "valores": valores,
            "resumen": resumen,
            "fecha_desde": fecha_desde,
            "fecha_hasta": fecha_hasta,
            "nombre_agrupacion": nombre_agrupacion,
            "nombre_dato": nombre_dato,
            "nombre_serie": nombre_serie,
            "nombre_tipo_grafico": nombre_tipo_grafico,
            "empresa": empresa,
        }

    @classmethod
    def exportar_pdf(
        cls,
        request,
        params: GraficoVentasParamsDTO,
    ) -> FileResponse:
        """
        Exporta el informe de Gráfico de Ventas a PDF.

        Args:
            request: HttpRequest con datos de sesión y empresa.
            params: DTO con todos los parámetros de filtrado.

        Returns:
            FileResponse con el PDF generado.

        Raises:
            ValueError: Si los parámetros son inválidos.
        """
        # Obtener contexto completo para exportación
        contexto = cls.obtener_contexto_exportacion(request, params)

        # Preparar datos para la tabla del PDF
        labels = contexto["labels"]
        valores = contexto["valores"]

        # Formatear valores con formato colombiano para la tabla
        datos_lista = [
            (label, formato_colombiano(valor)) for label, valor in zip(labels, valores)
        ]

        # Generar gráfico SVG
        grafico_svg = cls._generar_grafico_svg(
            labels=labels,
            valores=valores,
            tipo_grafico=params.tipo_grafico,
        )

        # Preparar resumen con valores formateados
        resumen = contexto["resumen"]
        resumen_formateado = {
            **resumen,
            "total_formateado": formato_colombiano(resumen["total"]),
            "promedio_formateado": formato_colombiano(resumen["promedio"]),
            "maximo_formateado": formato_colombiano(resumen["maximo"]),
            "minimo_formateado": formato_colombiano(resumen["minimo"]),
        }

        # Preparar contexto para el template
        context = {
            "titulo": "Gráfico de Ventas",
            "empresa": contexto["empresa"],
            **DocumentoImpresionService.get_logo_context(request),
            "fecha_generacion": datetime.now(),
            "fecha_desde": contexto["fecha_desde"],
            "fecha_hasta": contexto["fecha_hasta"],
            "dato_graficar": contexto["nombre_dato"],
            "agrupacion": contexto["nombre_agrupacion"],
            "tipo_grafico": contexto["nombre_tipo_grafico"],
            "serie": contexto["nombre_serie"],
            "incluir_impuestos": "Sí" if params.incluir_impuestos else "No",
            "datos_lista": datos_lista,
            "resumen": resumen_formateado,
            "grafico_svg": grafico_svg,
        }

        # Renderizar HTML y generar PDF
        html_content = render_to_string("pdf_templates/grafico_ventas.html", context)
        pdf_bytes = HTML(string=html_content).write_pdf()

        # Validar que se generó contenido
        if not pdf_bytes:
            raise ValueError(_("El PDF generado está vacío"))

        # Crear nombre de archivo
        nombre_archivo = f"grafico_ventas_{contexto['fecha_desde']:%Y%m%d}_{contexto['fecha_hasta']:%Y%m%d}.pdf"

        logger.info(f"PDF Gráfico de Ventas generado: {nombre_archivo}")

        # Retornar como FileResponse
        response = FileResponse(BytesIO(pdf_bytes), content_type="application/pdf")
        response["Content-Disposition"] = f'inline; filename="{nombre_archivo}"'
        return response

    # =========================================================================
    # MÉTODO: Exportación a Excel
    # =========================================================================

    @classmethod
    def exportar_excel(
        cls,
        request,
        params: GraficoVentasParamsDTO,
    ) -> HttpResponse:
        """
        Exporta el informe de Gráfico de Ventas a Excel.

        Delega la generación al servicio especializado
        ``GraficoVentasExcelService`` que usa xlsxwriter para producir
        un archivo profesional con tabla, resumen y gráfico nativo de Excel.

        Args:
            request: HttpRequest con datos de sesión y empresa.
            params: DTO con todos los parámetros de filtrado.

        Returns:
            HttpResponse con el archivo Excel.

        Raises:
            ValueError: Si los parámetros son inválidos.
        """
        from ewoa.inventory.services.grafico_ventas_excel_service import (
            GraficoVentasExcelService,
        )

        return GraficoVentasExcelService.generar_excel(request, params)

    # =========================================================================
    # MÉTODOS DE VALIDACIÓN
    # =========================================================================

    @staticmethod
    def _validar_parametros(params: GraficoVentasParamsDTO) -> None:
        """
        Valida los parámetros de entrada.

        Raises:
            ValueError: Si algún parámetro es inválido.
        """
        if params.dato_graficar not in ["valor", "cantidad"]:
            raise ValueError(
                _("dato_graficar debe ser 'valor' o 'cantidad'")
            )

        if params.agrupacion not in AGRUPACIONES_VALIDAS:
            raise ValueError(
                f"agrupacion debe ser una de: {', '.join(AGRUPACIONES_VALIDAS)}"
            )

        if params.tipo_grafico not in TIPOS_GRAFICO_VALIDOS:
            raise ValueError(
                f"tipo_grafico debe ser una de: {', '.join(TIPOS_GRAFICO_VALIDOS)}"
            )

        if params.serie not in SERIES_VALIDAS:
            raise ValueError(f"serie debe ser una de: {', '.join(SERIES_VALIDAS)}")

    # =========================================================================
    # MÉTODOS AUXILIARES: Obtención de datos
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
    def _obtener_tipos_documento(
        documentos_ids: Optional[List[int]] = None,
    ) -> List[int]:
        """
        Obtiene los IDs de los tipos de documento de venta.

        Args:
            documentos_ids: IDs específicos de documentos (opcional).

        Returns:
            Lista de IDs de tipos de documento.
        """
        query = TipoDocumento.objects.filter(
            naturaleza="S",
            afecta_inventario=True,
            activo=True,
        ).only("id")

        if documentos_ids:
            query = query.filter(id__in=documentos_ids)

        result = list(query.values_list("id", flat=True))

        # Si se especificaron documentos pero ninguno es válido, lanzar error
        if documentos_ids and not result:
            raise ValueError(
                f"Ninguno de los documentos seleccionados ({documentos_ids}) es válido. "
                f"Verifique que sean documentos de salida activos que afectan inventario."
            )

        return result

    # =========================================================================
    # MÉTODOS DE QUERY
    # =========================================================================

    @classmethod
    def _ejecutar_query_ventas(
        cls,
        fecha_desde: date,
        fecha_hasta: date,
        tipos_documento_ids: List[int],
        dato_graficar: str,
        incluir_impuestos: bool,
        agrupacion: str,
    ) -> List[Dict]:
        """
        Ejecuta la query principal para obtener datos de ventas agrupados.

        Optimización: Usa select_related para evitar N+1 en relaciones.

        Select related incluye:
        - documento: Para acceder a fecha, tipo, estado
        - documento__tercero: Para agrupación por tercero
        - documento__tercero__ciudad: Para agrupación por ciudad
        - documento__tercero__tipo_tercero: Para agrupación por tipo de tercero
        - documento__vendedor: Para agrupación por vendedor
        - producto__grupo: Para agrupación por grupo de producto
        - bodega: Para agrupación por bodega

        Args:
            fecha_desde: Fecha inicial del periodo.
            fecha_hasta: Fecha final del periodo.
            tipos_documento_ids: IDs de tipos de documento.
            dato_graficar: 'valor' o 'cantidad'.
            incluir_impuestos: Si incluir impuestos.
            agrupacion: Tipo de agrupación.

        Returns:
            Lista de diccionarios con los datos agrupados.
        """
        # Filtro base de documentos (estado confirmado)
        filtro_docs = Q(
            documento__tipo_de_documento_id__in=tipos_documento_ids,
            documento__fecha__gte=fecha_desde,
            documento__fecha__lte=fecha_hasta,
            documento__estado_edicion=EstadoEdicionChoices.EDICION_CERRADA,
            documento__anulado=False,
        )

        # Aplicar select_related para optimizar queries (evitar N+1)
        queryset = DocumentoItem.objects.filter(filtro_docs).select_related(
            "documento",
            "documento__tercero",
            "documento__tercero__ciudad",
            "documento__tercero__tipo_tercero",
            "documento__vendedor",
            "producto",
            "producto__grupo",
            "bodega",
        )

        # Determinar campo de valor a sumar
        if dato_graficar == "valor":
            campo_valor = Coalesce(
                Sum("tot_gran_total" if incluir_impuestos else "tot_valor_total"),
                Decimal("0"),
            )
        else:
            campo_valor = Coalesce(Sum("cantidad"), Decimal("0"))

        # Aplicar agrupación según tipo
        return cls._aplicar_agrupacion(queryset, agrupacion, campo_valor)

    @classmethod
    def _aplicar_agrupacion(
        cls,
        queryset,
        agrupacion: str,
        campo_valor,
    ) -> List[Dict]:
        """
        Aplica la agrupación específica al queryset.

        Args:
            queryset: QuerySet base de DocumentoItem.
            agrupacion: Tipo de agrupación.
            campo_valor: Expresión de agregación para el valor.

        Returns:
            Lista de diccionarios con los datos agrupados.
        """
        if agrupacion == "dia":
            return list(
                queryset.annotate(agrupacion_key=TruncDate("documento__fecha"))
                .values("agrupacion_key")
                .annotate(valor=campo_valor)
                .order_by("agrupacion_key")
            )

        elif agrupacion == "mes":
            return list(
                queryset.annotate(
                    mes=ExtractMonth("documento__fecha"),
                    anio=ExtractYear("documento__fecha"),
                )
                .values("mes", "anio")
                .annotate(valor=campo_valor)
                .order_by("anio", "mes")
            )

        elif agrupacion == "tercero":
            return list(
                queryset.filter(documento__tercero__isnull=False)
                .values(
                    "documento__tercero__id",
                    "documento__tercero__descripcion",
                )
                .annotate(valor=campo_valor)
                .order_by("-valor")[:20]
            )

        elif agrupacion == "grupo_producto":
            return list(
                queryset.filter(producto__grupo__isnull=False)
                .values(
                    "producto__grupo__id",
                    "producto__grupo__descripcion",
                )
                .annotate(valor=campo_valor)
                .order_by("-valor")
            )

        elif agrupacion == "vendedor":
            return list(
                queryset.filter(documento__vendedor__isnull=False)
                .values(
                    "documento__vendedor__id",
                    "documento__vendedor__nombre",
                )
                .annotate(valor=campo_valor)
                .order_by("-valor")
            )

        elif agrupacion == "bodega":
            return list(
                queryset.values(
                    "bodega__id",
                    "bodega__descripcion",
                )
                .annotate(valor=campo_valor)
                .order_by("-valor")
            )

        elif agrupacion == "dia_semana":
            return list(
                queryset.annotate(dia_semana=ExtractWeekDay("documento__fecha"))
                .values("dia_semana")
                .annotate(valor=campo_valor)
                .order_by("dia_semana")
            )

        elif agrupacion == "ciudad_tercero":
            return list(
                queryset.filter(documento__tercero__ciudad__isnull=False)
                .values(
                    "documento__tercero__ciudad__id",
                    "documento__tercero__ciudad__descripcion",
                )
                .annotate(valor=campo_valor)
                .order_by("-valor")[:20]
            )

        elif agrupacion == "tipo_tercero":
            return list(
                queryset.filter(documento__tercero__tipo_tercero__isnull=False)
                .values(
                    "documento__tercero__tipo_tercero__id",
                    "documento__tercero__tipo_tercero__descripcion",
                )
                .annotate(valor=campo_valor)
                .order_by("-valor")
            )

        return []

    @classmethod
    def _procesar_datos_grafico(
        cls,
        datos_raw: List[Dict],
        agrupacion: str,
    ) -> List[DatoGraficoDTO]:
        """
        Procesa los datos raw de la query a DTOs para el gráfico.

        Args:
            datos_raw: Datos crudos de la query.
            agrupacion: Tipo de agrupación.

        Returns:
            Lista de DTOs con los datos procesados.
        """
        return [
            DatoGraficoDTO(
                etiqueta=cls._obtener_etiqueta(item, agrupacion),
                valor=item.get("valor", Decimal("0")),
            )
            for item in datos_raw
        ]

    @staticmethod
    def _obtener_etiqueta(item: Dict, agrupacion: str) -> str:
        """Obtiene la etiqueta para un punto de datos según la agrupación."""
        if agrupacion == "dia":
            fecha = item.get("agrupacion_key")
            return fecha.strftime("%Y/%m/%d") if fecha else "Sin fecha"

        elif agrupacion == "mes":
            mes = item.get("mes")
            anio = item.get("anio")
            nombre_mes = MESES.get(mes, str(mes))
            return f"{anio}/{mes:02d} ({nombre_mes})"

        elif agrupacion == "tercero":
            return item.get("documento__tercero__descripcion") or "Sin tercero"

        elif agrupacion == "grupo_producto":
            return item.get("producto__grupo__descripcion") or "Sin grupo"

        elif agrupacion == "vendedor":
            return item.get("documento__vendedor__nombre") or "Sin vendedor"

        elif agrupacion == "bodega":
            return item.get("bodega__descripcion") or "Sin bodega"

        elif agrupacion == "dia_semana":
            dia = item.get("dia_semana")
            return DIAS_SEMANA.get(dia, str(dia))

        elif agrupacion == "ciudad_tercero":
            return item.get("documento__tercero__ciudad__descripcion") or "Sin ciudad"

        elif agrupacion == "tipo_tercero":
            return (
                item.get("documento__tercero__tipo_tercero__descripcion") or "Sin tipo"
            )

        return "Desconocido"

    @staticmethod
    def _calcular_resumen(datos: List[DatoGraficoDTO]) -> ResumenGraficoDTO:
        """Calcula el resumen estadístico de los datos."""
        if not datos:
            return ResumenGraficoDTO()

        valores = [d.valor for d in datos]
        total = sum(valores)
        cantidad = len(valores)

        return ResumenGraficoDTO(
            total=total,
            promedio=total / cantidad if cantidad > 0 else Decimal("0"),
            maximo=max(valores),
            minimo=min(valores),
            cantidad_registros=cantidad,
        )

    @staticmethod
    def _formatear_datos_chartjs(datos: List[DatoGraficoDTO]) -> Dict[str, Any]:
        """
        Formatea los datos para Chart.js.

        Args:
            datos: Lista de DTOs con los datos.

        Returns:
            Diccionario con formato para Chart.js.
        """
        return {
            "labels": [d.etiqueta for d in datos],
            "datasets": [
                {
                    "label": "Ventas",
                    "data": [float(d.valor) for d in datos],
                }
            ],
        }

    # =========================================================================
    # MÉTODO: Generación de Gráfico SVG para PDF
    # =========================================================================

    @classmethod
    def _generar_grafico_svg(
        cls,
        labels: List[str],
        valores: List[float],
        tipo_grafico: str = "barras",
    ) -> str:
        """
        Genera un gráfico SVG para incluir en el PDF.

        Args:
            labels: Etiquetas del eje X.
            valores: Valores numéricos.
            tipo_grafico: 'barras' o 'lineal'.

        Returns:
            String con el SVG del gráfico.
        """
        if not labels or not valores:
            return ""

        # Configuración del gráfico usando constantes
        ancho, alto = SVG_ANCHO_DEFAULT, SVG_ALTO_DEFAULT
        margen_izq, margen_der = SVG_MARGEN_IZQ, SVG_MARGEN_DER
        margen_sup, margen_inf = SVG_MARGEN_SUP, SVG_MARGEN_INF

        ancho_grafico = ancho - margen_izq - margen_der
        alto_grafico = alto - margen_sup - margen_inf

        max_valor = max(valores) if valores else 1
        if max_valor == 0:
            max_valor = 1

        # Colores alineados con dashboard Oceanic (informes)
        colores = {
            "principal": BRAND_NAVY,
            "linea": BRAND_BLUE,
            "punto": BRAND_BLUE,
            "grid": "#e2e8f0",
            "texto": "#64748b",
        }

        svg_parts = [
            f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {ancho} {alto}" '
            f'style="width: 100%; max-width: {ancho}px; height: auto;">',
            f'<rect width="{ancho}" height="{alto}" fill="white"/>',
        ]

        # Grid y etiquetas del eje Y
        num_lineas_y = SVG_NUM_LINEAS_GRID
        for i in range(num_lineas_y + 1):
            y = margen_sup + alto_grafico - (i * alto_grafico / num_lineas_y)
            valor_linea = max_valor * i / num_lineas_y

            svg_parts.append(
                f'<line x1="{margen_izq}" y1="{y}" x2="{ancho - margen_der}" y2="{y}" '
                f'stroke="{colores["grid"]}" stroke-width="1"/>'
            )
            svg_parts.append(
                f'<text x="{margen_izq - 10}" y="{y + 4}" text-anchor="end" '
                f'font-size="9" fill="{colores["texto"]}">{cls._formatear_numero_corto(valor_linea)}</text>'
            )

        # Calcular dimensiones
        num_items = len(labels)
        if num_items == 0:
            return ""

        espacio_item = ancho_grafico / num_items
        ancho_barra = min(espacio_item * SVG_PROPORCION_BARRA, SVG_ANCHO_BARRA_MAX)

        if tipo_grafico == "barras":
            cls._dibujar_barras(
                svg_parts,
                labels,
                valores,
                max_valor,
                margen_izq,
                margen_sup,
                alto_grafico,
                espacio_item,
                ancho_barra,
                colores,
            )
        else:
            cls._dibujar_lineas(
                svg_parts,
                valores,
                max_valor,
                margen_izq,
                margen_sup,
                alto_grafico,
                espacio_item,
                colores,
            )

        # Etiquetas del eje X (escapar para evitar XSS/errores de markup)
        rotacion = (
            SVG_ROTACION_ANGULO if num_items > SVG_ROTACION_LABEL_THRESHOLD else 0
        )
        for i, label in enumerate(labels):
            x = margen_izq + (i * espacio_item) + espacio_item / 2
            y = margen_sup + alto_grafico + 15
            label_corta = (
                label[:SVG_MAX_LENGTH_LABEL] + "..."
                if len(label) > SVG_MAX_LENGTH_LABEL
                else label
            )
            label_escaped = html.escape(label_corta)

            if rotacion != 0:
                svg_parts.append(
                    f'<text x="{x}" y="{y}" text-anchor="end" font-size="8" '
                    f'fill="{colores["texto"]}" transform="rotate({rotacion} {x} {y})">{label_escaped}</text>'
                )
            else:
                svg_parts.append(
                    f'<text x="{x}" y="{y}" text-anchor="middle" font-size="8" '
                    f'fill="{colores["texto"]}">{label_escaped}</text>'
                )

        # Ejes
        svg_parts.append(
            f'<line x1="{margen_izq}" y1="{margen_sup}" '
            f'x2="{margen_izq}" y2="{margen_sup + alto_grafico}" '
            f'stroke="{colores["principal"]}" stroke-width="1"/>'
        )
        svg_parts.append(
            f'<line x1="{margen_izq}" y1="{margen_sup + alto_grafico}" '
            f'x2="{ancho - margen_der}" y2="{margen_sup + alto_grafico}" '
            f'stroke="{colores["principal"]}" stroke-width="1"/>'
        )

        svg_parts.append("</svg>")
        return "".join(svg_parts)

    @classmethod
    def _dibujar_barras(
        cls,
        svg_parts,
        labels,
        valores,
        max_valor,
        margen_izq,
        margen_sup,
        alto_grafico,
        espacio_item,
        ancho_barra,
        colores,
    ):
        """Dibuja las barras del gráfico."""
        for i, (label, valor) in enumerate(zip(labels, valores)):
            x = margen_izq + (i * espacio_item) + (espacio_item - ancho_barra) / 2
            altura_barra = (valor / max_valor) * alto_grafico if max_valor > 0 else 0
            y = margen_sup + alto_grafico - altura_barra

            color_barra = informe_chart_color(i)
            svg_parts.append(
                f'<rect x="{x}" y="{y}" width="{ancho_barra}" height="{altura_barra}" '
                f'fill="{color_barra}" rx="2" ry="2" opacity="0.9"/>'
            )

            if altura_barra > 20:
                svg_parts.append(
                    f'<text x="{x + ancho_barra/2}" y="{y - 5}" text-anchor="middle" '
                    f'font-size="8" fill="{colores["principal"]}" font-weight="600">'
                    f"{cls._formatear_numero_corto(valor)}</text>"
                )

    @classmethod
    def _dibujar_lineas(
        cls,
        svg_parts,
        valores,
        max_valor,
        margen_izq,
        margen_sup,
        alto_grafico,
        espacio_item,
        colores,
    ):
        """Dibuja el gráfico de líneas."""
        puntos = []
        for i, valor in enumerate(valores):
            x = margen_izq + (i * espacio_item) + espacio_item / 2
            y = (
                margen_sup
                + alto_grafico
                - ((valor / max_valor) * alto_grafico if max_valor > 0 else 0)
            )
            puntos.append((x, y))

        if len(puntos) >= 2:
            # Área bajo la curva
            area_path = f"M {puntos[0][0]} {margen_sup + alto_grafico}"
            for x, y in puntos:
                area_path += f" L {x} {y}"
            area_path += f" L {puntos[-1][0]} {margen_sup + alto_grafico} Z"
            svg_parts.append(
                f'<path d="{area_path}" fill="{colores["linea"]}" opacity="0.1"/>'
            )

            # Línea
            path = f"M {puntos[0][0]} {puntos[0][1]}"
            for x, y in puntos[1:]:
                path += f" L {x} {y}"
            svg_parts.append(
                f'<path d="{path}" fill="none" stroke="{colores["linea"]}" '
                f'stroke-width="2.5" stroke-linejoin="round" stroke-linecap="round"/>'
            )

        # Puntos
        for i, (x, y) in enumerate(puntos):
            svg_parts.append(
                f'<circle cx="{x}" cy="{y}" r="4" fill="white" '
                f'stroke="{colores["punto"]}" stroke-width="2"/>'
            )
            svg_parts.append(
                f'<text x="{x}" y="{y - 10}" text-anchor="middle" '
                f'font-size="8" fill="{colores["principal"]}" font-weight="600">'
                f"{cls._formatear_numero_corto(valores[i])}</text>"
            )

    @staticmethod
    def _formatear_numero_corto(valor: float) -> str:
        """
        Formatea un número de forma corta para etiquetas del gráfico (formato colombiano).

        Args:
            valor: Valor numérico.

        Returns:
            String formateado (ej: 1,5M, 500K, 1.234).
        """
        if valor >= UMBRAL_MILLONES:
            return f"{valor/UMBRAL_MILLONES:,.1f}M".replace(",", ".")
        elif valor >= UMBRAL_MILES:
            return f"{valor/UMBRAL_MILES:,.1f}K".replace(",", ".")
        else:
            return f"{valor:,.0f}".replace(",", ".")
