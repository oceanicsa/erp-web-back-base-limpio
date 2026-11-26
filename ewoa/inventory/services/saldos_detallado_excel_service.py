"""
Saldos Detallado Excel Service
================================
Genera el informe Excel de Saldos Detallados de inventario usando xlsxwriter.

Secciones del Excel generado:
1. Encabezado con datos de empresa y título del informe.
2. Filtros aplicados (fecha de corte, método de valorización, bodegas, etc.).
3. Tabla de saldos agrupados por bodega con subtotales.
4. Resumen general (total cantidad, total costo, productos, bodegas).
5. Gráfico de dona por bodega (embebido en la hoja principal).

Reutiliza la lógica de cálculo de `SaldosDetalladoService` para mantener
consistencia con el reporte PDF.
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
from ewoa.inventory.services.saldos_detallado_service import (
    SaldosDetalladoParamsDTO,
    SaldosDetalladoService,
)

logger = logging.getLogger(__name__)

# =============================================================================
# CONSTANTES DE DISEÑO
# =============================================================================

# Paleta de colores corporativa (consistente con el PDF)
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

# Anchos de columna (en caracteres) — 7 columnas como el PDF
COL_WIDTH_CODIGO = 12
COL_WIDTH_DESCRIPCION = 35
COL_WIDTH_REFERENCIA = 14
COL_WIDTH_CANTIDAD = 14
COL_WIDTH_UNIDAD = 8
COL_WIDTH_COSTO_UNIT = 18
COL_WIDTH_COSTO_TOTAL = 20

# Número total de columnas del reporte (A..G = 0..6)
TOTAL_COLS = 7
LAST_COL = TOTAL_COLS - 1


# =============================================================================
# SERVICIO PRINCIPAL
# =============================================================================


class SaldosDetalladoExcelService:
    """Servicio para generar el informe Excel de Saldos Detallados.

    Utiliza xlsxwriter para crear un archivo Excel profesional con:
    - Formatos condicionales y estilos corporativos.
    - Agrupación de saldos por bodega con subtotales.
    - Resumen general con tarjetas de métricas.
    - Gráfico de dona: Distribución del inventario por bodega.
    """

    @classmethod
    def export_saldos_detallado_excel(
        cls,
        request,
        params: SaldosDetalladoParamsDTO,
    ) -> HttpResponse:
        """Exporta el informe de Saldos Detallados a Excel.

        Reutiliza `SaldosDetalladoService.calcular_datos()` para obtener los
        mismos datos que el PDF, y los presenta en formato Excel.

        Args:
            request: HttpRequest con datos de sesión y empresa.
            params: DTO con parámetros de filtrado.

        Returns:
            HttpResponse con el archivo Excel (.xlsx).

        Raises:
            ValueError: Si no se encuentran bodegas o datos válidos.
        """
        # --- Calcular datos (reutilizar lógica centralizada) ---
        d = SaldosDetalladoService.calcular_datos(request, params)

        # --- Generar Excel ---
        output = BytesIO()
        workbook = xlsxwriter.Workbook(output, {"in_memory": True})

        # Crear formatos
        formatos = cls._crear_formatos(workbook)

        # Crear hoja principal
        ws = workbook.add_worksheet("Saldos Detallado")

        # Configurar página
        ws.set_landscape()
        ws.set_paper(1)  # Letter
        ws.set_margins(left=0.4, right=0.4, top=0.5, bottom=0.5)
        ws.hide_gridlines(2)
        ws.set_print_scale(85)

        # Configurar anchos de columna
        # A=Producto  B=Descripción  C=Referencia  D=Cantidad
        # E=Und  F=Costo Unitario  G=Costo Total
        ws.set_column(0, 0, COL_WIDTH_CODIGO)
        ws.set_column(1, 1, COL_WIDTH_DESCRIPCION)
        ws.set_column(2, 2, COL_WIDTH_REFERENCIA)
        ws.set_column(3, 3, COL_WIDTH_CANTIDAD)
        ws.set_column(4, 4, COL_WIDTH_UNIDAD)
        ws.set_column(5, 5, COL_WIDTH_COSTO_UNIT)
        ws.set_column(6, 6, COL_WIDTH_COSTO_TOTAL)

        row = 0

        # =================================================================
        # SECCIÓN 1: ENCABEZADO
        # =================================================================
        row = cls._escribir_encabezado(ws, formatos, row, d.empresa, d.fecha_corte)

        # =================================================================
        # SECCIÓN 2: FILTROS APLICADOS
        # =================================================================
        row = cls._escribir_filtros(ws, formatos, row, d.filtros_display)

        # =================================================================
        # SECCIÓN 3: TABLA DE SALDOS POR BODEGA
        # =================================================================
        row = cls._escribir_bodegas_productos(
            ws,
            formatos,
            row,
            d.bodegas_data,
            d.total_cantidad,
            d.total_costo,
            d.incluir_costos,
            d.incluir_separado,
        )

        # =================================================================
        # SECCIÓN 4: RESUMEN GENERAL
        # =================================================================
        row = cls._escribir_resumen(
            ws,
            formatos,
            row,
            d.total_cantidad,
            d.total_costo,
            d.total_productos,
            d.num_bodegas,
        )

        # =================================================================
        # SECCIÓN 5: GRÁFICO DE DONA — Distribución por Bodega
        # =================================================================
        if len(d.distribucion_bodegas) > 1:
            cls._insertar_grafico_dona(
                workbook, ws, row, d.distribucion_bodegas, d.total_cantidad
            )

        # --- Cerrar y responder ---
        workbook.close()
        output.seek(0)

        nombre_archivo = f"saldos_detallado_{d.fecha_corte:%Y%m%d}.xlsx"
        logger.info("Excel Saldos Detallado generado: %s", nombre_archivo)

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
        """Crea todos los formatos reutilizables del libro Excel.

        Returns:
            Diccionario con todos los formatos nombrados.
        """
        base = {"font_name": "Calibri"}

        def fmt(**kwargs):
            props = {**base, **kwargs}
            return workbook.add_format(props)

        return {
            # --- Encabezado ---
            "titulo": fmt(
                bold=True,
                font_size=16,
                font_color=COLOR_AZUL_OSCURO,
                bottom=2,
                bottom_color=COLOR_AZUL_HEADER,
            ),
            "subtitulo": fmt(
                bold=True,
                font_size=11,
                font_color=COLOR_AZUL_HEADER,
            ),
            "fecha_corte_label": fmt(
                bold=True,
                font_size=10,
                font_color=COLOR_AZUL_OSCURO,
            ),
            "fecha_generacion": fmt(
                italic=True,
                font_size=9,
                font_color=COLOR_GRIS_LABEL,
            ),
            # --- Secciones ---
            "seccion_header": fmt(
                bold=True,
                font_size=10,
                font_color=COLOR_BLANCO,
                bg_color=COLOR_AZUL_HEADER,
                bottom=1,
                bottom_color=COLOR_AZUL_OSCURO,
            ),
            # --- Filtros ---
            "filtro_label": fmt(
                bold=True,
                font_size=9,
                font_color=COLOR_GRIS_LABEL,
                bg_color=COLOR_FONDO_INFO,
            ),
            "filtro_valor": fmt(
                bold=True,
                font_size=9,
                font_color=COLOR_AZUL_OSCURO,
            ),
            # --- Bodega header ---
            "bodega_header": fmt(
                bold=True,
                font_size=10,
                font_color=COLOR_AZUL_OSCURO,
                bg_color=COLOR_GRIS_CLARO,
                bottom=1,
                bottom_color=COLOR_GRIS_MEDIO,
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
            "celda_desc": fmt(
                font_size=8,
                font_color=COLOR_AZUL_OSCURO,
                align=ALINEACION_CELDA_INFORME,
                valign="vcenter",
                bottom=1,
                bottom_color=COLOR_GRIS_MEDIO,
            ),
            "celda_cantidad": fmt(
                font_size=8,
                font_color=COLOR_AZUL_OSCURO,
                bold=True,
                num_format="#,##0.00",
                align=ALINEACION_CELDA_INFORME,
                valign="vcenter",
                bottom=1,
                bottom_color=COLOR_GRIS_MEDIO,
            ),
            "celda_unidad": fmt(
                font_size=7,
                font_color=COLOR_GRIS_LABEL,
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
            "celda_moneda_bold": fmt(
                font_size=8,
                font_color=COLOR_AZUL_OSCURO,
                bold=True,
                num_format="$ #,##0.00",
                align=ALINEACION_CELDA_INFORME,
                valign="vcenter",
                bottom=1,
                bottom_color=COLOR_GRIS_MEDIO,
            ),
            "celda_vacia": fmt(
                font_size=8,
                font_color=COLOR_GRIS_LABEL,
                align=ALINEACION_CELDA_INFORME,
                valign="vcenter",
                bottom=1,
                bottom_color=COLOR_GRIS_MEDIO,
            ),
            # --- Subtotales de bodega ---
            "subtotal_label": fmt(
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
            "subtotal_cantidad": fmt(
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
            "subtotal_moneda": fmt(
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
            "subtotal_vacio": fmt(
                bg_color=COLOR_GRIS_MEDIO,
                top=2,
                top_color=COLOR_AZUL_OSCURO,
                bottom=1,
                bottom_color=COLOR_GRIS_MEDIO,
            ),
            # --- Total general ---
            "total_label": fmt(
                bold=True,
                font_size=10,
                font_color=COLOR_BLANCO,
                bg_color=COLOR_AZUL_OSCURO,
                align=ALINEACION_CELDA_INFORME,
            ),
            "total_cantidad": fmt(
                bold=True,
                font_size=10,
                font_color=COLOR_BLANCO,
                bg_color=COLOR_AZUL_OSCURO,
                num_format="#,##0.00",
                align=ALINEACION_CELDA_INFORME,
                border=1,
                border_color=COLOR_AZUL_OSCURO,
            ),
            "total_moneda": fmt(
                bold=True,
                font_size=10,
                font_color=COLOR_BLANCO,
                bg_color=COLOR_AZUL_OSCURO,
                num_format="$ #,##0.00",
                align=ALINEACION_CELDA_INFORME,
                border=1,
                border_color=COLOR_AZUL_OSCURO,
            ),
            "total_vacio": fmt(
                bg_color=COLOR_AZUL_OSCURO,
            ),
            # --- Resumen ---
            "resumen_header": fmt(
                bold=True,
                font_size=10,
                font_color=COLOR_BLANCO,
                bg_color=COLOR_AZUL_HEADER,
                bottom=1,
                bottom_color=COLOR_AZUL_OSCURO,
            ),
            "resumen_label": fmt(
                bold=True,
                font_size=9,
                font_color=COLOR_GRIS_LABEL,
                bg_color=COLOR_GRIS_CLARO,
                left=1,
                left_color=COLOR_GRIS_MEDIO,
                bottom=1,
                bottom_color=COLOR_GRIS_MEDIO,
            ),
            "resumen_valor": fmt(
                bold=True,
                font_size=9,
                font_color=COLOR_AZUL_OSCURO,
                num_format="#,##0.00",
                align=ALINEACION_CELDA_INFORME,
                right=1,
                right_color=COLOR_GRIS_MEDIO,
                bottom=1,
                bottom_color=COLOR_GRIS_MEDIO,
            ),
            "resumen_valor_moneda": fmt(
                bold=True,
                font_size=9,
                font_color=COLOR_AZUL_OSCURO,
                num_format="$ #,##0.00",
                align=ALINEACION_CELDA_INFORME,
                right=1,
                right_color=COLOR_GRIS_MEDIO,
                bottom=1,
                bottom_color=COLOR_GRIS_MEDIO,
            ),
            "resumen_valor_texto": fmt(
                bold=True,
                font_size=9,
                font_color=COLOR_AZUL_OSCURO,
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
    # SECCIÓN 1: ENCABEZADO
    # =========================================================================

    @classmethod
    def _escribir_encabezado(
        cls,
        ws,
        formatos: Dict,
        row: int,
        empresa: Dict,
        fecha_corte: date,
    ) -> int:
        """
        Escribe el encabezado del reporte con datos de empresa y fecha de corte.
        """
        # Título
        ws.merge_range(row, 0, row, LAST_COL, "Saldos detallado", formatos["titulo"])
        row += 1

        # Empresa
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

        # Fecha de corte
        ws.merge_range(
            row,
            0,
            row,
            LAST_COL,
            f"Fecha de Corte: {fecha_corte:%Y/%m/%d}",
            formatos["fecha_corte_label"],
        )
        row += 1

        # Fecha de generación
        fecha_gen = datetime.now().strftime("%Y/%m/%d %H:%M:%S")
        ws.merge_range(
            row,
            0,
            row,
            LAST_COL,
            f"Fecha de generación: {fecha_gen}",
            formatos["fecha_generacion"],
        )
        row += 2  # Línea en blanco

        return row

    # =========================================================================
    # SECCIÓN 2: FILTROS APLICADOS
    # =========================================================================

    @classmethod
    def _escribir_filtros(cls, ws, formatos: Dict, row: int, filtros: Dict) -> int:
        """
        Escribe los filtros aplicados al reporte.
        """
        ws.merge_range(
            row,
            0,
            row,
            LAST_COL,
            "  Filtros Aplicados",
            formatos["seccion_header"],
        )
        row += 1

        def _escribir_filtro(ws, row, label, valor, formatos):
            ws.write(row, 0, label, formatos["filtro_label"])
            ws.merge_range(row, 1, row, LAST_COL, valor, formatos["filtro_valor"])
            return row + 1

        # Método de valorización
        if filtros.get("metodo_valorizacion"):
            row = _escribir_filtro(
                ws, row, "Método", filtros["metodo_valorizacion"], formatos
            )

        # Bodegas
        if filtros.get("bodegas"):
            row = _escribir_filtro(ws, row, "Bodegas", filtros["bodegas"], formatos)

        # Producto específico
        if filtros.get("producto"):
            producto_info = filtros["producto"]
            detalles = []
            if filtros.get("grupo"):
                detalles.append(f"Grupo: {filtros['grupo']}")
            if filtros.get("subgrupo"):
                detalles.append(f"Subgrupo: {filtros['subgrupo']}")
            if filtros.get("tipo_inventario"):
                detalles.append(f"Tipo: {filtros['tipo_inventario']}")
            if filtros.get("unidad_medida"):
                detalles.append(f"U.M.: {filtros['unidad_medida']}")
            if detalles:
                producto_info += f"  ({' | '.join(detalles)})"
            row = _escribir_filtro(ws, row, "Producto", producto_info, formatos)
        else:
            # Filtros individuales
            if filtros.get("grupos"):
                row = _escribir_filtro(ws, row, "Grupo", filtros["grupos"], formatos)
            if filtros.get("subgrupos"):
                row = _escribir_filtro(
                    ws, row, "Subgrupo", filtros["subgrupos"], formatos
                )
            if filtros.get("tipos_inventario"):
                row = _escribir_filtro(
                    ws, row, "Tipo Inv.", filtros["tipos_inventario"], formatos
                )
            if filtros.get("unidades_medida"):
                row = _escribir_filtro(
                    ws, row, "U. Medida", filtros["unidades_medida"], formatos
                )

        row += 1  # Línea en blanco
        return row

    # =========================================================================
    # SECCIÓN 3: TABLA DE SALDOS POR BODEGA
    # =========================================================================

    @staticmethod
    def _headers_saldos_tabla(
        incluir_costos: bool, incluir_separado: bool
    ) -> List[str]:
        headers = ["Producto", "Descripción", "Referencia"]
        if incluir_separado:
            headers.extend(["Stock físico", "Comprom. sep.", "Disponible"])
        else:
            headers.append("Cantidad")
        headers.append("Und")
        if incluir_costos:
            headers.extend(["Costo Unitario", "Costo Total", "Margen de Utilidad"])
        return headers

    @classmethod
    def _escribir_bodegas_productos(
        cls,
        ws,
        formatos: Dict,
        row: int,
        bodegas_data: List[Dict],
        total_cantidad: float,
        total_costo: float,
        incluir_costos: bool = True,
        incluir_separado: bool = False,
    ) -> int:
        """Escribe la tabla principal de saldos agrupados por bodega.

        Estructura:
        - Por cada bodega:
            - Header de bodega
            - Encabezados de tabla
            - Filas de productos con saldo
            - Subtotales de bodega
        - Total general al final
        """
        headers = cls._headers_saldos_tabla(incluir_costos, incluir_separado)
        last_col = len(headers) - 1
        col_saldo = 3
        col_comp = 4 if incluir_separado else None
        col_disp = 5 if incluir_separado else None
        col_und = 6 if incluir_separado else 4
        col_costo_unit = col_und + 1 if incluir_costos else None
        col_costo_tot = col_costo_unit + 1 if incluir_costos else None
        col_margen = col_costo_tot + 1 if incluir_costos else None

        if not bodegas_data:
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

        for idx_bodega, bodega in enumerate(bodegas_data):
            # Separador entre bodegas
            if idx_bodega > 0:
                row += 1

            # === Header de bodega ===
            ws.merge_range(
                row,
                0,
                row,
                last_col,
                f"  {bodega['nombre']}",
                formatos["bodega_header"],
            )
            ws.set_row(row, 22)
            row += 1

            # === Encabezados de tabla ===
            for col, header in enumerate(headers):
                ws.write(row, col, header, formatos["tabla_header"])
            ws.set_row(row, 20)
            row += 1

            # Freeze panes en la primera bodega
            if idx_bodega == 0:
                ws.freeze_panes(row, 0)

            # === Filas de productos ===
            productos = bodega.get("productos", [])
            if not productos:
                ws.merge_range(
                    row,
                    0,
                    row,
                    last_col,
                    "Sin productos con saldo",
                    formatos["sin_datos"],
                )
                row += 1
            else:
                for prod in productos:
                    ws.write(row, 0, prod.get("codigo", ""), formatos["celda"])
                    ws.write(
                        row, 1, prod.get("descripcion", ""), formatos["celda_desc"]
                    )
                    ws.write(row, 2, prod.get("referencia", ""), formatos["celda"])
                    ws.write_number(
                        row,
                        col_saldo,
                        float(prod.get("saldo", 0)),
                        formatos["celda_cantidad"],
                    )
                    if incluir_separado:
                        ws.write_number(
                            row,
                            col_comp,
                            float(prod.get("comprometido_separado", 0)),
                            formatos["celda_cantidad"],
                        )
                        ws.write_number(
                            row,
                            col_disp,
                            float(prod.get("disponible", 0)),
                            formatos["celda_cantidad"],
                        )
                    ws.write(
                        row,
                        col_und,
                        prod.get("unidad_medida", ""),
                        formatos["celda_unidad"],
                    )
                    if incluir_costos:
                        ws.write_number(
                            row,
                            col_costo_unit,
                            float(prod.get("costo_unitario", 0)),
                            formatos["celda_moneda"],
                        )
                        ws.write_number(
                            row,
                            col_costo_tot,
                            float(prod.get("costo_total", 0)),
                            formatos["celda_moneda_bold"],
                        )
                        ws.write(
                            row,
                            col_margen,
                            prod.get("margen_utilidad_fmt", ""),
                            formatos["celda"],
                        )
                    row += 1

            # === Subtotales de bodega ===
            ws.merge_range(
                row,
                0,
                row,
                2,
                f"Subtotal {bodega['nombre']}:",
                formatos["subtotal_label"],
            )
            ws.write_number(
                row,
                col_saldo,
                float(bodega.get("total_cantidad", 0)),
                formatos["subtotal_cantidad"],
            )
            if incluir_separado:
                ws.write_number(
                    row,
                    col_comp,
                    float(bodega.get("total_comprometido_separado", 0)),
                    formatos["subtotal_cantidad"],
                )
                ws.write_number(
                    row,
                    col_disp,
                    float(bodega.get("total_disponible", 0)),
                    formatos["subtotal_cantidad"],
                )
            ws.write(row, col_und, "", formatos["subtotal_vacio"])
            if incluir_costos:
                ws.write(row, col_costo_unit, "", formatos["subtotal_vacio"])
                ws.write_number(
                    row,
                    col_costo_tot,
                    float(bodega.get("total_costo", 0)),
                    formatos["subtotal_moneda"],
                )
                ws.write(row, col_margen, "", formatos["subtotal_vacio"])
            row += 1

        # === Total General ===
        row += 1
        ws.merge_range(row, 0, row, 2, "Total general", formatos["total_label"])
        ws.write_number(
            row, col_saldo, float(total_cantidad), formatos["total_cantidad"]
        )
        if incluir_separado:
            total_comp = sum(
                float(b.get("total_comprometido_separado", 0))
                for b in bodegas_data
                if not b.get("sin_movimiento")
            )
            total_disp = sum(
                float(b.get("total_disponible", 0))
                for b in bodegas_data
                if not b.get("sin_movimiento")
            )
            ws.write_number(row, col_comp, total_comp, formatos["total_cantidad"])
            ws.write_number(row, col_disp, total_disp, formatos["total_cantidad"])
        ws.write(row, col_und, "", formatos["total_vacio"])
        if incluir_costos:
            ws.write(row, col_costo_unit, "", formatos["total_vacio"])
            ws.write_number(
                row, col_costo_tot, float(total_costo), formatos["total_moneda"]
            )
            ws.write(row, col_margen, "", formatos["total_vacio"])
        ws.set_row(row, 22)
        row += 2

        return row

    # =========================================================================
    # SECCIÓN 4: RESUMEN GENERAL
    # =========================================================================

    @classmethod
    def _escribir_resumen(
        cls,
        ws,
        formatos: Dict,
        row: int,
        total_cantidad: float,
        total_costo: float,
        total_productos: int,
        total_bodegas: int,
    ) -> int:
        """
        Escribe la sección de resumen estadístico.
        """
        # Header
        ws.merge_range(row, 0, row, 3, "  Resumen General", formatos["resumen_header"])
        ws.merge_range(row, 4, row, LAST_COL, "", formatos["resumen_header"])
        row += 1

        # Total Cantidad
        ws.merge_range(row, 0, row, 2, "Total Cantidad", formatos["resumen_label"])
        ws.merge_range(row, 3, row, 4, total_cantidad, formatos["resumen_valor"])
        ws.merge_range(row, 5, row, LAST_COL, "unidades", formatos["resumen_pct"])
        row += 1

        # Valor Total Inventario
        ws.merge_range(
            row, 0, row, 2, "Valor Total Inventario", formatos["resumen_label"]
        )
        ws.merge_range(row, 3, row, 4, total_costo, formatos["resumen_valor_moneda"])
        bodegas_txt = (
            f"{total_bodegas} bodega"
            if total_bodegas == 1
            else f"{total_bodegas} bodegas"
        )
        ws.merge_range(row, 5, row, LAST_COL, bodegas_txt, formatos["resumen_pct"])
        row += 1

        # Total Productos
        ws.merge_range(row, 0, row, 2, "Total Productos", formatos["resumen_label"])
        ws.merge_range(row, 3, row, 4, total_productos, formatos["resumen_valor_texto"])
        ws.merge_range(row, 5, row, LAST_COL, "con saldo", formatos["resumen_pct"])
        row += 1

        # Total Bodegas
        ws.merge_range(row, 0, row, 2, "Total Bodegas", formatos["resumen_label"])
        ws.merge_range(row, 3, row, 4, total_bodegas, formatos["resumen_valor_texto"])
        ws.merge_range(row, 5, row, LAST_COL, "con inventario", formatos["resumen_pct"])
        row += 2

        return row

    # =========================================================================
    # SECCIÓN 5: GRÁFICO DE DONA — Distribución por Bodega
    # =========================================================================

    # Umbral máximo de segmentos visibles en la dona.
    # Si hay más bodegas, las menos representativas se agrupan en "Otros".
    MAX_SEGMENTOS_DONA = 6

    @classmethod
    def _preparar_datos_grafico(
        cls,
        distribucion_bodegas: List[Dict],
        campo_nombre: str = "nombre",
        campo_cantidad: str = "cantidad",
    ) -> List[Dict]:
        """Prepara los datos para el gráfico de dona agrupando las bodegas menos
        representativas en un segmento «Otros» cuando el total de bodegas supera
        ``MAX_SEGMENTOS_DONA``.

        Lógica:
        1. Ordena las bodegas de mayor a menor cantidad.
        2. Si hay más de ``MAX_SEGMENTOS_DONA``, toma los primeros
           ``MAX_SEGMENTOS_DONA - 1`` y agrupa el resto como «Otros».
        3. Si no, devuelve la lista ordenada sin cambios.

        Args:
            distribucion_bodegas: Lista original con datos por bodega.
            campo_nombre: Clave del nombre de bodega en cada dict.
            campo_cantidad: Clave de la cantidad en cada dict.

        Returns:
            Lista consolidada lista para el gráfico.
        """
        # Ordenar de mayor a menor
        ordenadas = sorted(
            distribucion_bodegas,
            key=lambda b: float(b.get(campo_cantidad, 0)),
            reverse=True,
        )

        if len(ordenadas) <= cls.MAX_SEGMENTOS_DONA:
            return ordenadas

        top = ordenadas[: cls.MAX_SEGMENTOS_DONA - 1]
        resto = ordenadas[cls.MAX_SEGMENTOS_DONA - 1 :]

        cantidad_otros = sum(float(b.get(campo_cantidad, 0)) for b in resto)
        costo_otros = sum(float(b.get("costo", 0)) for b in resto)

        top.append(
            {
                campo_nombre: f"Otros ({len(resto)})",
                campo_cantidad: cantidad_otros,
                "costo": costo_otros,
            }
        )

        return top

    @classmethod
    def _insertar_grafico_dona(
        cls,
        workbook: xlsxwriter.Workbook,
        ws,
        row: int,
        distribucion_bodegas: List[Dict],
        total_cantidad: float,
    ) -> int:
        """Inserta un gráfico de dona con la distribución del inventario por bodega,
        directamente en la hoja principal.

        Mejoras de legibilidad:
        - Cuando hay muchas bodegas (> MAX_SEGMENTOS_DONA) se agrupan las
          menores en «Otros» para que la dona no se sature.
        - Si la cantidad de segmentos es alta se omiten las etiquetas de
          categoría sobre la dona y se deja solo el porcentaje; la leyenda
          lateral identifica cada color.
        - Debajo del gráfico se añade una tabla de detalle con nombre,
          cantidad y porcentaje de **todas** las bodegas originales, para
          que el dato completo siempre sea accesible.

        Args:
            workbook: Workbook de xlsxwriter.
            ws: Worksheet principal.
            row: Fila actual.
            distribucion_bodegas: Lista de dicts con {nombre, cantidad, costo}.
            total_cantidad: Total general de cantidad.

        Returns:
            La fila siguiente después del gráfico y la tabla de detalle.
        """
        # --- Título de sección ---
        chart_section_fmt = workbook.add_format(
            {
                "font_name": "Calibri",
                "bold": True,
                "font_size": 11,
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
            "  Distribución del Inventario por Bodega",
            chart_section_fmt,
        )
        row += 1

        # --- Consolidar datos para la dona ---
        datos_dona = cls._preparar_datos_grafico(
            distribucion_bodegas, campo_nombre="nombre", campo_cantidad="cantidad"
        )
        muchos_segmentos = len(distribucion_bodegas) > cls.MAX_SEGMENTOS_DONA

        # --- Hoja auxiliar oculta con los datos para el gráfico ---
        ws_data = workbook.add_worksheet("_ChartData")
        ws_data.hide()

        ws_data.write_string(0, 0, "Bodega")
        ws_data.write_string(0, 1, "Cantidad")

        num_segmentos = len(datos_dona)
        for i, bodega in enumerate(datos_dona):
            ws_data.write_string(i + 1, 0, bodega.get("nombre", f"Bodega {i + 1}"))
            ws_data.write_number(i + 1, 1, float(bodega.get("cantidad", 0)))

        # --- Crear gráfico de dona ---
        chart_donut = workbook.add_chart({"type": "doughnut"})
        chart_donut.set_title(
            {
                "name": "Distribución por Bodega",
                "name_font": {
                    "name": "Calibri",
                    "size": 12,
                    "bold": True,
                    "color": COLOR_AZUL_OSCURO,
                },
            }
        )
        chart_donut.set_style(10)
        chart_donut.set_size({"width": 560, "height": 380})

        # Colores por segmento
        points = []
        for i in range(num_segmentos):
            paleta = PALETA_CHART[i % len(PALETA_CHART)]
            points.append(
                {
                    "fill": {"color": paleta["fill"]},
                    "border": {"color": paleta["border"]},
                }
            )

        # Cuando hay muchos segmentos se omite el nombre de categoría
        # sobre la dona para evitar superposición; la leyenda basta.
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
                "name": "Inventario",
                "categories": ["_ChartData", 1, 0, num_segmentos, 0],
                "values": ["_ChartData", 1, 1, num_segmentos, 1],
                "points": points,
                "data_labels": data_labels,
            }
        )

        chart_donut.set_legend(
            {
                "position": "right",
                "font": {
                    "name": "Calibri",
                    "size": 9,
                    "color": COLOR_AZUL_OSCURO,
                },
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

        # Insertar el gráfico centrado
        ws.insert_chart(row, 1, chart_donut, {"x_offset": 10, "y_offset": 5})

        # Avanzar filas para dejar espacio al gráfico (~380px ÷ ~18px/fila)
        row += 22

        # -----------------------------------------------------------------
        # TABLA DE DETALLE — todas las bodegas originales (sin agrupar)
        # -----------------------------------------------------------------
        row = cls._escribir_tabla_distribucion(
            workbook,
            ws,
            row,
            distribucion_bodegas,
            total_cantidad,
            campo_nombre="nombre",
            campo_cantidad="cantidad",
        )

        return row

    @classmethod
    def _escribir_tabla_distribucion(
        cls,
        workbook: xlsxwriter.Workbook,
        ws,
        row: int,
        distribucion: List[Dict],
        total: float,
        campo_nombre: str = "nombre",
        campo_cantidad: str = "cantidad",
    ) -> int:
        """Escribe una tabla resumen con nombre, cantidad y % de cada bodega.

        Se muestra **siempre** con todas las bodegas originales (sin agrupar) para que
        el usuario tenga el dato exacto aunque el gráfico haya consolidado algunas en
        «Otros».
        """
        # Formatos de la tabla
        header_fmt = workbook.add_format(
            {
                "font_name": "Calibri",
                "bold": True,
                "font_size": 9,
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
                "font_size": 9,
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
                "font_size": 9,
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
                "font_size": 9,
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
            "font_size": 9,
            "align": ALINEACION_CELDA_INFORME,
            "valign": "vcenter",
            "bottom": 1,
            "bottom_color": COLOR_GRIS_MEDIO,
        }

        # Encabezados
        ws.write(row, 1, "", header_fmt)  # color
        ws.write(row, 2, "Bodega", header_fmt)
        ws.merge_range(row, 3, row, 4, "Cantidad", header_fmt)
        ws.merge_range(row, 5, row, LAST_COL, "Participación", header_fmt)
        row += 1

        # Ordenar de mayor a menor
        ordenadas = sorted(
            distribucion,
            key=lambda b: float(b.get(campo_cantidad, 0)),
            reverse=True,
        )

        for i, bodega in enumerate(ordenadas):
            cant = float(bodega.get(campo_cantidad, 0))
            pct = cant / total if total else 0

            # Indicador de color (cuadro coloreado)
            paleta = PALETA_CHART[i % len(PALETA_CHART)]
            cf = workbook.add_format(
                {
                    **color_fmt_base,
                    "bg_color": paleta["fill"],
                    "font_color": paleta["fill"],
                }
            )
            ws.write(row, 1, "██", cf)

            ws.write(row, 2, bodega.get(campo_nombre, ""), nombre_fmt)
            ws.merge_range(row, 3, row, 4, cant, cantidad_fmt)
            ws.merge_range(row, 5, row, LAST_COL, pct, pct_fmt)
            row += 1

        row += 1  # Espacio después de la tabla
        return row
