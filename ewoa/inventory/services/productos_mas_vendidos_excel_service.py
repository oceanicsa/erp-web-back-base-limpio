"""
Productos Más Vendidos Excel Service
=====================================
Genera el informe Excel de Productos Más Vendidos usando xlsxwriter.

Secciones del Excel generado:
1. Encabezado con datos de empresa y título del informe.
2. Filtros aplicados (fechas, grupos, bodegas, referencia, etc.).
3. Tabla de productos (cantidad, venta, costo, utilidad, rentabilidad).
4. Total general.
5. Resumen estadístico (tarjetas de métricas).
6. Gráfico de dona: Top productos por cantidad vendida.

Arquitectura (Separation of Concerns):
- La lógica de negocio (query, conversión a DTOs, ordenamiento, totales,
  nombres de filtros) está centralizada en
  `ProductosMasVendidosService.calcular_datos_reporte`.
- Este servicio se encarga exclusivamente de la generación del archivo Excel
  (formatos, estilos, gráficos xlsxwriter), consumiendo el DTO de datos
  ya calculado.
"""

# Plantilla xlsxwriter compartida entre informes de inventario.
# pylint: disable=duplicate-code

import logging
from datetime import date, datetime
from io import BytesIO
from typing import Dict, List, Optional

import xlsxwriter
from django.http import HttpResponse

from ewoa.core.constants.informe_chart_colors import (
    INFORME_CHART_PALETTE_EXCEL as PALETA_CHART,
)
from ewoa.core.utils.informe_tabla_alineacion import (
    ALINEACION_CELDA_INFORME,
    MIME_TIPO_EXCEL,
)
from ewoa.inventory.mensajes_informes import MENSAJE_INFORME_SIN_DATOS
from ewoa.inventory.services.documento_impresion_service import (
    DocumentoImpresionService,
)
from ewoa.inventory.services.productos_mas_vendidos_service import (
    ProductosMasVendidosParamsDTO,
    ProductosMasVendidosService,
    ProductoVendidoDTO,
    TotalesProductosDTO,
)

logger = logging.getLogger(__name__)

# =============================================================================
# CONSTANTES DE DISEÑO
# =============================================================================

# Paleta de colores corporativa
COLOR_AZUL_OSCURO = "#1E3A5F"
COLOR_AZUL_HEADER = "#2C5F8A"
COLOR_GRIS_CLARO = "#F1F5F9"
COLOR_GRIS_MEDIO = "#E2E8F0"
COLOR_GRIS_LABEL = "#64748B"
COLOR_VERDE = "#059669"
COLOR_ROJO = "#DC2626"
COLOR_NARANJA = "#F97316"
COLOR_BLANCO = "#FFFFFF"
COLOR_FONDO_INFO = "#F8FAFC"

# Paleta gráficos — ver ewoa.core.constants.informe_chart_colors

# Anchos de columna (9 columnas: Orden, Código, Descripción, Referencia,
# Cantidad, Valor Venta, Valor Costo, Utilidad, %Rentabilidad)
COL_WIDTH_ORDEN = 6
COL_WIDTH_CODIGO = 12
COL_WIDTH_DESCRIPCION = 30
COL_WIDTH_REFERENCIA = 14
COL_WIDTH_CANTIDAD = 14
COL_WIDTH_VALOR_VENTA = 18
COL_WIDTH_VALOR_COSTO = 18
COL_WIDTH_UTILIDAD = 18
COL_WIDTH_RENTABILIDAD = 12

TOTAL_COLS = 9
LAST_COL = TOTAL_COLS - 1

# Umbral máximo de segmentos visibles en la dona
MAX_SEGMENTOS_DONA = 6


# =============================================================================
# SERVICIO PRINCIPAL
# =============================================================================


class ProductosMasVendidosExcelService:
    """Servicio para generar el informe Excel de Productos Más Vendidos.

    Utiliza xlsxwriter para crear un archivo Excel profesional con:
    - Tabla de productos con métricas de venta, costo, utilidad y rentabilidad.
    - Resumen estadístico con tarjetas de métricas.
    - Gráfico de dona: Top productos por cantidad vendida.
    """

    # =========================================================================
    # MÉTODO PRINCIPAL
    # =========================================================================

    @classmethod
    def generar_excel(
        cls,
        request,
        params: ProductosMasVendidosParamsDTO,
    ) -> HttpResponse:
        """Genera el Excel del informe de Productos Más Vendidos.

        Delega el cálculo a `ProductosMasVendidosService.calcular_datos_reporte`
        y arma el workbook Excel con el resultado.

        Args:
            request: HttpRequest con datos de sesión y empresa.
            params: DTO con todos los parámetros de filtrado.

        Returns:
            HttpResponse con el archivo Excel (.xlsx).

        Raises:
            ValueError: Si las fechas son inválidas o no hay datos.
        """
        # --- Calcular datos (lógica centralizada, compartida con PDF) ---
        datos = ProductosMasVendidosService.calcular_datos_reporte(params)

        # --- Obtener datos de empresa ---
        empresa = DocumentoImpresionService.get_datos_empresa(request)

        # --- Distribución para gráfico (Top por cantidad vendida) ---
        distribucion = [
            {
                "nombre": f"{p.codigo} - {p.descripcion}"[:40],
                "cantidad": float(p.cantidad_vendida),
            }
            for p in datos.productos
        ]

        # --- Generar Excel ---
        output = BytesIO()
        workbook = xlsxwriter.Workbook(output, {"in_memory": True})
        formatos = cls._crear_formatos(workbook)

        ws = workbook.add_worksheet("Productos Más Vendidos")
        ws.set_landscape()
        ws.set_paper(1)  # Letter
        ws.set_margins(left=0.3, right=0.3, top=0.4, bottom=0.4)
        ws.hide_gridlines(2)
        ws.set_print_scale(80)

        # Configurar anchos de columna
        ws.set_column(0, 0, COL_WIDTH_ORDEN)
        ws.set_column(1, 1, COL_WIDTH_CODIGO)
        ws.set_column(2, 2, COL_WIDTH_DESCRIPCION)
        ws.set_column(3, 3, COL_WIDTH_REFERENCIA)
        ws.set_column(4, 4, COL_WIDTH_CANTIDAD)
        ws.set_column(5, 5, COL_WIDTH_VALOR_VENTA)
        ws.set_column(6, 6, COL_WIDTH_VALOR_COSTO)
        ws.set_column(7, 7, COL_WIDTH_UTILIDAD)
        ws.set_column(8, 8, COL_WIDTH_RENTABILIDAD)

        row = 0

        # Sección 1: Encabezado
        row = cls._escribir_encabezado(
            ws, formatos, row, empresa, datos.fecha_desde, datos.fecha_hasta
        )

        # Obtener nombre del producto si se filtró por producto_id
        producto_nombre = None
        if params.producto_id and datos.productos:
            # Si hay un producto_id, usamos el primer producto de la lista
            # (que debería ser el único si se filtró por producto específico)
            primer_prod = datos.productos[0]
            producto_nombre = f"{primer_prod.codigo} - {primer_prod.descripcion}"

        # Sección 2: Filtros
        row = cls._escribir_filtros(
            ws,
            formatos,
            row,
            params,
            datos.grupos_nombres,
            datos.bodegas_nombres,
            producto_nombre,
        )

        # Sección 3: Tabla de productos
        row = cls._escribir_tabla_productos(
            ws, formatos, row, datos.productos, datos.totales
        )

        # Sección 4: Resumen estadístico
        row = cls._escribir_resumen(ws, formatos, row, datos.totales)

        # Sección 5: Gráfico de distribución
        if len(distribucion) > 1:
            cls._insertar_grafico_dona(
                workbook, ws, row, distribucion, float(datos.totales.total_cantidad)
            )

        # --- Cerrar y responder ---
        workbook.close()
        output.seek(0)

        nombre_archivo = (
            f"productos_mas_vendidos_{datos.fecha_desde:%Y%m%d}_"
            f"{datos.fecha_hasta:%Y%m%d}.xlsx"
        )
        logger.info("Excel Productos Más Vendidos generado: %s", nombre_archivo)

        response = HttpResponse(
            output.getvalue(),
            content_type=MIME_TIPO_EXCEL,
        )
        response["Content-Disposition"] = f'attachment; filename="{nombre_archivo}"'
        return response

    # =========================================================================
    # FORMATOS
    # =========================================================================

    @classmethod
    def _crear_formatos(cls, workbook: xlsxwriter.Workbook) -> Dict:
        """
        Crea todos los formatos reutilizables del libro Excel.
        """
        base = {"font_name": "Calibri"}

        def fmt(**kwargs):
            props = {**base, **kwargs}
            return workbook.add_format(props)

        return {
            # --- Encabezado ---
            "titulo": fmt(
                bold=True,
                font_size=14,
                font_color=COLOR_AZUL_OSCURO,
                bottom=2,
                bottom_color=COLOR_AZUL_HEADER,
            ),
            "subtitulo": fmt(
                bold=True,
                font_size=10,
                font_color=COLOR_AZUL_HEADER,
            ),
            "fecha_rango": fmt(
                bold=True,
                font_size=9,
                font_color=COLOR_AZUL_OSCURO,
            ),
            "fecha_generacion": fmt(
                italic=True,
                font_size=8,
                font_color=COLOR_GRIS_LABEL,
            ),
            # --- Secciones ---
            "seccion_header": fmt(
                bold=True,
                font_size=9,
                font_color=COLOR_BLANCO,
                bg_color=COLOR_AZUL_HEADER,
                bottom=1,
                bottom_color=COLOR_AZUL_OSCURO,
            ),
            # --- Filtros ---
            "filtro_label": fmt(
                bold=True,
                font_size=8,
                font_color=COLOR_GRIS_LABEL,
                bg_color=COLOR_FONDO_INFO,
            ),
            "filtro_valor": fmt(
                font_size=8,
                font_color=COLOR_AZUL_OSCURO,
            ),
            # --- Tabla encabezados ---
            "tabla_header": fmt(
                bold=True,
                font_size=8,
                font_color=COLOR_BLANCO,
                bg_color=COLOR_AZUL_OSCURO,
                align=ALINEACION_CELDA_INFORME,
                valign="vcenter",
                text_wrap=True,
                border=1,
                border_color=COLOR_GRIS_MEDIO,
            ),
            # --- Celdas de datos ---
            "celda": fmt(
                font_size=8,
                font_color=COLOR_AZUL_OSCURO,
                align=ALINEACION_CELDA_INFORME,
                valign="vcenter",
                bottom=1,
                bottom_color=COLOR_GRIS_MEDIO,
            ),
            "celda_left": fmt(
                font_size=8,
                font_color=COLOR_AZUL_OSCURO,
                align=ALINEACION_CELDA_INFORME,
                valign="vcenter",
                bottom=1,
                bottom_color=COLOR_GRIS_MEDIO,
            ),
            "celda_bold": fmt(
                font_size=8,
                font_color=COLOR_AZUL_OSCURO,
                bold=True,
                align=ALINEACION_CELDA_INFORME,
                valign="vcenter",
                bottom=1,
                bottom_color=COLOR_GRIS_MEDIO,
            ),
            "celda_moneda": fmt(
                font_size=8,
                font_color=COLOR_AZUL_OSCURO,
                num_format="$ #,##0.00",
                align=ALINEACION_CELDA_INFORME,
                valign="vcenter",
                bottom=1,
                bottom_color=COLOR_GRIS_MEDIO,
            ),
            "celda_cantidad": fmt(
                font_size=8,
                font_color=COLOR_AZUL_OSCURO,
                num_format="#,##0.00",
                align=ALINEACION_CELDA_INFORME,
                valign="vcenter",
                bottom=1,
                bottom_color=COLOR_GRIS_MEDIO,
            ),
            "celda_pct": fmt(
                font_size=8,
                font_color=COLOR_AZUL_OSCURO,
                num_format="0.00%",
                align=ALINEACION_CELDA_INFORME,
                valign="vcenter",
                bottom=1,
                bottom_color=COLOR_GRIS_MEDIO,
            ),
            # --- Fila alterna ---
            "celda_alt": fmt(
                font_size=8,
                font_color=COLOR_AZUL_OSCURO,
                align=ALINEACION_CELDA_INFORME,
                valign="vcenter",
                bottom=1,
                bottom_color=COLOR_GRIS_MEDIO,
                bg_color=COLOR_GRIS_CLARO,
            ),
            "celda_left_alt": fmt(
                font_size=8,
                font_color=COLOR_AZUL_OSCURO,
                align=ALINEACION_CELDA_INFORME,
                valign="vcenter",
                bottom=1,
                bottom_color=COLOR_GRIS_MEDIO,
                bg_color=COLOR_GRIS_CLARO,
            ),
            "celda_bold_alt": fmt(
                font_size=8,
                font_color=COLOR_AZUL_OSCURO,
                bold=True,
                align=ALINEACION_CELDA_INFORME,
                valign="vcenter",
                bottom=1,
                bottom_color=COLOR_GRIS_MEDIO,
                bg_color=COLOR_GRIS_CLARO,
            ),
            "celda_moneda_alt": fmt(
                font_size=8,
                font_color=COLOR_AZUL_OSCURO,
                num_format="$ #,##0.00",
                align=ALINEACION_CELDA_INFORME,
                valign="vcenter",
                bottom=1,
                bottom_color=COLOR_GRIS_MEDIO,
                bg_color=COLOR_GRIS_CLARO,
            ),
            "celda_cantidad_alt": fmt(
                font_size=8,
                font_color=COLOR_AZUL_OSCURO,
                num_format="#,##0.00",
                align=ALINEACION_CELDA_INFORME,
                valign="vcenter",
                bottom=1,
                bottom_color=COLOR_GRIS_MEDIO,
                bg_color=COLOR_GRIS_CLARO,
            ),
            "celda_pct_alt": fmt(
                font_size=8,
                font_color=COLOR_AZUL_OSCURO,
                num_format="0.00%",
                align=ALINEACION_CELDA_INFORME,
                valign="vcenter",
                bottom=1,
                bottom_color=COLOR_GRIS_MEDIO,
                bg_color=COLOR_GRIS_CLARO,
            ),
            # --- Utilidad positiva/negativa ---
            "celda_utilidad_pos": fmt(
                font_size=8,
                font_color=COLOR_VERDE,
                bold=True,
                num_format="$ #,##0.00",
                align=ALINEACION_CELDA_INFORME,
                valign="vcenter",
                bottom=1,
                bottom_color=COLOR_GRIS_MEDIO,
            ),
            "celda_utilidad_neg": fmt(
                font_size=8,
                font_color=COLOR_ROJO,
                bold=True,
                num_format="$ #,##0.00",
                align=ALINEACION_CELDA_INFORME,
                valign="vcenter",
                bottom=1,
                bottom_color=COLOR_GRIS_MEDIO,
            ),
            "celda_utilidad_pos_alt": fmt(
                font_size=8,
                font_color=COLOR_VERDE,
                bold=True,
                num_format="$ #,##0.00",
                align=ALINEACION_CELDA_INFORME,
                valign="vcenter",
                bottom=1,
                bottom_color=COLOR_GRIS_MEDIO,
                bg_color=COLOR_GRIS_CLARO,
            ),
            "celda_utilidad_neg_alt": fmt(
                font_size=8,
                font_color=COLOR_ROJO,
                bold=True,
                num_format="$ #,##0.00",
                align=ALINEACION_CELDA_INFORME,
                valign="vcenter",
                bottom=1,
                bottom_color=COLOR_GRIS_MEDIO,
                bg_color=COLOR_GRIS_CLARO,
            ),
            "celda_rentabilidad_pos": fmt(
                font_size=8,
                font_color=COLOR_VERDE,
                bold=True,
                num_format='0.00"%"',
                align=ALINEACION_CELDA_INFORME,
                valign="vcenter",
                bottom=1,
                bottom_color=COLOR_GRIS_MEDIO,
            ),
            "celda_rentabilidad_neg": fmt(
                font_size=8,
                font_color=COLOR_ROJO,
                bold=True,
                num_format='0.00"%"',
                align=ALINEACION_CELDA_INFORME,
                valign="vcenter",
                bottom=1,
                bottom_color=COLOR_GRIS_MEDIO,
            ),
            "celda_rentabilidad_pos_alt": fmt(
                font_size=8,
                font_color=COLOR_VERDE,
                bold=True,
                num_format='0.00"%"',
                align=ALINEACION_CELDA_INFORME,
                valign="vcenter",
                bottom=1,
                bottom_color=COLOR_GRIS_MEDIO,
                bg_color=COLOR_GRIS_CLARO,
            ),
            "celda_rentabilidad_neg_alt": fmt(
                font_size=8,
                font_color=COLOR_ROJO,
                bold=True,
                num_format='0.00"%"',
                align=ALINEACION_CELDA_INFORME,
                valign="vcenter",
                bottom=1,
                bottom_color=COLOR_GRIS_MEDIO,
                bg_color=COLOR_GRIS_CLARO,
            ),
            # --- Total general ---
            "total_label": fmt(
                bold=True,
                font_size=9,
                font_color=COLOR_AZUL_OSCURO,
                bg_color=COLOR_GRIS_MEDIO,
                align=ALINEACION_CELDA_INFORME,
                top=2,
                top_color=COLOR_AZUL_OSCURO,
                bottom=1,
                bottom_color=COLOR_GRIS_MEDIO,
            ),
            "total_moneda": fmt(
                bold=True,
                font_size=9,
                font_color=COLOR_AZUL_OSCURO,
                bg_color=COLOR_GRIS_MEDIO,
                num_format="$ #,##0.00",
                align=ALINEACION_CELDA_INFORME,
                top=2,
                top_color=COLOR_AZUL_OSCURO,
                bottom=1,
                bottom_color=COLOR_GRIS_MEDIO,
            ),
            "total_cantidad": fmt(
                bold=True,
                font_size=9,
                font_color=COLOR_AZUL_OSCURO,
                bg_color=COLOR_GRIS_MEDIO,
                num_format="#,##0.00",
                align=ALINEACION_CELDA_INFORME,
                top=2,
                top_color=COLOR_AZUL_OSCURO,
                bottom=1,
                bottom_color=COLOR_GRIS_MEDIO,
            ),
            "total_pct": fmt(
                bold=True,
                font_size=9,
                font_color=COLOR_AZUL_OSCURO,
                bg_color=COLOR_GRIS_MEDIO,
                num_format="0.00%",
                align=ALINEACION_CELDA_INFORME,
                top=2,
                top_color=COLOR_AZUL_OSCURO,
                bottom=1,
                bottom_color=COLOR_GRIS_MEDIO,
            ),
            "total_vacio": fmt(
                bg_color=COLOR_GRIS_MEDIO,
                top=2,
                top_color=COLOR_AZUL_OSCURO,
                bottom=1,
                bottom_color=COLOR_GRIS_MEDIO,
            ),
            # --- Resumen ---
            "resumen_header": fmt(
                bold=True,
                font_size=9,
                font_color=COLOR_BLANCO,
                bg_color=COLOR_AZUL_HEADER,
            ),
            "resumen_label": fmt(
                bold=True,
                font_size=8,
                font_color=COLOR_GRIS_LABEL,
                bg_color=COLOR_GRIS_CLARO,
                left=1,
                left_color=COLOR_GRIS_MEDIO,
                bottom=1,
                bottom_color=COLOR_GRIS_MEDIO,
            ),
            "resumen_valor": fmt(
                bold=True,
                font_size=8,
                font_color=COLOR_AZUL_OSCURO,
                align=ALINEACION_CELDA_INFORME,
                right=1,
                right_color=COLOR_GRIS_MEDIO,
                bottom=1,
                bottom_color=COLOR_GRIS_MEDIO,
            ),
            "resumen_valor_moneda": fmt(
                bold=True,
                font_size=8,
                font_color=COLOR_AZUL_OSCURO,
                num_format="$ #,##0.00",
                align=ALINEACION_CELDA_INFORME,
                right=1,
                right_color=COLOR_GRIS_MEDIO,
                bottom=1,
                bottom_color=COLOR_GRIS_MEDIO,
            ),
            "resumen_pct": fmt(
                italic=True,
                font_size=8,
                font_color=COLOR_GRIS_LABEL,
                align=ALINEACION_CELDA_INFORME,
                bottom=1,
                bottom_color=COLOR_GRIS_MEDIO,
            ),
            # --- Sin datos ---
            "sin_datos": fmt(
                italic=True,
                font_size=9,
                font_color=COLOR_GRIS_LABEL,
                align=ALINEACION_CELDA_INFORME,
                valign="vcenter",
            ),
        }

    # =========================================================================
    # ENCABEZADO
    # =========================================================================

    @classmethod
    def _escribir_encabezado(
        cls,
        ws,
        formatos: Dict,
        row: int,
        empresa: Dict,
        fecha_desde: date,
        fecha_hasta: date,
    ) -> int:
        """
        Escribe el encabezado del reporte.
        """
        ws.merge_range(
            row,
            0,
            row,
            LAST_COL,
            "PRODUCTOS MÁS VENDIDOS",
            formatos["titulo"],
        )
        row += 1

        razon_social = empresa.get("razon_social", "N/A")
        nit = empresa.get("nit", "N/A")
        ws.merge_range(
            row,
            0,
            row,
            LAST_COL,
            f"{razon_social}  •  NIT: {nit}",
            formatos["subtitulo"],
        )
        row += 1

        ws.merge_range(
            row,
            0,
            row,
            LAST_COL,
            f"Rango de fechas: {fecha_desde:%Y/%m/%d} — {fecha_hasta:%Y/%m/%d}",
            formatos["fecha_rango"],
        )
        row += 1

        fecha_gen = datetime.now().strftime("%Y/%m/%d %H:%M:%S")
        ws.merge_range(
            row,
            0,
            row,
            LAST_COL,
            f"Fecha de generación: {fecha_gen}",
            formatos["fecha_generacion"],
        )
        row += 2
        return row

    # =========================================================================
    # FILTROS
    # =========================================================================

    @classmethod
    def _escribir_filtros(
        cls,
        ws,
        formatos: Dict,
        row: int,
        params: ProductosMasVendidosParamsDTO,
        grupos_nombres: Optional[List[str]],
        bodegas_nombres: Optional[List[str]],
        producto_nombre: Optional[str] = None,
    ) -> int:
        """
        Escribe los filtros aplicados al reporte.
        """
        tiene_filtros = any(
            [
                params.referencia,
                grupos_nombres,
                bodegas_nombres,
                producto_nombre,  # Usar nombre de producto en lugar de ID
                params.limite,
                params.ordenar_por and params.ordenar_por != "cantidad",
            ]
        )

        if not tiene_filtros:
            return row

        ws.merge_range(
            row,
            0,
            row,
            LAST_COL,
            "  Filtros Aplicados",
            formatos["seccion_header"],
        )
        row += 1

        def _filtro(ws, row, label, valor):
            ws.write(row, 0, label, formatos["filtro_label"])
            # Sanitizar valor para prevenir formula injection
            valor_str = str(valor)
            if valor_str and valor_str[0] in ("=", "+", "-", "@"):
                valor_str = "'" + valor_str
            ws.merge_range(row, 1, row, LAST_COL, valor_str, formatos["filtro_valor"])
            return row + 1

        if params.ordenar_por and params.ordenar_por != "cantidad":
            nombres_orden = {
                "valor": "Valor de Venta",
                "rentabilidad": "Rentabilidad",
            }
            row = _filtro(
                ws,
                row,
                "Ordenado por",
                nombres_orden.get(params.ordenar_por, params.ordenar_por),
            )

        if params.limite:
            row = _filtro(ws, row, "Límite", f"Top {params.limite}")

        if producto_nombre:
            row = _filtro(ws, row, "Producto", producto_nombre)

        if grupos_nombres:
            row = _filtro(ws, row, "Grupos", ", ".join(grupos_nombres))

        if bodegas_nombres:
            row = _filtro(ws, row, "Bodegas", ", ".join(bodegas_nombres))

        if params.referencia:
            row = _filtro(ws, row, "Referencia", params.referencia)

        row += 1
        return row

    # =========================================================================
    # TABLA DE PRODUCTOS
    # =========================================================================

    @classmethod
    def _escribir_tabla_productos(
        cls,
        ws,
        formatos: Dict,
        row: int,
        productos: List[ProductoVendidoDTO],
        totales: TotalesProductosDTO,
    ) -> int:
        """
        Escribe la tabla de productos más vendidos.
        """
        if not productos:
            ws.merge_range(
                row,
                0,
                row,
                LAST_COL,
                MENSAJE_INFORME_SIN_DATOS,
                formatos["sin_datos"],
            )
            row += 2
            return row

        # Encabezados
        headers = [
            "#",
            "Código",
            "Descripción",
            "Referencia",
            "Cantidad",
            "Vlr. Venta",
            "Vlr. Costo",
            "Utilidad",
            "% Rent.",
        ]
        for col, header in enumerate(headers):
            ws.write(row, col, header, formatos["tabla_header"])
        ws.set_row(row, 20)
        row += 1

        # Freeze panes
        ws.freeze_panes(row, 0)

        # Filas de datos
        for idx, prod in enumerate(productos):
            is_alt = idx % 2 == 1
            celda = formatos["celda_alt"] if is_alt else formatos["celda"]
            celda_left = (
                formatos["celda_left_alt"] if is_alt else formatos["celda_left"]
            )
            celda_bold = (
                formatos["celda_bold_alt"] if is_alt else formatos["celda_bold"]
            )
            celda_moneda = (
                formatos["celda_moneda_alt"] if is_alt else formatos["celda_moneda"]
            )
            celda_cantidad = (
                formatos["celda_cantidad_alt"] if is_alt else formatos["celda_cantidad"]
            )

            # Utilidad con color condicional
            utilidad_val = float(prod.utilidad)
            if utilidad_val >= 0:
                celda_utilidad = (
                    formatos["celda_utilidad_pos_alt"]
                    if is_alt
                    else formatos["celda_utilidad_pos"]
                )
            else:
                celda_utilidad = (
                    formatos["celda_utilidad_neg_alt"]
                    if is_alt
                    else formatos["celda_utilidad_neg"]
                )

            # Rentabilidad con color condicional
            rentabilidad_val = float(prod.rentabilidad)
            if rentabilidad_val >= 0:
                celda_rent = (
                    formatos["celda_rentabilidad_pos_alt"]
                    if is_alt
                    else formatos["celda_rentabilidad_pos"]
                )
            else:
                celda_rent = (
                    formatos["celda_rentabilidad_neg_alt"]
                    if is_alt
                    else formatos["celda_rentabilidad_neg"]
                )

            # Sanitizar campos de texto para prevenir formula injection
            codigo = str(prod.codigo)
            if codigo and codigo[0] in ("=", "+", "-", "@"):
                codigo = "'" + codigo

            descripcion = str(prod.descripcion)
            if descripcion and descripcion[0] in ("=", "+", "-", "@"):
                descripcion = "'" + descripcion

            referencia = str(prod.referencia) if prod.referencia else "-"
            if referencia and referencia[0] in ("=", "+", "-", "@"):
                referencia = "'" + referencia

            ws.write_number(row, 0, prod.orden, celda)
            ws.write_string(row, 1, codigo, celda_bold)
            ws.write_string(row, 2, descripcion, celda_left)
            ws.write_string(row, 3, referencia, celda)
            ws.write_number(row, 4, float(prod.cantidad_vendida), celda_cantidad)
            ws.write_number(row, 5, float(prod.valor_venta), celda_moneda)
            ws.write_number(row, 6, float(prod.valor_costo), celda_moneda)
            ws.write_number(row, 7, utilidad_val, celda_utilidad)
            ws.write_number(row, 8, rentabilidad_val, celda_rent)
            row += 1

        # Total General
        n = len(productos)
        ws.merge_range(
            row,
            0,
            row,
            3,
            f"Total General ({n} producto{'s' if n != 1 else ''})",
            formatos["total_label"],
        )
        ws.write_number(
            row, 4, float(totales.total_cantidad), formatos["total_cantidad"]
        )
        ws.write_number(
            row, 5, float(totales.total_valor_venta), formatos["total_moneda"]
        )
        ws.write_number(
            row, 6, float(totales.total_valor_costo), formatos["total_moneda"]
        )
        ws.write_number(row, 7, float(totales.total_utilidad), formatos["total_moneda"])
        # Rentabilidad: dividir por 100 (formato % de Excel multiplica)
        ws.write_number(
            row, 8, float(totales.rentabilidad_general) / 100, formatos["total_pct"]
        )
        ws.set_row(row, 20)
        row += 2

        return row

    # =========================================================================
    # RESUMEN ESTADÍSTICO
    # =========================================================================

    @classmethod
    def _escribir_resumen(
        cls,
        ws,
        formatos: Dict,
        row: int,
        totales: TotalesProductosDTO,
    ) -> int:
        """
        Escribe el resumen estadístico del informe.
        """
        ws.merge_range(row, 0, row, 3, "  Resumen General", formatos["resumen_header"])
        ws.merge_range(row, 4, row, LAST_COL, "", formatos["resumen_header"])
        row += 1

        # Total Productos
        ws.merge_range(row, 0, row, 2, "Total Productos", formatos["resumen_label"])
        ws.merge_range(
            row, 3, row, 5, totales.total_productos, formatos["resumen_valor"]
        )
        ws.merge_range(row, 6, row, LAST_COL, "productos", formatos["resumen_pct"])
        row += 1

        # Total Cantidad Vendida
        ws.merge_range(row, 0, row, 2, "Cantidad Vendida", formatos["resumen_label"])
        ws.merge_range(
            row, 3, row, 5, float(totales.total_cantidad), formatos["resumen_valor"]
        )
        ws.merge_range(row, 6, row, LAST_COL, "unidades", formatos["resumen_pct"])
        row += 1

        # Total Valor Venta
        ws.merge_range(row, 0, row, 2, "Valor de Venta", formatos["resumen_label"])
        ws.merge_range(
            row,
            3,
            row,
            5,
            float(totales.total_valor_venta),
            formatos["resumen_valor_moneda"],
        )
        ws.merge_range(row, 6, row, LAST_COL, "total ventas", formatos["resumen_pct"])
        row += 1

        # Total Valor Costo
        ws.merge_range(row, 0, row, 2, "Valor de Costo", formatos["resumen_label"])
        ws.merge_range(
            row,
            3,
            row,
            5,
            float(totales.total_valor_costo),
            formatos["resumen_valor_moneda"],
        )
        ws.merge_range(row, 6, row, LAST_COL, "costo total", formatos["resumen_pct"])
        row += 1

        # Utilidad Total
        ws.merge_range(row, 0, row, 2, "Utilidad Total", formatos["resumen_label"])
        ws.merge_range(
            row,
            3,
            row,
            5,
            float(totales.total_utilidad),
            formatos["resumen_valor_moneda"],
        )
        ws.merge_range(
            row,
            6,
            row,
            LAST_COL,
            f"{float(totales.rentabilidad_general):.2f}% rentabilidad",
            formatos["resumen_pct"],
        )
        row += 2

        return row

    # =========================================================================
    # GRÁFICO DE DONA
    # =========================================================================

    @classmethod
    def _preparar_datos_grafico(cls, distribucion: List[Dict]) -> List[Dict]:
        """
        Prepara los datos para el gráfico agrupando menores en 'Otros'.
        """
        ordenadas = sorted(
            distribucion, key=lambda b: b.get("cantidad", 0), reverse=True
        )

        if len(ordenadas) <= MAX_SEGMENTOS_DONA:
            return ordenadas

        top = ordenadas[: MAX_SEGMENTOS_DONA - 1]
        resto = ordenadas[MAX_SEGMENTOS_DONA - 1 :]
        cantidad_otros = sum(b.get("cantidad", 0) for b in resto)
        top.append({"nombre": f"Otros ({len(resto)})", "cantidad": cantidad_otros})
        return top

    @classmethod
    def _insertar_grafico_dona(
        cls,
        workbook,
        ws,
        row: int,
        distribucion: List[Dict],
        total: float,
    ) -> int:
        """
        Inserta un gráfico de dona con la distribución de productos vendidos.
        """
        # Título
        chart_section_fmt = workbook.add_format(
            {
                "font_name": "Calibri",
                "bold": True,
                "font_size": 10,
                "font_color": COLOR_AZUL_OSCURO,
                "bottom": 2,
                "bottom_color": COLOR_AZUL_HEADER,
                "bg_color": COLOR_BLANCO,
            }
        )
        ws.merge_range(
            row,
            0,
            row,
            LAST_COL,
            "  Top Productos por Cantidad Vendida",
            chart_section_fmt,
        )
        row += 1

        # Datos para la dona
        datos_dona = cls._preparar_datos_grafico(distribucion)
        muchos_segmentos = len(distribucion) > MAX_SEGMENTOS_DONA

        # Hoja auxiliar oculta
        ws_data = workbook.add_worksheet("_ChartData")
        ws_data.hide()

        ws_data.write_string(0, 0, "Producto")
        ws_data.write_string(0, 1, "Cantidad")

        num_segmentos = len(datos_dona)
        for i, item in enumerate(datos_dona):
            ws_data.write_string(i + 1, 0, item.get("nombre", f"Producto {i + 1}"))
            ws_data.write_number(i + 1, 1, item.get("cantidad", 0))

        # Crear gráfico
        chart_donut = workbook.add_chart({"type": "doughnut"})
        chart_donut.set_title(
            {
                "name": "Top Productos por Cantidad Vendida",
                "name_font": {
                    "name": "Calibri",
                    "size": 11,
                    "bold": True,
                    "color": COLOR_AZUL_OSCURO,
                },
            }
        )
        chart_donut.set_style(10)
        chart_donut.set_size({"width": 520, "height": 360})

        points = []
        for i in range(num_segmentos):
            paleta = PALETA_CHART[i % len(PALETA_CHART)]
            points.append(
                {
                    "fill": {"color": paleta["fill"]},
                    "border": {"color": paleta["border"]},
                }
            )

        data_labels = {
            "percentage": True,
            "category": not muchos_segmentos,
            "value": False,
            "separator": "\n",
            "font": {
                "name": "Calibri",
                "size": 8,
                "bold": True,
                "color": COLOR_AZUL_OSCURO,
            },
            "position": "best_fit",
        }

        chart_donut.add_series(
            {
                "name": "Cantidad Vendida",
                "categories": ["_ChartData", 1, 0, num_segmentos, 0],
                "values": ["_ChartData", 1, 1, num_segmentos, 1],
                "points": points,
                "data_labels": data_labels,
            }
        )

        chart_donut.set_legend(
            {
                "position": "right",
                "font": {"name": "Calibri", "size": 9, "color": COLOR_AZUL_OSCURO},
            }
        )
        chart_donut.set_chartarea(
            {
                "border": {"color": COLOR_GRIS_MEDIO, "dash_type": "solid"},
                "fill": {"color": COLOR_BLANCO},
            }
        )
        chart_donut.set_plotarea(
            {
                "border": {"none": True},
                "fill": {"color": COLOR_BLANCO},
            }
        )
        chart_donut.set_rotation(90)

        ws.insert_chart(row, 1, chart_donut, {"x_offset": 10, "y_offset": 5})
        row += 21

        # Tabla de detalle
        row = cls._escribir_tabla_distribucion(workbook, ws, row, distribucion, total)

        return row

    @classmethod
    def _escribir_tabla_distribucion(
        cls,
        workbook,
        ws,
        row: int,
        distribucion: List[Dict],
        total: float,
    ) -> int:
        """
        Escribe una tabla resumen con producto, cantidad y %.
        """
        header_fmt = workbook.add_format(
            {
                "font_name": "Calibri",
                "bold": True,
                "font_size": 8,
                "font_color": COLOR_BLANCO,
                "bg_color": COLOR_AZUL_HEADER,
                "align": ALINEACION_CELDA_INFORME,
                "valign": "vcenter",
                "border": 1,
                "border_color": COLOR_GRIS_MEDIO,
            }
        )
        nombre_fmt = workbook.add_format(
            {
                "font_name": "Calibri",
                "font_size": 8,
                "font_color": COLOR_AZUL_OSCURO,
                "align": ALINEACION_CELDA_INFORME,
                "bottom": 1,
                "bottom_color": COLOR_GRIS_MEDIO,
                "left": 1,
                "left_color": COLOR_GRIS_MEDIO,
            }
        )
        cantidad_fmt = workbook.add_format(
            {
                "font_name": "Calibri",
                "font_size": 8,
                "font_color": COLOR_AZUL_OSCURO,
                "bold": True,
                "num_format": "#,##0.00",
                "align": ALINEACION_CELDA_INFORME,
                "bottom": 1,
                "bottom_color": COLOR_GRIS_MEDIO,
            }
        )
        pct_fmt = workbook.add_format(
            {
                "font_name": "Calibri",
                "font_size": 8,
                "font_color": COLOR_GRIS_LABEL,
                "italic": True,
                "num_format": "0.0%",
                "align": ALINEACION_CELDA_INFORME,
                "bottom": 1,
                "bottom_color": COLOR_GRIS_MEDIO,
                "right": 1,
                "right_color": COLOR_GRIS_MEDIO,
            }
        )
        color_fmt_base = {
            "font_name": "Calibri",
            "font_size": 8,
            "align": ALINEACION_CELDA_INFORME,
            "valign": "vcenter",
            "bottom": 1,
            "bottom_color": COLOR_GRIS_MEDIO,
        }

        # Encabezados
        ws.write(row, 1, "", header_fmt)
        ws.merge_range(row, 2, row, 4, "Producto", header_fmt)
        ws.merge_range(row, 5, row, 6, "Cantidad", header_fmt)
        ws.merge_range(row, 7, row, LAST_COL, "Participación", header_fmt)
        row += 1

        ordenadas = sorted(
            distribucion, key=lambda b: b.get("cantidad", 0), reverse=True
        )

        for i, item in enumerate(ordenadas):
            cant = item.get("cantidad", 0)
            pct = cant / total if total else 0

            paleta = PALETA_CHART[i % len(PALETA_CHART)]
            cf = workbook.add_format(
                {
                    **color_fmt_base,
                    "bg_color": paleta["fill"],
                    "font_color": paleta["fill"],
                }
            )
            ws.write(row, 1, "██", cf)
            ws.merge_range(row, 2, row, 4, item.get("nombre", ""), nombre_fmt)
            ws.merge_range(row, 5, row, 6, cant, cantidad_fmt)
            ws.merge_range(row, 7, row, LAST_COL, pct, pct_fmt)
            row += 1

        row += 1
        return row
