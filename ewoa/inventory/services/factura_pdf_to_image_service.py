"""Pre-extracción de texto e imagen desde un PDF para doble verificación con IA."""

from __future__ import annotations
from django.utils.translation import gettext as _

import base64
import io
import logging
from typing import Optional

from django.core.files.uploadedfile import UploadedFile

logger = logging.getLogger(__name__)

_DEFAULT_DPI = 200  # resolución para Vision API; mayor = mejor lectura en FE


class FacturaPdfProcesamientoError(Exception):
    """El PDF no se pudo abrir o convertir para lectura con IA."""

    def __init__(self, mensaje: str):
        self.mensaje = mensaje
        super().__init__(mensaje)


class FacturaPdfToImageService:
    """
    Extrae texto nativo y renderiza la primera página de un PDF como PNG base64.

    El texto se pasa a la Vision API como contexto adicional para que la IA
    pueda corroborar y corregir lo que ve en la imagen (doble verificación).
    """

    @staticmethod
    def procesar_pdf(archivo: UploadedFile) -> tuple[str, Optional[str]]:
        """
        Retorna ``(imagen_base64_png, texto_crudo)`` de la primera página del PDF.

        ``texto_crudo`` puede ser ``None`` si el PDF no tiene texto extraíble (ej. imagen escaneada).

        Raises:
            FacturaPdfProcesamientoError: PDF inválido, vacío, protegido o ilegible.
            RuntimeError: pymupdf no instalado.
        """
        try:
            import pymupdf
        except ImportError as exc:
            raise RuntimeError(
                "pymupdf no está instalado. Agréguelo a requirements/base.txt."
            ) from exc

        nombre_archivo = archivo.name or "factura.pdf"
        archivo.seek(0)
        contenido = archivo.read()
        archivo.seek(0)

        if not contenido:
            raise FacturaPdfProcesamientoError(_("El archivo PDF está vacío."))

        try:
            doc = pymupdf.open(stream=contenido, filetype="pdf")
        except pymupdf.FileDataError as exc:
            logger.warning(
                "PDF inválido o corrupto para lectura IA (%s): %s",
                nombre_archivo,
                exc,
            )
            raise FacturaPdfProcesamientoError(
                "El archivo no es un PDF válido o está dañado."
            ) from exc
        except Exception as exc:
            logger.exception(
                "Error inesperado al abrir PDF para lectura IA (%s)",
                nombre_archivo,
            )
            raise FacturaPdfProcesamientoError(
                "No se pudo abrir el PDF. Verifique el archivo e intente de nuevo."
            ) from exc

        try:
            if doc.needs_pass:
                raise FacturaPdfProcesamientoError(
                    "El PDF está protegido con contraseña. "
                    "Suba una versión sin protección."
                )

            if doc.is_repaired:
                logger.warning(
                    "PDF abierto con reparación automática (%s). "
                    "Puede contener errores estructurales.",
                    nombre_archivo,
                )

            if doc.page_count == 0:
                raise FacturaPdfProcesamientoError(_("El PDF no contiene páginas."))

            pagina = doc[0]

            texto_crudo: Optional[str] = None
            texto = pagina.get_text().strip()
            if texto:
                texto_crudo = texto

            mat = pymupdf.Matrix(_DEFAULT_DPI / 72, _DEFAULT_DPI / 72)
            pixmap = pagina.get_pixmap(matrix=mat, alpha=False)

            buffer = io.BytesIO(pixmap.tobytes("png"))
            imagen_base64 = base64.b64encode(buffer.getvalue()).decode("utf-8")

            return imagen_base64, texto_crudo
        except FacturaPdfProcesamientoError:
            raise
        except Exception as exc:
            logger.exception(
                "Error al renderizar PDF para lectura IA (%s)",
                nombre_archivo,
            )
            raise FacturaPdfProcesamientoError(
                "No se pudo convertir el PDF a imagen. "
                "Intente con una foto (JPG/PNG) del documento."
            ) from exc
        finally:
            doc.close()
