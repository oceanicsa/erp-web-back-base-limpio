"""
Resumen de Ventas Excel Service
=================================
Genera el informe Excel de Resumen de Ventas usando xlsxwriter.

Secciones del Excel generado:
1. Encabezado con datos de empresa y título del informe.
2. Filtros aplicados (fechas, agrupación, tipos de documento, etc.).
3. Tabla de ventas agrupadas (1 o 2 niveles según agrupación).
4. Total general.
5. Resumen estadístico (tarjetas de métricas).
6. Gráfico de dona: Top 10 agrupaciones por total.

Arquitectura:
    Toda la lógica de negocio (query, DTOs, totales, top 10) se centraliza en
    `ResumenVentasService.calcular_datos_reporte()`. Este servicio solo se encarga
    de la presentación y formato Excel a partir de los datos ya calculados.
"""

# Plantilla xlsxwriter compartida entre informes de inventario.
# pylint: disable=duplicate-code

import logging
from datetime import date, datetime
from io import BytesIO
from typing import Dict, List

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
from ewoa.inventory.services.resumen_ventas_service import (
    NOMBRES_COLUMNA_AGRUPACION1,
    NOMBRES_COLUMNA_AGRUPACION2,
    DatosReporteResumenVentasDTO,
    ResumenVentasParamsDTO,
    ResumenVentasService,
    TotalesVentasDTO,
    VentaAgrupacionDTO,
)

logger = logging.getLogger(__name__)

# =============================================================================
# CONSTANTES DE DISEÑO
# =============================================================================

COLOR_AZUL_OSCURO = "#1E3A5F"
COLOR_AZUL_HEADER = "#2C5F8A"
COLOR_GRIS_CLARO = "#F1F5F9"
COLOR_GRIS_MEDIO = "#E2E8F0"
COLOR_GRIS_LABEL = "#64748B"
COLOR_BLANCO = "#FFFFFF"
COLOR_FONDO_INFO = "#F8FAFC"

# Paleta gráficos — ver ewoa.core.constants.informe_chart_colors

# Anchos de columna — Tabla con 2 niveles de agrupación
# Agr1 | Agr2 | Cantidad | Precio Total | IVA | INC | Descuento | Total
# Para 1 nivel: Agr1 se expande y Agr2 no se muestra.
COL_WIDTH_AGR1 = 28
COL_WIDTH_AGR2 = 24
COL_WIDTH_FECHA_DOC = 12
COL_WIDTH_CANTIDAD = 12
COL_WIDTH_PRECIO = 16
COL_WIDTH_IVA = 14
COL_WIDTH_INC = 12
COL_WIDTH_DESCUENTO = 14
COL_WIDTH_TOTAL = 18

# Columnas para 2 niveles de agrupación (8 columnas)
TOTAL_COLS_2N = 8
# Tipo Doc. / Documento: + columna Fecha
TOTAL_COLS_TIPO_DOCUMENTO = 9

# Columnas para 1 nivel de agrupación (7 columnas, sin col agr2)
TOTAL_COLS_1N = 7

MAX_SEGMENTOS_DONA = 8


# =============================================================================
# SERVICIO PRINCIPAL
# =============================================================================


class ResumenVentasExcelService:
    """Servicio para generar el informe Excel de Resumen de Ventas.

    Utiliza xlsxwriter para crear un archivo Excel profesional con:
    - Tabla de ventas agrupadas con totales.
    - Resumen estadístico.
    - Gráfico de dona: Top agrupaciones por total de ventas.
    """

    # =========================================================================
    # MÉTODO PRINCIPAL
    # =========================================================================

    @classmethod
    def generar_excel(
        cls,
        request,
        params: ResumenVentasParamsDTO,
    ) -> HttpResponse:
        """Genera el Excel del informe de Resumen de Ventas.

        Delega toda la lógica de cálculo a
        ``ResumenVentasService.calcular_datos_reporte()`` y se limita
        a construir la presentación Excel a partir de los datos calculados.

        Args:
            request: HttpRequest con datos de sesión y empresa.
            params: DTO con todos los parámetros de filtrado y configuración.

        Returns:
            HttpResponse con el archivo Excel (.xlsx).

        Raises:
            ValueError: Si los parámetros son inválidos o no hay datos.
        """
        # --- Obtener datos centralizados ---
        datos: DatosReporteResumenVentasDTO = (
            ResumenVentasService.calcular_datos_reporte(params)
        )

        # --- Datos de empresa ---
        empresa = DocumentoImpresionService.get_datos_empresa(request)

        # --- Configuración de columnas ---
        fecha_doc = datos.agrupado_por == "tipo_documento"
        if datos.tiene_dos_niveles and fecha_doc:
            total_cols = TOTAL_COLS_TIPO_DOCUMENTO
        else:
            total_cols = TOTAL_COLS_2N if datos.tiene_dos_niveles else TOTAL_COLS_1N
        last_col = total_cols - 1

        # --- Distribución para gráfico (centralizada en el servicio principal) ---
        distribucion = ResumenVentasService.calcular_distribucion_agrupacion1(
            datos.ventas_dto
        )

        # --- Generar Excel ---
        output = BytesIO()
        workbook = xlsxwriter.Workbook(output, {"in_memory": True})
        formatos = cls._crear_formatos(workbook)

        ws = workbook.add_worksheet("Resumen de Ventas")
        ws.set_landscape()
        ws.set_paper(1)
        ws.set_margins(left=0.3, right=0.3, top=0.4, bottom=0.4)
        ws.hide_gridlines(2)
        ws.set_print_scale(80)

        # Configurar anchos
        if datos.tiene_dos_niveles and fecha_doc:
            ws.set_column(0, 0, COL_WIDTH_AGR1)
            ws.set_column(1, 1, COL_WIDTH_AGR2)
            ws.set_column(2, 2, COL_WIDTH_FECHA_DOC)
            ws.set_column(3, 3, COL_WIDTH_CANTIDAD)
            ws.set_column(4, 4, COL_WIDTH_PRECIO)
            ws.set_column(5, 5, COL_WIDTH_IVA)
            ws.set_column(6, 6, COL_WIDTH_INC)
            ws.set_column(7, 7, COL_WIDTH_DESCUENTO)
            ws.set_column(8, 8, COL_WIDTH_TOTAL)
        elif datos.tiene_dos_niveles:
            ws.set_column(0, 0, COL_WIDTH_AGR1)
            ws.set_column(1, 1, COL_WIDTH_AGR2)
            ws.set_column(2, 2, COL_WIDTH_CANTIDAD)
            ws.set_column(3, 3, COL_WIDTH_PRECIO)
            ws.set_column(4, 4, COL_WIDTH_IVA)
            ws.set_column(5, 5, COL_WIDTH_INC)
            ws.set_column(6, 6, COL_WIDTH_DESCUENTO)
            ws.set_column(7, 7, COL_WIDTH_TOTAL)
        else:
            ws.set_column(0, 0, COL_WIDTH_AGR1 + 10)
            ws.set_column(1, 1, COL_WIDTH_CANTIDAD)
            ws.set_column(2, 2, COL_WIDTH_PRECIO)
            ws.set_column(3, 3, COL_WIDTH_IVA)
            ws.set_column(4, 4, COL_WIDTH_INC)
            ws.set_column(5, 5, COL_WIDTH_DESCUENTO)
            ws.set_column(6, 6, COL_WIDTH_TOTAL)

        row = 0

        # Sección 1: Encabezado
        row = cls._escribir_encabezado(
            ws,
            formatos,
            row,
            empresa,
            datos.fecha_desde,
            datos.fecha_hasta,
            datos.nombre_agrupacion,
            last_col,
        )

        # Sección 2: Filtros
        row = cls._escribir_filtros(ws, formatos, row, params, last_col)

        # Sección 3: Tabla de ventas
        row = cls._escribir_tabla_ventas(
            ws,
            formatos,
            row,
            datos.ventas_dto,
            datos.totales,
            datos.tiene_dos_niveles,
            last_col,
            agrupado_por=datos.agrupado_por,
        )

        # Sección 4: Resumen estadístico
        row = cls._escribir_resumen(ws, formatos, row, datos.totales, last_col)

        # Sección 5: Gráfico de distribución
        if len(distribucion) > 1:
            cls._insertar_grafico_dona(
                workbook,
                ws,
                row,
                distribucion,
                float(datos.totales.total_general),
                last_col,
                datos.nombre_agrupacion,
            )

        # --- Cerrar y responder ---
        workbook.close()
        output.seek(0)

        nombre_archivo = (
            f"resumen_ventas_{datos.fecha_desde:%Y%m%d}_{datos.fecha_hasta:%Y%m%d}.xlsx"
        )
        logger.info("Excel Resumen de Ventas generado: %s", nombre_archivo)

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
            "info_label": fmt(
                italic=True,
                font_size=8,
                font_color=COLOR_GRIS_LABEL,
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
        nombre_agrupacion: str,
        last_col: int,
    ) -> int:
        """
        Escribe el encabezado del reporte.
        """
        ws.merge_range(
            row,
            0,
            row,
            last_col,
            "Resumen de ventas",
            formatos["titulo"],
        )
        row += 1

        razon_social = empresa.get("razon_social", "N/A")
        nit = empresa.get("nit", "N/A")
        ws.merge_range(
            row,
            0,
            row,
            last_col,
            f"{razon_social}  •  NIT: {nit}",
            formatos["subtitulo"],
        )
        row += 1

        ws.merge_range(
            row,
            0,
            row,
            last_col,
            f"Rango de fechas: {fecha_desde:%Y/%m/%d} — {fecha_hasta:%Y/%m/%d}",
            formatos["fecha_rango"],
        )
        row += 1

        ws.merge_range(
            row,
            0,
            row,
            last_col,
            f"Agrupación: {nombre_agrupacion}",
            formatos["info_label"],
        )
        row += 1

        fecha_gen = datetime.now().strftime("%Y/%m/%d %H:%M:%S")
        ws.merge_range(
            row,
            0,
            row,
            last_col,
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
        params: ResumenVentasParamsDTO,
        last_col: int,
    ) -> int:
        """
        Escribe los filtros aplicados al reporte.
        """
        tiene_filtros = any(
            [
                params.tercero_id,
                params.producto_id,
                params.proveedor_id,
                params.referencia,
                params.vendedor_ids,
                params.forma_pago_ids,
                params.grupo_ids,
                params.subgrupo_ids,
                params.bodega_ids,
                params.restar_notas_credito,
                not params.incluir_impuestos,
            ]
        )

        if not tiene_filtros:
            return row

        ws.merge_range(
            row,
            0,
            row,
            last_col,
            "  Filtros Aplicados",
            formatos["seccion_header"],
        )
        row += 1

        def _filtro(ws, row, label, valor):
            ws.write(row, 0, label, formatos["filtro_label"])
            ws.merge_range(row, 1, row, last_col, str(valor), formatos["filtro_valor"])
            return row + 1

        if params.restar_notas_credito:
            row = _filtro(ws, row, "Notas Crédito", "Se restaron del total")

        if not params.incluir_impuestos:
            row = _filtro(ws, row, "Impuestos", "No incluidos")

        if params.tercero_id:
            row = _filtro(ws, row, "Cliente", f"ID: {params.tercero_id}")

        if params.producto_id:
            row = _filtro(ws, row, "Producto", f"ID: {params.producto_id}")

        if params.proveedor_id:
            row = _filtro(ws, row, "Proveedor", f"ID: {params.proveedor_id}")

        if params.referencia:
            row = _filtro(ws, row, "Referencia", params.referencia)

        if params.vendedor_ids:
            row = _filtro(
                ws, row, "Vendedores", f"{len(params.vendedor_ids)} seleccionados"
            )

        if params.forma_pago_ids:
            row = _filtro(
                ws, row, "Formas de Pago", f"{len(params.forma_pago_ids)} seleccionadas"
            )

        if params.grupo_ids:
            row = _filtro(ws, row, "Grupos", f"{len(params.grupo_ids)} seleccionados")

        if params.subgrupo_ids:
            row = _filtro(
                ws, row, "Subgrupos", f"{len(params.subgrupo_ids)} seleccionados"
            )

        if params.bodega_ids:
            row = _filtro(ws, row, "Bodegas", f"{len(params.bodega_ids)} seleccionadas")

        row += 1
        return row

    # =========================================================================
    # TABLA DE VENTAS
    # =========================================================================

    @classmethod
    def _escribir_tabla_ventas(
        cls,
        ws,
        formatos: Dict,
        row: int,
        ventas: List[VentaAgrupacionDTO],
        totales: TotalesVentasDTO,
        tiene_dos_niveles: bool,
        last_col: int,
        agrupado_por: str = "",
    ) -> int:
        """
        Escribe la tabla de ventas agrupadas.
        """
        if not ventas:
            ws.merge_range(
                row,
                0,
                row,
                last_col,
                MENSAJE_INFORME_SIN_DATOS,
                formatos["sin_datos"],
            )
            row += 2
            return row

        mostrar_fecha_doc = tiene_dos_niveles and agrupado_por == "tipo_documento"

        # Encabezados
        if tiene_dos_niveles:
            col1_name = NOMBRES_COLUMNA_AGRUPACION1.get(agrupado_por, "Agrupación 1")
            col2_name = NOMBRES_COLUMNA_AGRUPACION2.get(agrupado_por, "Agrupación 2")
            headers = [col1_name, col2_name]
            if mostrar_fecha_doc:
                headers.append("Fecha")
            headers.extend(
                [
                    "Cantidad",
                    "Precio Total",
                    "IVA",
                    "INC",
                    "Descuento",
                    "Total",
                ]
            )
        else:
            headers = [
                "Descripción",
                "Cantidad",
                "Precio Total",
                "IVA",
                "INC",
                "Descuento",
                "Total",
            ]

        for col, header in enumerate(headers):
            ws.write(row, col, header, formatos["tabla_header"])
        ws.set_row(row, 20)
        row += 1

        # Freeze panes
        ws.freeze_panes(row, 0)

        # Escribir filas
        for idx, venta in enumerate(ventas):
            is_alt = idx % 2 == 1
            celda_left = (
                formatos["celda_left_alt"] if is_alt else formatos["celda_left"]
            )
            celda_moneda = (
                formatos["celda_moneda_alt"] if is_alt else formatos["celda_moneda"]
            )
            celda_cantidad = (
                formatos["celda_cantidad_alt"] if is_alt else formatos["celda_cantidad"]
            )

            if tiene_dos_niveles:
                col = 0
                ws.write(row, col, venta.agrupacion1_desc or "-", celda_left)
                col += 1
                ws.write(row, col, venta.agrupacion2_desc or "-", celda_left)
                col += 1
                if mostrar_fecha_doc:
                    fecha_txt = (
                        venta.documento_fecha.strftime("%Y/%m/%d")
                        if venta.documento_fecha
                        else "-"
                    )
                    ws.write(row, col, fecha_txt, celda_left)
                    col += 1
                ws.write_number(row, col, float(venta.cantidad), celda_cantidad)
                col += 1
                ws.write_number(row, col, float(venta.precio_total), celda_moneda)
                col += 1
                ws.write_number(row, col, float(venta.iva), celda_moneda)
                col += 1
                ws.write_number(row, col, float(venta.inc), celda_moneda)
                col += 1
                ws.write_number(row, col, float(venta.descuento), celda_moneda)
                col += 1
                ws.write_number(row, col, float(venta.total), celda_moneda)
            else:
                ws.write(row, 0, venta.agrupacion1_desc or "-", celda_left)
                ws.write_number(row, 1, float(venta.cantidad), celda_cantidad)
                ws.write_number(row, 2, float(venta.precio_total), celda_moneda)
                ws.write_number(row, 3, float(venta.iva), celda_moneda)
                ws.write_number(row, 4, float(venta.inc), celda_moneda)
                ws.write_number(row, 5, float(venta.descuento), celda_moneda)
                ws.write_number(row, 6, float(venta.total), celda_moneda)
            row += 1

        # Total General
        n = len(ventas)
        label = f"Total General ({n} registro{'s' if n != 1 else ''})"

        if tiene_dos_niveles:
            merge_end = 2 if mostrar_fecha_doc else 1
            ws.merge_range(row, 0, row, merge_end, label, formatos["total_label"])
            base_col = merge_end + 1
            ws.write_number(
                row, base_col, float(totales.total_cantidad), formatos["total_cantidad"]
            )
            ws.write_number(
                row,
                base_col + 1,
                float(totales.total_precio),
                formatos["total_moneda"],
            )
            ws.write_number(
                row, base_col + 2, float(totales.total_iva), formatos["total_moneda"]
            )
            ws.write_number(
                row, base_col + 3, float(totales.total_inc), formatos["total_moneda"]
            )
            ws.write_number(
                row,
                base_col + 4,
                float(totales.total_descuento),
                formatos["total_moneda"],
            )
            ws.write_number(
                row,
                base_col + 5,
                float(totales.total_general),
                formatos["total_moneda"],
            )
        else:
            ws.write(row, 0, label, formatos["total_label"])
            ws.write_number(
                row, 1, float(totales.total_cantidad), formatos["total_cantidad"]
            )
            ws.write_number(
                row, 2, float(totales.total_precio), formatos["total_moneda"]
            )
            ws.write_number(row, 3, float(totales.total_iva), formatos["total_moneda"])
            ws.write_number(row, 4, float(totales.total_inc), formatos["total_moneda"])
            ws.write_number(
                row, 5, float(totales.total_descuento), formatos["total_moneda"]
            )
            ws.write_number(
                row, 6, float(totales.total_general), formatos["total_moneda"]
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
        totales: TotalesVentasDTO,
        last_col: int,
    ) -> int:
        """
        Escribe el resumen estadístico del informe.
        """
        mid = last_col // 2

        ws.merge_range(
            row, 0, row, mid, "  Resumen General", formatos["resumen_header"]
        )
        ws.merge_range(row, mid + 1, row, last_col, "", formatos["resumen_header"])
        row += 1

        # Total Registros
        ws.merge_range(
            row, 0, row, mid - 1, "Total Registros", formatos["resumen_label"]
        )
        ws.merge_range(
            row, mid, row, mid + 1, totales.total_registros, formatos["resumen_valor"]
        )
        ws.merge_range(
            row, mid + 2, row, last_col, "registros", formatos["resumen_pct"]
        )
        row += 1

        # Total Cantidad
        ws.merge_range(
            row, 0, row, mid - 1, "Total Cantidad", formatos["resumen_label"]
        )
        ws.merge_range(
            row,
            mid,
            row,
            mid + 1,
            float(totales.total_cantidad),
            formatos["resumen_valor"],
        )
        ws.merge_range(row, mid + 2, row, last_col, "unidades", formatos["resumen_pct"])
        row += 1

        # Total Precio
        ws.merge_range(row, 0, row, mid - 1, "Total Precio", formatos["resumen_label"])
        ws.merge_range(
            row,
            mid,
            row,
            mid + 1,
            float(totales.total_precio),
            formatos["resumen_valor_moneda"],
        )
        ws.merge_range(row, mid + 2, row, last_col, "subtotal", formatos["resumen_pct"])
        row += 1

        # Total IVA
        ws.merge_range(row, 0, row, mid - 1, "Total IVA", formatos["resumen_label"])
        ws.merge_range(
            row,
            mid,
            row,
            mid + 1,
            float(totales.total_iva),
            formatos["resumen_valor_moneda"],
        )
        ws.merge_range(row, mid + 2, row, last_col, "impuesto", formatos["resumen_pct"])
        row += 1

        # Total Descuento
        ws.merge_range(
            row, 0, row, mid - 1, "Total Descuento", formatos["resumen_label"]
        )
        ws.merge_range(
            row,
            mid,
            row,
            mid + 1,
            float(totales.total_descuento),
            formatos["resumen_valor_moneda"],
        )
        ws.merge_range(
            row, mid + 2, row, last_col, "descuentos", formatos["resumen_pct"]
        )
        row += 1

        # Total General
        ws.merge_range(row, 0, row, mid - 1, "Total General", formatos["resumen_label"])
        ws.merge_range(
            row,
            mid,
            row,
            mid + 1,
            float(totales.total_general),
            formatos["resumen_valor_moneda"],
        )
        ws.merge_range(
            row, mid + 2, row, last_col, "gran total", formatos["resumen_pct"]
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
        ordenadas = sorted(distribucion, key=lambda b: b.get("total", 0), reverse=True)

        if len(ordenadas) <= MAX_SEGMENTOS_DONA:
            return ordenadas

        top = ordenadas[: MAX_SEGMENTOS_DONA - 1]
        resto = ordenadas[MAX_SEGMENTOS_DONA - 1 :]
        total_otros = sum(b.get("total", 0) for b in resto)
        top.append({"nombre": f"Otros ({len(resto)})", "total": total_otros})
        return top

    @classmethod
    def _insertar_grafico_dona(
        cls,
        workbook,
        ws,
        row: int,
        distribucion: List[Dict],
        total_general: float,
        last_col: int,
        nombre_agrupacion: str,
    ) -> int:
        """
        Inserta un gráfico de dona con la distribución por agrupación.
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
            last_col,
            f"  Distribución por {nombre_agrupacion}",
            chart_section_fmt,
        )
        row += 1

        # Datos
        datos_dona = cls._preparar_datos_grafico(distribucion)
        muchos_segmentos = len(distribucion) > MAX_SEGMENTOS_DONA

        # Hoja auxiliar
        ws_data = workbook.add_worksheet("_ChartData")
        ws_data.hide()

        ws_data.write_string(0, 0, "Agrupación")
        ws_data.write_string(0, 1, "Total")

        num_segmentos = len(datos_dona)
        for i, item in enumerate(datos_dona):
            ws_data.write_string(i + 1, 0, item.get("nombre", f"Item {i + 1}"))
            ws_data.write_number(i + 1, 1, item.get("total", 0))

        # Gráfico
        chart_donut = workbook.add_chart({"type": "doughnut"})
        chart_donut.set_title(
            {
                "name": f"Distribución por {nombre_agrupacion}",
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
                "name": "Total Ventas",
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
        row = cls._escribir_tabla_distribucion(
            workbook,
            ws,
            row,
            distribucion,
            total_general,
            last_col,
        )

        return row

    @classmethod
    def _escribir_tabla_distribucion(
        cls,
        workbook,
        ws,
        row: int,
        distribucion: List[Dict],
        total_general: float,
        last_col: int,
    ) -> int:
        """
        Escribe una tabla resumen con agrupación, total y %.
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
        total_fmt = workbook.add_format(
            {
                "font_name": "Calibri",
                "font_size": 8,
                "font_color": COLOR_AZUL_OSCURO,
                "bold": True,
                "num_format": "$ #,##0.00",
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

        mid = last_col // 2

        # Encabezados
        ws.write(row, 1, "", header_fmt)
        ws.merge_range(row, 2, row, mid + 1, "Agrupación", header_fmt)
        if mid + 2 < last_col - 1:
            ws.merge_range(row, mid + 2, row, last_col - 1, "Total", header_fmt)
        else:
            ws.write(row, mid + 2, "Total", header_fmt)
        ws.write(row, last_col, "%", header_fmt)
        row += 1

        ordenadas = sorted(distribucion, key=lambda b: b.get("total", 0), reverse=True)

        for i, item in enumerate(ordenadas):
            total_val = item.get("total", 0)
            pct = total_val / total_general if total_general else 0

            paleta = PALETA_CHART[i % len(PALETA_CHART)]
            cf = workbook.add_format(
                {
                    **color_fmt_base,
                    "bg_color": paleta["fill"],
                    "font_color": paleta["fill"],
                }
            )
            ws.write(row, 1, "██", cf)
            ws.merge_range(row, 2, row, mid + 1, item.get("nombre", ""), nombre_fmt)
            if mid + 2 < last_col - 1:
                ws.merge_range(row, mid + 2, row, last_col - 1, total_val, total_fmt)
            else:
                ws.write_number(row, mid + 2, total_val, total_fmt)
            ws.write(row, last_col, pct, pct_fmt)
            row += 1

        row += 1
        return row
