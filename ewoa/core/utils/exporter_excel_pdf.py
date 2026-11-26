import base64
import logging
import os
from datetime import date, datetime
from decimal import Decimal
from enum import Enum
from io import BytesIO
from typing import Any, Dict, FrozenSet, List, NamedTuple, Optional, Tuple, Type, Union

import xlsxwriter
from django.core.exceptions import FieldDoesNotExist
from django.db import models
from django.http import FileResponse, HttpResponse
from fpdf import FPDF
from fpdf.enums import TableCellFillMode
from fpdf.fonts import FontFace
from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER, TA_LEFT, TA_RIGHT
from reportlab.lib.pagesizes import A4
from reportlab.lib.pagesizes import landscape as pagesize_landscape
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import (
    Image,
    Paragraph,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)
from rest_framework import status
from rest_framework.response import Response

from ewoa.core.utils.informe_tabla_alineacion import MIME_TIPO_EXCEL
from ewoa.utils.formatters import formato_colombiano

# Logger para el módulo de exportación
logger = logging.getLogger(__name__)

# Título (badge cabecera): fondo gris claro como informes (Cartera por edades).
# Encabezado de columnas de tabla: gris claro (alineado a informes personalizados).
PDF_TITULO_FONDO = colors.HexColor("#e8ecf0")
PDF_TITULO_TEXTO = colors.HexColor("#404040")
PDF_TITULO_BORDE = colors.HexColor("#d1d5db")
PDF_TITULO_FONDO_CSS = "#e8ecf0"
PDF_TITULO_TEXTO_CSS = "#404040"
PDF_TITULO_BORDE_CSS = "#d1d5db"
PDF_MARGEN_LATERAL = 10 * mm
PDF_MARGEN_LATERAL_HORIZONTAL = 8 * mm
PDF_MARGEN_SUPERIOR = 4 * mm
PDF_MARGEN_INFERIOR = 8 * mm
PDF_LOGO_TAMANO = 44

# Estándar Excel listados genéricos (referencia Unno / Guía del formato)
EXCEL_MARCA_UNNO = "Unno"
EXCEL_COLOR_MARCA = "#E8731F"
EXCEL_COLOR_AZUL_OSCURO = "#0B2C44"
EXCEL_COLOR_META = "#5D6675"
EXCEL_COLOR_ZEBRA = "#F6F8FA"
EXCEL_COLOR_BORDE_FILA = "#E2E8F0"
EXCEL_COLOR_SI_NO_INACTIVO = "#5D6675"
EXCEL_FUENTE = "Arial"
EXCEL_COLUMNAS_CONGELAR = 0
EXCEL_TEXTO_FIN_INFORME = "Fin del informe · Exportado desde Unno ERP"
EXCEL_TEXTO_FIN_PLANTILLA = (
    "Plantilla de importación · Complete las filas; no modifique los títulos."
)
EXCEL_REGISTROS_VISIBLES_COL_VALOR = 2

PDF_TABLA_HEADER_FONDO = colors.HexColor(EXCEL_COLOR_AZUL_OSCURO)
PDF_TABLA_HEADER_TEXTO = colors.white
PDF_TABLA_LINEA_DIVISORIA = PDF_TITULO_BORDE
PDF_TABLA_ZEBRA = colors.HexColor("#f5f5f5")
PDF_TABLA_BORDE = colors.HexColor("#e5e5e5")
PDF_TABLA_TEXTO = colors.HexColor("#404040")


class _ArchivoPdfTemporal:
    """Wrapper de archivo que elimina el PDF del disco al cerrarse.

    FileResponse cierra el stream cuando termina de enviar la respuesta.
    """

    def __init__(self, path: str):
        self._path = path
        self._file = open(path, "rb")

    def read(self, *args, **kwargs):
        return self._file.read(*args, **kwargs)

    def close(self):
        try:
            self._file.close()
        finally:
            try:
                os.remove(self._path)
            except OSError:
                logger.debug("No se pudo eliminar el PDF temporal: %s", self._path)

    def __iter__(self):
        return iter(self._file)

    def __getattr__(self, name):
        return getattr(self._file, name)


# Nombres de meses en español
MESES_ESPANOL = [
    "Enero",
    "Febrero",
    "Marzo",
    "Abril",
    "Mayo",
    "Junio",
    "Julio",
    "Agosto",
    "Septiembre",
    "Octubre",
    "Noviembre",
    "Diciembre",
]


def convertir_mes_a_nombre(mes: Union[int, str, None]) -> str:
    """Convierte el número del mes (1-12) al nombre del mes en español.

    Si el valor no es válido, retorna el valor original como string.
    """
    if mes is None:
        return ""

    try:
        mes_int = int(mes)
        if 1 <= mes_int <= 12:
            return MESES_ESPANOL[mes_int - 1]
    except (ValueError, TypeError):
        pass

    return str(mes) if mes is not None else ""


def get_logo_por_defecto() -> str:
    """
    Lee el logo desde: ewoa/static/logo_base64.txt SIEMPRE debe existir el archivo con
    el logo.
    """
    # __file__ = ewoa/core/utils/exporter_excel_pdf.py
    # dirname(__file__) = ewoa/core/utils
    # dirname(dirname(__file__)) = ewoa/core
    # dirname(dirname(dirname(__file__))) = ewoa  <- necesitamos llegar aquí
    logo_file = os.path.join(
        os.path.dirname(os.path.dirname(os.path.dirname(__file__))),
        "static",
        "logo_base64.txt",
    )

    if not os.path.exists(logo_file):
        raise FileNotFoundError(f"El archivo de logo no existe: {logo_file}")

    with open(logo_file, "r") as f:
        content = f.read().strip()

    if not content:
        raise ValueError(f"El archivo de logo está vacío: {logo_file}")

    return content


def resolver_logo_base64_export(usuario: Optional[object] = None) -> str:
    """Logo para PDF/Excel del exportador genérico (listados imprimir/exportar).

    Usa el logo de Configuración empresa; si no hay, cae al logo Oceanic por defecto
    (mismo criterio que los informes WeasyPrint).
    """
    del usuario  # Mantener firma; el logo es por empresa, no por usuario.
    try:
        from ewoa.core.utils.s3_logo_empresa import get_logo_empresa_for_pdf

        empresa_logo = get_logo_empresa_for_pdf()
        if empresa_logo:
            return empresa_logo[0]
    except Exception as exc:
        logger.warning("No se pudo obtener logo de empresa para export: %s", exc)

    try:
        return get_logo_por_defecto()
    except Exception as exc:
        logger.warning("No se pudo cargar logo Oceanic por defecto: %s", exc)
        return ""


class ExportarFormato(Enum):
    EXCEL = 1
    PDF = 2


class ExportarAlineacion(Enum):
    IZQUIERDA = 1
    CENTRO = 2
    DERECHA = 3
    JUSTIFICADO = 4


class ExportarColumnaProp(NamedTuple):
    llave: str
    titulo: Optional[str] = None
    es_fecha: Optional[bool] = False
    es_numero_formateado: Optional[bool] = False
    cantidad_decimales: Optional[int] = 0
    alineacion: Optional[ExportarAlineacion] = ExportarAlineacion.IZQUIERDA
    totalizar: Optional[bool] = False
    ancho_porcentaje: Optional[int] = 0  # Solo para PDF
    # tipo: compatibilidad con modelos (ej. Producto); el exportador no lo usa
    tipo: Optional[Type[Any]] = None


def _es_valor_numerico_export(dato: Any) -> bool:
    """
    True si el valor es numérico exportable (no bool).
    """
    return isinstance(dato, (int, float, Decimal)) and not isinstance(dato, bool)


def _formatear_numero_export(dato: Any, columna: "ExportarColumnaProp") -> str:
    """
    Formato colombiano (1.234.567,89) para celdas Excel/PDF.
    """
    if columna.es_numero_formateado:
        decimales = (
            columna.cantidad_decimales if columna.cantidad_decimales is not None else 2
        )
    elif isinstance(dato, int) and not isinstance(dato, bool):
        # Enteros sin marca de formato (ids, códigos): sin decimales forzados.
        decimales = 0
    elif columna.cantidad_decimales and columna.cantidad_decimales > 0:
        decimales = columna.cantidad_decimales
    else:
        # float/Decimal (montos/costos): 2 decimales CO por defecto.
        # El NamedTuple usa cantidad_decimales=0 como default (= sin override).
        decimales = 2
    return formato_colombiano(dato, decimales=decimales)


def _resolver_valor_celda_export(
    record: Union[models.Model, dict],
    columna: "ExportarColumnaProp",
) -> Any:
    """
    Obtiene el valor de celda; invoca métodos display (get_*_display) del modelo.
    """
    if isinstance(record, dict):
        dato = record.get(columna.llave, None)
    elif "." in columna.llave:
        llaves = columna.llave.split(".")
        dato = record
        for llave in llaves:
            if dato is None:
                break
            dato = getattr(dato, llave, None)
    else:
        dato = getattr(record, columna.llave, None)

    if callable(dato) and not isinstance(dato, type):
        try:
            dato = dato()
        except TypeError:
            pass

    return dato


def _debe_aplicar_formato_colombiano(dato: Any, columna: "ExportarColumnaProp") -> bool:
    if not _es_valor_numerico_export(dato):
        return False
    if columna.es_numero_formateado:
        return True
    # Decimales / floats siempre en formato CO (montos).
    return isinstance(dato, (float, Decimal))


def _columna_es_moneda_export(columna: ExportarColumnaProp) -> bool:
    titulo = columna.titulo or columna.llave or ""
    return "$" in titulo or bool(columna.es_numero_formateado)


def _inferir_alineacion_columna_export(
    columna: ExportarColumnaProp,
) -> ExportarAlineacion:
    """
    Alineación por tipo de columna (estándar listados Unno).
    """
    llave = (columna.llave or "").lower()
    if llave in ("activo", "se_factura", "es_kit", "maneja_existencias"):
        return ExportarAlineacion.CENTRO
    if columna.es_fecha:
        return ExportarAlineacion.CENTRO
    if columna.es_numero_formateado or _columna_es_moneda_export(columna):
        return ExportarAlineacion.DERECHA
    if columna.alineacion:
        return columna.alineacion
    return ExportarAlineacion.IZQUIERDA


def _usuario_login_sin_prefijo_empresa(user) -> str:
    """
    Login para meta de export (sin prefijo id_empresa del username).
    """
    if not user or not getattr(user, "is_authenticated", False):
        return "Sistema"
    if hasattr(user, "username_sin_prefijo"):
        login = user.username_sin_prefijo
        if login:
            return login
    try:
        from ewoa.users.models import User

        return User._valor_sin_prefijo_empresa(user.username) or "Sistema"
    except Exception:
        return getattr(user, "username", None) or "Sistema"


def _extraer_contexto_export_request(request) -> Dict[str, str]:
    """
    Empresa, usuario y metadata para encabezados Excel/PDF genéricos.
    """
    usuario_nombre = "Sistema"
    empresa_nombre = "N/A"
    nit = "N/A"
    if request and getattr(request, "user", None):
        user = request.user
        if user.is_authenticated:
            usuario_nombre = _usuario_login_sin_prefijo_empresa(user)
            empresa = getattr(user, "empresa", None)
            if empresa:
                empresa_nombre = empresa.razon_social or empresa_nombre
                nit = empresa.nit or nit
    ahora = datetime.now()
    return {
        "usuario": usuario_nombre,
        "empresa": empresa_nombre,
        "nit": nit,
        "fecha": ahora.strftime("%Y-%m-%d"),
        "hora": ahora.strftime("%H:%M"),
        "fecha_hora_pdf": ahora.strftime("%d/%m/%Y %I:%M:%S %p"),
    }


def _linea_meta_exportacion(meta: Dict[str, str]) -> str:
    return (
        f"{meta['empresa']} · NIT {meta['nit']} · "
        f"Generado el {meta['fecha']} a las {meta['hora']} · "
        f"Usuario: {meta['usuario']}"
    )


def _exportar_alineacion_a_ta(alineacion: ExportarAlineacion):
    if alineacion == ExportarAlineacion.CENTRO:
        return TA_CENTER
    if alineacion == ExportarAlineacion.DERECHA:
        return TA_RIGHT
    return TA_LEFT


class ExcelGenerator:
    """
    Exportación Excel estándar Unno (listados genéricos).
    """

    def __init__(self, file_name: str = "export.xlsx"):
        self._file_name = file_name if file_name else "export.xlsx"
        self._response = self._inicializar_response()
        self._workbook: xlsxwriter = None
        self._worksheet = None
        self._current_row: int = 0
        self._row_inicial_datos: int = -1
        self._row_final_datos: int = -1
        self._row_encabezados: int = -1
        self._num_columnas: int = 0
        self._request = None
        self._formato_columnas: List[Any] = []
        self._formatos: Dict[str, Any] = {}
        self._totales_acumulados: List[Optional[Decimal]] = []
        self._plantilla_importacion = False
        self._columnas_bloqueadas_llaves: Optional[FrozenSet[str]] = None

    def generar(
        self,
        columnas: List[ExportarColumnaProp],
        data_source: Union[models.Model, models.QuerySet],
        header: Optional[str] = None,
        footer: Optional[str] = None,
        nombre_hoja: Optional[str] = "Exportación",
        mostrar_fecha_hora_generacion: Optional[bool] = True,
        request: Optional[object] = None,
        plantilla_importacion: bool = False,
        encabezado_unno: bool = False,
        columnas_bloqueadas_llaves: Optional[FrozenSet[str]] = None,
    ) -> HttpResponse:
        """
        Exporta los datos a un archivo Excel.
        """
        self._request = request
        self._plantilla_importacion = plantilla_importacion
        self._num_columnas = len(columnas)
        self._columnas_bloqueadas_llaves = columnas_bloqueadas_llaves
        self._crear_libro_trabajo(nombre_hoja)
        self._inicializar_formatos_unno()
        usa_encabezado_unno = bool(header) and (
            encabezado_unno or request is not None or plantilla_importacion
        )
        if usa_encabezado_unno:
            self._escribir_encabezado_unno(header)
        else:
            self._escribir_header(header, mostrar_fecha_hora_generacion)
        self._escribir_titulos_columnas(columnas)
        self._definir_formato_para_columnas(columnas)
        self._escribir_registros(columnas, data_source)
        self._generar_totales(columnas)
        if not plantilla_importacion:
            self._escribir_resumen_registros_visibles(columnas)
            self._escribir_fin_informe(columnas)
        self._escribir_footer(footer)
        self._aplicar_tabla_autofiltro_congelar(columnas)
        self._ocultar_cuadricula_hoja()
        self._configurar_impresion(columnas)
        self._establecer_anchos_columnas(columnas)
        if usa_encabezado_unno:
            if plantilla_importacion:
                self._agregar_hoja_guia_importacion()
            else:
                self._agregar_hoja_guia_formato()
        else:
            self._autoajustar_columnas()
        self._proteger_hoja_si_columnas_bloqueadas()
        self._cerrar_libro_trabajo()
        return self._response

    def _inicializar_response(self) -> HttpResponse:
        # Crear una respuesta HTTP con el archivo Excel
        response = HttpResponse(content_type=MIME_TIPO_EXCEL)
        response["Content-Disposition"] = f"attachment; filename={self._file_name}"
        return response

    def _crear_libro_trabajo(self, titulo_hoja: str):
        self._workbook = xlsxwriter.Workbook(self._response, {"in_memory": True})
        nombre = (titulo_hoja or "Exportación")[:31]
        self._worksheet = self._workbook.add_worksheet(nombre)
        if not self._plantilla_importacion:
            self._worksheet.hide_gridlines(2)

    def _ocultar_cuadricula_hoja(self):
        if self._worksheet is None or self._plantilla_importacion:
            return
        self._worksheet.hide_gridlines(2)

    def _inicializar_formatos_unno(self):
        wb = self._workbook

        def _fmt(**kwargs):
            kwargs.setdefault("font_name", EXCEL_FUENTE)
            kwargs.setdefault("font_size", 10)
            return wb.add_format(kwargs)

        self._formatos = {
            "marca": _fmt(
                bold=True, font_size=11, font_color=EXCEL_COLOR_MARCA, align="left"
            ),
            "titulo_informe": _fmt(
                bold=True,
                font_size=18,
                font_color=EXCEL_COLOR_AZUL_OSCURO,
                align="left",
            ),
            "meta": _fmt(font_size=9, font_color=EXCEL_COLOR_META, align="left"),
            "tabla_header": _fmt(
                bold=True,
                font_color="#FFFFFF",
                bg_color=EXCEL_COLOR_AZUL_OSCURO,
                align="center",
                valign="vcenter",
                bottom=1,
                bottom_color=EXCEL_COLOR_AZUL_OSCURO,
            ),
            "footer_nota": _fmt(bold=True, font_size=12),
            "resumen_label": _fmt(bold=True, font_color=EXCEL_COLOR_AZUL_OSCURO),
            "resumen_valor": _fmt(
                bold=True,
                font_color=EXCEL_COLOR_AZUL_OSCURO,
                align="right",
            ),
            "si": _fmt(align="center"),
            "no": _fmt(align="center", font_color=EXCEL_COLOR_SI_NO_INACTIVO),
            "fecha": _fmt(align="center", num_format="dd/mm/yyyy"),
        }

    def _escribir_encabezado_unno(self, header: str):
        last_col = max(self._num_columnas - 1, 0)
        meta = _extraer_contexto_export_request(self._request)
        self._worksheet.merge_range(
            self._current_row,
            0,
            self._current_row,
            last_col,
            EXCEL_MARCA_UNNO,
            self._formatos["marca"],
        )
        self._current_row += 1
        self._worksheet.merge_range(
            self._current_row,
            0,
            self._current_row,
            last_col,
            header,
            self._formatos["titulo_informe"],
        )
        self._current_row += 1
        self._worksheet.merge_range(
            self._current_row,
            0,
            self._current_row,
            last_col,
            _linea_meta_exportacion(meta),
            self._formatos["meta"],
        )
        self._current_row += 2

    def _formato_fila_datos(
        self,
        columna: ExportarColumnaProp,
        zebra: bool,
        *,
        moneda: bool = False,
        decimales: int = 2,
    ):
        props = {
            "font_name": EXCEL_FUENTE,
            "font_size": 10,
            "align": {
                ExportarAlineacion.IZQUIERDA: "left",
                ExportarAlineacion.CENTRO: "center",
                ExportarAlineacion.DERECHA: "right",
                ExportarAlineacion.JUSTIFICADO: "justify",
            }[_inferir_alineacion_columna_export(columna)],
            "bottom": 1,
            "bottom_color": EXCEL_COLOR_BORDE_FILA,
        }
        if zebra:
            props["bg_color"] = EXCEL_COLOR_ZEBRA
        if moneda:
            props["num_format"] = (
                f'"$"#,##0.{"0" * decimales}' if decimales else '"$"#,##0'
            )
        elif decimales > 0:
            props["num_format"] = f"#,##0.{'0' * decimales}"
        elif columna.es_numero_formateado:
            props["num_format"] = "#,##0"
        return self._workbook.add_format(props)

    def _decimales_columna(self, columna: ExportarColumnaProp) -> int:
        if columna.es_numero_formateado:
            return (
                columna.cantidad_decimales
                if columna.cantidad_decimales is not None
                else 2
            )
        if columna.cantidad_decimales and columna.cantidad_decimales > 0:
            return columna.cantidad_decimales
        return 2

    def _formato_celda(
        self,
        negrita: bool = False,
        formato_numero: bool = False,
        cantidad_decimales: int = 0,
        tamaño_fuente: int = 0,
        alineacion_horizontal: Optional[ExportarAlineacion] = None,
        color_fondo: Optional[str] = None,
        bloqueada: Optional[bool] = None,
    ) -> xlsxwriter.format:
        """Define el formato de una celda.

        :return: Formato de la celda para ser aplicado.
        """
        formato = {}

        if negrita:
            formato["bold"] = True

        if formato_numero:
            # Códigos Excel (independientes de locale): miles=',' decimal='.'.
            # En Excel con regional Colombia se muestra 1.234.567,89.
            if cantidad_decimales and cantidad_decimales > 0:
                formato["num_format"] = f"#,##0.{'0' * cantidad_decimales}"
            else:
                formato["num_format"] = "#,##0"

        if tamaño_fuente:
            formato["font_size"] = tamaño_fuente

        if alineacion_horizontal:
            if alineacion_horizontal == ExportarAlineacion.IZQUIERDA:
                formato["align"] = "left"
            elif alineacion_horizontal == ExportarAlineacion.CENTRO:
                formato["align"] = "center"
            elif alineacion_horizontal == ExportarAlineacion.DERECHA:
                formato["align"] = "right"
            elif alineacion_horizontal == ExportarAlineacion.JUSTIFICADO:
                formato["align"] = "justify"

        if color_fondo:
            formato["bg_color"] = color_fondo

        if bloqueada is not None:
            formato["locked"] = bloqueada

        if not formato:
            return None
        return self._workbook.add_format(formato)

    def _celda_bloqueada_por_llave(self, llave: str) -> Optional[bool]:
        if self._columnas_bloqueadas_llaves is None:
            return None
        if llave in self._columnas_bloqueadas_llaves:
            return True
        return False

    def _definir_formato_para_columnas(self, columnas: List[ExportarColumnaProp]):
        for columna in columnas:
            self._formato_columnas.append(
                self._formato_celda(
                    formato_numero=columna.es_numero_formateado,
                    cantidad_decimales=columna.cantidad_decimales,
                    alineacion_horizontal=_inferir_alineacion_columna_export(columna),
                    bloqueada=self._celda_bloqueada_por_llave(columna.llave),
                )
            )

    def _proteger_hoja_si_columnas_bloqueadas(self) -> None:
        if self._columnas_bloqueadas_llaves is None:
            return
        self._worksheet.protect(
            "",
            {
                "select_locked_cells": True,
                "select_unlocked_cells": True,
            },
        )

    def _escribir_header(
        self, header: Optional[str], mostrar_fecha_hora_generacion: Optional[bool]
    ):
        if header:
            self._worksheet.write(
                self._current_row,
                0,
                header,
                self._formato_celda(negrita=True, tamaño_fuente=14),
            )
            self._current_row += 1

            if mostrar_fecha_hora_generacion:
                fecha_hora_actual = datetime.now().strftime("%Y-%m-%d %H:%M")

                self._worksheet.write(
                    self._current_row,
                    0,
                    f"Fecha - hora de generación: {fecha_hora_actual}",
                    self._formato_celda(negrita=True, tamaño_fuente=11),
                )
                self._current_row += 1

    def _escribir_footer(self, footer: Optional[str]):
        if footer:
            self._current_row += 1

            self._worksheet.write(
                self._current_row,
                0,
                footer,
                self._formato_celda(negrita=True, tamaño_fuente=12),
            )

            self._current_row += 1

    def _escribir_titulos_columnas(self, columnas: List[ExportarColumnaProp]):
        if not columnas:
            raise ValueError("No se han definido columnas para exportar")

        self._row_encabezados = self._current_row
        for col_num, columna in enumerate(columnas):
            self._worksheet.write(
                self._current_row,
                col_num,
                columna.titulo if columna.titulo else columna.llave,
                self._formatos.get("tabla_header")
                or self._formato_celda(negrita=True, color_fondo="gray"),
            )
        self._worksheet.set_row(self._current_row, 22)
        self._current_row += 1

    def _escribir_registros(
        self,
        columnas: List[ExportarColumnaProp],
        data_source: Union[models.Model, models.QuerySet, list],
    ):
        self._row_inicial_datos = self._current_row
        self._totales_acumulados = [
            Decimal("0") if columna.totalizar else None for columna in columnas
        ]

        if isinstance(data_source, list) and all(
            isinstance(item, dict) for item in data_source
        ):
            registros = data_source
        elif isinstance(data_source, models.base.ModelBase):
            registros = data_source.objects.all()
        else:
            registros = data_source

        zebra = False
        for record in registros:
            for col_num, data_columna in enumerate(columnas):
                dato = _resolver_valor_celda_export(record, data_columna)
                decimales = self._decimales_columna(data_columna)
                moneda = _columna_es_moneda_export(data_columna)
                fmt = self._formato_fila_datos(
                    data_columna, zebra, moneda=moneda, decimales=decimales
                )

                if isinstance(dato, bool):
                    texto = "Sí" if dato else "No"
                    fmt_si_no = self._formatos["si"] if dato else self._formatos["no"]
                    self._worksheet.write(self._current_row, col_num, texto, fmt_si_no)
                elif data_columna.es_fecha and isinstance(dato, datetime):
                    valor = dato.replace(tzinfo=None)
                    self._worksheet.write_datetime(
                        self._current_row,
                        col_num,
                        valor,
                        self._formatos["fecha"],
                    )
                elif data_columna.es_fecha and isinstance(dato, date):
                    valor_dt = datetime(dato.year, dato.month, dato.day)
                    self._worksheet.write_datetime(
                        self._current_row,
                        col_num,
                        valor_dt,
                        self._formatos["fecha"],
                    )
                elif (
                    not isinstance(record, dict)
                    and hasattr(record, "_meta")
                    and record._meta.model_name == "periodo"
                    and data_columna.llave == "mes"
                    and isinstance(dato, (int, str))
                ):
                    dato = convertir_mes_a_nombre(dato)
                    self._worksheet.write(self._current_row, col_num, dato, fmt)
                elif _debe_aplicar_formato_colombiano(dato, data_columna):
                    if (
                        data_columna.totalizar
                        and self._totales_acumulados[col_num] is not None
                    ):
                        self._totales_acumulados[col_num] += Decimal(str(dato))
                    self._worksheet.write_number(
                        self._current_row, col_num, float(dato), fmt
                    )
                elif (
                    data_columna.totalizar
                    and self._totales_acumulados[col_num] is not None
                    and _es_valor_numerico_export(dato)
                ):
                    self._totales_acumulados[col_num] += Decimal(str(dato))
                    self._worksheet.write_number(
                        self._current_row, col_num, float(dato), fmt
                    )
                elif _es_valor_numerico_export(dato):
                    self._worksheet.write_number(
                        self._current_row, col_num, float(dato), fmt
                    )
                elif dato is None:
                    self._worksheet.write_blank(self._current_row, col_num, None, fmt)
                else:
                    if dato.__class__ == str:
                        dato = dato.replace("\ufffd", "")
                        if dato in ("Sí", "No"):
                            fmt_sn = (
                                self._formatos["si"]
                                if dato == "Sí"
                                else self._formatos["no"]
                            )
                            self._worksheet.write(
                                self._current_row, col_num, dato, fmt_sn
                            )
                            continue
                    self._worksheet.write(self._current_row, col_num, dato, fmt)

            zebra = not zebra
            self._current_row += 1

        self._row_final_datos = self._current_row - 1

    def _generar_totales(self, columnas: List[ExportarColumnaProp]):
        generar_totales = any(columna.totalizar for columna in columnas)

        if not generar_totales:
            return

        self._current_row += 1

        for col_num, columna in enumerate(columnas):
            if not columna.totalizar:
                continue
            total = (
                self._totales_acumulados[col_num]
                if col_num < len(self._totales_acumulados)
                else None
            )
            if total is None:
                continue
            fmt_total = self._workbook.add_format(
                {
                    "font_name": EXCEL_FUENTE,
                    "bold": True,
                    "font_size": 10,
                    "align": "right",
                    "num_format": (
                        f'"$"#,##0.{"0" * self._decimales_columna(columna)}'
                        if _columna_es_moneda_export(columna)
                        else "#,##0"
                    ),
                }
            )
            if columna.es_numero_formateado or isinstance(total, (float, Decimal)):
                self._worksheet.write_number(
                    self._current_row, col_num, float(total), fmt_total
                )
            else:
                self._worksheet.write(self._current_row, col_num, total, fmt_total)

        self._current_row += 1

    def _escribir_resumen_registros_visibles(self, columnas: List[ExportarColumnaProp]):
        if (
            self._row_inicial_datos < 0
            or self._row_final_datos < self._row_inicial_datos
        ):
            return
        if not self._formatos:
            return
        last_col = max(len(columnas) - 1, 0)
        fila_excel_ini = self._row_inicial_datos + 1
        fila_excel_fin = self._row_final_datos + 1
        formula = f"=SUBTOTAL(103,A{fila_excel_ini}:A{fila_excel_fin})"
        self._current_row += 1
        self._worksheet.write(
            self._current_row,
            0,
            "Registros visibles (cambia al filtrar)",
            self._formatos["resumen_label"],
        )
        valor_col = min(EXCEL_REGISTROS_VISIBLES_COL_VALOR, last_col)
        self._worksheet.write_formula(
            self._current_row,
            valor_col,
            formula,
            self._formatos["resumen_valor"],
        )
        self._current_row += 1

    def _escribir_fin_informe(self, columnas: List[ExportarColumnaProp]):
        if not self._formatos or self._row_encabezados < 0:
            return
        last_col = max(len(columnas) - 1, 0)
        self._current_row += 1
        texto_fin = (
            EXCEL_TEXTO_FIN_PLANTILLA
            if self._plantilla_importacion
            else EXCEL_TEXTO_FIN_INFORME
        )
        fmt = self._workbook.add_format(
            {
                "font_name": EXCEL_FUENTE,
                "font_size": 9,
                "font_color": EXCEL_COLOR_META,
                "italic": True,
            }
        )
        self._worksheet.merge_range(
            self._current_row,
            0,
            self._current_row,
            last_col,
            texto_fin,
            fmt,
        )
        self._current_row += 1

    def _aplicar_tabla_autofiltro_congelar(self, columnas: List[ExportarColumnaProp]):
        if self._plantilla_importacion:
            return
        if self._row_encabezados < 0 or not columnas:
            return
        last_col = len(columnas) - 1
        last_row = max(self._row_final_datos, self._row_encabezados)
        self._worksheet.autofilter(self._row_encabezados, 0, last_row, last_col)
        cols_freeze = (
            EXCEL_COLUMNAS_CONGELAR if len(columnas) >= EXCEL_COLUMNAS_CONGELAR else 0
        )
        self._worksheet.freeze_panes(self._row_inicial_datos, cols_freeze)

    def _configurar_impresion(self, columnas: List[ExportarColumnaProp]):
        if self._row_encabezados < 0:
            return
        self._worksheet.set_landscape()
        self._worksheet.fit_to_pages(1, 0)
        self._worksheet.repeat_rows(self._row_encabezados, self._row_encabezados)
        self._worksheet.set_footer("&CPágina &P de &N")

    def _establecer_anchos_columnas(self, columnas: List[ExportarColumnaProp]):
        for idx, columna in enumerate(columnas):
            if columna.ancho_porcentaje and columna.ancho_porcentaje > 0:
                ancho = max(8, min(50, columna.ancho_porcentaje / 3))
            else:
                llave = (columna.llave or "").lower()
                titulo = (columna.titulo or "").lower()
                if llave in ("codigo", "id") or titulo.startswith("código"):
                    ancho = 12
                elif "descripcion" in llave or "descripción" in titulo:
                    ancho = 32
                elif columna.es_fecha:
                    ancho = 14
                elif _columna_es_moneda_export(columna):
                    ancho = 16
                else:
                    ancho = 14
            self._worksheet.set_column(idx, idx, ancho)

    def _agregar_hoja_guia_formato(self):
        ws = self._workbook.add_worksheet("Guía del formato")
        fmt_titulo = self._workbook.add_format(
            {
                "bold": True,
                "font_name": EXCEL_FUENTE,
                "font_size": 12,
                "font_color": EXCEL_COLOR_AZUL_OSCURO,
            }
        )
        fmt_body = self._workbook.add_format(
            {"font_name": EXCEL_FUENTE, "font_size": 10, "text_wrap": True}
        )
        filas = [
            (1, "Estándar de exportación a Excel · Unno", fmt_titulo),
            (
                3,
                "Encabezado: marca, informe, empresa, NIT, fecha y usuario.",
                fmt_body,
            ),
            (
                4,
                "Fila de títulos: fondo azul oscuro; congelada al desplazar.",
                fmt_body,
            ),
            (5, "Filtros activos en la tabla de datos.", fmt_body),
            (
                6,
                "Números y fechas como tipo nativo (sumar, ordenar, filtrar).",
                fmt_body,
            ),
        ]
        for row, texto, fmt in filas:
            ws.merge_range(row, 0, row, 3, texto, fmt)
        ws.set_column(0, 3, 40)

    def _agregar_hoja_guia_importacion(self):
        ws = self._workbook.add_worksheet("Instrucciones")
        fmt_titulo = self._workbook.add_format(
            {
                "bold": True,
                "font_name": EXCEL_FUENTE,
                "font_size": 12,
                "font_color": EXCEL_COLOR_AZUL_OSCURO,
            }
        )
        fmt_body = self._workbook.add_format(
            {"font_name": EXCEL_FUENTE, "font_size": 10, "text_wrap": True}
        )
        filas = [
            (1, "Plantilla de importación · Unno", fmt_titulo),
            (
                3,
                "No elimine ni renombre la fila de títulos (fondo azul oscuro).",
                fmt_body,
            ),
            (
                4,
                "Columnas con « * » en el título son obligatorias.",
                fmt_body,
            ),
            (
                5,
                "Complete filas debajo de los títulos; las filas de ejemplo "
                "puede borrarlas o sustituirlas.",
                fmt_body,
            ),
            (
                6,
                "Importe el archivo desde el ERP: menú Importar → subir .xlsx.",
                fmt_body,
            ),
        ]
        for row, texto, fmt in filas:
            ws.merge_range(row, 0, row, 3, texto, fmt)
        ws.set_column(0, 3, 48)

    def _cerrar_libro_trabajo(self):
        self._workbook.close()


class PDFOrientacion(Enum):
    HORIZONTAL = "landscape"
    VERTICAL = "portrait"


def _resolver_orientacion_pdf(
    request,
    *,
    default: PDFOrientacion = PDFOrientacion.VERTICAL,
) -> PDFOrientacion:
    """Resuelve orientación del PDF de listados exportables.

    Por defecto: vertical (retrato), igual que ``ReportLabGenerator.generar``.
    Query param ``orientacion``: landscape|horizontal|portrait|vertical
    (también acepta abreviaturas h/v).
    """
    if request is not None:
        raw = request.query_params.get("orientacion")
        if raw:
            val = str(raw).strip().lower()
            if val in ("landscape", "horizontal", "h"):
                return PDFOrientacion.HORIZONTAL
            if val in ("portrait", "vertical", "v"):
                return PDFOrientacion.VERTICAL
    return default


class PDFAlineacion(Enum):
    IZQUIERDA = "L"
    CENTRO = "C"
    DERECHA = "R"
    JUSTIFICADO = "J"


class PDFFuenteEstilo(Enum):
    REGULAR = ""
    NEGRITA = "B"
    CURSIVA = "I"
    NEGRITA_CURSIVA = "BI"


class PDFGeneratorTable(FPDF):
    """Clase para exportar datos a un archivo PDF.

    Permite exportar datos de un modelo o queryset.
    """

    def __init__(self, file_name: str = "export.pdf"):
        super().__init__(orientation=PDFOrientacion.VERTICAL.value, format="letter")
        self._file_name = file_name if file_name else "export.pdf"
        self._formato_columnas: List[Dict[ExportarColumnaProp]] = []
        self._header = None
        self._mostrar_fecha_hora_generacion = False
        self._request = None
        self._datos_reporte = None
        self.set_auto_page_break(
            auto=True, margin=15
        )  # Auto salto de página. Deja margen de 15 mm

    def generar(
        self,
        columnas: List[ExportarColumnaProp],
        data_source: Union[models.Model, models.QuerySet],
        header: Optional[str] = None,
        footer: Optional[str] = None,
        mostrar_fecha_hora_generacion: Optional[bool] = True,
        request: Optional[object] = None,
        datos_reporte: Optional[Dict] = None,
    ) -> str:
        """Exporta los datos a un archivo PDF.

        :param columnas: Listado de columnas a exportar.
        :param data_source: Modelo o queryset con los datos a exportar.
        :param header: Texto a mostrar en la parte superior del archivo.
        :param footer: Texto a mostrar en la parte inferior del archivo.
        :param mostrar_fecha_hora_generacion: Indica si se debe mostrar la fecha y hora
            de generación del archivo.
        :param request: Objeto request de Django para obtener usuario autenticado
            automáticamente.
        :param datos_reporte: Diccionario con datos adicionales del reporte (usuario,
            periodo).
        :return: Nombre del archivo generado
        """
        if header:
            self._header = header
            self._mostrar_fecha_hora_generacion = mostrar_fecha_hora_generacion
            self.set_title(header)

        # Guardar datos para usar en header()
        self._request = request
        self._datos_reporte = datos_reporte

        self._add_page()
        self._escribir_registros(columnas, data_source)
        self._escribir_footer(footer)

        # Guardar PDF
        self.output(self._file_name)
        return self._file_name

    def header(self):
        self._escribir_header(self._header, self._mostrar_fecha_hora_generacion)

    def footer(self):
        # Position cursor at 1.5 cm from bottom:
        self.set_y(-10)
        # Setting font: helvetica italic 8
        self.set_font("helvetica", style="I", size=8)
        # Printing page number:
        self.cell(0, 10, f"Página {self.page_no()}/{self.pages}", align="C")

    def _add_page(self):
        self.add_page()
        self.set_font("Arial", size=12)

    def _extraer_datos_empresa(self) -> Dict:
        """Extrae los datos de la empresa desde el usuario autenticado en request.user.

        :return: Diccionario con los datos de la empresa
        """
        if (
            not self._request
            or not hasattr(self._request, "user")
            or not self._request.user.is_authenticated
        ):
            return {}

        usuario = self._request.user

        if not hasattr(usuario, "empresa") or not usuario.empresa:
            return {}

        empresa = usuario.empresa

        from ewoa.utils.empresa_identificacion import etiqueta_identificacion_empresa

        nit_etiqueta = etiqueta_identificacion_empresa(
            getattr(empresa, "tipo_persona", None)
        )
        datos_empresa = {
            "nombre": empresa.razon_social or "N/A",
            "nit": empresa.nit or "N/A",
            "nit_etiqueta": nit_etiqueta,
            "email": empresa.email or "N/A",
        }

        datos_empresa["logo_base64"] = resolver_logo_base64_export(usuario)
        return datos_empresa

    def _escribir_header(
        self, header: Optional[str], mostrar_fecha_hora_generacion: Optional[bool]
    ):
        # Si hay request y usuario autenticado, usar el header complejo
        if (
            self._request
            and hasattr(self._request, "user")
            and self._request.user.is_authenticated
        ):
            self._escribir_header_complejo(header, mostrar_fecha_hora_generacion)
        else:
            # Header simple (funcionalidad original)
            if header:
                self.set_font("Arial", style=PDFFuenteEstilo.NEGRITA.value, size=16)
                self.cell(0, 10, header, align=PDFAlineacion.CENTRO.value)
                self.ln(5)

                if mostrar_fecha_hora_generacion:
                    fecha_hora_actual = datetime.now().strftime("%Y-%m-%d %H:%M")
                    self.set_font("Arial", style=PDFFuenteEstilo.NEGRITA.value, size=12)
                    self.cell(
                        0,
                        10,
                        f"Fecha - hora de generación: {fecha_hora_actual}",
                        align=PDFAlineacion.CENTRO.value,
                    )
                    self.ln(10)

    def _escribir_header_complejo(
        self, header: Optional[str], mostrar_fecha_hora_generacion: Optional[bool]
    ):
        """
        Crea un encabezado complejo con información de empresa y datos del reporte.
        """
        # Extraer datos de la empresa desde el usuario
        datos_empresa = self._extraer_datos_empresa()
        datos_reporte = self._datos_reporte or {}

        # Información de empresa (lado izquierdo)
        self.set_font("Arial", style=PDFFuenteEstilo.NEGRITA.value, size=14)
        self.cell(
            0,
            8,
            datos_empresa.get("nombre", "Nombre de la Empresa"),
            align=PDFAlineacion.IZQUIERDA.value,
        )
        self.ln(4)

        self.set_font("Arial", size=10)
        nit = datos_empresa.get("nit", "N/A")
        email = datos_empresa.get("email", "N/A")
        nit_lbl = datos_empresa.get("nit_etiqueta", "NIT")
        self.cell(
            0,
            5,
            f"{nit_lbl}: {nit} | Email: {email}",
            align=PDFAlineacion.IZQUIERDA.value,
        )
        self.ln(8)

        # Logo (lado derecho) - si existe
        if datos_empresa.get("logo_base64"):
            try:
                # Crear archivo temporal para el logo
                import base64
                import tempfile

                # Decodificar base64 y crear archivo temporal
                logo_data = base64.b64decode(datos_empresa["logo_base64"])
                with tempfile.NamedTemporaryFile(
                    delete=False, suffix=".png"
                ) as temp_file:
                    temp_file.write(logo_data)
                    temp_file_path = temp_file.name

                # Posicionar logo en la esquina superior derecha
                logo_x = self.w - 60  # 60mm desde el borde derecho
                logo_y = 20  # 20mm desde arriba
                self.image(temp_file_path, x=logo_x, y=logo_y, w=50, h=50)

                # Limpiar archivo temporal
                import os

                os.unlink(temp_file_path)
            except Exception:
                # Si no se puede cargar la imagen, continuar sin logo
                pass

        # Título del reporte (centrado)
        if header:
            self.set_font("Arial", style=PDFFuenteEstilo.NEGRITA.value, size=16)
            self.cell(0, 10, header, align=PDFAlineacion.CENTRO.value)
            self.ln(8)

        # Línea divisoria
        self.set_draw_color(0, 0, 0)  # Color negro
        self.set_line_width(0.5)
        self.line(10, self.get_y(), self.w - 10, self.get_y())
        self.ln(5)

        # Información del reporte en tabla
        fecha_hora_actual = datetime.now().strftime("%Y-%m-%d %H:%M")

        # Crear datos para la tabla
        datos_tabla = [
            ["Fecha:", fecha_hora_actual.split(" ")[0]],
            ["Hora:", fecha_hora_actual.split(" ")[1]],
            [
                "Usuario:",
                datos_reporte.get(
                    "usuario",
                    (
                        self._request.user.get_full_name()
                        or self._request.user.username
                        if self._request and self._request.user.is_authenticated
                        else "Sistema"
                    ),
                ),
            ],
            ["Período:", datos_reporte.get("periodo", "N/A")],
        ]

        # Crear tabla
        ancho_tabla = self.w - 20  # Ancho de la página menos márgenes
        ancho_col1 = ancho_tabla * 0.3  # 30% para etiquetas
        ancho_col2 = ancho_tabla * 0.7  # 70% para valores

        self.set_font("Arial", size=9)

        for fila in datos_tabla:
            # Etiqueta (izquierda)
            self.set_font("Arial", style=PDFFuenteEstilo.NEGRITA.value, size=9)
            self.cell(
                ancho_col1, 6, fila[0], border=0, align=PDFAlineacion.IZQUIERDA.value
            )

            # Valor (izquierda)
            self.set_font("Arial", size=9)
            self.cell(
                ancho_col2, 6, fila[1], border=0, align=PDFAlineacion.IZQUIERDA.value
            )
            self.ln(6)

        # Línea divisoria final
        self.ln(3)
        self.set_draw_color(0, 0, 0)
        self.set_line_width(0.5)
        self.line(10, self.get_y(), self.w - 10, self.get_y())
        self.ln(8)

    def _escribir_footer(self, footer: Optional[str]):
        if footer:
            self.set_font("Arial", style=PDFFuenteEstilo.NEGRITA.value, size=12)
            self.cell(0, 10, footer, ln=True, align=PDFAlineacion.CENTRO.value)
            self.ln(10)

    def _escribir_registros(
        self,
        columnas: List[ExportarColumnaProp],
        data_source: Union[models.Model, models.QuerySet],
    ):
        if isinstance(data_source, list) and all(
            isinstance(item, dict) for item in data_source
        ):
            registros = data_source
        elif isinstance(data_source, models.base.ModelBase):
            registros = data_source.objects.all()
        else:
            registros = data_source

        ancho_tabla = (
            self.w - self.l_margin - self.r_margin
        )  # Ancho de la página menos los márgenes

        hay_ancho_de_col_definido = any(
            [True for columna in columnas if columna.ancho_porcentaje]
        )

        if hay_ancho_de_col_definido:
            if not all([columna.ancho_porcentaje > 0 for columna in columnas]):
                raise ValueError(
                    "El ancho de todas las columnas debe ser > 0 "
                    "si se define en alguna"
                )

        alineacion_cols = []
        anchos_de_columnas = [] if hay_ancho_de_col_definido else None

        for columna in columnas:
            alineacion_cols.append("LEFT")

            if hay_ancho_de_col_definido:
                ancho_col = ancho_tabla * columna.ancho_porcentaje / 100
                anchos_de_columnas.append(ancho_col)

        self.set_font("Arial", size=10)

        self.set_draw_color(96, 96, 96)  # Color de línea: Gris oscuro
        self.set_line_width(0.3)
        headings_style = FontFace(
            emphasis="BOLD", color=0, fill_color=(189, 189, 189)
        )  # Negrita, texto negro, fondo gris (impresión térmica)
        with self.table(
            borders_layout="NO_HORIZONTAL_LINES",
            cell_fill_mode=TableCellFillMode.NONE,
            col_widths=tuple(anchos_de_columnas),
            headings_style=headings_style,
            line_height=6,
            text_align=tuple(alineacion_cols),
            width=ancho_tabla,
        ) as table:
            # Titulos de tabla
            row = table.row()
            for data_columna in columnas:
                row.cell(
                    data_columna.titulo if data_columna.titulo else data_columna.llave,
                    align=PDFAlineacion.IZQUIERDA.value,
                )
            # Datos de la tabla
            for record in registros:
                row = table.row()
                for data_columna in columnas:
                    dato = _resolver_valor_celda_export(record, data_columna)

                    # Formatear datos
                    if data_columna.es_fecha:
                        if isinstance(dato, datetime):
                            dato = dato.replace(tzinfo=None).strftime("%Y-%m-%d")
                        elif isinstance(dato, date):
                            dato = dato.strftime("%Y-%m-%d")
                    elif (
                        not isinstance(record, dict)
                        and hasattr(record, "_meta")
                        and record._meta.model_name == "periodo"
                        and data_columna.llave == "mes"
                        and isinstance(dato, (int, str))
                    ):
                        # Convertir mes a nombre para el modelo Periodo
                        dato = convertir_mes_a_nombre(dato)
                    elif dato.__class__ == str:
                        dato = dato.replace("�", "")
                    elif dato.__class__ == bool:
                        dato = "Sí" if dato else "No"
                    elif _debe_aplicar_formato_colombiano(dato, data_columna):
                        dato = _formatear_numero_export(dato, data_columna)
                    elif dato.__class__ == int:
                        dato = str(dato)
                    elif dato is None:
                        dato = ""
                    else:
                        dato = str(dato)
                    row.cell(dato)


class ExportarModelosCodigoDescripcion:
    """
    Exporta modelos con campos código y descripción a Excel o PDF.
    """

    @classmethod
    def exportar(
        cls,
        formato: ExportarFormato,
        modelo: models.Model,
        **filter_kwargs: Dict[str, str],
    ):
        columnas = [
            ExportarColumnaProp(llave="codigo", titulo="Código", ancho_porcentaje=30),
            ExportarColumnaProp(
                llave="descripcion", titulo="Descripción", ancho_porcentaje=70
            ),
        ]

        return exportar_generico(
            formato=formato, modelo=modelo, columnas=columnas, **filter_kwargs
        )


def _obtener_nombre_modelo_para_header(modelo: models.Model) -> str:
    """Obtiene el nombre del modelo para usar en el header del PDF/Excel.

    Maneja casos donde la traducción devuelve '(anonymous)'.
    """
    nombre_modelo = modelo._meta.verbose_name_plural
    if hasattr(nombre_modelo, "_proxy____args__"):
        # Si es un objeto de traducción, usar el texto original
        nombre_modelo = str(nombre_modelo)
    if nombre_modelo == "(anonymous)" or not nombre_modelo:
        # Fallback al nombre de la clase del modelo
        nombre_modelo = modelo.__name__
    return nombre_modelo.capitalize()


def exportar_generico(
    request,
    formato: ExportarFormato,
    modelo: models.Model,
    columnas: List[ExportarColumnaProp],
    order_by: str = "descripcion",
    queryset=None,
    **filter_kwargs: Dict[str, str],
):
    """Exporta datos genéricos de un modelo a Excel o PDF.

    Args:
        request: Request de Django
        formato: Formato de exportación (ExportarFormato.EXCEL o ExportarFormato.PDF)
        modelo: Modelo a exportar
        columnas: Lista de columnas a exportar
        order_by: Campo por el cual ordenar (por defecto "descripcion")
        **filter_kwargs: Filtros adicionales para aplicar al queryset
    """
    # Validar que el campo de ordenamiento existe
    if queryset is None:
        try:
            campo_base = order_by.split("__")[0]  # Para campos relacionados
            modelo._meta.get_field(campo_base)
        except (FieldDoesNotExist, AttributeError):
            # Si el campo no existe, usar el ordering del Meta o "id" como fallback
            if hasattr(modelo._meta, "ordering") and modelo._meta.ordering:
                order_by_meta = modelo._meta.ordering[0]
                if isinstance(order_by_meta, str):
                    order_by = order_by_meta.lstrip("-")
                else:
                    order_by = "id"
            else:
                order_by = "id"

        queryset = modelo.objects.filter(**filter_kwargs)
        if hasattr(modelo, "optimizar_queryset_exportar"):
            queryset = modelo.optimizar_queryset_exportar(queryset)
        data_source = queryset.order_by(order_by)
    else:
        data_source = queryset
        if hasattr(modelo, "optimizar_queryset_exportar"):
            data_source = modelo.optimizar_queryset_exportar(data_source)
    nombre_header = _obtener_nombre_modelo_para_header(modelo)
    nombre_archivo = str(modelo._meta.verbose_name).replace("/", "_").replace(" ", "_")

    if formato == ExportarFormato.EXCEL:
        excel = ExcelGenerator(file_name=f"reporte_{nombre_archivo}.xlsx")
        return excel.generar(
            header=nombre_header,
            columnas=columnas,
            data_source=data_source,
            mostrar_fecha_hora_generacion=True,
            request=request,
            nombre_hoja=nombre_header[:31],
        )
    if formato == ExportarFormato.PDF:
        orientacion = _resolver_orientacion_pdf(request)
        pdf = ReportLabGenerator(file_name=f"reporte_{nombre_archivo}.pdf")
        pdf_file = pdf.generar(
            columnas=columnas,
            data_source=data_source,
            header=nombre_header,
            mostrar_fecha_hora_generacion=True,
            request=request,
            orientacion=orientacion,
        )

        # _ArchivoPdfTemporal elimina el PDF temporal al cerrar el stream.
        response = FileResponse(
            _ArchivoPdfTemporal(pdf_file), content_type="application/pdf"
        )
        response["Content-Disposition"] = 'inline; filename="reporte_productos.pdf"'
        return response
    return Response(
        {"message": "Tipo de exportación no válido."},
        status=status.HTTP_400_BAD_REQUEST,
    )


def _filtrar_columnas_seleccionadas(
    todas_las_columnas: List[ExportarColumnaProp],
    columnas_seleccionadas: Optional[List[str]],
) -> List[ExportarColumnaProp]:
    """Filtra las columnas según la selección del usuario.

    Si no se especifican columnas, devuelve todas.
    """
    if not columnas_seleccionadas:
        return todas_las_columnas

    # Filtrar solo las columnas seleccionadas
    columnas_filtradas = [
        col for col in todas_las_columnas if col.llave in columnas_seleccionadas
    ]

    return columnas_filtradas if columnas_filtradas else todas_las_columnas


# Query params que no son filtros de modelo (DRF, exportación, tirilla POS, etc.)
PARAMETROS_EXCLUIDOS_EXPORT_QUERY = frozenset(
    {
        "tipo_export",
        "formato",
        "columnas",
        "page",
        "page_size",
        "ordering",
        "search",
        "search_date",
        "fecha_inicial",
        "fecha_final",
        "usuario",
        "tabla",
        "codigo",
        "accion",
        "tipo_acceso",
        "object_id",
        "imprimir",
        "format",
        "renderer",
        "orientacion",
    }
)


def _resolver_filtros_y_order_export(
    request,
    modelo: Type[models.Model],
    order_by: str,
) -> Tuple[Dict[str, str], str]:
    """
    Misma resolución de ``order_by``, filtros desde query y diccionario ``filtros`` que
    usa ``exportar_desde_request`` / ``exportar_generico``.
    """
    try:
        campo_base = order_by.split("__")[
            0
        ]  # Para campos relacionados como "tipo_documento__codigo"
        modelo._meta.get_field(campo_base)
    except (FieldDoesNotExist, AttributeError):
        if hasattr(modelo._meta, "ordering") and modelo._meta.ordering:
            order_by_meta = modelo._meta.ordering[0]
            if isinstance(order_by_meta, str):
                order_by = order_by_meta.lstrip("-")
            else:
                order_by = "id"
        else:
            order_by = "id"

    parametros_excluidos = PARAMETROS_EXCLUIDOS_EXPORT_QUERY

    filtros: Dict[str, str] = {}
    for key, value in dict(request.query_params).items():
        if key not in parametros_excluidos:
            campo_base = key.split("__")[0]
            try:
                modelo._meta.get_field(campo_base)
            except (FieldDoesNotExist, AttributeError):
                continue
            raw = value[0] if isinstance(value, list) else value
            if raw is None:
                continue
            if isinstance(raw, str):
                raw = raw.strip()
                if not raw:
                    continue
            filtros[key] = raw

    return filtros, order_by


def queryset_exportar_desde_request(
    request,
    modelo: Type[models.Model],
    order_by: str = "descripcion",
):
    """Queryset del modelo con los mismos filtros de query que
    ``exportar_desde_request``.

    Útil para PDF/HTML propios sin pasar por ReportLab del exportador genérico.
    """
    filtros, order_by_resuelto = _resolver_filtros_y_order_export(
        request, modelo, order_by
    )
    return modelo.objects.filter(**filtros).order_by(order_by_resuelto)


def exportar_desde_request(
    request,
    modelo: Type[models.Model],
    order_by: str = "descripcion",
    tipo_export: str = "pdf",
):
    """Exporta datos de un modelo a Excel o PDF desde una request.

    Args:
        request: Request de Django
        modelo: Modelo a exportar
        order_by: Campo por el cual ordenar (por defecto "descripcion")
        tipo_export: Tipo de exportación ("pdf" o "excel")

    Si el campo de ordenamiento por defecto no existe, intenta usar:
    1. El primer campo del ordering del Meta del modelo
    2. "id" como fallback
    """
    tipo = tipo_export

    filtros, order_by = _resolver_filtros_y_order_export(request, modelo, order_by)

    # Obtener columnas seleccionadas del query parameter
    columnas_param = request.query_params.get("columnas", None)
    columnas_seleccionadas = None
    if columnas_param:
        columnas_seleccionadas = [col.strip() for col in columnas_param.split(",")]

    if (
        tipo == "pdf"
        and not columnas_seleccionadas
        and hasattr(modelo, "obtener_columnas_imprimir")
    ):
        columnas_a_exportar = modelo.obtener_columnas_imprimir()
    else:
        todas_las_columnas = modelo.obtener_columnas_exportar()
        columnas_a_exportar = _filtrar_columnas_seleccionadas(
            todas_las_columnas, columnas_seleccionadas
        )

    if tipo == "pdf":
        formato = ExportarFormato.PDF
    elif tipo == "excel":
        formato = ExportarFormato.EXCEL
    else:
        return Response(
            {"message": "Tipo de exportación no válido."},
            status=status.HTTP_400_BAD_REQUEST,
        )

    return exportar_generico(
        request=request,
        formato=formato,
        modelo=modelo,
        columnas=columnas_a_exportar,
        order_by=order_by,
        **filtros,
    )


def exportar_queryset_desde_request(
    request,
    queryset,
    modelo: Type[models.Model],
    tipo_export: str = "pdf",
):
    """Exporta un queryset ya filtrado y ordenado (p.

    ej. desde un ViewSet con búsqueda).
    """
    tipo = tipo_export

    columnas_param = request.query_params.get("columnas", None)
    columnas_seleccionadas = None
    if columnas_param:
        columnas_seleccionadas = [col.strip() for col in columnas_param.split(",")]

    todas_las_columnas = modelo.obtener_columnas_exportar()
    columnas_a_exportar = _filtrar_columnas_seleccionadas(
        todas_las_columnas, columnas_seleccionadas
    )

    if tipo == "pdf":
        formato = ExportarFormato.PDF
    elif tipo == "excel":
        formato = ExportarFormato.EXCEL
    else:
        return Response(
            {"message": "Tipo de exportación no válido."},
            status=status.HTTP_400_BAD_REQUEST,
        )

    return exportar_generico(
        request=request,
        formato=formato,
        modelo=modelo,
        columnas=columnas_a_exportar,
        queryset=queryset,
    )


def exportar_listado_dict_desde_request(
    request,
    formato: str,
    header: str,
    filename: str,
    columnas: List[ExportarColumnaProp],
    data_source: List[Dict[str, Any]],
):
    """
    Listados en memoria (dicts): misma plantilla Excel/PDF que
    ``exportar_generico`` / tabla productos.
    """
    nombre_hoja = (header or filename)[:31]
    slug = filename.replace("/", "_").replace(" ", "_")

    if formato == "excel":
        excel = ExcelGenerator(file_name=f"reporte_{slug}.xlsx")
        return excel.generar(
            header=header,
            columnas=columnas,
            data_source=data_source,
            mostrar_fecha_hora_generacion=True,
            request=request,
            encabezado_unno=True,
            nombre_hoja=nombre_hoja,
        )
    if formato == "pdf":
        orientacion = _resolver_orientacion_pdf(request)
        pdf = ReportLabGenerator(file_name=f"reporte_{slug}.pdf")
        pdf_file = pdf.generar(
            columnas=columnas,
            data_source=data_source,
            header=header,
            mostrar_fecha_hora_generacion=True,
            request=request,
            orientacion=orientacion,
        )
        response = FileResponse(
            _ArchivoPdfTemporal(pdf_file), content_type="application/pdf"
        )
        response["Content-Disposition"] = f'inline; filename="reporte_{slug}.pdf"'
        return response
    return Response(
        {"message": "Tipo de exportación no válido."},
        status=status.HTTP_400_BAD_REQUEST,
    )


def exportar_informe(
    formato: str,
    header: str,
    filename: str,
    columnas: List[ExportarColumnaProp],
    data_source: List[Dict[str, any]],
    request=None,
) -> Response:
    return exportar_listado_dict_desde_request(
        request, formato, header, filename, columnas, data_source
    )


class ReportLabGenerator:
    """Clase para exportar datos a un archivo PDF usando ReportLab.

    Permite crear encabezados complejos con información de empresa.
    """

    def __init__(self, file_name: str = "export.pdf"):
        self.file_name = file_name if file_name else "export.pdf"
        self.story = []
        self.styles = getSampleStyleSheet()
        self._crear_estilos_personalizados()
        self._request = None
        self._datos_reporte = None
        self._total_pages = 0
        self._total_registros = 0
        # Ancho útil del contenido (se actualiza al crear el documento)
        self._ancho_contenido = 500
        # Fecha fija al momento de crear el generador
        self._fecha_generacion = datetime.now().strftime("%d/%m/%Y %I:%M:%S %p")

    def _crear_estilos_personalizados(self):
        """
        Crea estilos personalizados para el PDF.
        """
        # Estilo para nombre de empresa
        self.estilo_empresa_nombre = ParagraphStyle(
            "EmpresaNombre",
            parent=self.styles["Normal"],
            fontName="Helvetica-Bold",
            fontSize=18,
            textColor=colors.HexColor("#2C3E50"),
            spaceAfter=12,
            alignment=TA_LEFT,
        )

        # Estilo para NIT
        self.estilo_nit = ParagraphStyle(
            "NIT",
            parent=self.styles["Normal"],
            fontName="Helvetica",
            fontSize=11,
            textColor=colors.HexColor("#7F8C8D"),
            alignment=TA_LEFT,
        )

        # Estilo para título del reporte
        self.estilo_titulo = ParagraphStyle(
            "TituloReporte",
            parent=self.styles["Heading1"],
            fontName="Helvetica-Bold",
            fontSize=16,
            textColor=colors.HexColor("#737373"),
            spaceAfter=0,
            leftIndent=-15,
            rightIndent=0,
            alignment=TA_LEFT,
        )

        # Estilo para datos del reporte
        self.estilo_datos_reporte = ParagraphStyle(
            "DatosReporte",
            parent=self.styles["Normal"],
            fontName="Helvetica",
            fontSize=10,
            textColor=colors.HexColor("#2C3E50"),
            spaceAfter=2,
            alignment=TA_LEFT,
        )

        # Estilo para fecha en header
        self.estilo_fecha_header = ParagraphStyle(
            "FechaHeader",
            parent=self.styles["Normal"],
            fontName="Helvetica-Bold",
            fontSize=12,
            textColor=colors.HexColor("#2C3E50"),
            alignment=TA_RIGHT,
        )

    def generar(
        self,
        columnas: List[ExportarColumnaProp],
        data_source: Union[models.Model, models.QuerySet],
        header: Optional[str] = None,
        footer: Optional[str] = None,
        mostrar_fecha_hora_generacion: Optional[bool] = True,
        request: Optional[object] = None,
        datos_reporte: Optional[Dict] = None,
        orientacion: PDFOrientacion = PDFOrientacion.VERTICAL,
    ) -> str:
        """
        Exporta los datos a un archivo PDF.
        """
        self._request = request
        self._datos_reporte = datos_reporte or {}

        page_size = (
            pagesize_landscape(A4) if orientacion == PDFOrientacion.HORIZONTAL else A4
        )
        margen_lateral = (
            PDF_MARGEN_LATERAL_HORIZONTAL
            if orientacion == PDFOrientacion.HORIZONTAL
            else PDF_MARGEN_LATERAL
        )

        # Crear documento
        doc = SimpleDocTemplate(
            self.file_name,
            pagesize=page_size,
            rightMargin=margen_lateral,
            leftMargin=margen_lateral,
            topMargin=PDF_MARGEN_SUPERIOR,
            bottomMargin=PDF_MARGEN_INFERIOR,
            title=header or "Reporte",
            author="Sistema ERP",
            subject="Reporte generado automáticamente",
        )
        self._ancho_contenido = doc.width

        # Limpiar story
        self.story = []

        # Agregar encabezado
        if request and hasattr(request, "user") and request.user.is_authenticated:
            self._agregar_header_complejo(header)
        else:
            self._agregar_header_simple(header, mostrar_fecha_hora_generacion)

        # Agregar tabla de datos
        self._agregar_tabla_datos(columnas, data_source)

        # La numeración se maneja automáticamente por ReportLab

        # Agregar footer
        if footer:
            self._agregar_footer(footer)

        # Generar PDF con paginación
        doc.build(
            self.story,
            onFirstPage=self._agregar_footer_pagina,
            onLaterPages=self._agregar_footer_pagina,
        )
        return self.file_name

    def _extraer_datos_empresa(self) -> Dict:
        """
        Extrae los datos de la empresa desde el usuario autenticado.
        """
        if (
            not self._request
            or not hasattr(self._request, "user")
            or not self._request.user.is_authenticated
        ):
            return {}

        usuario = self._request.user

        empresa = usuario.empresa
        if not empresa:
            datos_empresa = {
                "nombre": "N/A",
                "nit": "N/A",
                "email": "N/A",
            }
        else:
            datos_empresa = {
                "nombre": empresa.razon_social,
                "nit": empresa.nit,
                "email": empresa.email,
            }

        datos_empresa["logo_base64"] = resolver_logo_base64_export(usuario)
        return datos_empresa

    def _calcular_anchos_columnas_tabla(
        self, columnas: List[ExportarColumnaProp]
    ) -> List[float]:
        """
        Distribuye el ancho útil de la página entre las columnas del reporte.
        """
        n = len(columnas) or 1
        anchos_raw = [float(columna.ancho_porcentaje or 0) for columna in columnas]
        definidos = [a for a in anchos_raw if a > 0]
        if not definidos:
            ancho_col = self._ancho_contenido / n
            return [ancho_col] * n

        # Si alguna columna no tiene ancho, reparte el % restante entre ellas.
        sin_definir_idx = [i for i, a in enumerate(anchos_raw) if a <= 0]
        if sin_definir_idx:
            usados = sum(definidos)
            resto = max(0.0, 100.0 - usados)
            if resto <= 0:
                # Ya suman 100+: escalar definidas y dejar un mínimo al resto.
                factor = 90.0 / usados if usados else 1.0
                anchos_raw = [a * factor if a > 0 else 0.0 for a in anchos_raw]
                resto = 10.0
            por_col = resto / len(sin_definir_idx)
            for i in sin_definir_idx:
                anchos_raw[i] = por_col

        return [self._ancho_contenido * a / 100.0 for a in anchos_raw]

    def _anchos_header_export(self) -> Tuple[float, float, float]:
        """
        Proporciones del encabezado escaladas al ancho útil de la página.
        """
        ref_total = 510.0
        w = self._ancho_contenido
        return (90 / ref_total * w, 250 / ref_total * w, 170 / ref_total * w)

    def _crear_titulo_badge(self, header: str) -> Table:
        """
        Título centrado con estilo similar a base_informe (sin mayúsculas forzadas).
        """
        estilo_badge = ParagraphStyle(
            "TituloBadgeExport",
            parent=self.styles["Normal"],
            fontName="Helvetica-Bold",
            fontSize=10,
            textColor=PDF_TITULO_TEXTO,
            alignment=TA_CENTER,
            leading=12,
        )
        titulo = Paragraph(f"<b>{header}</b>", estilo_badge)
        _, ancho_centro, _ = self._anchos_header_export()
        badge = Table([[titulo]], colWidths=[ancho_centro * 0.96])
        badge.setStyle(
            TableStyle(
                [
                    ("BACKGROUND", (0, 0), (-1, -1), PDF_TITULO_FONDO),
                    ("BOX", (0, 0), (-1, -1), 0.75, PDF_TITULO_BORDE),
                    ("ALIGN", (0, 0), (-1, -1), "CENTER"),
                    ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                    ("TOPPADDING", (0, 0), (-1, -1), 4),
                    ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
                    ("LEFTPADDING", (0, 0), (-1, -1), 10),
                    ("RIGHTPADDING", (0, 0), (-1, -1), 10),
                ]
            )
        )
        return badge

    def _agregar_header_complejo(self, header: Optional[str]):
        """
        Encabezado: logo (izq), título (centro), empresa (der).
        """
        datos_empresa = self._extraer_datos_empresa()

        if not datos_empresa:
            self._agregar_header_simple(header, True)
            return

        logo = self._crear_logo(datos_empresa)
        titulo_celda = self._crear_titulo_badge(header) if header else Spacer(1, 1)

        estilo_empresa_der = ParagraphStyle(
            "EmpresaDerechaExport",
            parent=self.styles["Normal"],
            fontName="Helvetica-Bold",
            fontSize=8,
            textColor=colors.HexColor("#404040"),
            alignment=TA_RIGHT,
            leading=10,
        )
        estilo_nit_der = ParagraphStyle(
            "NitDerechaExport",
            parent=self.styles["Normal"],
            fontName="Helvetica",
            fontSize=7,
            textColor=colors.HexColor("#64748b"),
            alignment=TA_RIGHT,
            leading=9,
        )

        nombre_empresa = Paragraph(
            f"<b>{datos_empresa.get('nombre', 'N/A')}</b>", estilo_empresa_der
        )
        nit_texto = Paragraph(f"NIT: {datos_empresa.get('nit', 'N/A')}", estilo_nit_der)
        fecha_texto = Paragraph(self._fecha_generacion, estilo_nit_der)
        _, _, ancho_empresa = self._anchos_header_export()
        empresa_tabla = Table(
            [[nombre_empresa], [nit_texto], [fecha_texto]],
            colWidths=[ancho_empresa],
        )
        empresa_tabla.setStyle(
            TableStyle(
                [
                    ("VALIGN", (0, 0), (-1, -1), "TOP"),
                    ("ALIGN", (0, 0), (-1, -1), "RIGHT"),
                    ("LEFTPADDING", (0, 0), (-1, -1), 0),
                    ("RIGHTPADDING", (0, 0), (-1, -1), 0),
                    ("BOTTOMPADDING", (0, 0), (-1, -1), 0),
                ]
            )
        )

        header_data = [[logo, titulo_celda, empresa_tabla]]
        ancho_logo, ancho_centro, ancho_empresa = self._anchos_header_export()
        if not datos_empresa.get("logo_base64"):
            ancho_centro += ancho_logo * 0.55
            ancho_empresa += ancho_logo * 0.45
            ancho_logo = 0.01
        header_table = Table(
            header_data, colWidths=[ancho_logo, ancho_centro, ancho_empresa]
        )
        header_table.setStyle(
            TableStyle(
                [
                    ("VALIGN", (0, 0), (-1, -1), "TOP"),
                    ("ALIGN", (0, 0), (0, 0), "LEFT"),
                    ("ALIGN", (1, 0), (1, 0), "CENTER"),
                    ("ALIGN", (2, 0), (2, 0), "RIGHT"),
                    ("LEFTPADDING", (0, 0), (-1, -1), 0),
                    ("RIGHTPADDING", (0, 0), (-1, -1), 0),
                    ("BOTTOMPADDING", (0, 0), (-1, -1), 0),
                    ("LINEBELOW", (0, 0), (-1, -1), 0, colors.white),
                    ("LINEABOVE", (0, 0), (-1, -1), 0, colors.white),
                    ("LINELEFT", (0, 0), (-1, -1), 0, colors.white),
                    ("LINERIGHT", (0, 0), (-1, -1), 0, colors.white),
                ]
            )
        )

        self.story.append(header_table)
        meta = _extraer_contexto_export_request(self._request)
        estilo_meta = ParagraphStyle(
            "MetaExportListado",
            parent=self.styles["Normal"],
            fontName="Helvetica",
            fontSize=8,
            textColor=colors.HexColor(EXCEL_COLOR_META),
            alignment=TA_LEFT,
            leading=10,
        )
        self.story.append(Paragraph(_linea_meta_exportacion(meta), estilo_meta))
        self.story.append(Spacer(1, 3))
        self._agregar_linea_divisoria()
        self.story.append(Spacer(1, 3))

    def _crear_logo_con_bordes_redondeados(
        self, image_data: bytes, width: int, height: int
    ) -> Table:
        """
        Crea un logo simple con la imagen.
        """
        try:
            # Crear la imagen real
            logo = Image(BytesIO(image_data), width=width, height=height)

            # Crear tabla con la imagen
            logo_table = Table([[logo]], colWidths=[width], rowHeights=[height])
            logo_table.setStyle(
                TableStyle(
                    [
                        ("ALIGN", (0, 0), (-1, -1), "CENTER"),
                        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                    ]
                )
            )
            return logo_table
        except Exception:
            # Si falla, retornar el logo por defecto
            raise

    def _crear_logo(self, datos_empresa: Dict) -> Table:
        """
        Crea el logo para el encabezado.
        """
        logo_base64 = datos_empresa.get("logo_base64")

        if logo_base64:
            try:
                # Decodificar Base64
                logo_data = base64.b64decode(logo_base64)
                # Crear logo con bordes redondeados
                return self._crear_logo_con_bordes_redondeados(
                    logo_data, PDF_LOGO_TAMANO, PDF_LOGO_TAMANO
                )
            except (ValueError, TypeError) as exc:
                logger.warning("Logo base64 inválido en export PDF: %s", exc)
            except Exception as exc:
                logger.error(
                    "Error inesperado al crear logo desde base64: %s",
                    exc,
                    exc_info=True,
                )

        return self._crear_logo_placeholder(1, 1)

    def _crear_logo_placeholder(self, width: int, height: int) -> Spacer:
        """
        Sin logo: no reservar bloque alto en el encabezado.
        """
        return Spacer(width, height)

    def _agregar_linea_divisoria(self):
        """
        Agrega una línea divisoria gris.
        """
        linea_data = [[""]]
        linea = Table(linea_data, colWidths=[self._ancho_contenido])
        linea.setStyle(
            TableStyle(
                [
                    ("LINEBELOW", (0, 0), (-1, -1), 2, PDF_TABLA_LINEA_DIVISORIA),
                ]
            )
        )
        self.story.append(linea)
        self.story.append(Spacer(1, 2))

    def _agregar_header_simple(
        self, header: Optional[str], mostrar_fecha_hora_generacion: Optional[bool]
    ):
        """
        Agrega un encabezado simple.
        """
        if header:
            titulo = Paragraph(f"<b>{header}</b>", self.estilo_titulo)
            self.story.append(titulo)

            # La fecha se muestra en el canvas de cada página, no aquí

            self.story.append(Spacer(1, 12))

    def _agregar_tabla_datos(
        self,
        columnas: List[ExportarColumnaProp],
        data_source: Union[models.Model, models.QuerySet],
    ):
        """
        Agrega la tabla de datos principales.
        """
        if isinstance(data_source, list) and all(
            isinstance(item, dict) for item in data_source
        ):
            registros = data_source
        elif isinstance(data_source, models.base.ModelBase):
            registros = data_source.objects.all()
        else:
            registros = data_source

        # Preparar datos de la tabla
        datos_tabla = []

        # Encabezados con saltos de línea automáticos
        encabezados = []
        for columna in columnas:
            titulo = columna.titulo if columna.titulo else columna.llave
            alin = _inferir_alineacion_columna_export(columna)
            estilo_header = ParagraphStyle(
                "HeaderCelda",
                parent=self.styles["Normal"],
                fontName="Helvetica-Bold",
                fontSize=8,
                textColor=PDF_TABLA_HEADER_TEXTO,
                alignment=_exportar_alineacion_a_ta(alin),
                leading=10,
            )
            encabezados.append(Paragraph(titulo, estilo_header))
        datos_tabla.append(encabezados)

        # Contar total de registros
        self._total_registros = (
            len(registros)
            if hasattr(registros, "__len__")
            else sum(1 for _ in registros)
        )

        # Datos
        for record in registros:
            fila = []
            for columna in columnas:
                dato = _resolver_valor_celda_export(record, columna)

                # Formatear datos
                if dato.__class__ == bool:
                    dato = "Sí" if dato else "No"
                elif columna.es_fecha:
                    if isinstance(dato, datetime):
                        dato = dato.replace(tzinfo=None).strftime("%Y-%m-%d")
                    elif isinstance(dato, date):
                        dato = dato.strftime("%Y-%m-%d")
                elif (
                    not isinstance(record, dict)
                    and hasattr(record, "_meta")
                    and record._meta.model_name == "periodo"
                    and columna.llave == "mes"
                    and isinstance(dato, (int, str))
                ):
                    # Convertir mes a nombre para el modelo Periodo
                    dato = convertir_mes_a_nombre(dato)
                elif _debe_aplicar_formato_colombiano(dato, columna):
                    # Decimal/float (costos, tarifas, precios) → XXX.XXX,XX
                    dato = _formatear_numero_export(dato, columna)

                # Crear párrafo para saltos de línea automáticos
                texto_final = str(dato) if dato is not None else ""
                # Truncar texto muy largo para evitar celdas demasiado grandes en PDF
                # Especialmente importante para campos como cambios_unidos
                if texto_final and len(texto_final) > 500:
                    texto_final = texto_final[:500] + "..."
                if texto_final:
                    alineacion = _exportar_alineacion_a_ta(
                        _inferir_alineacion_columna_export(columna)
                    )

                    estilo_celda = ParagraphStyle(
                        "CeldaDatos",
                        parent=self.styles["Normal"],
                        fontName="Helvetica",
                        fontSize=8,
                        textColor=PDF_TABLA_TEXTO,
                        alignment=alineacion,
                        leading=9,
                        spaceAfter=2,
                        spaceBefore=2,
                    )
                    fila.append(Paragraph(texto_final, estilo_celda))
                else:
                    fila.append("")
            datos_tabla.append(fila)

        # Crear tabla (repeatRows repite encabezados en cada página del PDF)
        col_widths = self._calcular_anchos_columnas_tabla(columnas)
        tabla = Table(datos_tabla, colWidths=col_widths, repeatRows=1)

        # Crear estilos de tabla (encabezado claro + zebra)
        estilos_tabla = [
            ("BACKGROUND", (0, 0), (-1, 0), PDF_TABLA_HEADER_FONDO),
            ("TEXTCOLOR", (0, 0), (-1, 0), PDF_TABLA_HEADER_TEXTO),
            ("VALIGN", (0, 0), (-1, -1), "TOP"),
            ("LEFTPADDING", (0, 0), (-1, -1), 5),
            ("RIGHTPADDING", (0, 0), (-1, -1), 5),
            ("TOPPADDING", (0, 0), (-1, -1), 4),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
            ("FONTSIZE", (0, 1), (-1, -1), 8),
            ("BOX", (0, 0), (-1, -1), 0.6, PDF_TABLA_BORDE),
            ("INNERGRID", (0, 0), (-1, -1), 0.4, PDF_TABLA_BORDE),
        ]
        # Filas alternas
        for idx in range(1, len(datos_tabla)):
            if idx % 2 == 0:
                estilos_tabla.append(
                    ("BACKGROUND", (0, idx), (-1, idx), PDF_TABLA_ZEBRA)
                )

        for i, columna in enumerate(columnas):
            alin = _inferir_alineacion_columna_export(columna)
            if alin == ExportarAlineacion.CENTRO:
                halign = "CENTER"
            elif alin == ExportarAlineacion.DERECHA:
                halign = "RIGHT"
            else:
                halign = "LEFT"
            estilos_tabla.append(("ALIGN", (i, 0), (i, -1), halign))

        tabla.setStyle(TableStyle(estilos_tabla))

        self.story.append(tabla)

        # Agregar total de registros después de la tabla
        if self._total_registros > 0:
            self.story.append(Spacer(1, 8))

            estilo_total = ParagraphStyle(
                "TotalRegistros",
                parent=self.styles["Normal"],
                fontName="Helvetica-Bold",
                fontSize=9,
                textColor=colors.HexColor("#2C3E50"),
                alignment=TA_CENTER,
                spaceAfter=4,
            )

            # Agregar texto del total
            total_texto = Paragraph(
                f"Registros visibles (cambia al filtrar): " f"{self._total_registros}",
                estilo_total,
            )
            self.story.append(total_texto)

            estilo_fin = ParagraphStyle(
                "FinInformeExport",
                parent=self.styles["Normal"],
                fontName="Helvetica-Oblique",
                fontSize=8,
                textColor=colors.HexColor(EXCEL_COLOR_META),
                alignment=TA_LEFT,
                spaceBefore=6,
            )
            self.story.append(Paragraph(EXCEL_TEXTO_FIN_INFORME, estilo_fin))

    def _agregar_footer_pagina(self, canvas, doc):
        """
        Número de página discreto en el pie.
        """
        canvas.saveState()

        canvas.setFont("Helvetica", 7)
        canvas.setFillColor(colors.HexColor("#64748b"))

        page_num = canvas.getPageNumber()

        canvas.drawCentredString(
            doc.pagesize[0] / 2,
            4 * mm,
            f"Página {page_num}",
        )
        canvas.restoreState()

    def _agregar_numero_pagina_simple(self):
        """
        Agrega el número de página de manera simple al final del documento.
        """
        # Agregar espacio
        self.story.append(Spacer(1, 40))

        # Crear tabla con número de página
        numero_pagina_tabla = Table([["Página 1"]], colWidths=[self._ancho_contenido])
        numero_pagina_tabla.setStyle(
            TableStyle(
                [
                    ("ALIGN", (0, 0), (-1, -1), "RIGHT"),
                    ("FONTNAME", (0, 0), (-1, -1), "Helvetica-Bold"),
                    ("FONTSIZE", (0, 0), (-1, -1), 16),
                    ("TEXTCOLOR", (0, 0), (-1, -1), colors.HexColor("#737373")),
                    ("BOTTOMPADDING", (0, 0), (-1, -1), 25),
                    ("TOPPADDING", (0, 0), (-1, -1), 25),
                ]
            )
        )
        self.story.append(numero_pagina_tabla)

    def _agregar_footer(self, footer: str):
        """
        Agrega el footer al PDF.
        """
        self.story.append(Spacer(1, 12))
        footer_parrafo = Paragraph(f"<b>{footer}</b>", self.estilo_datos_reporte)
        self.story.append(footer_parrafo)
