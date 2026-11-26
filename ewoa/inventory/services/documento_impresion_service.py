"""Servicio para la impresión de documentos de inventario usando WeasyPrint.

Genera PDFs desde templates HTML reutilizables.
"""

# pylint: disable=too-many-arguments,too-many-locals,too-many-return-statements
# pylint: disable=broad-exception-caught,logging-fstring-interpolation,unused-variable
# pylint: disable=protected-access,redefined-outer-name,reimported

import base64
import logging
import math
import os
import socket
from collections import defaultdict
from decimal import Decimal
from io import BytesIO
from typing import Any, Dict, List, Optional, Tuple

import qrcode
import usb.core
import usb.util
from django.db import connections, transaction
from django.db.models import ObjectDoesNotExist
from django.http import FileResponse, HttpResponse
from django.template.loader import render_to_string
from django.utils import timezone
from django.utils.translation import gettext as _
from escpos.printer import Network, Serial, Usb
from num2words import num2words
from weasyprint import HTML

from ewoa.core.models.configuracion_general import ConfiguracionGeneral
from ewoa.core.services.suscriptor_empresa_responsabilidades_impresion import (
    listar_codigos_responsabilidades_empresa,
    texto_responsabilidades_impresion,
)
from ewoa.core.utils.exporter_excel_pdf import get_logo_por_defecto
from ewoa.core.utils.s3_logo_empresa import get_logo_empresa_for_pdf
from ewoa.inventory.constants.documento_constants import (
    FORMATOS_IMPRESION_SIN_OBS_ITEM_EN_DESCRIPCION,
    PIE_REPRESENTACION_FACTURA_VENTA_ELECTRONICA,
    PIE_SOFTWARE_OCEANIC_FACTURA_VENTA_ELECTRONICA,
)
from ewoa.inventory.constants.tipo_documento_constants import TipoDocumentoConstants
from ewoa.inventory.errors.errores_documento import (
    DocumentoImpresionTirillaError,
    DocumentoNotFoundError,
)
from ewoa.inventory.models.documentos import Documento, DocumentoImpresion
from ewoa.inventory.models.forma_pago import ValoresMetodoDePagoDian
from ewoa.inventory.models.resoluciones import Resolucion
from ewoa.inventory.services.forma_pago_plazo_utils import max_dias_plazo_forma_pago
from ewoa.inventory.utils.nit_dv import calcular_dv_nit
from ewoa.inventory.utils.resolucion_dian_texto import format_texto_resolucion_dian
from ewoa.utils.formatters import formato_colombiano
from ewoa.utils.request_language import translation_override_for_request

# PNG 1x1 transparente (fallback si falla la generación del QR).
_QR_PNG_BASE64_FALLBACK = (
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk"
    "+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg=="
)

logger = logging.getLogger(__name__)


class _ProductoDescripcionObservacionImpresion:
    """
    Delega al producto salvo `descripcion` (nombre + observación en carta).
    """

    __slots__ = ("_producto", "descripcion")

    def __init__(self, producto, descripcion: str):
        self._producto = producto
        self.descripcion = descripcion

    def __getattr__(self, name: str):
        return getattr(self._producto, name)


class DocumentoImpresionService:
    """Servicio principal para la impresión de documentos.

    Usa WeasyPrint y templates HTML para generar PDFs profesionales.
    """

    @classmethod
    def imprimir_documento(
        cls,
        documento_id: int,
        request,
        variante: str = "ESTANDAR",
        formato_override: Optional[str] = None,
        informe: Optional[str] = None,
    ) -> FileResponse:
        """Genera e imprime un documento en formato PDF.

        Args:
            documento_id: ID del documento a imprimir
            request: Request de Django (para obtener usuario y empresa)
            variante: Variante del documento (no usado actualmente)
            formato_override: Formato específico a usar (no usado actualmente)
            informe: Tipo de informe (opcional, para compatibilidad con la vista)

        Returns:
            FileResponse con el PDF generado

        Raises:
            DocumentoNotFoundError: Si el documento no existe
        """
        try:
            documento = (
                Documento.objects.select_related(
                    "tipo_de_documento",
                    "tercero",
                    "forma_de_pago",
                    "forma_de_pago__medio_pago_dian",
                    "vendedor",
                    "despacho_ciudad",
                    "domiciliario",
                    "mesa__seccion_bodega__bodega",
                )
                .prefetch_related(
                    "documentos_pagos__forma_pago__medio_pago_dian",
                )
                .get(id=documento_id)
            )
        except Documento.DoesNotExist as exc:
            raise DocumentoNotFoundError() from exc

        with translation_override_for_request(request):
            return cls._imprimir_documento_con_contexto(documento, request)

    @classmethod
    def _imprimir_documento_con_contexto(
        cls, documento: Documento, request
    ) -> FileResponse:
        context = cls._preparar_contexto(documento, request)
        cls._current_format = context.get("formato", "carta")

        if cls._current_format == "tirilla_impresora":
            return cls._imprimir_tirilla_impresora(documento, request, context)

        # Si es formato de tirilla/precuenta/comprobante, generar PDF de tirilla
        if cls._current_format in (
            "tirilla_pdf",
            "precuenta_pdf",
            "comprobante_pago_pdf",
        ):
            return cls._imprimir_tirilla_pdf(documento, request, context)

        template_name = cls._template_html_impresion(documento)

        # Renderizar HTML

        html_string = render_to_string(template_name, context)
        cls._registrar_impresion(documento, request.user)

        return cls.renderizar_html(
            html_string,
            request,
            f"documento_{documento.prefijo}{documento.numero_documento}",
        )

    @classmethod
    def renderizar_html(
        cls, html_string: str, request, nombre_archivo: str
    ) -> FileResponse:
        try:
            pdf_bytes = HTML(string=html_string).write_pdf()
        except Exception:
            logger.exception("Error al renderizar HTML a PDF")
            raise

        response = FileResponse(BytesIO(pdf_bytes), content_type="application/pdf")
        response["Content-Disposition"] = f'inline; filename="{nombre_archivo}.pdf"'
        return response

    @classmethod
    def obtener_pdf_bytes(
        cls,
        documento_id: int,
        request,
    ) -> Tuple[bytes, str]:
        """Obtiene los bytes del PDF de un documento sin crear un FileResponse.

        Args:
            documento_id: ID del documento a imprimir
            request: Request de Django (para obtener usuario y empresa)

        Returns:
            tuple: (bytes del PDF, nombre del archivo)

        Raises:
            DocumentoNotFoundError: Si el documento no existe
        """
        try:
            documento = (
                Documento.objects.select_related(
                    "tipo_de_documento",
                    "tercero",
                    "forma_de_pago",
                    "forma_de_pago__medio_pago_dian",
                    "vendedor",
                    "despacho_ciudad",
                    "domiciliario",
                    "mesa__seccion_bodega__bodega",
                )
                .prefetch_related(
                    "documentos_pagos__forma_pago__medio_pago_dian",
                )
                .get(id=documento_id)
            )
        except Documento.DoesNotExist as exc:
            raise DocumentoNotFoundError() from exc

        with translation_override_for_request(request):
            context = cls._preparar_contexto(documento, request)
            cls._current_format = context.get("formato", "carta")

            if cls._current_format == "tirilla_impresora":
                raise ValueError(
                    "No se puede obtener PDF de formato tirilla_impresora. "
                    "Use formato tirilla_pdf."
                )

            template_name = cls._template_html_impresion(documento)
            html_string = render_to_string(template_name, context)
            pdf_bytes = HTML(string=html_string).write_pdf()
            cls._registrar_impresion(documento, request.user)

        # Generar nombre del archivo
        numero_completo = f"{documento.prefijo}-{documento.numero_documento}"
        nombre_archivo = f"documento_{numero_completo}.pdf"

        return pdf_bytes, nombre_archivo

    @classmethod
    def _imprimir_tirilla_pdf(
        cls, documento: Documento, request, context: Dict
    ) -> FileResponse:
        """Genera la tirilla como PDF para descarga/visualización.

        Args:
            documento: Documento a imprimir
            request: Request de Django
            context: Contexto ya preparado con todos los datos

        Returns:
            FileResponse con el PDF de la tirilla
        """
        template_name = cls._template_html_impresion(documento)
        html_string = render_to_string(template_name, context)

        # Generar PDF con WeasyPrint
        pdf_bytes = HTML(string=html_string).write_pdf()

        # Registrar impresión
        cls._registrar_impresion(documento, request.user)

        # Retornar FileResponse como PDF
        numero_completo = f"{documento.prefijo}{documento.numero_documento}"
        response = FileResponse(BytesIO(pdf_bytes), content_type="application/pdf")
        response["Content-Disposition"] = (
            f'inline; filename="tirilla_{numero_completo}.pdf"'
        )

        return response

    @classmethod
    def _conectar_impresora_escpos_usb(cls):
        try:
            devices = usb.core.find(find_all=True)
            for device in devices:
                try:
                    vendor_id = device.idVendor
                    product_id = device.idProduct
                    printer = Usb(vendor_id, product_id)
                    logger.info(f"Impresora USB encontrada: {vendor_id}:{product_id}")
                    return printer
                except Exception as e:
                    logger.debug(
                        f"Error al conectar USB {vendor_id}:{product_id}: {str(e)}"
                    )
                    continue
        except Exception as e:
            logger.debug(f"Error al buscar dispositivos USB: {str(e)}")
        return None

    @classmethod
    def _conectar_impresora_escpos_serial(cls):
        try:
            printer = Serial(devfile="/dev/ttyUSB0", baudrate=9600)
            logger.info("Impresora Serial encontrada en /dev/ttyUSB0")
            return printer
        except Exception as e:
            logger.debug(f"Error al conectar Serial /dev/ttyUSB0: {str(e)}")
        try:
            for port in ["/dev/ttyUSB1", "/dev/ttyS0", "/dev/ttyS1"]:
                try:
                    printer = Serial(devfile=port, baudrate=9600)
                    logger.info(f"Impresora Serial encontrada en {port}")
                    return printer
                except Exception as e:
                    logger.debug(f"Error al conectar Serial {port}: {str(e)}")
                    continue
        except Exception as e:
            logger.debug(f"Error al buscar puertos Serial: {str(e)}")
        return None

    @classmethod
    def _conectar_impresora_escpos_network(cls):
        ip_impresora = os.getenv("IMPRESORA_IP", None)
        ip_list = []
        if ip_impresora:
            ip_list.append(ip_impresora)
        ip_list.extend(["192.168.1.100", "192.168.0.100", "10.0.0.100"])
        for ip in ip_list:
            try:
                sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
                sock.settimeout(2)
                result = sock.connect_ex((ip, 9100))
                sock.close()
                if result == 0:
                    printer = Network(ip)
                    logger.info(f"Impresora de red encontrada en {ip}")
                    return printer
                logger.debug(f"Puerto 9100 cerrado en {ip}")
            except socket.timeout:
                logger.debug(f"Timeout al verificar conectividad con {ip}")
                continue
            except socket.gaierror:
                logger.debug(f"Error de resolución de nombre para {ip}")
                continue
            except Exception as e:
                logger.debug(f"Error al conectar con impresora de red {ip}: {str(e)}")
                continue
        return None

    @classmethod
    def _resolver_impresora_escpos(cls):
        printer = cls._conectar_impresora_escpos_usb()
        if printer is not None:
            return printer
        printer = cls._conectar_impresora_escpos_serial()
        if printer is not None:
            return printer
        return cls._conectar_impresora_escpos_network()

    @classmethod
    def _escpos_imprimir_encabezado_tirilla(
        cls, printer, empresa: Dict, context: Dict, documento: Documento
    ) -> None:
        adquiriente = context.get("adquiriente", {})
        printer.set(font="a", width=1, height=1, density=9)
        printer.text("\n")
        printer.set(align="center", font="b", width=2, height=2)
        printer.text(f"{empresa.get('razon_social', 'Oceanic')}\n")
        printer.set(align="center", font="a", width=1, height=1)
        printer.text(f"{empresa.get('nit', 'N/A')}\n")
        printer.text("SIN VALOR FISCAL\n")
        printer.text(f"{empresa.get('direccion', 'N/A')}\n")
        printer.text("-" * 32 + "\n\n")
        printer.set(align="left", font="a", width=1, height=1)
        titulo_doc = (
            f"{context.get('titulo_documento_impresion') or 'Factura de Venta'}\n"
        )
        printer.text(titulo_doc)
        printer.text(f"Número: {documento.prefijo}-{documento.numero_documento}\n")
        fecha_doc = getattr(documento, "fecha", None)
        if fecha_doc:
            printer.text(f"Fecha: {fecha_doc.strftime('%d/%m/%Y')}\n")
        else:
            printer.text("Fecha: -\n")
        printer.text("-" * 32 + "\n\n")
        printer.text(f"Cliente: {adquiriente.get('razon_social', 'N/A')}\n")
        printer.text(f"NIT: {adquiriente.get('identificacion', 'N/A')}\n")
        printer.text(f"Dir: {adquiriente.get('direccion', 'N/A')}\n")
        printer.text("-" * 32 + "\n\n")

    @classmethod
    def _escpos_imprimir_items_tirilla(cls, printer, items: List) -> None:
        printer.set(font="a", width=1, height=1)
        for item in items:
            producto = item.get("producto", {})
            descripcion = (
                getattr(producto, "descripcion", "-")
                if hasattr(producto, "descripcion")
                else "-"
            )
            cantidad = item.get("cantidad_fmt", "0")
            precio_unit = item.get("precio_unitario_fmt", "0")
            total = item.get("tot_gran_total_fmt", "0")
            printer.text(f"{cantidad} x {descripcion[:20]}\n")
            printer.text(f"   ${precio_unit} = ${total}\n")
        printer.text("-" * 32 + "\n\n")

    @classmethod
    def _escpos_imprimir_impuestos_tirilla(cls, printer, impuestos: List) -> None:
        for imp in impuestos:
            if imp.get("total", 0) > 0:
                printer.text(f"{imp.get('nombre', '')}: ${imp.get('total_fmt', '0')}\n")

    @classmethod
    def _escpos_imprimir_retenciones_tirilla(cls, printer, context: Dict) -> None:
        for ret in context.get("retenciones") or []:
            total = ret.get("total") or 0
            if total <= 0:
                continue
            nombre = ret.get("nombre") or "Retención"
            printer.text(f"{nombre}: ${ret.get('total_fmt', '0')}\n")

    @classmethod
    def _escpos_imprimir_bolsas_tirilla(cls, printer, bolsas_ctx: Dict) -> None:
        if not bolsas_ctx.get("activo"):
            return
        printer.text(
            f"{bolsas_ctx.get('etiqueta', 'Bolsas')}: "
            f"${bolsas_ctx.get('valor_fmt', '0')}\n"
        )

    @staticmethod
    def _escpos_texto_campo_tirilla(printer, etiqueta: str, valor) -> None:
        if valor:
            printer.text(f"{etiqueta}: {valor}\n")

    @classmethod
    def _escpos_imprimir_lineas_domicilio_tirilla(
        cls, printer, domicilio_ctx: Dict
    ) -> None:
        if not domicilio_ctx.get("activo"):
            return
        if domicilio_ctx.get("monto_fmt"):
            printer.text(
                f"{domicilio_ctx.get('etiqueta', 'Domicilio')}: "
                f"${domicilio_ctx.get('monto_fmt')}\n"
            )
        if not domicilio_ctx.get("tiene_datos"):
            return
        printer.text("DOMICILIO\n")
        for clave, etiqueta in (
            ("nombre", "Nombre"),
            ("telefono", "Tel"),
            ("direccion", "Dir"),
            ("domiciliario", "Domiciliario"),
            ("observacion", "Obs"),
        ):
            cls._escpos_texto_campo_tirilla(printer, etiqueta, domicilio_ctx.get(clave))

    @classmethod
    def _escpos_imprimir_totales_y_cargos_tirilla(cls, printer, context: Dict) -> None:
        totals = context.get("documento_totales_fmt", {})
        printer.text(f"SUBTOTAL: ${totals.get('subtotal', '0')}\n")
        cls._escpos_imprimir_impuestos_tirilla(printer, context.get("impuestos", []))
        cls._escpos_imprimir_retenciones_tirilla(printer, context)
        cls._escpos_imprimir_bolsas_tirilla(
            printer, context.get("bolsas_tirilla") or {}
        )
        cls._escpos_imprimir_lineas_domicilio_tirilla(
            printer, context.get("domicilio_tirilla") or {}
        )
        printer.set(font="b", width=2, height=2)
        printer.text(f"TOTAL: ${totals.get('tot_gran_total', '0')}\n")
        printer.set(font="a", width=1, height=1)
        printer.text("-" * 32 + "\n\n")

    @classmethod
    def _escpos_imprimir_pago_propina_tirilla(cls, printer, context: Dict) -> None:
        medios_pago = context.get("medios_pago", [{}])
        medio_pago = medios_pago[0] if medios_pago else {}
        etiqueta = medio_pago.get("etiqueta_resumen") or medio_pago.get("metodo", "N/A")
        printer.text(f"Pago: {etiqueta}\n")
        propina_ctx = context.get("propina_tirilla") or {}
        if propina_ctx.get("activo"):
            printer.text(f"Propina: ${propina_ctx.get('valor_fmt', '0')}\n")
            printer.text(
                f"Total c/propina: ${propina_ctx.get('total_con_propina_fmt', '0')}\n"
            )
        printer.text("-" * 32 + "\n\n")

    @classmethod
    def _escpos_imprimir_cufe_y_qr_tirilla(
        cls, printer, context: Dict, cufe: str
    ) -> None:
        if not context.get("es_documento_electronico"):
            return
        printer.set(align="center", font="a", width=1, height=1)
        printer.text(f"CUFE:\n{cufe or '-'}\n\n")
        qr_base64 = context.get("qr_base64")
        if qr_base64:
            try:
                from PIL import Image

                qr_image = Image.open(BytesIO(base64.b64decode(qr_base64)))
                printer.image(qr_image)
            except Exception as e:
                logger.debug(f"Error al imprimir QR: {str(e)}")
                printer.text("[QR Code]\n")
        printer.text("\n" * 2)

    @classmethod
    def _escpos_imprimir_pie_tirilla(cls, printer, context: Dict) -> None:
        printer.set(align="center", font="a", width=1, height=1)
        if context.get("es_factura_venta_electronica"):
            printer.text(f"{PIE_REPRESENTACION_FACTURA_VENTA_ELECTRONICA}\n")
            printer.text(f"{PIE_SOFTWARE_OCEANIC_FACTURA_VENTA_ELECTRONICA}\n")
        elif context.get("es_documento_electronico"):
            titulo = context.get("titulo_documento_impresion", "Documento Electrónico")
            printer.text(f"Representación Gráfica de {titulo}\n")
            printer.text("Software Empresarial Oceanic\n")
            printer.text("https://oceanicsa.com/\n")
        else:
            printer.text("Representación Gráfica\n")
            printer.text("Software Empresarial Oceanic\n")
            printer.text("https://oceanicsa.com/\n")
        printer.text("\n" * 3)

    @classmethod
    def _imprimir_cuerpo_tirilla_escpos(
        cls, printer, documento: Documento, context: Dict
    ):
        empresa = context.get("empresa", {})
        items = context.get("items", [])
        cufe = context.get("cufe", "-")
        cls._escpos_imprimir_encabezado_tirilla(printer, empresa, context, documento)
        cls._escpos_imprimir_items_tirilla(printer, items)
        cls._escpos_imprimir_totales_y_cargos_tirilla(printer, context)
        cls._escpos_imprimir_pago_propina_tirilla(printer, context)
        cls._escpos_imprimir_cufe_y_qr_tirilla(printer, context, cufe)
        cls._escpos_imprimir_pie_tirilla(printer, context)

    @classmethod
    def _imprimir_tirilla_impresora(
        cls, documento: Documento, request, context: Dict
    ) -> HttpResponse:
        """Genera la tirilla en formato ESC/POS para impresoras térmicas.

        Args:
            documento: Documento a imprimir
            request: Request de Django
            context: Contexto ya preparado con todos los datos

        Returns:
            FileResponse con los datos ESC/POS generados
        """
        numero_completo = f"{documento.prefijo}{documento.numero_documento}"

        try:
            printer = cls._resolver_impresora_escpos()

            if printer is None:
                # NO hacer fallback a PDF, lanzar excepción
                cls._registrar_impresion(documento, request.user)
                error_msg = (
                    f"No se encontró ninguna impresora térmica ESC/POS conectada "
                    f"para imprimir la tirilla {numero_completo}"
                )
                logger.warning(error_msg)
                raise DocumentoImpresionTirillaError(
                    mensaje=error_msg,
                    solucion="Verifique que la impresora esté conectada (USB/Serial)",
                )

            cls._imprimir_cuerpo_tirilla_escpos(printer, documento, context)
            printer.cut()

            # Cerrar conexión
            printer.close()

            # Registrar impresión
            cls._registrar_impresion(documento, request.user)

            # Retornar respuesta HTTP simple indicando éxito
            logger.info(f"Tirilla impresa exitosamente: {numero_completo}")
            return HttpResponse(
                f"Tirilla impresa exitosamente: {numero_completo}",
                content_type="text/plain",
            )

        except DocumentoImpresionTirillaError:
            # Re-lanzar excepciones de impresión de tirilla tal cual
            raise
        except Exception as e:
            # Capturar cualquier otro error durante la impresión
            error_msg = f"Error al imprimir la tirilla {numero_completo}: {str(e)}"
            logger.error(error_msg, exc_info=True)
            cls._registrar_impresion(documento, request.user)
            # Convertir a excepción de impresión de tirilla
            raise DocumentoImpresionTirillaError(
                mensaje=error_msg,
                solucion=(
                    "Verifique que la impresora esté conectada y configurada "
                    "correctamente. Si el problema persiste, contacte al "
                    "administrador del sistema."
                ),
            ) from e

    @staticmethod
    def _bloque_impuestos_alto_tirilla_pos_mm(impuestos_count: int) -> float:
        if impuestos_count <= 0:
            return 0
        return max(5 + 7 + impuestos_count * 4.5, 3 + impuestos_count * 3.5)

    @staticmethod
    def _bloque_retenciones_alto_tirilla_pos_mm(retenciones_count: int) -> float:
        """
        Cabecera + filas del bloque Retenciones (misma lógica que impuestos).
        """
        if retenciones_count <= 0:
            return 0
        return max(5 + 7 + retenciones_count * 4.5, 3 + retenciones_count * 3.5)

    @staticmethod
    def _campos_texto_domicilio_tirilla(documento: Documento) -> dict:
        domiciliario_obj = getattr(documento, "domiciliario", None)
        domiciliario = (
            (getattr(domiciliario_obj, "nombre", None) or "").strip()
            if domiciliario_obj is not None
            else ""
        )
        return {
            "nombre": (getattr(documento, "domicilio_nombre", None) or "").strip(),
            "telefono": (getattr(documento, "domicilio_telefono", None) or "").strip(),
            "direccion": (
                getattr(documento, "domicilio_direccion", None) or ""
            ).strip(),
            "observacion": (
                getattr(documento, "domicilio_observacion", None) or ""
            ).strip(),
            "domiciliario": domiciliario,
        }

    @classmethod
    def _calcular_alto_tirilla_pos_mm(
        cls,
        *,
        items_count: int,
        impuestos_count: int,
        retenciones_count: int,
        tiene_descuento: bool,
        es_documento_electronico: bool = False,
        lineas_cargos_cabecera: int = 0,
    ) -> int:
        """Alto del **page box** para tirilla/precuenta (valor en ``@page size``).

        WeasyPrint no trata bien ``height: auto``; hay que fijar la altura. El cálculo
        desglosa el contenido entre márgenes (pie OCEANIC incluido) y **suma los
        márgenes verticales** de la plantilla POS, porque el cuerpo solo dispone de
        ``alto_página - margen_sup - margen_inf``.

        Si el alto del page box es menor que contenido + márgenes, el bloque total/pie
        (``page-break-inside: avoid``) puede saltar a una 2ª página con hueco debajo
        en la 1ª.

        El **ancho** del rollo es el fijo de configuración; el **largo** no tiene tope
        arbitrario: crece con el contenido estimado + márgenes ``@page`` + un margen
        inferior tras el pie (tirilla continua).
        """
        # Coincide con precuenta_pos_80mm.html / informe_ventas_pos_80mm.html /
        # cuadre_caja_pos.html:
        #   @page { margin: 3mm 4mm; }
        margen_vertical_pagina_mm = 6
        # Blanco después del último tramo (pie), debajo del texto útil.
        margen_tras_ultimo_bloque_mm = 20

        # Zona útil (entre márgenes). Valores afinados a precuentas reales (pocas líneas
        # + cabecera compacta): cifras mayores generaban ~50–60 % de página en blanco.
        # Colchón final + márgenes @page siguen evitando cortar total/pie a otra página.
        cabecera_mm = 60
        if not es_documento_electronico:
            # Sin bloque resolución DIAN en cabecera (solo documentos electrónicos).
            cabecera_mm -= 14
        bloque_cufe_qr_mm = 0
        if es_documento_electronico:
            bloque_cufe_qr_mm = 22 + (4 * max(0, impuestos_count))
        tabla_head_mm = 6
        # Por fila: una línea típica + un poco de margen si el producto hace wrap.
        mm_por_fila_item = 8.5
        bloque_resumen_tras_tabla_mm = 9
        bloque_impuestos_mm = cls._bloque_impuestos_alto_tirilla_pos_mm(impuestos_count)
        bloque_retenciones_mm = cls._bloque_retenciones_alto_tirilla_pos_mm(
            retenciones_count
        )
        bloque_total_mm = 11 + (6 if tiene_descuento else 0) + 8
        bloque_cargos_cabecera_mm = max(0, lineas_cargos_cabecera) * 5
        bloque_footer_mm = 8
        # Colchón por fuentes / redondeo (margen fino: margen_tras_ultimo_bloque_mm).
        colchon_render_mm = 3

        if items_count <= 0:
            bloque_sin_lineas_mm = 14
            contenido_entre_margenes_mm = (
                cabecera_mm
                + bloque_sin_lineas_mm
                + bloque_total_mm
                + bloque_cargos_cabecera_mm
                + bloque_footer_mm
                + bloque_retenciones_mm
                + bloque_cufe_qr_mm
                + colchon_render_mm
            )
        else:
            contenido_entre_margenes_mm = (
                cabecera_mm
                + tabla_head_mm
                + items_count * mm_por_fila_item
                + bloque_resumen_tras_tabla_mm
                + bloque_impuestos_mm
                + bloque_total_mm
                + bloque_cargos_cabecera_mm
                + bloque_footer_mm
                + bloque_retenciones_mm
                + bloque_cufe_qr_mm
                + colchon_render_mm
            )

        alto_page_box_mm = int(
            round(
                contenido_entre_margenes_mm
                + margen_vertical_pagina_mm
                + margen_tras_ultimo_bloque_mm
            )
        )
        # Muy bajo puede cortar el pie.
        alto_min_absoluto_mm = 102
        return max(alto_min_absoluto_mm, alto_page_box_mm)

    @classmethod
    def _calcular_alto_tirilla_cuadre_caja_pos_mm(
        cls,
        *,
        formas_cuadre_count: int,
        mostrar_totales_recibos_ingreso: bool = True,
        mostrar_totales_recibos_egreso: bool = True,
    ) -> int:
        """Alto del **page box** para la tirilla de cuadre de caja POS.

        Misma convención que ``_calcular_alto_tirilla_pos_mm`` (márgenes ``@page``
        3mm/4mm, pie OCEANIC, colchón inferior).
        """
        margen_vertical_pagina_mm = 6
        # Un poco más de colchón para evitar que el footer salte a otra página
        # cuando el bloque de totales crece (base final efectivo + desglose).
        margen_tras_ultimo_bloque_mm = 28
        cabecera_mm = 50
        mm_por_forma = 20
        # Totales actuales en cuadre_caja_pos.html:
        # - Total facturación
        # - [opcional] total recibos ingreso/egreso
        # - Base inicial, FV, NC, recibos ingreso, recibos egreso, base final
        # - Total cierre neto
        lineas_totales = (
            8
            + int(mostrar_totales_recibos_ingreso)
            + int(mostrar_totales_recibos_egreso)
        )
        bloque_totales_mm = max(16, 12 + lineas_totales * 6)
        bloque_footer_mm = 14
        colchon_render_mm = 3
        contenido_entre_margenes_mm = (
            cabecera_mm
            + max(0, formas_cuadre_count) * mm_por_forma
            + bloque_totales_mm
            + bloque_footer_mm
            + colchon_render_mm
        )
        alto_page_box_mm = int(
            round(
                contenido_entre_margenes_mm
                + margen_vertical_pagina_mm
                + margen_tras_ultimo_bloque_mm
            )
        )
        alto_min_absoluto_mm = 102
        return max(alto_min_absoluto_mm, alto_page_box_mm)

    @classmethod
    def contexto_tirilla_pos_cuadre_caja(
        cls,
        *,
        formas_cuadre_count: int,
        mostrar_totales_recibos_ingreso: bool = True,
        mostrar_totales_recibos_egreso: bool = True,
    ) -> Dict[str, Any]:
        """
        Ancho/tipografía/alto de página para ``cuadre_caja_pos.html`` (como precuenta).
        """
        ancho_impresora_pos_mm = ConfiguracionGeneral.pos_ancho_impresora_mm()
        ancho_impresion_util_mm = ConfiguracionGeneral.pos_ancho_impresion_util_mm()
        precuenta_tipografia = cls._tipografia_tirilla_pos(ancho_impresion_util_mm)
        alto_tirilla_pos_mm = cls._calcular_alto_tirilla_cuadre_caja_pos_mm(
            formas_cuadre_count=formas_cuadre_count,
            mostrar_totales_recibos_ingreso=mostrar_totales_recibos_ingreso,
            mostrar_totales_recibos_egreso=mostrar_totales_recibos_egreso,
        )
        return {
            "ancho_impresora_pos_mm": ancho_impresora_pos_mm,
            "ancho_impresion_util_mm": ancho_impresion_util_mm,
            "precuenta_tipografia": precuenta_tipografia,
            "alto_tirilla_pos_mm": alto_tirilla_pos_mm,
        }

    @classmethod
    def contexto_tirilla_pos_tirilla_cierre(
        cls,
        *,
        alto_tirilla_pos_mm: int,
    ) -> Dict[str, Any]:
        """
        Ancho/tipografía y alto total (varios días en un solo PDF continuo).
        """
        ancho_impresora_pos_mm = ConfiguracionGeneral.pos_ancho_impresora_mm()
        ancho_impresion_util_mm = ConfiguracionGeneral.pos_ancho_impresion_util_mm()
        precuenta_tipografia = cls._tipografia_tirilla_pos(ancho_impresion_util_mm)
        alto = max(400, int(alto_tirilla_pos_mm))
        return {
            "ancho_impresora_pos_mm": ancho_impresora_pos_mm,
            "ancho_impresion_util_mm": ancho_impresion_util_mm,
            "precuenta_tipografia": precuenta_tipografia,
            "alto_tirilla_pos_mm": alto,
        }

    @classmethod
    def contexto_tirilla_pos_altura_lineas(
        cls,
        *,
        lineas_estimadas: int,
        alto_min_mm: int = 95,
        colchon_mm: float = 24.0,
        margenes_verticales_mm: float = 6.0,
        alto_max_mm: int = 3000,
    ) -> Dict[str, Any]:
        """
        Ancho, tipografía y alto de página para informes POS tipo listado (tirilla),
        estimando altura a partir de líneas de texto (misma idea que consecutivos
        faltantes).
        """
        ancho_impresora_pos_mm = ConfiguracionGeneral.pos_ancho_impresora_mm()
        ancho_impresion_util_mm = ConfiguracionGeneral.pos_ancho_impresion_util_mm()
        precuenta_tipografia = cls._tipografia_tirilla_pos(ancho_impresion_util_mm)
        body_raw = precuenta_tipografia.get("body") or "8pt"
        try:
            body_pt = float(str(body_raw).strip().lower().replace("pt", "") or "8")
        except (TypeError, ValueError):
            body_pt = 8.0
        line_height_mm = body_pt * 0.3528 * 1.35
        lineas = max(1, int(lineas_estimadas))
        alto = int(
            math.ceil((lineas * line_height_mm) + margenes_verticales_mm + colchon_mm)
        )
        alto = max(alto_min_mm, min(alto, alto_max_mm))
        return {
            "ancho_impresora_pos_mm": ancho_impresora_pos_mm,
            "ancho_impresion_util_mm": ancho_impresion_util_mm,
            "precuenta_tipografia": precuenta_tipografia,
            "alto_tirilla_pos_mm": alto,
        }

    @staticmethod
    def _tipografia_precuenta_pos(
        ancho_util_mm: int,
        *,
        density_factor: float = 1.0,
    ) -> Dict[str, str]:
        """Escala tipográfica para precuenta POS según ancho útil del rollo.

        El diseño base corresponde a ~72mm útiles (rollo 80mm). Por debajo se reduce la
        letra para que quepa; por encima el ancho del PDF crece pero el tamaño de letra
        no se dispara (evita texto gigante en rollos anchos, p. ej. 200mm).
        """
        ref_util = 72.0
        ratio = float(ancho_util_mm) / ref_util
        if ratio < 1.0:
            s = max(0.55, ratio)
        else:
            s = 1.0
        s *= max(0.5, min(float(density_factor), 1.0))

        def pt(base: float) -> str:
            return f"{max(4.0, base * s):.2f}pt"

        def px(base: int) -> str:
            return f"{max(22, int(round(base * s)))}px"

        return {
            "escala": f"{s:.4f}",
            "body": pt(7),
            "small": pt(6),
            "xs": pt(5.5),
            "title": pt(8.5),
            "box_title": pt(9),
            "th": pt(6.5),
            "total_pay": pt(9),
            "kv": pt(7),
            "section_heading": pt(8),
            "client": pt(7),
            "tax": pt(6),
            "footer": pt(6),
            "logo_h": px(38),
            "pad_sm": f"{max(1, int(round(2 * s)))}px",
            "pad_block": f"{max(2, int(round(3 * s)))}px",
        }

    @staticmethod
    def _tipografia_tirilla_pos(ancho_util_mm: int) -> Dict[str, str]:
        """
        Tipografía más compacta que precuenta (solo tirillas / informes 80 mm).
        """
        return DocumentoImpresionService._tipografia_precuenta_pos(
            ancho_util_mm,
            density_factor=0.88,
        )

    @classmethod
    def _tipografia_comanda_pos(cls, ancho_util_mm: int) -> Dict[str, str]:
        """
        Tipografía ampliada para comandas de cocina (más legible que precuenta).
        """
        base = cls._tipografia_precuenta_pos(ancho_util_mm)
        factor = 1.35

        def bump_pt(value: str, extra: float = 0.0) -> str:
            raw = str(value).strip().lower().replace("pt", "")
            try:
                pt_val = float(raw)
            except (TypeError, ValueError):
                pt_val = 8.0
            return f"{max(6.0, (pt_val + extra) * factor):.2f}pt"

        return {
            **base,
            "body": bump_pt(base["body"]),
            "small": bump_pt(base["small"]),
            "title": bump_pt(base["title"], extra=1.5),
            "item": bump_pt(base["body"], extra=1.0),
            "mesa": bump_pt(base["title"]),
            "spacer": f"{max(8, int(round(12 * float(base['escala']))))}px",
            "line_height": "1.55",
        }

    @staticmethod
    def _codigo_unidad_medida_dian_producto(producto) -> str:
        """Código DIAN de unidad (literal art.

        617 ET) para representación gráfica.
        """
        if not producto:
            return ""
        unidad = getattr(producto, "unidad_medida", None)
        if not unidad:
            return ""
        dian = getattr(unidad, "dian_unidad", None)
        if dian:
            codigo = (getattr(dian, "codigo", None) or "").strip()
            if codigo:
                return codigo
        return (getattr(unidad, "codigo", None) or "").strip()

    @staticmethod
    def _descripcion_unidad_medida_dian_producto(producto) -> str:
        """Descripción DIAN de unidad para PDF/tirilla (art.

        617 ET).
        """
        if not producto:
            return ""
        unidad = getattr(producto, "unidad_medida", None)
        if not unidad:
            return ""
        dian = getattr(unidad, "dian_unidad", None)
        if dian:
            desc = (getattr(dian, "descripcion", None) or "").strip()
            if desc:
                return desc
        return (getattr(unidad, "descripcion", None) or "").strip()

    @classmethod
    def _etiqueta_unidad_medida_dian_impresion(cls, producto) -> str:
        """
        Texto de UM en impresión: descripción DIAN; si no hay, código.
        """
        desc = cls._descripcion_unidad_medida_dian_producto(producto)
        if desc:
            return desc
        return cls._codigo_unidad_medida_dian_producto(producto)

    @staticmethod
    def _cantidad_con_unidad_dian_fmt(cantidad_fmt: str, etiqueta_um_dian: str) -> str:
        if not etiqueta_um_dian:
            return cantidad_fmt
        return f"{cantidad_fmt} ({etiqueta_um_dian})"

    @classmethod
    def _completar_campos_linea_impresion(cls, fila: Dict) -> None:
        producto = fila.get("producto")
        codigo_um = cls._codigo_unidad_medida_dian_producto(producto)
        desc_um = cls._descripcion_unidad_medida_dian_producto(producto)
        fila["unidad_medida_dian_codigo"] = codigo_um
        fila["unidad_medida_dian_descripcion"] = desc_um or codigo_um
        cantidad_fmt = fila.get("cantidad_fmt")
        if not cantidad_fmt and fila.get("cantidad") is not None:
            cantidad_fmt = cls._formatear_cantidad_impresion(fila["cantidad"])
        etiqueta_um = desc_um or codigo_um
        fila["cantidad_unidad_dian_fmt"] = cls._cantidad_con_unidad_dian_fmt(
            cantidad_fmt or "0", etiqueta_um
        )

    @staticmethod
    def _resolver_almacen_descripcion_documento(documento: Documento) -> str:
        """Almacén/bodega del documento (misma regla que precuenta POS).

        Prioriza mesa → sección bodega; si no hay mesa, primera bodega de ítems.
        """
        mesa = getattr(documento, "mesa", None)
        if mesa is not None:
            seccion_bodega = getattr(mesa, "seccion_bodega", None)
            bodega = getattr(seccion_bodega, "bodega", None) if seccion_bodega else None
            desc = (getattr(bodega, "descripcion", None) or "").strip()
            if desc:
                return desc
        primer_item = (
            documento.documentos_items.select_related("bodega")
            .order_by("numero_item")
            .first()
        )
        if primer_item and getattr(primer_item, "bodega", None):
            desc = (getattr(primer_item.bodega, "descripcion", None) or "").strip()
            if desc:
                return desc
        return ""

    @classmethod
    def _linea_sin_impuestos_item_impresion(cls, item, valor_unitario) -> Decimal:
        tot_base_item = getattr(item, "tot_base", None)
        if tot_base_item is not None:
            return Decimal(str(tot_base_item))
        try:
            return (valor_unitario * item.cantidad) - (item.tot_descuento or 0)
        except Exception:
            return Decimal("0")

    @classmethod
    def _iva_porcentaje_decimal_item_impresion(cls, item) -> Decimal:
        iva_porcentaje = item.impuesto_iva_porcentaje
        if iva_porcentaje is None or Decimal(str(iva_porcentaje or 0)) == 0:
            tarifa = getattr(item, "impuesto_iva", None)
            if tarifa is not None and getattr(tarifa, "porcentaje", None) is not None:
                iva_porcentaje = tarifa.porcentaje
        if iva_porcentaje is None:
            return Decimal("0")
        try:
            return Decimal(str(iva_porcentaje))
        except Exception:
            return Decimal("0")

    @staticmethod
    def _descuento_decimal_item_impresion(item) -> Decimal:
        descuento_valor = item.tot_descuento
        if descuento_valor is None:
            return Decimal("0")
        try:
            return Decimal(str(descuento_valor))
        except Exception:
            return Decimal("0")

    @staticmethod
    def _formato_incluye_observacion_item_en_descripcion(formato: str) -> bool:
        return formato not in FORMATOS_IMPRESION_SIN_OBS_ITEM_EN_DESCRIPCION

    @staticmethod
    def _texto_descripcion_item_carta_impresion(nombre: str, observacion: str) -> str:
        nombre_limpio = (nombre or "").strip() or "-"
        obs = (observacion or "").strip()
        if not obs:
            return nombre_limpio
        return f"{nombre_limpio} - {obs}"

    @classmethod
    def _aplicar_observacion_item_descripcion_carta(
        cls, items_formateados: List[Dict]
    ) -> None:
        for item_dict in items_formateados:
            obs = item_dict.pop("observaciones_item", None)
            if not obs:
                continue
            prod = item_dict.get("producto")
            if prod is None:
                continue
            nombre = getattr(prod, "descripcion", None) or ""
            texto = cls._texto_descripcion_item_carta_impresion(nombre, obs)
            item_dict["producto"] = _ProductoDescripcionObservacionImpresion(
                prod, texto
            )

    @classmethod
    def _dict_item_formateado_impresion(
        cls,
        item,
        numero_linea: int,
        valor_unitario,
        iva_porcentaje: Decimal,
        descuento_valor: Decimal,
    ) -> Dict:
        cantidad_fmt = cls._formatear_cantidad_impresion(item.cantidad)
        obs_item = (getattr(item, "observaciones", None) or "").strip() or None
        return {
            "numero_item": numero_linea,
            "producto": item.producto,
            "observaciones_item": obs_item,
            "bodega": item.bodega,
            "cantidad_fmt": cantidad_fmt,
            "cantidad": item.cantidad,
            "precio_unitario_fmt": formato_colombiano(valor_unitario),
            "precio_unitario": valor_unitario,
            "impuesto_iva_porcentaje": iva_porcentaje,
            "impuesto_iva_porcentaje_fmt": (
                f"{formato_colombiano(iva_porcentaje, decimales=2)} %"
            ),
            "impuesto_inc_porcentaje": item.impuesto_inc_porcentaje,
            "tot_valor_iva": item.tot_valor_iva,
            "tot_valor_inc": item.tot_valor_inc,
            "impuesto_total_fmt": formato_colombiano(
                item.tot_valor_iva + item.tot_valor_inc
            ),
            "tot_descuento": descuento_valor,
            "descuento_fmt": formato_colombiano(descuento_valor),
            "tot_gran_total_fmt": formato_colombiano(item.tot_gran_total),
            "tot_gran_total": item.tot_gran_total,
        }

    @classmethod
    def _pies_representacion_impresa_contexto(
        cls,
        documento: Documento,
        *,
        es_documento_electronico: bool,
        titulo_documento_impresion: str,
    ) -> Tuple[str, Optional[str]]:
        if cls._es_factura_venta_electronica(documento):
            return (
                _(PIE_REPRESENTACION_FACTURA_VENTA_ELECTRONICA),
                _(PIE_SOFTWARE_OCEANIC_FACTURA_VENTA_ELECTRONICA),
            )
        pie_repr = _("Representación Gráfica de {title}").format(
            title=titulo_documento_impresion
        )
        if es_documento_electronico:
            return pie_repr, _(PIE_SOFTWARE_OCEANIC_FACTURA_VENTA_ELECTRONICA)
        return pie_repr, None

    @classmethod
    def _etiquetas_valor_unitario_impresion(
        cls, *, es_compra: bool
    ) -> Tuple[str, str, bool]:
        impuesto_incluido = (
            False
            if es_compra
            else ConfiguracionGeneral.empresa_impuesto_incluido_en_precio()
        )
        if impuesto_incluido:
            return (
                "Precio Unitario con IVA",
                "Precio Unitario<br>con IVA",
                impuesto_incluido,
            )
        return (
            "Precio Unitario sin IVA",
            "Precio Unitario<br>sin IVA",
            impuesto_incluido,
        )

    @staticmethod
    def _sumar_decimal_impresion_seguro(acum: Decimal, valor: Any) -> Decimal:
        try:
            return acum + Decimal(str(valor or 0))
        except Exception:
            return acum

    @classmethod
    def _formatear_linea_item_documento_impresion(
        cls,
        item,
        numero_item: int,
        usar_costo: bool,
    ) -> Tuple[Dict, float]:
        valor_unitario = item.costo_unitario if usar_costo else item.precio_unitario
        linea_sin_impuestos = cls._linea_sin_impuestos_item_impresion(
            item, valor_unitario
        )
        iva_porcentaje = cls._iva_porcentaje_decimal_item_impresion(item)
        descuento_valor = cls._descuento_decimal_item_impresion(item)
        numero_linea = (
            int(item.numero_item) if getattr(item, "numero_item", None) else numero_item
        )
        item_dict = cls._dict_item_formateado_impresion(
            item,
            numero_linea,
            valor_unitario,
            iva_porcentaje,
            descuento_valor,
        )
        cls._completar_campos_linea_impresion(item_dict)
        return item_dict, float(linea_sin_impuestos or 0)

    @classmethod
    def _anexar_linea_extra_impresion_y_acumular(
        cls,
        items_formateados: List[Dict],
        linea: Dict,
        numero_item: int,
        total_cantidad_items: Decimal,
        total_valor_items: Decimal,
        subtotal_sin_impuestos: float,
        *,
        subtotal_extra: Optional[float] = None,
    ) -> Tuple[int, Decimal, Decimal, float]:
        linea["numero_item"] = numero_item
        cls._completar_campos_linea_impresion(linea)
        items_formateados.append(linea)
        total_cantidad_items = cls._sumar_decimal_impresion_seguro(
            total_cantidad_items, linea.get("cantidad")
        )
        total_valor_items = cls._sumar_decimal_impresion_seguro(
            total_valor_items, linea.get("tot_gran_total")
        )
        if subtotal_extra is not None:
            subtotal_sin_impuestos += subtotal_extra
        return (
            numero_item,
            total_cantidad_items,
            total_valor_items,
            subtotal_sin_impuestos,
        )

    @staticmethod
    def _subtotal_linea_activo_fijo_impresion(af_item: Dict) -> float:
        try:
            return float(
                (
                    Decimal(str(af_item.get("precio_unitario") or 0))
                    * Decimal(str(af_item.get("cantidad") or 0))
                )
                - Decimal(str(af_item.get("tot_descuento") or 0))
            )
        except Exception:
            return 0.0

    @staticmethod
    def _subtotal_linea_gasto_impresion(gasto_item: Dict) -> float:
        try:
            return float(Decimal(str(gasto_item.get("precio_unitario") or 0)))
        except Exception:
            return 0.0

    @classmethod
    def _construir_items_formateados_impresion(
        cls, documento: Documento, items, usar_costo: bool
    ) -> Tuple[List[Dict], float, Decimal, Decimal]:
        items_formateados: List[Dict] = []
        numero_item = 0
        subtotal_sin_impuestos = 0.0
        total_cantidad_items = Decimal("0")
        total_valor_items = Decimal("0")
        for item in items:
            numero_item += 1
            item_dict, linea_subtotal = cls._formatear_linea_item_documento_impresion(
                item, numero_item, usar_costo
            )
            subtotal_sin_impuestos += linea_subtotal
            items_formateados.append(item_dict)
            total_cantidad_items = cls._sumar_decimal_impresion_seguro(
                total_cantidad_items, item.cantidad
            )
            total_valor_items = cls._sumar_decimal_impresion_seguro(
                total_valor_items, item.tot_gran_total
            )

        for af_item in cls._items_activo_fijo_para_impresion(documento):
            numero_item += 1
            subtotal_extra = cls._subtotal_linea_activo_fijo_impresion(af_item)
            (
                numero_item,
                total_cantidad_items,
                total_valor_items,
                subtotal_sin_impuestos,
            ) = cls._anexar_linea_extra_impresion_y_acumular(
                items_formateados,
                af_item,
                numero_item,
                total_cantidad_items,
                total_valor_items,
                subtotal_sin_impuestos,
                subtotal_extra=subtotal_extra,
            )

        for gasto_item in cls._items_gasto_para_impresion(documento):
            numero_item += 1
            subtotal_extra = cls._subtotal_linea_gasto_impresion(gasto_item)
            (
                numero_item,
                total_cantidad_items,
                total_valor_items,
                subtotal_sin_impuestos,
            ) = cls._anexar_linea_extra_impresion_y_acumular(
                items_formateados,
                gasto_item,
                numero_item,
                total_cantidad_items,
                total_valor_items,
                subtotal_sin_impuestos,
                subtotal_extra=subtotal_extra,
            )

        return (
            items_formateados,
            subtotal_sin_impuestos,
            total_cantidad_items,
            total_valor_items,
        )

    @staticmethod
    def _formatear_linea_impuesto_o_retencion_impresion(entrada: Dict) -> Dict:
        return {
            "nombre": entrada["nombre"],
            "porcentaje": entrada["porcentaje"],
            "porcentaje_fmt": formato_colombiano(entrada["porcentaje"]),
            "base": entrada["base"],
            "base_fmt": formato_colombiano(entrada["base"]),
            "total": entrada["total"],
            "total_fmt": formato_colombiano(entrada["total"]),
        }

    @classmethod
    def _formatear_impuestos_retenciones_contexto(
        cls, documento: Documento
    ) -> Tuple[List[Dict], float, List[Dict]]:
        impuestos = cls._calcular_impuestos(documento)
        impuestos_formateados = []
        total_impuestos = 0
        for imp in impuestos:
            total_impuestos += float(imp["total"])
            impuestos_formateados.append(
                cls._formatear_linea_impuesto_o_retencion_impresion(imp)
            )
        retenciones = cls._calcular_retenciones(documento)
        retenciones_formateadas = [
            cls._formatear_linea_impuesto_o_retencion_impresion(ret)
            for ret in retenciones
        ]
        return impuestos_formateados, total_impuestos, retenciones_formateadas

    @classmethod
    def _formato_impresion_desde_request(cls, request) -> str:
        formato = "carta"
        try:
            if request and hasattr(request, "GET"):
                formato = request.GET.get("formato", "carta").lower().strip() or "carta"
        except Exception:
            formato = "carta"
        return formato

    @classmethod
    def _ajustar_alto_tirilla_pos_mm(
        cls,
        *,
        alto_tirilla_pos_mm: int,
        formato: str,
        es_tirilla_pos: bool,
        medios_pago: List,
        propina_tirilla: Dict,
        domicilio_tirilla: Dict,
        documento: Documento,
        items,
    ) -> Tuple[int, Dict[str, Any]]:
        if es_tirilla_pos:
            alto_tirilla_pos_mm = int(
                round(alto_tirilla_pos_mm + 8 + len(medios_pago) * 5)
            )
        if es_tirilla_pos and propina_tirilla.get("activo"):
            alto_tirilla_pos_mm = int(round(alto_tirilla_pos_mm + 16))
        if formato in (
            "tirilla_pdf",
            "comprobante_pago_pdf",
            "precuenta_pdf",
        ) and domicilio_tirilla.get("activo"):
            alto_extra = 8
            if domicilio_tirilla.get("tiene_datos"):
                alto_extra += 18
            if domicilio_tirilla.get("monto", 0) > 0:
                alto_extra += 4
            alto_tirilla_pos_mm = int(round(alto_tirilla_pos_mm + alto_extra))
        precuenta_propina: Dict[str, Any] = {"activo": False}
        if formato == "precuenta_pdf":
            from ewoa.pos.utils.propina_precuenta import (
                construir_precuenta_propina_context,
            )

            precuenta_propina = construir_precuenta_propina_context(
                documento, items=list(items)
            )
            if precuenta_propina.get("activo"):
                alto_tirilla_pos_mm = int(round(alto_tirilla_pos_mm + 24))
        return alto_tirilla_pos_mm, precuenta_propina

    @classmethod
    def _identificadores_impresion_contexto(
        cls,
        documento: Documento,
        es_documento_electronico: bool,
        tipo_doc,
    ) -> Tuple[Any, str, str, str, str, str]:
        tipo_clase = getattr(tipo_doc, "clase_documento", None)
        necesita_resolucion_impresion = (
            es_documento_electronico
            or tipo_clase == TipoDocumentoConstants.CLASE_DOC_SOPORTE
        )
        resolucion = (
            cls._get_resolucion_dian(documento)
            if necesita_resolucion_impresion
            else None
        )
        prefijo_documento_impresion = cls._prefijo_documento_impresion(
            documento,
            es_documento_electronico=es_documento_electronico,
            resolucion=resolucion,
        )
        numero_documento_impresion = cls._numero_documento_impresion(
            documento,
            prefijo_documento_impresion,
        )
        titulo_documento_impresion = cls._titulo_documento_impresion(documento)
        pie_representacion_impresa, pie_software_oceanic = (
            cls._pies_representacion_impresa_contexto(
                documento,
                es_documento_electronico=es_documento_electronico,
                titulo_documento_impresion=titulo_documento_impresion,
            )
        )
        return (
            resolucion,
            prefijo_documento_impresion,
            numero_documento_impresion,
            titulo_documento_impresion,
            pie_representacion_impresa,
            pie_software_oceanic,
        )

    @classmethod
    def _empresa_datos_impresion_contexto(cls, documento: Documento, request) -> Dict:
        empresa_datos = cls.get_datos_empresa(request)
        if (
            cls._es_factura_venta_documento(documento)
            and request
            and hasattr(request, "user")
        ):
            usuario_ctx = request.user
            empresa_emisor = cls._empresa_emisor_default_desde_usuario(usuario_ctx)
            if empresa_emisor:
                empresa_datos = cls._enriquecer_datos_emisor_factura_venta(
                    empresa_emisor,
                    empresa_datos,
                )
        return empresa_datos

    @classmethod
    def _documento_totales_fmt_impresion_contexto(
        cls,
        documento: Documento,
        subtotal_sin_impuestos: float,
        subtotal_bruto: float,
    ) -> Dict[str, str]:
        return {
            "subtotal": formato_colombiano(subtotal_sin_impuestos),
            "subtotal_bruto": formato_colombiano(subtotal_bruto),
            "base_descuento": formato_colombiano(subtotal_bruto),
            "base_imponible": formato_colombiano(subtotal_sin_impuestos),
            "total_base_imponible": formato_colombiano(subtotal_sin_impuestos),
            "tot_valor_iva": formato_colombiano(documento.tot_valor_iva),
            "tot_valor_inc": formato_colombiano(documento.tot_valor_inc),
            "tot_valor_ibua": formato_colombiano(documento.tot_valor_ibua),
            "tot_valor_icui": formato_colombiano(documento.tot_valor_icui),
            "tot_descuento": formato_colombiano(documento.tot_descuento),
            "tot_gran_total": formato_colombiano(documento.tot_gran_total),
        }

    @classmethod
    def _metadatos_pago_resolucion_impresion_contexto(
        cls,
        documento: Documento,
        es_documento_electronico: bool,
        resolucion: Any,
    ) -> Dict[str, Any]:
        mostrar_resolucion_dian = cls._mostrar_resolucion_dian_impresion(
            documento, es_documento_electronico
        )
        formas_de_pago_impresion = cls._formas_de_pago_impresion(documento)
        forma_de_pago_texto = (
            formas_de_pago_impresion[0] if formas_de_pago_impresion else "Contado"
        )
        resolucion_dian_texto = None
        if mostrar_resolucion_dian and resolucion:
            resolucion_dian_texto = format_texto_resolucion_dian(
                resolucion,
                (resolucion or {}).get("prefijo") or "",
            )
        return {
            "mostrar_resolucion_dian": mostrar_resolucion_dian,
            "fecha_validacion_impresion": cls._get_fecha_validacion_impresion(
                documento
            ),
            "forma_de_pago_texto": forma_de_pago_texto,
            "formas_de_pago_impresion": formas_de_pago_impresion,
            "es_forma_pago_contado": cls._documento_tiene_forma_contado(documento),
            "etiqueta_codigo_unico": cls._etiqueta_codigo_unico_electronico(documento),
            "resolucion_dian_texto": resolucion_dian_texto,
        }

    @classmethod
    def _notas_usuario_impresion_contexto(cls) -> Tuple[str, str, str]:
        nota_usuario_encabezado = ConfiguracionGeneral.nota_facturacion_encabezado()
        nota_usuario_pie = ConfiguracionGeneral.nota_facturacion_pie()
        return nota_usuario_encabezado, nota_usuario_pie, nota_usuario_encabezado

    @classmethod
    def _usuario_elaboro_impresion_desde_request(cls, request) -> str:
        try:
            if request and hasattr(request, "user") and request.user:
                return request.user.username
        except Exception:
            pass
        return "N/A"

    @classmethod
    def _layout_tirilla_pos_impresion_contexto(
        cls,
        documento: Documento,
        request,
        items,
        items_formateados: List[Dict],
        impuestos_formateados: List[Dict],
        retenciones_formateadas: List[Dict],
    ) -> Dict[str, Any]:
        formato = cls._formato_impresion_desde_request(request)
        propina_tirilla = cls._resolver_propina_tirilla(documento)
        bolsas_tirilla = cls._resolver_bolsas_tirilla(documento)
        domicilio_tirilla = cls._resolver_domicilio_tirilla(documento)
        flete_tirilla = cls._resolver_flete_tirilla(documento)
        lineas_cargos_cabecera = sum(
            1 for bloque in (bolsas_tirilla, flete_tirilla) if bloque.get("activo")
        )
        if domicilio_tirilla.get("activo") and domicilio_tirilla.get("monto", 0) > 0:
            lineas_cargos_cabecera += 1

        ancho_impresora_pos_mm = ConfiguracionGeneral.pos_ancho_impresora_mm()
        ancho_impresion_util_mm = ConfiguracionGeneral.pos_ancho_impresion_util_mm()
        es_documento_electronico = cls._documento_es_electronico(documento)
        medios_pago = cls._get_medios_pago(documento)
        es_tirilla_pos = formato in ("tirilla_pdf", "comprobante_pago_pdf")
        if es_tirilla_pos:
            precuenta_tipografia = cls._tipografia_tirilla_pos(ancho_impresion_util_mm)
        else:
            precuenta_tipografia = cls._tipografia_precuenta_pos(
                ancho_impresion_util_mm
            )
        alto_tirilla_pos_mm = cls._calcular_alto_tirilla_pos_mm(
            items_count=len(items_formateados),
            impuestos_count=len(impuestos_formateados),
            retenciones_count=len(retenciones_formateadas),
            tiene_descuento=bool(
                documento.tot_descuento and documento.tot_descuento > 0
            ),
            es_documento_electronico=es_documento_electronico,
            lineas_cargos_cabecera=lineas_cargos_cabecera,
        )
        alto_tirilla_pos_mm, precuenta_propina = cls._ajustar_alto_tirilla_pos_mm(
            alto_tirilla_pos_mm=alto_tirilla_pos_mm,
            formato=formato,
            es_tirilla_pos=es_tirilla_pos,
            medios_pago=medios_pago,
            propina_tirilla=propina_tirilla,
            domicilio_tirilla=domicilio_tirilla,
            documento=documento,
            items=items,
        )
        return {
            "formato": formato,
            "propina_tirilla": propina_tirilla,
            "bolsas_tirilla": bolsas_tirilla,
            "domicilio_tirilla": domicilio_tirilla,
            "flete_tirilla": flete_tirilla,
            "ancho_impresora_pos_mm": ancho_impresora_pos_mm,
            "ancho_impresion_util_mm": ancho_impresion_util_mm,
            "precuenta_tipografia": precuenta_tipografia,
            "es_documento_electronico": es_documento_electronico,
            "medios_pago": medios_pago,
            "alto_tirilla_pos_mm": alto_tirilla_pos_mm,
            "precuenta_propina": precuenta_propina,
            "usuario_elaboro": cls._usuario_elaboro_impresion_desde_request(request),
        }

    @classmethod
    def _bloque_cabecera_items_impresion_contexto(
        cls,
        *,
        documento: Documento,
        prefijo_documento_impresion: str,
        numero_documento_impresion: str,
        almacen_descripcion: str,
        nota_usuario: str,
        nota_usuario_encabezado: str,
        nota_usuario_pie: str,
        subtotal_sin_impuestos: float,
        subtotal_bruto: float,
        etiqueta_valor_unitario: str,
        etiqueta_valor_unitario_html: str,
        empresa_datos: Dict,
        items_formateados: List[Dict],
        total_cantidad_items: Decimal,
        total_cantidad_items_fmt: str,
        total_valor_items: Decimal,
        formato: str,
    ) -> Dict[str, Any]:
        return {
            "documento": documento,
            "prefijo_documento_impresion": prefijo_documento_impresion,
            "numero_documento_impresion": numero_documento_impresion,
            "almacen_descripcion": almacen_descripcion,
            "nota_usuario": nota_usuario,
            "nota_usuario_encabezado": nota_usuario_encabezado,
            "nota_usuario_pie": nota_usuario_pie,
            "documento_totales_fmt": cls._documento_totales_fmt_impresion_contexto(
                documento, subtotal_sin_impuestos, subtotal_bruto
            ),
            "base_imponible_valor": subtotal_sin_impuestos,
            "etiqueta_valor_unitario": etiqueta_valor_unitario,
            "etiqueta_valor_unitario_html": etiqueta_valor_unitario_html,
            "empresa": empresa_datos,
            "adquiriente": cls._get_datos_adquirente(documento),
            "items": items_formateados,
            "total_cantidad_items": total_cantidad_items,
            "total_cantidad_items_fmt": total_cantidad_items_fmt,
            "total_lineas_items": len(items_formateados),
            "total_valor_items": total_valor_items,
            "total_valor_items_fmt": formato_colombiano(total_valor_items),
            "formato": formato,
        }

    @classmethod
    def _preparar_contexto(cls, documento: Documento, request) -> Dict:
        """Prepara el contexto completo para renderizar el template.

        Args:
            documento: Documento a imprimir
            request: Request de Django

        Returns:
            Dict con todos los datos necesarios para el template
        """
        # Preparar items con valores formateados
        items = documento.documentos_items.select_related(
            "producto",
            "producto__unidad_medida",
            "producto__unidad_medida__dian_unidad",
            "bodega",
            "centro_costo",
            "tercero",
            "bodega_destino",
            "impuesto_iva",
            "impuesto_inc",
        ).order_by("numero_item")

        tipo_doc = documento.tipo_de_documento
        usar_costo = cls._usa_costo_en_impresion(tipo_doc)
        (
            items_formateados,
            subtotal_sin_impuestos,
            total_cantidad_items,
            total_valor_items,
        ) = cls._construir_items_formateados_impresion(documento, items, usar_costo)
        impuestos_formateados, total_impuestos, retenciones_formateadas = (
            cls._formatear_impuestos_retenciones_contexto(documento)
        )

        layout_tirilla = cls._layout_tirilla_pos_impresion_contexto(
            documento,
            request,
            items,
            items_formateados,
            impuestos_formateados,
            retenciones_formateadas,
        )
        formato = layout_tirilla["formato"]
        if cls._formato_incluye_observacion_item_en_descripcion(formato):
            cls._aplicar_observacion_item_descripcion_carta(items_formateados)
        propina_tirilla = layout_tirilla["propina_tirilla"]
        bolsas_tirilla = layout_tirilla["bolsas_tirilla"]
        domicilio_tirilla = layout_tirilla["domicilio_tirilla"]
        flete_tirilla = layout_tirilla["flete_tirilla"]
        ancho_impresora_pos_mm = layout_tirilla["ancho_impresora_pos_mm"]
        ancho_impresion_util_mm = layout_tirilla["ancho_impresion_util_mm"]
        precuenta_tipografia = layout_tirilla["precuenta_tipografia"]
        es_documento_electronico = layout_tirilla["es_documento_electronico"]
        medios_pago = layout_tirilla["medios_pago"]
        alto_tirilla_pos_mm = layout_tirilla["alto_tirilla_pos_mm"]
        precuenta_propina = layout_tirilla["precuenta_propina"]
        usuario_elaboro = layout_tirilla["usuario_elaboro"]

        subtotal_bruto = subtotal_sin_impuestos + float(documento.tot_descuento or 0)

        es_compra = bool(tipo_doc) and cls._es_compra(tipo_doc)
        (
            etiqueta_valor_unitario,
            etiqueta_valor_unitario_html,
            impuesto_incluido_en_precio,
        ) = cls._etiquetas_valor_unitario_impresion(es_compra=es_compra)

        (
            resolucion,
            prefijo_documento_impresion,
            numero_documento_impresion,
            titulo_documento_impresion,
            pie_representacion_impresa,
            pie_software_oceanic,
        ) = cls._identificadores_impresion_contexto(
            documento, es_documento_electronico, tipo_doc
        )
        es_factura_venta_electronica = cls._es_factura_venta_electronica(documento)
        empresa_datos = cls._empresa_datos_impresion_contexto(documento, request)
        es_factura_venta_impresion = cls._es_factura_venta_documento(documento)
        nota_usuario_encabezado, nota_usuario_pie, nota_usuario = (
            cls._notas_usuario_impresion_contexto()
        )

        almacen_descripcion = cls._resolver_almacen_descripcion_documento(documento)

        meta_pago_resolucion = cls._metadatos_pago_resolucion_impresion_contexto(
            documento, es_documento_electronico, resolucion
        )
        mostrar_resolucion_dian = meta_pago_resolucion["mostrar_resolucion_dian"]
        fecha_validacion_impresion = meta_pago_resolucion["fecha_validacion_impresion"]
        formas_de_pago_impresion = meta_pago_resolucion["formas_de_pago_impresion"]
        forma_de_pago_texto = meta_pago_resolucion["forma_de_pago_texto"]
        es_forma_pago_contado = meta_pago_resolucion["es_forma_pago_contado"]
        etiqueta_codigo_unico = meta_pago_resolucion["etiqueta_codigo_unico"]
        resolucion_dian_texto = meta_pago_resolucion["resolucion_dian_texto"]
        documento_referenciado = cls._resolver_documento_referenciado_impresion(
            documento, request
        )
        total_cantidad_items_fmt = cls._formatear_total_cantidad_items(
            total_cantidad_items
        )

        bloque_cabecera = cls._bloque_cabecera_items_impresion_contexto(
            documento=documento,
            prefijo_documento_impresion=prefijo_documento_impresion,
            numero_documento_impresion=numero_documento_impresion,
            almacen_descripcion=almacen_descripcion,
            nota_usuario=nota_usuario,
            nota_usuario_encabezado=nota_usuario_encabezado,
            nota_usuario_pie=nota_usuario_pie,
            subtotal_sin_impuestos=subtotal_sin_impuestos,
            subtotal_bruto=subtotal_bruto,
            etiqueta_valor_unitario=etiqueta_valor_unitario,
            etiqueta_valor_unitario_html=etiqueta_valor_unitario_html,
            empresa_datos=empresa_datos,
            items_formateados=items_formateados,
            total_cantidad_items=total_cantidad_items,
            total_cantidad_items_fmt=total_cantidad_items_fmt,
            total_valor_items=total_valor_items,
            formato=formato,
        )

        return {
            **bloque_cabecera,
            # Formato de impresión
            "ancho_impresora_pos_mm": ancho_impresora_pos_mm,
            "ancho_impresion_util_mm": ancho_impresion_util_mm,
            "precuenta_tipografia": precuenta_tipografia,
            "alto_tirilla_pos_mm": alto_tirilla_pos_mm,
            **cls._bloque_financiero_impresion_contexto(
                documento,
                request,
                empresa_datos,
                impuestos_formateados,
                total_impuestos,
                retenciones_formateadas,
                mostrar_retenciones_en_filas_totales=False,
            ),
            # Resolución DIAN (si aplica)
            "resolucion": resolucion,
            "resolucion_dian_texto": resolucion_dian_texto,
            "mostrar_resolucion_dian": mostrar_resolucion_dian,
            "fecha_validacion_impresion": fecha_validacion_impresion,
            "forma_de_pago_texto": forma_de_pago_texto,
            "formas_de_pago_impresion": formas_de_pago_impresion,
            "es_forma_pago_contado": es_forma_pago_contado,
            "etiqueta_codigo_unico": etiqueta_codigo_unico,
            "documento_referenciado": documento_referenciado,
            # Medios de pago
            "medios_pago": medios_pago,
            "es_documento_electronico": es_documento_electronico,
            "es_factura_venta_electronica": es_factura_venta_electronica,
            "es_factura_venta_impresion": es_factura_venta_impresion,
            "titulo_documento_impresion": titulo_documento_impresion,
            "pie_representacion_impresa": pie_representacion_impresa,
            "pie_software_oceanic": pie_software_oceanic,
            # CUFE (solo factura electrónica)
            "cufe": cls._get_cufe(documento),
            **cls._bloque_tirilla_y_flags_plantilla_impresion_contexto(
                documento,
                propina_tirilla,
                bolsas_tirilla,
                domicilio_tirilla,
                flete_tirilla,
                precuenta_propina,
                usuario_elaboro,
            ),
        }

    @staticmethod
    def _texto_catalogo_impresion(relacion) -> str:
        if not relacion:
            return ""
        codigo = getattr(relacion, "codigo", None)
        return str(codigo) if codigo else str(relacion)

    @staticmethod
    def _texto_empresa_o_suscriptor_impresion(empresa, nombre_attr: str) -> str:
        try:
            valor = getattr(empresa, nombre_attr)
            if valor:
                return (
                    DocumentoImpresionService._texto_catalogo_impresion(valor)
                    if nombre_attr == "actividad_economica"
                    else str(valor)
                )
        except ObjectDoesNotExist:
            pass
        try:
            suscriptor = empresa.suscriptor
            if not suscriptor:
                return ""
            valor = getattr(suscriptor, nombre_attr)
            if not valor:
                return ""
            if nombre_attr == "actividad_economica":
                return DocumentoImpresionService._texto_catalogo_impresion(valor)
            return str(valor)
        except ObjectDoesNotExist:
            return ""

    @staticmethod
    def _actividad_economica_empresa_impresion(empresa) -> str:
        return DocumentoImpresionService._texto_empresa_o_suscriptor_impresion(
            empresa, "actividad_economica"
        )

    @staticmethod
    def _responsabilidad_regimen_empresa_impresion(empresa) -> str:
        return DocumentoImpresionService._texto_empresa_o_suscriptor_impresion(
            empresa, "regimen"
        )

    @classmethod
    def _empresa_emisor_desde_tenant_db(cls):
        """
        Empresa del tenant actual (sin usuario en el request).
        """
        from ewoa.core.models.suscriptor import SuscriptorEmpresa

        return SuscriptorEmpresa.objects.order_by("id").first()

    @classmethod
    def _build_datos_empresa_dict(cls, empresa) -> Dict:
        if empresa is None:
            return cls._get_empresa_default()

        actividad_economica = cls._actividad_economica_empresa_impresion(empresa)
        responsabilidad = cls._responsabilidad_regimen_empresa_impresion(empresa)

        nit_raw = empresa.nit if empresa.nit else "N/A"
        empresa_id = getattr(empresa, "id", None)
        codigos_resp = listar_codigos_responsabilidades_empresa(empresa_id)
        responsabilidades_dian = texto_responsabilidades_impresion(codigos_resp)

        from ewoa.utils.empresa_identificacion import enrich_datos_empresa_impresion

        return enrich_datos_empresa_impresion(
            {
                "razon_social": empresa.razon_social if empresa.razon_social else "N/A",
                "nit": cls._nit_con_digito_verificacion(nit_raw),
                "tipo_persona": getattr(empresa, "tipo_persona", None),
                "direccion": empresa.direccion if empresa.direccion else "",
                "telefono": empresa.telefono if empresa.telefono else "",
                "email": empresa.email if empresa.email else "",
                "actividad_economica": actividad_economica or "",
                "responsabilidad": responsabilidades_dian or responsabilidad or "",
            }
        )

    @classmethod
    def get_datos_empresa(cls, request) -> Dict:
        """Obtiene los datos de la empresa del usuario.

        Args:
            request: Request de Django

        Returns:
            Dict con datos de la empresa o valores por defecto
        """
        usuario = getattr(request, "user", None) if request else None
        if usuario and getattr(usuario, "empresa", None):
            return cls._build_datos_empresa_dict(usuario.empresa)

        empresa_tenant = cls._empresa_emisor_desde_tenant_db()
        if empresa_tenant is not None:
            return cls._build_datos_empresa_dict(empresa_tenant)

        return cls._get_empresa_default()

    @classmethod
    def _get_empresa_default(cls) -> Dict:
        """
        Retorna datos de empresa por defecto cuando el usuario no tiene empresa
        asignada.
        """
        from ewoa.utils.empresa_identificacion import enrich_datos_empresa_impresion

        return enrich_datos_empresa_impresion(
            {
                "razon_social": "N/A",
                "nit": "N/A",
                "direccion": "",
                "telefono": "",
                "email": "",
                "actividad_economica": "",
                "responsabilidad": "",
            }
        )

    @classmethod
    def _es_factura_venta_documento(cls, documento: Documento) -> bool:
        tipo = getattr(documento, "tipo_de_documento", None)
        if tipo is None:
            return False
        return tipo.clase_documento == TipoDocumentoConstants.CLASE_FACTURA_VENTA

    @classmethod
    def _empresa_emisor_default_desde_usuario(cls, usuario):
        """
        SuscriptorEmpresa en BD default (catálogo admin), no vía FK lazy en tenant.
        """
        eid = getattr(usuario, "empresa_id", None)
        if not eid:
            return None
        from ewoa.core.models.suscriptor import SuscriptorEmpresa

        return (
            SuscriptorEmpresa.objects.using("default")
            .only("ciudad_id", "regimen_id", "suscriptor_id")
            .filter(pk=eid)
            .first()
        )

    @classmethod
    def _descripcion_ciudad_catalogo(cls, ciudad_id: Optional[int]) -> str:
        if not ciudad_id:
            return ""
        from ewoa.common.models.pais import Ciudad

        for lookup in (
            lambda: Ciudad.objects.using("default")
            .filter(pk=ciudad_id)
            .values_list("descripcion", flat=True)
            .first(),
            lambda: Ciudad.objects.filter(pk=ciudad_id)
            .values_list("descripcion", flat=True)
            .first(),
        ):
            try:
                row = lookup()
                if row:
                    return str(row).strip()
            except Exception:  # noqa: BLE001 — fallback siguiente alias
                continue
        try:
            with transaction.atomic(using="default"):
                with connections["default"].cursor() as cursor:
                    cursor.execute(
                        "SELECT descripcion FROM ttp_ciudad WHERE id = %s",
                        [ciudad_id],
                    )
                    row = cursor.fetchone()
                    if row and row[0]:
                        return str(row[0]).strip()
        except Exception:  # noqa: BLE001
            pass
        return ""

    @classmethod
    def _descripcion_regimen_catalogo(cls, regimen_id: Optional[int]) -> str:
        if not regimen_id:
            return ""
        try:
            with transaction.atomic(using="default"):
                with connections["default"].cursor() as cursor:
                    cursor.execute(
                        "SELECT descripcion FROM core_regimen WHERE id = %s",
                        [regimen_id],
                    )
                    row = cursor.fetchone()
                    if row and row[0]:
                        return str(row[0]).strip()
        except Exception:  # noqa: BLE001
            pass
        from ewoa.common.models.regimen import Regimen

        try:
            row = (
                Regimen.objects.filter(pk=regimen_id)
                .values_list("descripcion", flat=True)
                .first()
            )
            if row:
                return str(row).strip()
        except Exception:  # noqa: BLE001
            pass
        return ""

    @classmethod
    def _ciudad_texto_impresion_empresa(cls, empresa) -> str:
        cid = getattr(empresa, "ciudad_id", None)
        txt = cls._descripcion_ciudad_catalogo(cid)
        if txt:
            return txt
        sid = getattr(empresa, "suscriptor_id", None)
        if not sid:
            return ""
        from ewoa.core.models.suscriptor import Suscriptor

        try:
            sub_cid = (
                Suscriptor.objects.using("default")
                .filter(pk=sid)
                .values_list("ciudad_id", flat=True)
                .first()
            )
            return cls._descripcion_ciudad_catalogo(sub_cid)
        except Exception:  # noqa: BLE001
            return ""

    @classmethod
    def _regimen_descripcion_impresion_empresa(cls, empresa) -> str:
        rid = getattr(empresa, "regimen_id", None)
        txt = cls._descripcion_regimen_catalogo(rid)
        if txt:
            return txt
        sid = getattr(empresa, "suscriptor_id", None)
        if not sid:
            return ""
        from ewoa.core.models.suscriptor import Suscriptor

        try:
            sub_rid = (
                Suscriptor.objects.using("default")
                .filter(pk=sid)
                .values_list("regimen_id", flat=True)
                .first()
            )
            return cls._descripcion_regimen_catalogo(sub_rid)
        except Exception:  # noqa: BLE001
            return ""

    @classmethod
    def _enriquecer_datos_emisor_factura_venta(cls, empresa, datos: Dict) -> Dict:
        """
        Dirección con ciudad y responsabilidad DIAN con régimen (solo FV).
        """
        out = dict(datos)
        ciudad = cls._ciudad_texto_impresion_empresa(empresa)
        direccion = (out.get("direccion") or "").strip()
        if ciudad:
            out["direccion"] = f"{direccion} - {ciudad}" if direccion else ciudad
        regimen_txt = cls._regimen_descripcion_impresion_empresa(empresa)
        resp_base = (out.get("responsabilidad") or "").strip()
        if regimen_txt:
            out["responsabilidad"] = (
                f"{resp_base} - {regimen_txt}" if resp_base else regimen_txt
            )
        return out

    @classmethod
    def get_logo_with_mime(cls, request) -> Tuple[str, str]:
        """Obtiene el logo en base64 y su tipo MIME para PDF/HTML.

        Prioridad: logo de Configuración empresa → logo Oceanic por defecto.
        """
        del request  # El logo es por empresa (configuración), no por usuario.
        try:
            empresa_logo = get_logo_empresa_for_pdf()
            if empresa_logo:
                return empresa_logo
        except Exception as exc:
            logger.warning("No se pudo obtener logo de empresa para PDF: %s", exc)

        try:
            logo = get_logo_por_defecto()
            mime = "image/jpeg" if (logo or "").startswith("/9j/") else "image/png"
            return logo, mime
        except Exception as exc:
            logger.warning("No se pudo cargar logo Oceanic por defecto: %s", exc)
            return "", ""

    @classmethod
    def get_logo_context(cls, request) -> Dict[str, str]:
        """
        Logo en base64 y MIME para plantillas PDF que extienden base_informe.
        """
        logo_base64, logo_mime_type = cls.get_logo_with_mime(request)
        return {
            "logo_base64": logo_base64,
            "logo_mime_type": logo_mime_type,
        }

    @classmethod
    def get_logo(cls, request) -> str:
        """Obtiene el logo en base64.

        Returns:
            String con el logo en formato base64
        """
        logo_base64, _mime = cls.get_logo_with_mime(request)
        return logo_base64

    @staticmethod
    def _razon_social_tercero_impresion(tercero) -> str:
        razon_social = (
            getattr(tercero, "nombre_persona_o_empresa", None)
            or getattr(tercero, "descripcion", None)
            or " ".join(
                list(
                    filter(
                        None,
                        [
                            getattr(tercero, "nombre_1", None),
                            getattr(tercero, "nombre_2", None),
                            getattr(tercero, "apellido_1", None),
                            getattr(tercero, "apellido_2", None),
                        ],
                    )
                )
            ).strip()
        )
        if not razon_social:
            razon_social = tercero.identificacion or "N/A"
        return razon_social

    @staticmethod
    def _telefono_email_tercero_impresion(tercero) -> Tuple[str, str]:
        telefonos = tercero.telefonos_tercero.all()
        if telefonos:
            telefono = telefonos[0].telefono if telefonos[0].telefono else ""
        else:
            telefono = ""
        emails = tercero.emails_tercero.all()
        if emails:
            e_con_informes = next(
                (e for e in emails if e.envio_informes and e.email), None
            )
            elegido = e_con_informes or emails[0]
            email = elegido.email or ""
        else:
            email = ""
        return telefono, email

    @staticmethod
    def _adquirente_vacio_impresion() -> Dict:
        return {
            "razon_social": "N/A",
            "identificacion": "N/A",
            "direccion": "",
            "telefono": "",
            "email": "",
            "ciudad": "",
            "actividad_economica": "",
        }

    @classmethod
    def _adquirente_desde_tercero_impresion(cls, tercero) -> Dict:
        razon_social = cls._razon_social_tercero_impresion(tercero)
        identificacion = tercero.identificacion or "N/A"
        if tercero.digito_verificacion:
            identificacion = f"{identificacion}-{tercero.digito_verificacion}"

        actividad = "N/A"
        if getattr(tercero, "actividad_economica", None):
            actividad = getattr(tercero.actividad_economica, "codigo", None) or str(
                tercero.actividad_economica
            )

        telefono, email = cls._telefono_email_tercero_impresion(tercero)
        direccion = getattr(tercero, "direccion", None) or ""
        ciudad = ""
        if getattr(tercero, "ciudad", None):
            ciudad = getattr(tercero.ciudad, "descripcion", None) or str(tercero.ciudad)

        return {
            "razon_social": razon_social,
            "identificacion": identificacion,
            "direccion": direccion,
            "telefono": telefono,
            "email": email,
            "ciudad": ciudad,
            "actividad_economica": actividad,
        }

    @classmethod
    def _get_datos_adquirente(cls, documento: Documento) -> Dict:
        """Obtiene datos del adquirente (tercero) del documento.

        Prioriza campos disponibles en `common.models.Tercero`.
        """
        tercero = getattr(documento, "tercero", None)
        if not tercero:
            return cls._adquirente_vacio_impresion()
        return cls._adquirente_desde_tercero_impresion(tercero)

    @classmethod
    def _extraer_url_desde_qr_str(cls, qr_str: str) -> str:
        """
        Extrae la primera URL http(s) de un QRStr (URL sola o multilínea DIAN).
        """
        texto = (qr_str or "").strip()
        if not texto:
            return ""
        if texto.startswith("http://") or texto.startswith("https://"):
            return texto
        for linea in texto.splitlines():
            linea = linea.strip()
            if not linea:
                continue
            if linea.startswith("http://") or linea.startswith("https://"):
                return linea
            for prefijo in ("https://", "http://"):
                idx = linea.find(prefijo)
                if idx >= 0:
                    return linea[idx:].strip()
        return ""

    @classmethod
    def _nit_facturador_para_qr(
        cls, documento: Documento, nit_facturador: Optional[str] = None
    ) -> str:
        """
        NIT del OFE sin DV ni separadores para el campo NitFac del QR DIAN.
        """
        from ewoa.inventory.utils.nit_dv import (
            identificacion_dian_sin_codigo_verificacion,
        )

        nit_raw = (nit_facturador or "").strip()
        if nit_raw in ("", "N/A"):
            empresa = getattr(documento, "empresa", None)
            if empresa is not None and getattr(empresa, "nit", None):
                nit_raw = str(empresa.nit)
        if nit_raw in ("", "N/A"):
            nit_raw = ""
        return identificacion_dian_sin_codigo_verificacion(nit_raw)

    @classmethod
    def _documento_electronico_reciente_impresion(cls, documento: Documento):
        try:
            related = getattr(documento, "documentos_electronicos", None)
            if related is not None:
                return related.order_by("-created_at").first()
        except Exception:
            return None
        return None

    @classmethod
    def _url_dian_para_qr(cls, documento: Documento) -> str:
        """
        URL catalogo-vpfe: QRStr Faclatam si existe; si no, se arma con el CUFE.
        """
        from ewoa.inventory.services.documento_electronico_services import (
            DocumentoElectronicoService,
        )

        doc_elec = cls._documento_electronico_reciente_impresion(documento)

        if doc_elec is not None:
            qr_str = DocumentoElectronicoService.obtener_qr_str_si_procesado(doc_elec)
            url = cls._extraer_url_desde_qr_str(qr_str or "")
            if url:
                return url

        cufe = cls._get_cufe(documento)
        return (
            DocumentoElectronicoService._construir_qr_url_desde_cufe(cufe) or ""
        ).strip()

    @classmethod
    def _importes_qr_dian_documento(cls, documento: Documento) -> tuple:
        base_imponible = Decimal("0")
        for item in documento.documentos_items.all():
            base_imponible += Decimal(str(item.tot_base or 0))
        iva = Decimal(str(documento.tot_valor_iva or 0))
        inc = Decimal(str(documento.tot_valor_inc or 0))
        ibua = Decimal(str(documento.tot_valor_ibua or 0))
        icui = Decimal(str(documento.tot_valor_icui or 0))
        gran_total = Decimal(str(documento.tot_gran_total or 0))
        otros_impuestos = inc + ibua + icui
        return base_imponible, iva, otros_impuestos, gran_total

    @staticmethod
    def _doc_adquiriente_limpio_qr(tercero) -> str:
        if not tercero or not getattr(tercero, "identificacion", None):
            return ""
        from ewoa.inventory.utils.nit_dv import (
            identificacion_dian_sin_codigo_verificacion,
        )

        return identificacion_dian_sin_codigo_verificacion(str(tercero.identificacion))

    @classmethod
    def _lineas_texto_qr_dian(
        cls,
        documento: Documento,
        *,
        nit_limpio: str,
        doc_adquiriente: str,
        cufe: str,
        url_dian: str,
        importes: tuple,
    ) -> list:
        base_imponible, iva, otros_impuestos, gran_total = importes
        fecha_str = documento.fecha.strftime("%Y-%m-%d")
        if getattr(documento, "created_at", None):
            hora_str = documento.created_at.strftime("%H:%M:%S-05:00")
        else:
            hora_str = "00:00:00-05:00"
        qr_lines = [
            f"NumFac: {cls._numfac_para_qr(documento)}",
            f"FecFac: {fecha_str}",
            f"HorFac: {hora_str}",
            f"NitFac: {nit_limpio}",
            f"DocAdq: {doc_adquiriente}",
            f"ValFac: {float(base_imponible):.2f}",
            f"ValIva: {float(iva):.2f}",
            f"ValOtroIm: {float(otros_impuestos):.2f}",
            f"ValTolFac: {float(gran_total):.2f}",
        ]
        if cufe:
            qr_lines.append(f"CUFE: {cufe}")
        if url_dian:
            qr_lines.append(url_dian)
        return qr_lines

    @classmethod
    def _contenido_qr_para_impresion(
        cls, documento: Documento, nit_facturador: Optional[str] = None
    ) -> str:
        """Contenido del QR según Anexo Técnico DIAN 1.9:

        NumFac, FecFac, HorFac, NitFac, DocAdq, ValFac, ValIva, ValOtroIm, ValTolFac,
        CUFE y URL de consulta (para que el celular abra el catálogo).
        """
        if not cls._documento_es_electronico(documento):
            return ""

        cufe = (cls._get_cufe(documento) or "").strip()
        url_dian = cls._url_dian_para_qr(documento)
        if not cufe and not url_dian:
            return ""

        nit_limpio = cls._nit_facturador_para_qr(documento, nit_facturador)
        doc_adquiriente = cls._doc_adquiriente_limpio_qr(documento.tercero)
        importes = cls._importes_qr_dian_documento(documento)
        qr_lines = cls._lineas_texto_qr_dian(
            documento,
            nit_limpio=nit_limpio,
            doc_adquiriente=doc_adquiriente,
            cufe=cufe,
            url_dian=url_dian,
            importes=importes,
        )
        return "\n".join(qr_lines)

    @staticmethod
    def _qr_png_base64_desde_contenido(qr_data: str) -> str:
        qr = qrcode.QRCode(
            version=None,
            error_correction=qrcode.constants.ERROR_CORRECT_Q,
            box_size=5,
            border=4,
        )
        qr.add_data(qr_data)
        qr.make(fit=True)
        img = qr.make_image(fill_color="black", back_color="white")
        buffer = BytesIO()
        img.save(buffer, format="PNG")
        return base64.b64encode(buffer.getvalue()).decode()

    @classmethod
    def _generar_qr(
        cls, documento: Documento, nit_facturador: Optional[str] = None
    ) -> str:
        """
        Genera el QR de impresión (PNG base64) con datos DIAN + URL consultable.
        """
        if not cls._documento_es_electronico(documento):
            return ""

        try:
            qr_data = cls._contenido_qr_para_impresion(
                documento, nit_facturador=nit_facturador
            )
            if not qr_data:
                return ""
            return cls._qr_png_base64_desde_contenido(qr_data)

        except Exception as e:
            logger = logging.getLogger(__name__)
            logger.error("Error generando QR: %s", str(e))
            return _QR_PNG_BASE64_FALLBACK

    @classmethod
    def _fila_activo_fijo_impresion(cls, linea, und) -> Dict:
        from types import SimpleNamespace

        af = linea.activo_fijo
        bodega = linea.bodega
        descuento = linea.descuento_total or Decimal("0")
        iva_pct = linea.porcentaje_iva or Decimal("0")
        return {
            "producto": SimpleNamespace(
                codigo=getattr(af, "codigo", None) or "-",
                descripcion=getattr(af, "descripcion", None) or "Activo fijo",
                unidad_medida=und,
            ),
            "bodega": SimpleNamespace(codigo=getattr(bodega, "codigo", None) or ""),
            "cantidad_fmt": cls._formatear_cantidad_impresion(linea.cantidad),
            "cantidad": linea.cantidad,
            "precio_unitario_fmt": formato_colombiano(linea.valor_unitario),
            "precio_unitario": linea.valor_unitario,
            "impuesto_iva_porcentaje": iva_pct,
            "impuesto_iva_porcentaje_fmt": (
                f"{formato_colombiano(iva_pct, decimales=2)} %"
            ),
            "impuesto_inc_porcentaje": Decimal("0"),
            "tot_valor_iva": linea.valor_iva,
            "tot_valor_inc": Decimal("0"),
            "impuesto_total_fmt": formato_colombiano(linea.valor_iva or 0),
            "tot_descuento": descuento,
            "descuento_fmt": formato_colombiano(descuento),
            "tot_gran_total_fmt": formato_colombiano(linea.valor_total),
            "tot_gran_total": linea.valor_total,
            "es_activo_fijo": True,
        }

    @classmethod
    def _items_activo_fijo_para_impresion(cls, documento: Documento) -> List[Dict]:
        """
        Convierte líneas AF de la FC en filas compatibles con templates de impresión.
        """
        from types import SimpleNamespace

        from ewoa.contabilidad.models.activo_fijo_documento import ActivoFijoDocumento

        und = SimpleNamespace(codigo="UND")
        lineas = (
            ActivoFijoDocumento.objects.filter(documento_id=documento.id)
            .select_related("activo_fijo", "bodega")
            .order_by("id")
        )
        return [cls._fila_activo_fijo_impresion(linea, und) for linea in lineas]

    @classmethod
    def _fila_gasto_impresion(cls, linea, und) -> Dict:
        from types import SimpleNamespace

        gasto = linea.gasto
        nombre = getattr(gasto, "nombre", None) or "Gasto"
        obs = (linea.observacion or "").strip()
        descripcion = f"{nombre} — {obs}" if obs else nombre
        iva_pct = linea.porcentaje_iva or Decimal("0")
        cons_pct = linea.porcentaje_consumo or Decimal("0")
        valor_iva = linea.valor_iva or Decimal("0")
        valor_cons = linea.valor_consumo or Decimal("0")
        return {
            "producto": SimpleNamespace(
                codigo=getattr(gasto, "codigo", None) or "-",
                descripcion=descripcion,
                unidad_medida=und,
            ),
            "bodega": SimpleNamespace(codigo=""),
            "cantidad_fmt": cls._formatear_cantidad_impresion(Decimal("1")),
            "cantidad": Decimal("1"),
            "precio_unitario_fmt": formato_colombiano(linea.valor_base),
            "precio_unitario": linea.valor_base,
            "impuesto_iva_porcentaje": iva_pct,
            "impuesto_iva_porcentaje_fmt": (
                f"{formato_colombiano(iva_pct, decimales=2)} %"
            ),
            "impuesto_inc_porcentaje": cons_pct,
            "impuesto_inc_porcentaje_fmt": (
                f"{formato_colombiano(cons_pct, decimales=2)} %"
            ),
            "tot_valor_iva": valor_iva,
            "tot_valor_iva_fmt": formato_colombiano(valor_iva),
            "tot_valor_inc": valor_cons,
            "tot_valor_inc_fmt": formato_colombiano(valor_cons),
            "impuesto_total_fmt": formato_colombiano(valor_iva + valor_cons),
            "tot_descuento": Decimal("0"),
            "descuento_fmt": formato_colombiano(Decimal("0")),
            "tot_gran_total_fmt": formato_colombiano(linea.valor_total),
            "tot_gran_total": linea.valor_total,
            "es_gasto": True,
        }

    @classmethod
    def _items_gasto_para_impresion(cls, documento: Documento) -> List[Dict]:
        """
        Convierte líneas de gasto de la FC en filas compatibles con templates.
        """
        from types import SimpleNamespace

        from ewoa.inventory.models.gasto_documento import GastoDocumento

        und = SimpleNamespace(codigo="UND")
        lineas = (
            GastoDocumento.objects.filter(documento_id=documento.id)
            .select_related("gasto")
            .order_by("id")
        )
        return [cls._fila_gasto_impresion(linea, und) for linea in lineas]

    @classmethod
    def _proxies_af_para_impuestos(cls, documento: Documento) -> List[Any]:
        """
        Proxies AF para agrupar IVA como si fueran ítems de inventario.
        """
        from types import SimpleNamespace

        from ewoa.contabilidad.models.activo_fijo_documento import ActivoFijoDocumento

        proxies: List[Any] = []
        for linea in ActivoFijoDocumento.objects.filter(documento_id=documento.id):
            proxies.append(
                SimpleNamespace(
                    impuesto_iva_porcentaje=linea.porcentaje_iva or Decimal("0"),
                    tot_valor_iva=linea.valor_iva or Decimal("0"),
                    precio_unitario=linea.valor_unitario or Decimal("0"),
                    cantidad=linea.cantidad or Decimal("0"),
                    impuesto_inc_porcentaje=Decimal("0"),
                    tot_valor_inc=Decimal("0"),
                    impuesto_ic_porcentaje=Decimal("0"),
                    tot_valor_ic=Decimal("0"),
                    ibua_valor=Decimal("0"),
                    icui_valor=Decimal("0"),
                )
            )
        return proxies

    @staticmethod
    def _base_linea_agrupar_impuesto_item(
        item,
        campo_base: str,
        pct_dec: Decimal,
        valor_dec: Decimal,
    ) -> Decimal:
        base_raw = getattr(item, campo_base, None)
        if base_raw is None and campo_base != "tot_base":
            base_raw = getattr(item, "tot_base", None)
        if base_raw is not None:
            return Decimal(str(base_raw))
        if pct_dec > 0:
            return (valor_dec / (pct_dec / Decimal("100"))).quantize(Decimal("0.01"))
        try:
            pu = Decimal(str(getattr(item, "precio_unitario", 0) or 0))
            cant = Decimal(str(getattr(item, "cantidad", 0) or 0))
            return pu * cant
        except Exception:
            return Decimal("0")

    @staticmethod
    def _decimal_atributo_item_impresion(item, nombre_attr: str) -> Decimal:
        try:
            raw = getattr(item, nombre_attr, None)
            if raw is None:
                return Decimal("0")
            return Decimal(str(raw))
        except Exception:
            return Decimal("0")

    @classmethod
    def _agrupar_impuesto_por_tarifa_desde_items(
        cls,
        items,
        *,
        nombre: str,
        campo_porcentaje: str,
        campo_valor: str,
        campo_base: str = "tot_base",
    ) -> List[Dict[str, Any]]:
        """Agrupa base e importe por tarifa declarada en cada línea (evita un «%
        promedio» cuando conviven varias tarifas del mismo impuesto, p.

        ej. IVA 19 % y 10 %).
        """
        groups: Dict[Decimal, Dict[str, Decimal]] = defaultdict(
            lambda: {"base": Decimal("0"), "total": Decimal("0")}
        )
        from ewoa.inventory.services.tarifa_iva_regimen import (
            es_tarifa_iva_cero_sin_clasificacion,
        )

        for item in items:
            if campo_valor == "tot_valor_iva":
                tarifa = getattr(item, "impuesto_iva", None)
                if tarifa is not None and es_tarifa_iva_cero_sin_clasificacion(tarifa):
                    continue
            valor_dec = cls._decimal_atributo_item_impresion(item, campo_valor)
            if valor_dec <= 0:
                continue
            pct_dec = cls._decimal_atributo_item_impresion(item, campo_porcentaje)
            key = pct_dec.quantize(Decimal("0.0001"))
            base_linea = cls._base_linea_agrupar_impuesto_item(
                item, campo_base, pct_dec, valor_dec
            )
            groups[key]["base"] += base_linea
            groups[key]["total"] += valor_dec
        out: List[Dict[str, Any]] = []
        for pct in sorted(groups.keys(), reverse=True):
            g = groups[pct]
            out.append(
                {
                    "nombre": nombre,
                    "porcentaje": float(pct),
                    "base": g["base"],
                    "total": g["total"],
                }
            )
        return out

    @classmethod
    def _proxies_gasto_para_impuestos(cls, documento: Documento) -> List[Any]:
        """
        Proxies de gasto para agrupar IVA / consumo como ítems de inventario.
        """
        from types import SimpleNamespace

        from ewoa.inventory.models.gasto_documento import GastoDocumento

        proxies: List[Any] = []
        for linea in GastoDocumento.objects.filter(
            documento_id=documento.id
        ).select_related("impuesto_iva"):
            proxies.append(
                SimpleNamespace(
                    impuesto_iva=linea.impuesto_iva,
                    impuesto_iva_porcentaje=linea.porcentaje_iva or Decimal("0"),
                    tot_valor_iva=linea.valor_iva or Decimal("0"),
                    impuesto_inc_porcentaje=linea.porcentaje_consumo or Decimal("0"),
                    tot_valor_inc=linea.valor_consumo or Decimal("0"),
                    icui_tarifa=linea.porcentaje_icui or Decimal("0"),
                    icui_valor=linea.valor_icui or Decimal("0"),
                    precio_unitario=linea.valor_base or Decimal("0"),
                    cantidad=Decimal("1"),
                    impuesto_ic_porcentaje=Decimal("0"),
                    tot_valor_ic=Decimal("0"),
                    ibua_valor=linea.valor_ibua or Decimal("0"),
                )
            )
        return proxies

    @staticmethod
    def _base_imponible_respaldo_impresion(documento: Documento) -> float:
        base = (
            (documento.tot_gran_total or 0)
            - (documento.tot_valor_iva or 0)
            - (documento.tot_valor_inc or 0)
            - (documento.tot_valor_ibua or 0)
            - (documento.tot_valor_icui or 0)
            + (documento.tot_descuento or 0)
        )
        if base < 0:
            base = abs(base)
        return base

    @staticmethod
    def _bases_ibua_icui_desde_items_impresion(items) -> Tuple[float, float]:
        base_ibua = 0
        base_icui = 0
        for item in items:
            if hasattr(item, "ibua_valor") and item.ibua_valor > 0:
                base_ibua += item.precio_unitario * item.cantidad
            if hasattr(item, "icui_valor") and item.icui_valor > 0:
                base_icui += item.precio_unitario * item.cantidad
        return base_ibua, base_icui

    @classmethod
    def _items_tributarios_impresion(cls, documento: Documento) -> list:
        items = list(documento.documentos_items.all())
        items.extend(cls._proxies_af_para_impuestos(documento))
        items.extend(cls._proxies_gasto_para_impuestos(documento))
        return items

    @staticmethod
    def _fila_impuesto_porcentaje_efectivo_impresion(
        nombre: str,
        total,
        base_especifica: float,
        base_respaldo: float,
    ) -> Dict:
        base = base_especifica if base_especifica > 0 else base_respaldo
        porcentaje = round((total / base) * 100, 2) if base > 0 else 0.00
        return {
            "nombre": nombre,
            "porcentaje": porcentaje,
            "base": base,
            "total": total,
        }

    @classmethod
    def _filas_impuesto_agrupado_o_promedio_impresion(
        cls,
        items,
        *,
        nombre: str,
        total_documento,
        campo_porcentaje: str,
        campo_valor: str,
        base_imponible_respaldo: float,
        campo_base: str = "tot_base",
    ) -> List[Dict]:
        por_tarifa = cls._agrupar_impuesto_por_tarifa_desde_items(
            items,
            nombre=nombre,
            campo_porcentaje=campo_porcentaje,
            campo_valor=campo_valor,
            campo_base=campo_base,
        )
        if por_tarifa:
            return [
                {
                    "nombre": fila["nombre"],
                    "porcentaje": fila["porcentaje"],
                    "base": fila["base"],
                    "total": fila["total"],
                }
                for fila in por_tarifa
            ]
        porcentaje, base = cls._porcentaje_y_base_impuesto_promedio_impresion(
            items=items,
            total_documento=total_documento,
            campo_porcentaje=campo_porcentaje,
            campo_valor=campo_valor,
            base_imponible_respaldo=base_imponible_respaldo,
        )
        return [
            {
                "nombre": nombre,
                "porcentaje": porcentaje,
                "base": base,
                "total": total_documento,
            }
        ]

    @classmethod
    def _porcentaje_y_base_impuesto_promedio_impresion(
        cls,
        *,
        items,
        total_documento,
        campo_porcentaje: str,
        campo_valor: str,
        base_imponible_respaldo: float,
    ) -> Tuple[float, float]:
        porcentaje = cls._calcular_porcentaje_promedio(
            items, campo_porcentaje, campo_valor
        )
        base = (
            total_documento / (porcentaje / 100)
            if porcentaje > 0
            else base_imponible_respaldo
        )
        if (not porcentaje or porcentaje <= 0) and base:
            porcentaje = round((total_documento / base) * 100, 2)
        return porcentaje, base

    @classmethod
    def _fila_impuesto_promedio_items_impresion(
        cls,
        *,
        nombre: str,
        total_documento,
        items,
        campo_porcentaje: str,
        campo_valor: str,
        base_imponible_respaldo: float,
    ) -> Dict:
        porcentaje, base = cls._porcentaje_y_base_impuesto_promedio_impresion(
            items=items,
            total_documento=total_documento,
            campo_porcentaje=campo_porcentaje,
            campo_valor=campo_valor,
            base_imponible_respaldo=base_imponible_respaldo,
        )
        return {
            "nombre": nombre,
            "porcentaje": porcentaje,
            "base": base,
            "total": total_documento,
        }

    @staticmethod
    def _total_cabecera_documento_positivo(documento: Documento, campo: str):
        if not hasattr(documento, campo):
            return None
        valor = getattr(documento, campo, None) or 0
        return valor if valor > 0 else None

    @classmethod
    def _filas_iva_exento_excluido_desde_items(cls, items) -> List[Dict]:
        """
        Filas IVA con total 0 y base de líneas exentas o excluidas.
        """
        base_exento = Decimal("0")
        base_excluido = Decimal("0")
        from ewoa.inventory.services.tarifa_iva_regimen import (
            es_tarifa_iva_cero_sin_clasificacion,
        )

        for item in items:
            valor_iva = cls._decimal_atributo_item_impresion(item, "tot_valor_iva")
            if valor_iva > 0:
                continue
            tarifa = getattr(item, "impuesto_iva", None)
            if tarifa is None:
                continue
            if es_tarifa_iva_cero_sin_clasificacion(tarifa):
                continue
            base_linea = cls._base_linea_agrupar_impuesto_item(
                item,
                "tot_base",
                Decimal("0"),
                Decimal("0"),
            )
            if base_linea <= 0:
                continue
            if getattr(tarifa, "exento", False):
                base_exento += base_linea
            elif getattr(tarifa, "excluido", False):
                base_excluido += base_linea
        filas: List[Dict] = []
        if base_exento > 0:
            filas.append(
                {
                    "nombre": "IVA Exento",
                    "porcentaje": 0.0,
                    "base": float(base_exento),
                    "total": 0.0,
                }
            )
        if base_excluido > 0:
            filas.append(
                {
                    "nombre": "IVA Excluido",
                    "porcentaje": 0.0,
                    "base": float(base_excluido),
                    "total": 0.0,
                }
            )
        return filas

    @classmethod
    def _calcular_impuestos(cls, documento: Documento) -> List[Dict]:
        """Resumen de impuestos del documento (solo importes > 0).

        IVA e INC se desglosan por tarifa según cada ítem; no se usa un porcentaje
        promedio ponderado en esos casos (evita mostrar p. ej. 15,90 % cuando hay 19 % y
        10 %).
        """
        impuestos = []

        items = cls._items_tributarios_impresion(documento)
        base_ibua, base_icui = cls._bases_ibua_icui_desde_items_impresion(items)
        base_imponible_respaldo = cls._base_imponible_respaldo_impresion(documento)

        if documento.tot_valor_iva and documento.tot_valor_iva > 0:
            impuestos.extend(
                cls._filas_impuesto_agrupado_o_promedio_impresion(
                    items,
                    nombre="IVA",
                    total_documento=documento.tot_valor_iva,
                    campo_porcentaje="impuesto_iva_porcentaje",
                    campo_valor="tot_valor_iva",
                    base_imponible_respaldo=base_imponible_respaldo,
                )
            )

        impuestos.extend(cls._filas_iva_exento_excluido_desde_items(items))

        for nombre, campo_total, campo_pct, campo_val in (
            ("IC", "tot_valor_ic", "impuesto_ic_porcentaje", "tot_valor_ic"),
            ("ICA", "tot_valor_ica", "impuesto_ica_porcentaje", "tot_valor_ica"),
        ):
            total = cls._total_cabecera_documento_positivo(documento, campo_total)
            if total is None:
                continue
            impuestos.append(
                cls._fila_impuesto_promedio_items_impresion(
                    nombre=nombre,
                    total_documento=total,
                    items=items,
                    campo_porcentaje=campo_pct,
                    campo_valor=campo_val,
                    base_imponible_respaldo=base_imponible_respaldo,
                )
            )

        if documento.tot_valor_inc and documento.tot_valor_inc > 0:
            impuestos.extend(
                cls._filas_impuesto_agrupado_o_promedio_impresion(
                    items,
                    nombre="INC",
                    total_documento=documento.tot_valor_inc,
                    campo_porcentaje="impuesto_inc_porcentaje",
                    campo_valor="tot_valor_inc",
                    base_imponible_respaldo=base_imponible_respaldo,
                    campo_base="tot_base_inc",
                )
            )

        total_bolsas = cls._total_cabecera_documento_positivo(
            documento, "tot_valor_inc_bolsas"
        )
        if total_bolsas is not None:
            impuestos.append(
                cls._fila_impuesto_promedio_items_impresion(
                    nombre="INC Bolsas",
                    total_documento=total_bolsas,
                    items=items,
                    campo_porcentaje="impuesto_inc_bolsas_porcentaje",
                    campo_valor="tot_valor_inc_bolsas",
                    base_imponible_respaldo=base_imponible_respaldo,
                )
            )

        if documento.tot_valor_ibua and documento.tot_valor_ibua > 0:
            impuestos.append(
                cls._fila_impuesto_porcentaje_efectivo_impresion(
                    "IBUA",
                    documento.tot_valor_ibua,
                    base_ibua,
                    base_imponible_respaldo,
                )
            )

        if documento.tot_valor_icui and documento.tot_valor_icui > 0:
            filas_icui = cls._filas_impuesto_agrupado_o_promedio_impresion(
                items,
                nombre="ICUI",
                total_documento=documento.tot_valor_icui,
                campo_porcentaje="icui_tarifa",
                campo_valor="icui_valor",
                base_imponible_respaldo=base_icui,
            )
            if filas_icui:
                impuestos.extend(filas_icui)
            else:
                impuestos.append(
                    cls._fila_impuesto_porcentaje_efectivo_impresion(
                        "ICUI",
                        documento.tot_valor_icui,
                        base_icui,
                        base_imponible_respaldo,
                    )
                )

        from ewoa.inventory.services.tarifa_iva_regimen import (
            filtrar_filas_impuestos_tabla_por_regimen,
        )

        return filtrar_filas_impuestos_tabla_por_regimen(impuestos)

    @classmethod
    def _calcular_porcentaje_promedio(
        cls, items, campo_porcentaje: str, campo_valor: str
    ) -> float:
        """Calcula el porcentaje promedio ponderado de un impuesto desde los ítems.

        Args:
            items: QuerySet de items del documento
            campo_porcentaje: Nombre del campo que contiene el porcentaje
            campo_valor: Nombre del campo que contiene el valor del impuesto

        Returns:
            Float con el porcentaje promedio ponderado
        """
        total_valor = 0
        total_ponderado = 0

        from ewoa.inventory.services.tarifa_iva_regimen import (
            es_tarifa_iva_cero_sin_clasificacion,
        )

        for item in items:
            if campo_porcentaje == "impuesto_iva_porcentaje":
                tarifa = getattr(item, "impuesto_iva", None)
                if tarifa is not None and es_tarifa_iva_cero_sin_clasificacion(tarifa):
                    continue
            porcentaje = getattr(item, campo_porcentaje, 0) or 0
            valor = getattr(item, campo_valor, 0) or 0

            if valor > 0:
                total_valor += valor
                total_ponderado += porcentaje * valor

        if total_valor > 0:
            return round(total_ponderado / total_valor, 2)

        return 0.00

    @staticmethod
    def _nombre_retencion_desde_fila_impuesto(row: dict) -> str:
        if row["tipo"] == "retefuente":
            return "Retención en la fuente"
        return "Retención ICA"

    @classmethod
    def _retenciones_desde_detalle_impuesto(cls, documento: Documento) -> List[Dict]:
        from decimal import Decimal

        from ewoa.inventory.services.retenciones.documento_impuesto_service import (
            listar_serializado,
        )

        impuestos = listar_serializado(documento.id)
        if not impuestos:
            return []
        out: List[Dict] = []
        for row in impuestos:
            valor = float(Decimal(str(row["valor"])))
            if valor <= 0:
                continue
            out.append(
                {
                    "nombre": cls._nombre_retencion_desde_fila_impuesto(row),
                    "porcentaje": float(Decimal(str(row["porcentaje"]))),
                    "base": float(Decimal(str(row["base"]))),
                    "total": valor,
                    "tipo": row["tipo"],
                }
            )
        return out

    @staticmethod
    def _retenciones_fallback_cabecera_documento(documento: Documento) -> List[Dict]:
        from decimal import Decimal

        base = Decimal(str(documento.tot_gran_total or 0)) - Decimal(
            str(documento.tot_valor_iva or 0)
        )
        if base < 0:
            base = Decimal("0")
        out: List[Dict] = []
        for campo_total, nombre in (
            ("tot_valor_retefuente", "Retención en la fuente"),
            ("tot_valor_reteica", "Retención ICA"),
        ):
            monto = Decimal(str(getattr(documento, campo_total, 0) or 0))
            if monto <= 0:
                continue
            pct = (
                float((monto * Decimal("100") / base).quantize(Decimal("0.01")))
                if base
                else 0.0
            )
            out.append(
                {
                    "nombre": nombre,
                    "porcentaje": pct,
                    "base": float(base),
                    "total": float(monto),
                }
            )
        return out

    @classmethod
    def _calcular_retenciones(cls, documento: Documento) -> List[Dict]:
        """Retenciones para impresión.

        Preferencia: detalle ``inm_documento_impuesto`` (misma fuente que el modal).
        Fallback: totales de cabecera ``tot_valor_rete*``.
        """
        out = cls._retenciones_desde_detalle_impuesto(documento)
        if out:
            return out
        return cls._retenciones_fallback_cabecera_documento(documento)

    @classmethod
    def _numero_a_letras(cls, numero: float) -> str:
        """Convierte un número a su representación en letras (formato colombiano).

        Args:
            numero: Número a convertir

        Returns:
            String con el número en letras en español

        Example:
            1234567.89 -> UN MILLÓN ... PESOS CON OCHENTA Y NUEVE CENTAVOS (num2words)
        """
        try:
            if numero is None or numero == 0:
                return "CERO PESOS"

            # Convertir a letras usando num2words
            letras = num2words(numero, lang="es", to="currency", currency="COP")

            # Capitalizar y limpiar formato
            letras = letras.upper()

            # Reemplazar "PESOS COLOMBIANOS" por "PESOS" para ser más conciso
            letras = letras.replace(" PESOS COLOMBIANOS", " PESOS")
            letras = letras.replace(" CENTAVOS", " CENTAVOS")

            return letras
        except Exception as e:
            # Si falla, retornar formato simple
            import logging

            logger = logging.getLogger(__name__)
            logger.error(f"Error convirtiendo número a letras: {str(e)}")
            return f"{numero:,.2f} COP"

    @classmethod
    def _resolucion_dian_dict(cls, resolucion: Resolucion) -> Dict:
        return {
            "numero_resolucion": resolucion.numero_resolucion,
            "prefijo": resolucion.prefijo_facturacion,
            "desde": resolucion.factura_inicial,
            "hasta": resolucion.factura_final,
            "fecha_desde": resolucion.fecha_expedicion,
            "fecha_hasta": resolucion.fecha_fin_vigencia,
            "vigencia": resolucion.vigencia,
        }

    @classmethod
    def _get_resolucion_dian(cls, documento: Documento) -> Optional[Dict]:
        """
        Resolución DIAN asignada al documento en inm_documento_resolución.
        """
        try:
            documento_resolucion = documento.documentos_resoluciones.select_related(
                "resolucion"
            ).first()
            if documento_resolucion and documento_resolucion.resolucion:
                return cls._resolucion_dian_dict(documento_resolucion.resolucion)
        except Exception:
            pass

        return None

    @classmethod
    def _usa_prefijo_resolucion_impresion(cls, documento: Documento) -> bool:
        """
        Prefijo DIAN de resolución solo en factura de venta y documento soporte.
        """
        tipo = getattr(documento, "tipo_de_documento", None)
        clase = getattr(tipo, "clase_documento", None)
        return clase in (
            TipoDocumentoConstants.CLASE_FACTURA_VENTA,
            TipoDocumentoConstants.CLASE_DOC_SOPORTE,
        )

    @classmethod
    def _prefijo_documento_impresion(
        cls,
        documento: Documento,
        *,
        es_documento_electronico: bool,
        resolucion: Optional[Dict],
    ) -> str:
        prefijo_bodega = (getattr(documento, "prefijo", None) or "").strip()
        if (
            es_documento_electronico
            and resolucion
            and cls._usa_prefijo_resolucion_impresion(documento)
        ):
            prefijo_resolucion = (resolucion.get("prefijo") or "").strip()
            if prefijo_resolucion:
                return prefijo_resolucion
        return prefijo_bodega

    @classmethod
    def _numero_documento_impresion(
        cls,
        documento: Documento,
        prefijo_impresion: str,
    ) -> str:
        numero = getattr(documento, "numero_documento", None)
        if numero is None:
            return prefijo_impresion or ""
        prefijo = (prefijo_impresion or "").strip()
        if prefijo:
            return f"{prefijo}-{numero}"
        return str(numero)

    @classmethod
    def _numfac_para_qr(cls, documento: Documento) -> str:
        """
        NumFac: mismo prefijo que impresión (resolución FV/DS si aplica) + número.
        """
        es_documento_electronico = cls._documento_es_electronico(documento)
        tipo_doc = getattr(documento, "tipo_de_documento", None)
        tipo_clase = getattr(tipo_doc, "clase_documento", None)
        necesita_resolucion_impresion = (
            es_documento_electronico
            or tipo_clase == TipoDocumentoConstants.CLASE_DOC_SOPORTE
        )
        resolucion = (
            cls._get_resolucion_dian(documento)
            if necesita_resolucion_impresion
            else None
        )
        prefijo = cls._prefijo_documento_impresion(
            documento,
            es_documento_electronico=es_documento_electronico,
            resolucion=resolucion,
        )
        numero = getattr(documento, "numero_documento", None)
        if numero is None:
            return prefijo or ""
        return f"{prefijo}{numero}"

    @classmethod
    def _etiqueta_resumen_forma_pago(cls, forma) -> str:
        """
        Etiqueta visible: nombre de la forma (Nequi, Efectivo); DIAN solo fallback.
        """
        desc = (getattr(forma, "descripcion", None) or "").strip() or "N/A"
        medio = None
        try:
            if hasattr(forma, "medio_pago_dian") and forma.medio_pago_dian:
                medio = (
                    getattr(forma.medio_pago_dian, "descripcion", None) or ""
                ).strip()
        except Exception:
            medio = None
        if desc and desc != "N/A":
            return desc
        return medio or desc

    @staticmethod
    def _fecha_vencimiento_impresion_documento(documento: Documento):
        vencimiento = getattr(documento, "fecha_vencimiento", None)
        if vencimiento is None:
            cxc = getattr(documento, "cxc_documento", None)
            vencimiento = getattr(cxc, "fecha_vencimiento", None)
        return vencimiento or documento.fecha

    @classmethod
    def _entrada_medio_pago_desde_forma(
        cls,
        forma,
        *,
        documento: Documento,
        valor_pago: Optional[Decimal] = None,
    ) -> Dict[str, Any]:
        medio_desc = None
        try:
            if hasattr(forma, "medio_pago_dian") and forma.medio_pago_dian:
                medio_desc = getattr(forma.medio_pago_dian, "descripcion", None)
        except Exception:
            medio_desc = None
        desc_forma = getattr(forma, "descripcion", None) or "N/A"
        desc_visible = (desc_forma or "").strip() or "N/A"
        medio_dian_txt = (medio_desc or "").strip()
        medio_columna = medio_dian_txt or cls._etiqueta_resumen_forma_pago(forma)
        out: Dict[str, Any] = {
            "forma_pago": cls._forma_pago_linea_desde_forma(forma),
            "es_contado": cls._forma_es_contado(forma),
            "metodo": desc_visible if desc_visible != "N/A" else (medio_desc or ""),
            "medio": desc_forma,
            "medio_pago_dian": medio_dian_txt,
            "medio_pago_impresion": medio_columna or "—",
            "etiqueta_resumen": cls._etiqueta_resumen_forma_pago(forma),
            "fecha_vencimiento": cls._fecha_vencimiento_impresion_documento(documento),
            "referencia": getattr(documento, "documento_externo", "") or "-",
        }
        if valor_pago is not None:
            out["valor_pago_fmt"] = formato_colombiano(valor_pago)
        return out

    @staticmethod
    def _titulo_documento_electronico_por_clase(clase) -> Optional[str]:
        if clase == TipoDocumentoConstants.CLASE_NC_FACTURA_VENTA:
            return "Nota Crédito de la Factura Electrónica de Venta"
        if clase == TipoDocumentoConstants.CLASE_ND_FACTURA_VENTA:
            return "Nota Débito de la Factura Electrónica de Venta"
        if clase == TipoDocumentoConstants.CLASE_DOC_SOPORTE:
            return (
                "Documento Soporte en Adquisiciones Efectuadas a "
                "No Obligados a Facturar"
            )
        if clase == TipoDocumentoConstants.CLASE_NOTA_AJUSTE_DOC_SOPORTE:
            return (
                "Nota de Ajuste del Documento Soporte en Adquisiciones "
                "Efectuadas a No Obligados a Facturar"
            )
        return None

    @classmethod
    def _resolver_propina_tirilla(cls, documento: Documento) -> Dict[str, Any]:
        """
        Suma propinas registradas en pagos del documento (POS).
        """
        propina_total = Decimal("0")
        for dp in documento.documentos_pagos.all():
            try:
                propina_total += Decimal(str(getattr(dp, "valor_propina", None) or 0))
            except Exception:
                continue
        activo = propina_total > 0
        try:
            tot_doc = Decimal(str(documento.tot_gran_total or 0))
        except Exception:
            tot_doc = Decimal("0")
        tot_con = tot_doc + propina_total if activo else tot_doc
        return {
            "activo": activo,
            "valor_fmt": formato_colombiano(propina_total) if activo else None,
            "total_con_propina_fmt": formato_colombiano(tot_con),
            "subtotal_documento_fmt": formato_colombiano(tot_doc),
        }

    @classmethod
    def _resolver_bolsas_tirilla(cls, documento: Documento) -> Dict[str, Any]:
        """
        Cargo de bolsas plásticas del documento (cantidad + valor total).
        """
        try:
            cantidad = int(getattr(documento, "cantidad_de_bolsas", None) or 0)
        except (TypeError, ValueError):
            cantidad = 0
        try:
            valor = Decimal(str(getattr(documento, "valor_total_bolsas", None) or 0))
        except Exception:
            valor = Decimal("0")
        activo = valor > 0
        if cantidad > 0:
            etiqueta = f"Bolsas ({cantidad}) und"
        else:
            etiqueta = "Bolsas und"
        return {
            "activo": activo,
            "cantidad": cantidad,
            "valor": valor,
            "valor_fmt": formato_colombiano(valor) if activo else None,
            "etiqueta": etiqueta,
        }

    @staticmethod
    def _monto_domicilio_documento(documento: Documento) -> Decimal:
        try:
            return Decimal(str(getattr(documento, "domicilio_monto", None) or 0))
        except Exception:
            return Decimal("0")

    @classmethod
    def _resolver_domicilio_tirilla(cls, documento: Documento) -> Dict[str, Any]:
        """Domicilio del documento para tirilla/comprobante.

        Solo activo si el documento tiene domicilio marcado o monto > 0. El monto ya
        está incluido en ``tot_gran_total`` (como bolsas). Campos vacíos/incompletos se
        omiten (None) para no imprimir la línea.
        """
        monto = cls._monto_domicilio_documento(documento)
        activo_flag = bool(getattr(documento, "domicilio_activo", False))
        campos = cls._campos_texto_domicilio_tirilla(documento)
        nombre = campos["nombre"]
        telefono = campos["telefono"]
        direccion = campos["direccion"]
        observacion = campos["observacion"]
        domiciliario = campos["domiciliario"]
        tiene_datos = bool(
            nombre or telefono or direccion or observacion or domiciliario
        )
        activo = activo_flag or monto > 0
        return {
            "activo": activo,
            "monto": monto,
            "monto_fmt": formato_colombiano(monto) if monto > 0 else None,
            "etiqueta": "Domicilio",
            "tiene_datos": tiene_datos,
            "nombre": nombre or None,
            "telefono": telefono or None,
            "direccion": direccion or None,
            "domiciliario": domiciliario or None,
            "observacion": observacion or None,
        }

    @classmethod
    def _resolver_flete_tirilla(cls, documento: Documento) -> Dict[str, Any]:
        """
        Cargo de flete del documento (suma a tot_gran_total, como bolsas).
        """
        try:
            valor = Decimal(str(documento.valor_flete or 0))
        except Exception:
            valor = Decimal("0")
        activo = valor > 0
        return {
            "activo": activo,
            "valor": valor,
            "valor_fmt": formato_colombiano(valor) if activo else None,
            "etiqueta": "Flete",
        }

    @classmethod
    def _valor_pago_impresion(cls, pago) -> Decimal:
        """Monto cobrado a mostrar en tirilla: valor del documento + propina de la
        línea.

        En POS la propina se guarda en ``valor_propina`` y se resta de ``valor_pago``;
        en impresión debe verse lo que el cliente entregó por esa forma.
        """
        try:
            base = Decimal(str(getattr(pago, "valor_pago", None) or 0))
        except Exception:
            base = Decimal("0")
        try:
            propina = Decimal(str(getattr(pago, "valor_propina", None) or 0))
        except Exception:
            propina = Decimal("0")
        return base + propina

    @classmethod
    def _get_medios_pago(cls, documento: Documento) -> List[Dict]:
        """Medios de pago para tirilla / comprobante.

        Si hay ``documentos_pagos``, se usa lo cobrado (montos + propina por línea). Si
        no, la forma de la cabecera (crédito / sin detalle de montos).
        """
        medios: List[Dict[str, Any]] = []
        pagos_qs = documento.documentos_pagos.select_related(
            "forma_pago",
            "forma_pago__medio_pago_dian",
        ).order_by("id")

        for pago in pagos_qs:
            if getattr(pago, "es_domicilio", False):
                continue
            fp = getattr(pago, "forma_pago", None)
            if not fp:
                continue
            medios.append(
                cls._entrada_medio_pago_desde_forma(
                    fp,
                    documento=documento,
                    valor_pago=cls._valor_pago_impresion(pago),
                )
            )

        if medios:
            return medios

        if documento.forma_de_pago:
            medios.append(
                cls._entrada_medio_pago_desde_forma(
                    documento.forma_de_pago,
                    documento=documento,
                )
            )

        return medios

    @classmethod
    def _nit_con_digito_verificacion(cls, nit: Optional[str]) -> str:
        raw = (nit or "").strip()
        if not raw or raw == "N/A":
            return raw or "N/A"
        if "-" in raw:
            return raw
        digits = "".join(c for c in raw if c.isdigit())
        if not digits:
            return raw
        return f"{digits}-{calcular_dv_nit(digits)}"

    @classmethod
    def _forma_es_contado(cls, forma) -> bool:
        if not forma:
            return True
        metodo = getattr(forma, "metodo_pago_dian", None)
        if metodo == ValoresMetodoDePagoDian.CREDITO:
            return False
        if metodo == ValoresMetodoDePagoDian.CONTADO:
            return True
        desc = (getattr(forma, "descripcion", None) or "").strip().casefold()
        if desc in {"crédito", "credito"}:
            return False
        return True

    @classmethod
    def _formas_de_pago_impresion(cls, documento: Documento) -> List[str]:
        textos: List[str] = []
        pagos = list(documento.documentos_pagos.select_related("forma_pago").all())
        if pagos:
            for pago in pagos:
                fp = getattr(pago, "forma_pago", None)
                if not fp:
                    continue
                linea = cls._forma_pago_linea_desde_forma(fp)
                if linea not in textos:
                    textos.append(linea)
        if not textos:
            forma = getattr(documento, "forma_de_pago", None)
            if forma:
                textos.append(cls._forma_pago_linea_desde_forma(forma))
            else:
                textos.append("Contado")
        return textos

    @classmethod
    def _documento_tiene_forma_contado(cls, documento: Documento) -> bool:
        for pago in documento.documentos_pagos.select_related("forma_pago").all():
            fp = getattr(pago, "forma_pago", None)
            if fp and cls._forma_es_contado(fp):
                return True
        forma = getattr(documento, "forma_de_pago", None)
        if forma:
            return cls._forma_es_contado(forma)
        return True

    @classmethod
    def _get_fecha_validacion_impresion(cls, documento: Documento) -> Optional[str]:
        if not cls._documento_es_electronico(documento):
            return None
        try:
            registro = documento.documentos_electronicos.order_by("-created_at").first()
            aceptacion = getattr(registro, "fecha_hora_aceptacion", None)
            if not aceptacion:
                return None
            dt = aceptacion
            if timezone.is_aware(dt):
                dt = timezone.localtime(dt)
            return dt.strftime("%Y-%m-%d %H:%M:%S")
        except Exception:
            return None

    @classmethod
    def _formatear_cantidad_impresion(cls, cantidad) -> str:
        """
        Cantidades en tirilla/carta: enteros sin ,00; fracciones con decimales.
        """
        try:
            cant_dec = Decimal(str(cantidad))
        except Exception:
            return formato_colombiano(cantidad)
        if cant_dec == cant_dec.to_integral_value():
            return formato_colombiano(cant_dec, 0)
        return formato_colombiano(cant_dec)

    @classmethod
    def _formatear_total_cantidad_items(cls, total: Decimal) -> str:
        return cls._formatear_cantidad_impresion(total)

    @classmethod
    def _forma_pago_linea_desde_forma(cls, forma) -> str:
        if not forma:
            return "Contado"
        metodo = getattr(forma, "metodo_pago_dian", None)
        forma_id = getattr(forma, "id", None)
        if metodo == ValoresMetodoDePagoDian.CREDITO:
            dias = max_dias_plazo_forma_pago(forma_id)
            if dias > 0:
                return f"Crédito, plazo {dias} días"
            return "Crédito"
        if metodo == ValoresMetodoDePagoDian.CONTADO:
            return "Contado"
        desc = (getattr(forma, "descripcion", None) or "").strip().casefold()
        if desc in {"crédito", "credito"}:
            dias = max_dias_plazo_forma_pago(forma_id)
            if dias > 0:
                return f"Crédito, plazo {dias} días"
            return "Crédito"
        return "Contado"

    @classmethod
    def _texto_forma_de_pago_impresion(cls, documento: Documento) -> str:
        formas = cls._formas_de_pago_impresion(documento)
        return formas[0] if formas else "Contado"

    @classmethod
    def _es_forma_pago_contado(cls, documento: Documento) -> bool:
        return cls._documento_tiene_forma_contado(documento)

    @classmethod
    def _etiqueta_codigo_unico_electronico(cls, documento: Documento) -> str:
        tipo = getattr(documento, "tipo_de_documento", None)
        clase = getattr(tipo, "clase_documento", None)
        if clase in (
            TipoDocumentoConstants.CLASE_NC_FACTURA_VENTA,
            TipoDocumentoConstants.CLASE_ND_FACTURA_VENTA,
        ):
            return "CUDE"
        if clase in (
            TipoDocumentoConstants.CLASE_DOC_SOPORTE,
            TipoDocumentoConstants.CLASE_NOTA_AJUSTE_DOC_SOPORTE,
        ):
            return "CUDS"
        return "CUFE"

    @classmethod
    def _mostrar_resolucion_dian_impresion(
        cls, documento: Documento, es_documento_electronico: bool
    ) -> bool:
        if not es_documento_electronico:
            return False
        clase = getattr(documento.tipo_de_documento, "clase_documento", None)
        if clase in (
            TipoDocumentoConstants.CLASE_NC_FACTURA_VENTA,
            TipoDocumentoConstants.CLASE_ND_FACTURA_VENTA,
            TipoDocumentoConstants.CLASE_NOTA_AJUSTE_DOC_SOPORTE,
        ):
            return False
        return True

    @classmethod
    def _resolver_documento_referenciado_impresion(
        cls, documento: Documento, request
    ) -> Optional[Dict[str, Any]]:
        tipo = getattr(documento, "tipo_de_documento", None)
        clase = getattr(tipo, "clase_documento", None)
        if clase not in (
            TipoDocumentoConstants.CLASE_NC_FACTURA_VENTA,
            TipoDocumentoConstants.CLASE_ND_FACTURA_VENTA,
            TipoDocumentoConstants.CLASE_NOTA_AJUSTE_DOC_SOPORTE,
        ):
            return None

        origen = getattr(documento, "factura_origen", None)
        if not origen:
            return {"activo": True, "sin_referencia": True}

        es_origen_elec = cls._documento_es_electronico(origen)
        resolucion_origen = cls._get_resolucion_dian(origen) if es_origen_elec else None
        prefijo_origen = cls._prefijo_documento_impresion(
            origen,
            es_documento_electronico=es_origen_elec,
            resolucion=resolucion_origen,
        )
        numero_origen = cls._numero_documento_impresion(origen, prefijo_origen)
        codigo_etiqueta = (
            "CUDS"
            if getattr(origen.tipo_de_documento, "clase_documento", None)
            == TipoDocumentoConstants.CLASE_DOC_SOPORTE
            else "CUFE"
        )
        codigo_valor = cls._get_cufe(origen) if es_origen_elec else None
        fecha_origen = getattr(origen, "fecha", None)
        fecha_txt = fecha_origen.strftime("%Y-%m-%d") if fecha_origen else ""

        return {
            "activo": True,
            "sin_referencia": False,
            "numero": numero_origen,
            "codigo_etiqueta": codigo_etiqueta,
            "codigo": codigo_valor,
            "fecha": fecha_txt,
        }

    @classmethod
    def _titulo_documento_impresion(cls, documento: Documento) -> str:
        """
        Título visible en PDF/tirilla según clase y flag electrónico.
        """
        tipo = getattr(documento, "tipo_de_documento", None)
        clase = getattr(tipo, "clase_documento", None)
        es_electronico = cls._documento_es_electronico(documento)

        if cls._es_factura_venta_electronica(documento):
            return _("Factura Electrónica de Venta")

        if es_electronico:
            titulo_electronico = cls._titulo_documento_electronico_por_clase(clase)
            if titulo_electronico:
                return titulo_electronico

        descripcion = str(getattr(tipo, "descripcion", None) or "").strip()
        if descripcion:
            return descripcion.rstrip(".")
        return _("Factura de Venta")

    @classmethod
    def _documento_es_electronico(cls, documento: Documento) -> bool:
        """
        Indica si el tipo de documento exige facturación electrónica (CUFE/QR).
        """
        try:
            if hasattr(documento, "es_documento_electronico"):
                return bool(documento.es_documento_electronico())
        except Exception:
            pass
        tipo = getattr(documento, "tipo_de_documento", None)
        if tipo is not None:
            return bool(getattr(tipo, "es_documento_electronico", False))
        return False

    @classmethod
    def _cufe_registro_electronico_documento(
        cls, documento: Documento
    ) -> Optional[str]:
        try:
            doc_elec = getattr(documento, "documentos_electronicos", None)
            if doc_elec:
                registro = doc_elec.order_by("-created_at").first()
                if registro and getattr(registro, "cufe", None):
                    return registro.cufe
        except Exception:
            pass
        return None

    @classmethod
    def _get_cufe(cls, documento: Documento) -> Optional[str]:
        """Obtiene el CUFE (Código Único de Factura Electrónica).

        Args:
            documento: Documento a consultar

        Returns:
            String con el CUFE o None
        """
        if not cls._documento_es_electronico(documento):
            return None
        return cls._cufe_registro_electronico_documento(documento)

    @classmethod
    def _bloque_financiero_impresion_contexto(
        cls,
        documento: Documento,
        request,
        empresa_datos: Dict,
        impuestos_formateados: List[Dict],
        total_impuestos: float,
        retenciones_formateadas: List[Dict],
        *,
        mostrar_retenciones_en_filas_totales: bool = False,
    ) -> Dict[str, Any]:
        from ewoa.core.services.retenciones_terceros_config import (
            fv_ocultar_retenciones_en_impresion,
        )

        retenciones_ctx = retenciones_formateadas
        if fv_ocultar_retenciones_en_impresion(documento):
            retenciones_ctx = []

        return {
            "logo_base64": cls.get_logo(request),
            "qr_base64": cls._generar_qr(
                documento,
                nit_facturador=(empresa_datos.get("nit") or ""),
            ),
            "impuestos": impuestos_formateados,
            "retenciones": retenciones_ctx,
            "mostrar_retenciones_en_filas_totales": (
                mostrar_retenciones_en_filas_totales
            ),
            "total_impuestos_fmt": (
                formato_colombiano(total_impuestos) if total_impuestos > 0 else None
            ),
            "total_letras": cls._numero_a_letras(documento.tot_gran_total),
        }

    @classmethod
    def _bloque_tirilla_y_flags_plantilla_impresion_contexto(
        cls,
        documento: Documento,
        propina_tirilla: Dict,
        bolsas_tirilla: Dict,
        domicilio_tirilla: Dict,
        flete_tirilla: Dict,
        precuenta_propina: Dict,
        usuario_elaboro: str,
    ) -> Dict[str, Any]:
        tipo_doc = getattr(documento, "tipo_de_documento", None)
        return {
            "usuario_elaboro": usuario_elaboro,
            "precuenta_propina": precuenta_propina,
            "propina_tirilla": propina_tirilla,
            "es_detalle_gasto": bool(getattr(documento, "es_detalle_gasto", False)),
            "es_documento_soporte": cls._es_documento_soporte(tipo_doc),
            "es_nota_ajuste_doc_soporte": cls._es_nota_ajuste_doc_soporte(tipo_doc),
            "bolsas_tirilla": bolsas_tirilla,
            "domicilio_tirilla": domicilio_tirilla,
            "flete_tirilla": flete_tirilla,
        }

    @classmethod
    def _formato_desde_request_o_config(
        cls, request, *, pdf_en_navegador: bool = False
    ) -> str:
        """
        Formato: query ``formato`` o ``doc_inv_formato_impresion_predeterminado``.
        """
        predeterminado = ConfiguracionGeneral.doc_inv_formato_impresion_predeterminado()
        formato = predeterminado
        try:
            if request and hasattr(request, "GET"):
                raw = request.GET.get("formato")
                if raw:
                    candidato = str(raw).lower().strip()
                    if candidato in (
                        "carta",
                        "tirilla",
                        "tirilla_pdf",
                        "tirilla_impresora",
                        "precuenta_pdf",
                        "comprobante_pago_pdf",
                    ):
                        formato = candidato
        except Exception:
            formato = predeterminado
        if formato == "tirilla":
            formato = "tirilla_pdf"
        if pdf_en_navegador and formato == "tirilla_impresora":
            return "tirilla_pdf"
        return formato

    @classmethod
    def imprimir_documento_tras_pago(cls, documento_id: int, request):
        """
        Impresión al pagar: respeta config inventario; si es tirilla impresora, envía
        ESC/POS (PrintNode) y devuelve PDF tirilla para el navegador.
        """
        formato_cfg = cls._formato_desde_request_o_config(request)
        if formato_cfg == "tirilla_impresora":
            try:
                from ewoa.pos.services import (
                    documento_factura_impresion_printnode_service as _fact_print,
                )

                DocumentoFacturaImpresionPrintnodeService = (
                    _fact_print.DocumentoFacturaImpresionPrintnodeService
                )

                DocumentoFacturaImpresionPrintnodeService.ejecutar_si_impresora(
                    request.user, int(documento_id)
                )
            except Exception as exc:
                logger.warning(
                    "Pago con imprimir: no se pudo enviar tirilla a impresora "
                    "(documento_id=%s): %s",
                    documento_id,
                    exc,
                )
        formato_pdf = cls._formato_desde_request_o_config(
            request, pdf_en_navegador=True
        )
        request_imp = type(
            "PagarImprimirRequest",
            (),
            {"user": request.user, "GET": {"formato": formato_pdf}},
        )()
        return cls.imprimir_documento(documento_id, request_imp)

    @classmethod
    def _formato_impresion_actual(cls) -> str:
        try:
            if hasattr(cls, "_current_format"):
                return cls._current_format or "carta"
        except (AttributeError, TypeError):
            pass
        return "carta"

    @classmethod
    def _es_formato_tirilla_pdf(cls, formato: str) -> bool:
        return formato in (
            "tirilla",
            "tirilla_pdf",
            "precuenta_pdf",
            "comprobante_pago_pdf",
        )

    @classmethod
    def _template_html_impresion(cls, documento: Documento) -> str:
        formato = cls._formato_impresion_actual()
        if formato == "precuenta_pdf":
            return "pdf_templates/precuenta_pos_80mm.html"
        if formato == "comprobante_pago_pdf":
            return "pdf_templates/comprobante_pago_tirilla.html"
        if cls._es_formato_tirilla_pdf(formato):
            return cls._get_template_name(documento, formato=formato)
        return cls._get_template_name(documento, formato="carta")

    @classmethod
    def _es_formato_tirilla_impresion(cls, formato: str) -> bool:
        return cls._es_formato_tirilla_pdf(formato) or formato in (
            "tirilla",
            "tirilla_pdf",
        )

    @classmethod
    def _template_tirilla_o_alterno(cls, formato: str, alterno: str) -> str:
        if cls._es_formato_tirilla_impresion(formato):
            return "pdf_templates/factura_tirilla.html"
        return alterno

    @classmethod
    def _get_template_name(cls, documento: Documento, formato: str = "carta") -> str:
        """
        Determina el template a usar según el tipo de documento.
        """
        tipo_doc = documento.tipo_de_documento

        if cls._es_documento_soporte(tipo_doc) or cls._es_nota_ajuste_doc_soporte(
            tipo_doc
        ):
            if cls._documento_es_electronico(documento):
                return cls._template_tirilla_o_alterno(
                    formato, "pdf_templates/factura_electronica.html"
                )
            return cls._template_tirilla_o_alterno(
                formato, "pdf_templates/documento_soporte.html"
            )

        if cls._es_compra(tipo_doc):
            return cls._template_tirilla_o_alterno(
                formato, "pdf_templates/factura_compra.html"
            )

        if cls._es_movimiento(tipo_doc):
            return "pdf_templates/factura_movimiento.html"

        if cls._documento_es_electronico(documento):
            return cls._template_tirilla_o_alterno(
                formato, "pdf_templates/factura_electronica.html"
            )

        return cls._template_tirilla_o_alterno(
            formato, "pdf_templates/factura_con_precios.html"
        )

    @classmethod
    def _es_documento_soporte(cls, tipo_documento) -> bool:
        """Determina si el tipo de documento es Documento Soporte.

        Args:
            tipo_documento: Tipo de documento a evaluar

        Returns:
            True si es Documento Soporte
        """
        return (
            tipo_documento.clase_documento == TipoDocumentoConstants.CLASE_DOC_SOPORTE
        )

    @classmethod
    def _es_nota_ajuste_doc_soporte(cls, tipo_documento) -> bool:
        return (
            tipo_documento.clase_documento
            == TipoDocumentoConstants.CLASE_NOTA_AJUSTE_DOC_SOPORTE
        )

    @classmethod
    def _usa_costo_en_impresion(cls, tipo_documento) -> bool:
        """
        Entradas y compras imprimen costo unitario, no precio de venta.
        """
        if cls._es_compra(tipo_documento):
            return True
        return bool(
            getattr(tipo_documento, "es_entrada", None) and tipo_documento.es_entrada()
        )

    @classmethod
    def _es_movimiento(cls, tipo_documento) -> bool:
        """Determina si el tipo de documento es de movimiento.

        Args:
            tipo_documento: Tipo de documento a evaluar

        Returns:
            True si es documento de movimiento
        """
        return tipo_documento.clase_documento == TipoDocumentoConstants.CLASE_MOVIMIENTO

    @classmethod
    def _es_compra(cls, tipo_documento) -> bool:
        """Determina si el tipo de documento es de compra.

        Args:
            tipo_documento: Tipo de documento a evaluar

        Returns:
            True si es documento de compra
        """
        return (
            tipo_documento.clase_documento
            == TipoDocumentoConstants.CLASE_FACTURA_COMPRA
        )

    @classmethod
    def _es_factura_venta_electronica(cls, documento: Documento) -> bool:
        """
        Factura de venta (clase 1) con flag es_documento_electronico.
        """
        tipo = getattr(documento, "tipo_de_documento", None)
        if tipo is None:
            return False
        return (
            tipo.clase_documento == TipoDocumentoConstants.CLASE_FACTURA_VENTA
            and bool(getattr(tipo, "es_documento_electronico", False))
        )

    @classmethod
    def _es_venta_electronica(cls, tipo_documento) -> bool:
        """Determina si el tipo de documento es venta electrónica.

        Solo aplica cuando el tipo tiene marcado es_documento_electronico.
        """
        return (
            tipo_documento.clase_documento == TipoDocumentoConstants.CLASE_FACTURA_VENTA
            and bool(getattr(tipo_documento, "es_documento_electronico", False))
        )

    @classmethod
    def _registrar_impresion(cls, documento: Documento, usuario):
        """Registra el evento de impresión en la base de datos.

        Args:
            documento: Documento impreso
            usuario: Usuario que imprimió
        """
        try:
            DocumentoImpresion.objects.create(
                documento=documento,
                usuario=usuario.username if usuario else "Sistema",
            )
        except Exception:
            # No fallar si no se puede registrar la impresión
            pass

    @classmethod
    def obtener_formatos_disponibles(cls) -> List[Dict[str, str]]:
        """Retorna la lista de formatos de impresión disponibles.

        Returns:
            Lista de diccionarios con información de formatos
        """
        return [
            {
                "codigo": "VENTA_ELECTRONICA",
                "nombre": "Venta Electrónica",
                "descripcion": "Formato para factura electrónica DIAN",
            },
            {
                "codigo": "VENTA_ESTANDAR",
                "nombre": "Venta Estándar",
                "descripcion": "Formato para ventas no electrónicas",
            },
            {
                "codigo": "COMPRA",
                "nombre": "Compra",
                "descripcion": "Formato para documentos de compra",
            },
            {
                "codigo": "INVENTARIO",
                "nombre": "Inventario",
                "descripcion": "Formato para movimientos de inventario",
            },
        ]
