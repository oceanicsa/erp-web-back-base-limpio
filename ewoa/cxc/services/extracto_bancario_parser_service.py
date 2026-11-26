"""Parser de extractos bancarios (PDF y Excel) para identificar créditos."""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from io import BytesIO
from typing import Any, Dict, List, Optional, Tuple

from django.core.files.uploadedfile import UploadedFile
from django.utils.dateparse import parse_date

from ewoa.cxc.errors.errores_extracto_bancario import ExtractoBancarioArchivoError
from ewoa.inventory.services.factura_pdf_to_image_service import (
    FacturaPdfToImageService,
)

_MAX_PAGINAS_VISION = 5

_EXTENSIONES_EXCEL = {"xlsx", "xls"}
_EXTENSIONES_PDF = {"pdf"}

_RE_FECHA = re.compile(
    r"(?P<d>\d{1,2})[/-](?P<m>\d{1,2})[/-](?P<y>\d{2,4})"
    r"|(?P<y2>\d{4})-(?P<m2>\d{1,2})-(?P<d2>\d{1,2})"
)
_RE_MONTO = re.compile(
    r"(?<!\d)([\d]{1,3}(?:[.,]\d{3})+(?:[.,]\d{2})?|[\d]{1,3}(?:[.,]\d{3})*(?:[.,]\d{2})|[\d]+[.,]\d{2})(?!\d)"
)

_DEBITO_KEYWORDS = (
    "DEBITO",
    "DÉBITO",
    "DB ",
    " DB",
    "RETIRO",
    "PAGO ",
    "PAGO DE ",
    "PAGO INTERBANC",
    "COMISION",
    "COMISIÓN",
    "CARGO",
    "TRANSFERENCIA ENVIADA",
    "EGRESO",
    "AVANCE",
    "CUOTA DE MANEJO",
    "INTERESES",
    "SEGURO",
    "SEG DEUD",
    "FIANZA",
    "DEBITO AUTOMATICO",
    "DÉBITO AUTOMÁTICO",
)
_CREDITO_KEYWORDS = (
    "CREDITO",
    "CRÉDITO",
    "CR ",
    " CR",
    "ABONO",
    "CONSIGN",
    "RECIBIDO",
    "INGRESO",
    "TRANSFERENCIA RECIBIDA",
    "DEPOSITO",
    "DEPÓSITO",
    "PAGO T.CREDITO",
    "PAGO TARJETA",
    "PAGO T. CREDITO",
    "ABONO SUCURSAL",
)


@dataclass
class MovimientoExtractoRaw:
    linea_numero: int
    fecha: date
    valor: Decimal
    descripcion: str


class ExtractoBancarioParserService:
    """Extrae movimientos de crédito desde PDF o Excel."""

    @classmethod
    def _es_descripcion_debito(cls, descripcion: str) -> bool:
        upper = (descripcion or "").strip().upper()
        if not upper:
            return False
        has_cred = any(k in upper for k in _CREDITO_KEYWORDS)
        has_deb = any(k in upper for k in _DEBITO_KEYWORDS)
        if has_deb and not has_cred:
            return True
        if upper.startswith("PAGO") and not has_cred:
            return True
        return False

    @classmethod
    def _es_descripcion_credito(cls, descripcion: str) -> bool:
        upper = (descripcion or "").strip().upper()
        return bool(upper) and any(k in upper for k in _CREDITO_KEYWORDS)

    @classmethod
    def parse(
        cls, archivo: UploadedFile
    ) -> Tuple[str, List[MovimientoExtractoRaw], bool, Optional[str]]:
        """
        Retorna (tipo_archivo, movimientos, uso_vision, advertencia).
        ``uso_vision`` es True si se invocó OpenRouter Vision para leer el PDF.
        ``advertencia`` avisa límites de lectura (p. ej. PDF con más páginas de las procesadas).
        """
        nombre = (archivo.name or "").strip()
        extension = nombre.rsplit(".", 1)[-1].lower() if "." in nombre else ""
        if extension in _EXTENSIONES_PDF:
            movs, uso_vision, advertencia = cls._parse_pdf(archivo)
            return "pdf", movs, uso_vision, advertencia
        if extension in _EXTENSIONES_EXCEL:
            return extension, cls._parse_excel(archivo), False, None
        raise ExtractoBancarioArchivoError(
            message="Formato de archivo no soportado.",
            solution="Suba un archivo PDF o Excel (.xlsx).",
        )

    @classmethod
    def _parse_pdf(
        cls, archivo: UploadedFile
    ) -> Tuple[List[MovimientoExtractoRaw], bool, Optional[str]]:
        """
        PDF: primero texto nativo (rápido); si falla, Vision vía OpenRouter
        (mismo stack que factura compra FC: FacturaPdfToImageService + OPENAI_*).
        """
        res_extraer = cls._extraer_texto_pdf(archivo)
        if len(res_extraer) == 3:
            lineas_estandar, lineas_visuales, texto_completo = res_extraer
        else:
            lineas_estandar, texto_completo = res_extraer
            lineas_visuales = []

        es_tarjeta = "TARJETA" in (texto_completo or "").upper()

        if lineas_estandar:
            try:
                return (
                    cls._parse_lineas_texto(
                        lineas_estandar, solo_credito_explicito=es_tarjeta
                    ),
                    False,
                    None,
                )
            except ExtractoBancarioArchivoError:
                pass

        if lineas_visuales:
            try:
                return (
                    cls._parse_lineas_texto(
                        lineas_visuales, solo_credito_explicito=es_tarjeta
                    ),
                    False,
                    None,
                )
            except ExtractoBancarioArchivoError:
                pass

        movs, advertencia = cls._parse_pdf_con_vision(
            archivo, texto_crudo=texto_completo
        )
        return movs, True, advertencia

    @classmethod
    def _extraer_texto_pdf(
        cls, archivo: UploadedFile
    ) -> Tuple[List[str], List[str], str]:
        try:
            import pymupdf
        except ImportError as exc:
            raise ExtractoBancarioArchivoError(
                message="No está disponible el lector de PDF.",
                solution="Contacte al administrador del sistema.",
            ) from exc

        archivo.seek(0)
        contenido = archivo.read()
        archivo.seek(0)

        try:
            doc = pymupdf.open(stream=contenido, filetype="pdf")
        except Exception as exc:
            raise ExtractoBancarioArchivoError(
                message="No se pudo abrir el archivo PDF.",
                solution="Verifique que el archivo no esté dañado e intente de nuevo.",
            ) from exc

        lineas: List[str] = []
        lineas_visuales: List[str] = []
        bloques: List[str] = []
        try:
            for pagina in doc:
                texto = pagina.get_text().strip()
                if texto:
                    bloques.append(texto)
                    lineas.extend(texto.splitlines())
                words = pagina.get_text("words")
                if words:
                    by_y: Dict[float, List[Any]] = {}
                    for w in words:
                        y_approx = round(w[1] / 3.5) * 3.5
                        by_y.setdefault(y_approx, []).append(w)
                    for _, ws in sorted(by_y.items()):
                        linea_visual = " ".join(
                            w[4] for w in sorted(ws, key=lambda x: x[0])
                        ).strip()
                        if len(linea_visual) >= 5:
                            lineas_visuales.append(linea_visual)
        finally:
            doc.close()

        return lineas, lineas_visuales, "\n".join(bloques)

    @classmethod
    def _render_imagenes_pdf(
        cls, archivo: UploadedFile, max_paginas: int = _MAX_PAGINAS_VISION
    ) -> Tuple[List[str], int]:
        """Renderiza páginas del PDF a PNG base64. Retorna (imágenes, total_páginas)."""
        import base64
        import io

        try:
            import pymupdf
        except ImportError:
            return []

        archivo.seek(0)
        contenido = archivo.read()
        archivo.seek(0)

        try:
            doc = pymupdf.open(stream=contenido, filetype="pdf")
        except Exception:
            return [], 0

        imagenes: List[str] = []
        dpi = 200
        mat = pymupdf.Matrix(dpi / 72, dpi / 72)
        total_paginas = len(doc)
        try:
            for i, pagina in enumerate(doc):
                if i >= max_paginas:
                    break
                pixmap = pagina.get_pixmap(matrix=mat, alpha=False)
                buffer = io.BytesIO(pixmap.tobytes("png"))
                imagenes.append(base64.b64encode(buffer.getvalue()).decode("utf-8"))
        finally:
            doc.close()
        return imagenes, total_paginas

    @classmethod
    def _advertencia_paginas_pdf(
        cls, total_paginas: int, paginas_procesadas: int
    ) -> Optional[str]:
        if total_paginas <= paginas_procesadas:
            return None
        return (
            f"El PDF tiene {total_paginas} páginas; la lectura con IA procesó solo "
            f"las primeras {paginas_procesadas}. Revise si faltan créditos en páginas "
            f"posteriores o exporte el extracto a Excel."
        )

    @classmethod
    def _parse_pdf_con_vision(
        cls,
        archivo: UploadedFile,
        *,
        texto_crudo: str = "",
    ) -> Tuple[List[MovimientoExtractoRaw], Optional[str]]:
        from ewoa.cxc.services.extracto_bancario_vision_service import (
            ExtractoBancarioVisionService,
        )

        if not ExtractoBancarioVisionService.esta_configurado():
            raise ExtractoBancarioArchivoError(
                message="No se pudo leer el PDF y la lectura con IA no está configurada.",
                solution="Configure OPENAI_API_KEY y OPENAI_BASE_URL, o exporte el extracto a Excel.",
            )

        imagenes, total_paginas = cls._render_imagenes_pdf(archivo)
        paginas_procesadas = len(imagenes)
        if not imagenes:
            try:
                imagen_base64, texto_pag1 = FacturaPdfToImageService.procesar_pdf(
                    archivo
                )
                imagenes = [imagen_base64]
                paginas_procesadas = 1
                if not texto_crudo and texto_pag1:
                    texto_crudo = texto_pag1
            except Exception as exc:
                raise ExtractoBancarioArchivoError(
                    message="No se pudo procesar el PDF para lectura con IA.",
                    solution="Verifique el archivo o exporte el extracto a Excel.",
                ) from exc

        advertencia = cls._advertencia_paginas_pdf(total_paginas, paginas_procesadas)

        try:
            creditos_raw = ExtractoBancarioVisionService.extraer_creditos(
                imagenes_base64=imagenes,
                mime="image/png",
                texto_crudo=texto_crudo or None,
            )
        except RuntimeError as exc:
            raise ExtractoBancarioArchivoError(
                message=str(exc),
                solution="Revise la configuración OpenRouter (OPENAI_API_KEY, OPENAI_BASE_URL).",
            ) from exc
        except Exception as exc:
            raise ExtractoBancarioArchivoError(
                message="Error al leer el extracto con IA.",
                solution="Intente de nuevo o exporte el extracto a Excel.",
            ) from exc

        movimientos: List[MovimientoExtractoRaw] = []
        filas_fecha_invalida = 0
        filas_debito = 0
        for idx, item in enumerate(creditos_raw, start=1):
            descripcion = str(item.get("descripcion") or "").strip()[:500]
            if cls._es_descripcion_debito(descripcion):
                filas_debito += 1
                continue
            fecha = cls._parse_fecha_celda(item.get("fecha"))
            valor = cls._parse_monto(item.get("valor"))
            if not fecha:
                filas_fecha_invalida += 1
                continue
            if not valor:
                continue
            movimientos.append(
                MovimientoExtractoRaw(
                    linea_numero=idx,
                    fecha=fecha,
                    valor=valor,
                    descripcion=descripcion,
                )
            )

        if not movimientos:
            if filas_fecha_invalida > 0:
                raise ExtractoBancarioArchivoError(
                    message=(
                        f"La IA leyó movimientos pero {filas_fecha_invalida} tenían "
                        "fecha inválida."
                    ),
                    solution="Revise las fechas del extracto o exporte a Excel.",
                )
            if filas_debito > 0:
                raise ExtractoBancarioArchivoError(
                    message="Solo se detectaron salidas de dinero (débitos) en el extracto.",
                    solution="El proceso importa únicamente entradas (créditos/abonos).",
                )
            raise ExtractoBancarioArchivoError(
                message="No se identificaron entradas de dinero (créditos) en el PDF.",
                solution="Verifique el extracto o exporte a Excel con columnas Fecha/Débito/Crédito.",
            )
        return movimientos, advertencia

    @classmethod
    def _parse_excel(cls, archivo: UploadedFile) -> List[MovimientoExtractoRaw]:
        nombre = (archivo.name or "").strip().lower()
        rows: List[List[Any]] = []

        # Intentar con openpyxl primero si no es .xls
        if not nombre.endswith(".xls"):
            try:
                from openpyxl import load_workbook

                archivo.seek(0)
                wb = load_workbook(BytesIO(archivo.read()), data_only=True)
                sheet = wb.active
                for r in sheet.iter_rows(values_only=True):
                    rows.append(list(r))
            except Exception:
                rows = []
            finally:
                archivo.seek(0)

        # Si no se pudo leer con openpyxl o es .xls, intentar con xlrd
        if not rows:
            try:
                import xlrd

                archivo.seek(0)
                book = xlrd.open_workbook(file_contents=archivo.read())
                sheet = book.sheet_by_index(0)
                for r in range(sheet.nrows):
                    rows.append([sheet.cell_value(r, c) for c in range(sheet.ncols)])
            except Exception as exc:
                raise ExtractoBancarioArchivoError(
                    message="No se pudo leer el archivo Excel.",
                    solution="Verifique el formato (.xlsx o .xls) e intente de nuevo.",
                ) from exc
            finally:
                archivo.seek(0)

        if len(rows) < 2:
            raise ExtractoBancarioArchivoError(
                message="El Excel no contiene movimientos.",
                solution="Incluya encabezados y al menos una fila de datos.",
            )

        # Detectar año en las filas de metadatos superiores (ej. "HASTA: 2026/01/31" o "Periodo: ... 2026")
        anio_detectado = date.today().year
        anio_encontrado = False
        for row in rows[:15]:
            if anio_encontrado:
                break
            for cell in row:
                txt = str(cell or "")
                m_hasta = re.search(r"HASTA:\s*(\d{4})", txt, re.IGNORECASE)
                if m_hasta:
                    anio_detectado = int(m_hasta.group(1))
                    anio_encontrado = True
                    break
                m_fecha = re.search(r"\b(\d{4})[-/]\d{1,2}[-/]\d{1,2}\b", txt)
                if m_fecha:
                    anio_detectado = int(m_fecha.group(1))
                    anio_encontrado = True
                    break
                m_periodo = re.search(r"\b(\d{4})\b", txt)
                if m_periodo and not any(
                    ch.isdigit() for ch in txt.replace(m_periodo.group(1), "")
                ):
                    anio_detectado = int(m_periodo.group(1))
                    anio_encontrado = True
                    break

        # Buscar fila de encabezados dinámicamente en las primeras 30 filas
        header_row_idx = None
        for idx, row in enumerate(rows[:30]):
            for val in row:
                if str(val or "").strip().upper() in (
                    "FECHA",
                    "FECHA MOVIMIENTO",
                    "FECHA TRANSACCION",
                    "FECHA TRANSACCIÓN",
                ):
                    header_row_idx = idx
                    break
            if header_row_idx is not None:
                break

        if header_row_idx is None:
            raise ExtractoBancarioArchivoError(
                message="No se encontró la columna Fecha en el Excel.",
                solution="Use columnas: Fecha, Descripción, Débito, Crédito.",
            )

        header_row = rows[header_row_idx]
        headers = [str(c or "").strip().upper() for c in header_row]
        header_map = {h: i for i, h in enumerate(headers) if h}

        idx_fecha = cls._buscar_columna(
            header_map,
            ("FECHA", "FECHA MOVIMIENTO", "FECHA TRANSACCION", "FECHA TRANSACCIÓN"),
        )
        idx_desc = cls._buscar_columna(
            header_map,
            (
                "DESCRIPCION",
                "DESCRIPCIÓN",
                "DETALLE",
                "CONCEPTO",
                "REFERENCIA",
                "TERCERO",
            ),
        )
        idx_debito = cls._buscar_columna(
            header_map,
            ("DEBITO", "DÉBITO", "DEBITOS", "DÉBITOS", "SALIDA", "EGRESO"),
        )
        idx_credito = cls._buscar_columna(
            header_map,
            ("CREDITO", "CRÉDITO", "CREDITOS", "CRÉDITOS", "ENTRADA", "INGRESO"),
        )
        idx_valor = cls._buscar_columna(
            header_map, ("VALOR", "MONTO", "IMPORTE", "DCTO.")
        )
        idx_tipo = cls._buscar_columna(header_map, ("TIPO", "NATURALEZA", "MOVIMIENTO"))
        idx_doc = cls._buscar_columna(header_map, ("DOCUMENTO", "DCTO", "NRO"))
        idx_comp = cls._buscar_columna(header_map, ("COMP", "COMPROBANTE"))
        idx_tercero = cls._buscar_columna(
            header_map, ("TERCERO", "CLIENTE", "PROVEEDOR")
        )

        # Caso tabla Bancolombia: si "DCTO." tiene los valores numéricos
        if "DCTO." in header_map and "VALOR" in header_map and idx_credito is None:
            idx_valor = header_map["DCTO."]

        es_auxiliar_contable = (
            ("DEBITOS" in header_map or "DÉBITOS" in header_map)
            and "CREDITO" not in header_map
            and "CRÉDITO" not in header_map
        )

        movimientos: List[MovimientoExtractoRaw] = []
        filas_datos = 0
        filas_fecha_invalida = 0
        filas_debito = 0
        for line_num, row in enumerate(
            rows[header_row_idx + 1 :], start=header_row_idx + 2
        ):
            if not row or all(v in (None, "") for v in row):
                continue

            if idx_fecha is None or idx_fecha >= len(row):
                continue

            filas_datos += 1
            fecha = cls._parse_fecha_celda(row[idx_fecha], anio_default=anio_detectado)
            if not fecha:
                filas_fecha_invalida += 1
                continue

            descripcion = ""
            partes_desc = []
            if idx_comp is not None and idx_comp < len(row) and row[idx_comp]:
                partes_desc.append(str(row[idx_comp]).strip())
            if idx_doc is not None and idx_doc < len(row) and row[idx_doc]:
                doc_val = str(row[idx_doc]).strip()
                if doc_val.endswith(".0"):
                    doc_val = doc_val[:-2]
                partes_desc.append(doc_val)
            if idx_tercero is not None and idx_tercero < len(row) and row[idx_tercero]:
                partes_desc.append(str(row[idx_tercero]).strip())

            if partes_desc:
                descripcion = " ".join(partes_desc)
            elif idx_desc is not None and idx_desc < len(row):
                descripcion = str(row[idx_desc] or "").strip()

            credito = Decimal("0")

            if es_auxiliar_contable:
                # En auxiliar contable de banco (Activo), el DÉBITO representa entrada de dinero
                col_deb = cls._buscar_columna(header_map, ("DEBITOS", "DÉBITOS"))
                if col_deb is not None and col_deb < len(row):
                    credito = cls._parse_monto(row[col_deb]) or Decimal("0")
            elif idx_credito is not None and idx_credito < len(row):
                credito = cls._parse_monto(row[idx_credito]) or Decimal("0")
            elif idx_valor is not None and idx_tipo is not None:
                if idx_valor >= len(row) or idx_tipo >= len(row):
                    continue
                valor = cls._parse_monto(row[idx_valor])
                tipo = str(row[idx_tipo] or "").strip().upper()
                if valor and tipo in ("C", "CR", "CREDITO", "CRÉDITO", "ENTRADA"):
                    credito = valor
            elif idx_valor is not None and idx_debito is None and idx_credito is None:
                valor = cls._parse_monto(row[idx_valor])
                if valor and valor > 0:
                    credito = valor

            if (
                not es_auxiliar_contable
                and idx_debito is not None
                and idx_credito is not None
            ):
                debito = cls._parse_monto(row[idx_debito]) or Decimal("0")
                if credito <= 0 and debito > 0:
                    filas_debito += 1
                    continue

            if credito <= 0:
                continue

            if cls._es_descripcion_debito(descripcion):
                filas_debito += 1
                continue

            movimientos.append(
                MovimientoExtractoRaw(
                    linea_numero=line_num,
                    fecha=fecha,
                    valor=credito,
                    descripcion=descripcion,
                )
            )

        if not movimientos:
            cls._lanzar_error_sin_creditos_excel(
                filas_datos=filas_datos,
                filas_fecha_invalida=filas_fecha_invalida,
                filas_debito=filas_debito,
            )
        return movimientos

    @classmethod
    def _lanzar_error_sin_creditos_excel(
        cls,
        *,
        filas_datos: int,
        filas_fecha_invalida: int,
        filas_debito: int,
    ) -> None:
        if filas_datos > 0 and filas_fecha_invalida == filas_datos:
            raise ExtractoBancarioArchivoError(
                message="No se pudo leer la fecha en ninguna fila del Excel.",
                solution="Revise el formato de la columna Fecha (ej. DD/MM/AAAA o AAAA-MM-DD).",
            )
        if filas_datos > 0 and filas_debito == filas_datos:
            raise ExtractoBancarioArchivoError(
                message="El Excel solo contiene salidas de dinero (débitos).",
                solution="El extracto debe incluir entradas (créditos/abonos/consignaciones).",
            )
        if filas_fecha_invalida > 0:
            raise ExtractoBancarioArchivoError(
                message=(
                    f"Se omitieron {filas_fecha_invalida} fila(s) por fecha inválida "
                    "y no quedaron créditos."
                ),
                solution="Corrija las fechas del extracto o exporte nuevamente desde el banco.",
            )
        raise ExtractoBancarioArchivoError(
            message="No se identificaron entradas de dinero (créditos) en el Excel.",
            solution="Verifique que la columna Crédito tenga valores mayores a cero.",
        )

    @classmethod
    def _parse_lineas_texto(
        cls, lineas: List[str], solo_credito_explicito: bool = False
    ) -> List[MovimientoExtractoRaw]:
        movimientos: List[MovimientoExtractoRaw] = []
        for num, linea in enumerate(lineas, start=1):
            texto = linea.strip()
            if len(texto) < 5:
                continue
            upper = texto.upper()
            has_deb = any(k in upper for k in _DEBITO_KEYWORDS)
            has_cred = any(k in upper for k in _CREDITO_KEYWORDS)
            if has_deb and not has_cred:
                continue
            if solo_credito_explicito and not has_cred:
                continue

            fecha = cls._parse_fecha_en_texto(texto)
            if not fecha:
                continue

            montos = [
                _m
                for _m in (_parse_monto_str(m) for m in _RE_MONTO.findall(texto))
                if _m
            ]
            if not montos:
                continue

            if has_cred:
                valor = montos[0]
            elif has_deb:
                continue
            else:
                continue

            if valor <= 0:
                continue

            descripcion = _RE_FECHA.sub("", texto)
            descripcion = _RE_MONTO.sub("", descripcion).strip(" -|,$")
            movimientos.append(
                MovimientoExtractoRaw(
                    linea_numero=num,
                    fecha=fecha,
                    valor=valor,
                    descripcion=descripcion[:500],
                )
            )

        if not movimientos:
            raise ExtractoBancarioArchivoError(
                message="No se identificaron entradas de dinero (créditos) en el PDF.",
                solution="Exporte el extracto a Excel o use un PDF con texto legible.",
            )
        return movimientos

    @staticmethod
    def _buscar_columna(header_map: dict, nombres: Tuple[str, ...]) -> Optional[int]:
        for nombre in nombres:
            if nombre in header_map:
                return header_map[nombre]
        return None

    _MESES_ES = {
        "ene": 1,
        "feb": 2,
        "mar": 3,
        "abr": 4,
        "may": 5,
        "jun": 6,
        "jul": 7,
        "ago": 8,
        "sep": 9,
        "oct": 10,
        "nov": 11,
        "dic": 12,
    }

    @classmethod
    def _parse_fecha_celda(cls, raw, anio_default: int = 2026) -> Optional[date]:
        if raw is None or raw == "":
            return None
        if isinstance(raw, datetime):
            return raw.date()
        if isinstance(raw, date):
            return raw
        s = str(raw).strip()

        # Formato 'Ene 1/26' o 'Ene 15/2026'
        m_mes = re.match(r"^([A-Za-z]{3})\s+(\d{1,2})/(\d{2,4})$", s)
        if m_mes:
            mes_str = m_mes.group(1).lower()
            d = int(m_mes.group(2))
            y = int(m_mes.group(3))
            if y < 100:
                y += 2000
            m = cls._MESES_ES.get(mes_str[:3], 1)
            try:
                return date(y, m, d)
            except ValueError:
                return None

        # Formato '1/01' o '15/01' (día/mes sin año)
        m_dia = re.match(r"^(\d{1,2})/(\d{1,2})$", s)
        if m_dia:
            d = int(m_dia.group(1))
            m = int(m_dia.group(2))
            try:
                return date(anio_default, m, d)
            except ValueError:
                return None

        parsed = parse_date(s)
        if parsed:
            return parsed
        return cls._parse_fecha_en_texto(s)

    @classmethod
    def _parse_fecha_en_texto(cls, texto: str) -> Optional[date]:
        match = _RE_FECHA.search(texto)
        if not match:
            return None
        gd = match.groupdict()
        try:
            if gd.get("y2"):
                y, m, d = int(gd["y2"]), int(gd["m2"]), int(gd["d2"])
            else:
                d, m, y = int(gd["d"]), int(gd["m"]), int(gd["y"])
                if y < 100:
                    y += 2000
            return date(y, m, d)
        except (TypeError, ValueError):
            return None

    @staticmethod
    def _parse_monto(raw) -> Optional[Decimal]:
        if raw is None or raw == "":
            return None
        if isinstance(raw, (int, float, Decimal)):
            try:
                val = Decimal(str(raw))
                return val if val > 0 else None
            except InvalidOperation:
                return None
        return _parse_monto_str(str(raw).strip())


def _parse_monto_str(texto: str) -> Optional[Decimal]:
    if not texto:
        return None
    limpio = texto.replace("$", "").replace(" ", "").strip()
    if not limpio:
        return None
    if "," in limpio and "." in limpio:
        if limpio.rfind(",") > limpio.rfind("."):
            limpio = limpio.replace(".", "").replace(",", ".")
        else:
            limpio = limpio.replace(",", "")
    elif "," in limpio:
        partes = limpio.split(",")
        if len(partes[-1]) == 2:
            limpio = limpio.replace(".", "").replace(",", ".")
        else:
            limpio = limpio.replace(",", "")
    try:
        val = Decimal(limpio)
        return val if val > 0 else None
    except InvalidOperation:
        return None
