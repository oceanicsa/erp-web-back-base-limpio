"""Montaje de factura de compra en ERP desde adjunto de correo."""

from __future__ import annotations
from django.utils.translation import gettext as _

import logging
from datetime import date, datetime, timedelta
from decimal import Decimal
from typing import Any, Optional

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import IntegrityError
from django.utils import timezone

from ewoa.common.models.tercero import Tercero
from ewoa.core.services.notification_service import enviar_notificacion_empresa
from ewoa.core.tenant_transaction import atomic_tenant
from ewoa.inventory.constants.tipo_documento_constants import TipoDocumentoConstants
from ewoa.inventory.errors.errores_documento import DocumentoCreateError
from ewoa.inventory.models.correo_factura_compra import CorreoFacturaCompraConfig
from ewoa.inventory.models.documentos import (
    ClasificacionCompraEstadoChoices,
    Documento,
    ModoDetalleDocumentoChoices,
    OrigenChoices,
)
from ewoa.inventory.models.gasto_documento import GastoDocumento
from ewoa.inventory.models.tipo_documento import TipoDocumento
from ewoa.inventory.services.correo_factura_compra.catalogo_pendiente_service import (
    CorreoFacturaCatalogoPendienteService,
)
from ewoa.inventory.services.correo_factura_compra.clasificacion_service import (
    ClasificacionCompraService,
)
from ewoa.inventory.services.correo_factura_compra.types import CorreoAdjunto
from ewoa.inventory.services.documento_desde_xml_service import (
    DocumentoDesdeXmlService,
    _PayloadSerializer,
)
from ewoa.inventory.services.documento_item_services import DocumentoItemService
from ewoa.inventory.services.documento_services import DocumentoService
from ewoa.inventory.services.factura_homologacion_service import (
    ESTADO_VINCULADO,
    TIPO_LINEA_GASTO,
)
from ewoa.inventory.services.factura_lectura_ia_service import (
    FacturaLecturaError,
    FacturaLecturaIaService,
    FacturaLecturaResultado,
)
from ewoa.inventory.services.factura_ocr_admin_config_service import (
    FacturaOcrAdminConfigService,
)
from ewoa.inventory.services.gasto_documento_services import GastoDocumentoService

logger = logging.getLogger(__name__)
User = get_user_model()
_MAX_ADJUNTO_BYTES = 15 * 1024 * 1024


class FacturaDesdeCorreoService:
    _MAX_ADJUNTO_BYTES = _MAX_ADJUNTO_BYTES

    @staticmethod
    def _usuario_sistema() -> Any:
        from ewoa.core.middleware import get_current_db_name

        db_alias = get_current_db_name()
        qs = User.objects
        if db_alias and db_alias != "default":
            qs = User.objects.using(db_alias)
        user = qs.filter(is_superuser=True, is_active=True).order_by("id").first()
        if not user:
            raise RuntimeError(_("No hay superusuario activo en el tenant."))
        return user

    @staticmethod
    def _resolver_tipo_documento(config: CorreoFacturaCompraConfig) -> TipoDocumento:
        if config.tipo_documento_id:
            return TipoDocumento.objects.get(pk=config.tipo_documento_id)
        tipo = (
            TipoDocumento.objects.filter(
                clase_documento=TipoDocumentoConstants.CLASE_FACTURA_COMPRA,
                activo=True,
            )
            .order_by("id")
            .first()
        )
        if not tipo:
            raise ValueError(_("No hay tipo de documento factura compra activo."))
        return tipo

    @staticmethod
    def _fecha_es_plausible(fecha_doc: date) -> bool:
        hoy = timezone.localdate()
        minima = hoy - timedelta(days=730)
        maxima = hoy + timedelta(days=45)
        return minima <= fecha_doc <= maxima

    @classmethod
    def _parse_fecha(
        cls,
        valor: Optional[str],
        *,
        fecha_correo: Optional[datetime] = None,
    ) -> date:
        hoy = timezone.localdate()
        parsed: Optional[date] = None

        if valor:
            texto = str(valor).strip()
            for fmt in ("%Y-%m-%d", "%d/%m/%Y", "%d-%m-%Y"):
                try:
                    parsed = datetime.strptime(texto[:10], fmt).date()
                    break
                except ValueError:
                    continue

        if parsed and cls._fecha_es_plausible(parsed):
            return parsed

        if fecha_correo is not None:
            if timezone.is_aware(fecha_correo):
                return timezone.localtime(fecha_correo).date()
            return fecha_correo.date()

        return parsed or hoy

    @staticmethod
    def _documento_por_message_id(message_id: str) -> Documento | None:
        return Documento.objects.filter(correo_message_id=message_id).first()

    @classmethod
    def _crear_documento_correo(
        cls,
        *,
        user: Any,
        payload: dict,
        message_id: str,
    ) -> Documento:
        payload = {
            **payload,
            "origen": OrigenChoices.EMAIL,
            "correo_message_id": message_id,
        }
        try:
            doc_result = DocumentoService.crear_documento(
                user, _PayloadSerializer(payload)
            )
            return Documento.objects.get(pk=doc_result["data"]["id"])
        except (IntegrityError, DocumentoCreateError):
            existente = cls._documento_por_message_id(message_id)
            if existente:
                return existente
            raise

    @classmethod
    @atomic_tenant
    def procesar_adjunto(
        cls,
        *,
        config: CorreoFacturaCompraConfig,
        adjunto: CorreoAdjunto,
        message_id: str,
        empresa_id: int,
        fecha_correo: Optional[datetime] = None,
    ) -> Documento:
        existente = cls._documento_por_message_id(message_id)
        if existente:
            return existente

        tamano = len(adjunto.contenido or b"")
        if tamano > cls._MAX_ADJUNTO_BYTES:
            raise ValueError(
                f"El adjunto supera el tamaño máximo permitido "
                f"({cls._MAX_ADJUNTO_BYTES // (1024 * 1024)} MB)."
            )

        user = cls._usuario_sistema()
        uploaded = SimpleUploadedFile(
            name=adjunto.nombre,
            content=adjunto.contenido,
            content_type=adjunto.content_type,
        )

        ocr_config = FacturaOcrAdminConfigService.obtener_config_para_empresa(
            empresa_id
        )
        try:
            resultado = FacturaLecturaIaService.leer_factura_desde_archivo(
                uploaded,
                user,
                canal_correo=True,
                ocr_config=ocr_config,
            )
            return cls._crear_desde_lectura(
                user=user,
                config=config,
                resultado=resultado,
                message_id=message_id,
                empresa_id=empresa_id,
                fecha_correo=fecha_correo,
            )
        except FacturaLecturaError as exc:
            return cls._crear_stub_revision(
                user=user,
                config=config,
                message_id=message_id,
                motivo=str(exc),
                empresa_id=empresa_id,
                fecha_correo=fecha_correo,
            )

    @classmethod
    def _crear_desde_lectura(
        cls,
        *,
        user: Any,
        config: CorreoFacturaCompraConfig,
        resultado: FacturaLecturaResultado,
        message_id: str,
        empresa_id: int,
        fecha_correo: Optional[datetime] = None,
    ) -> Documento:
        enc = resultado.encabezado
        tipo_documento = cls._resolver_tipo_documento(config)
        tercero = None
        if enc.tercero_id:
            tercero = Tercero.objects.filter(pk=enc.tercero_id).first()

        prefijo = DocumentoDesdeXmlService._resolver_prefijo_erp(tipo_documento)
        modo, clasif = ClasificacionCompraService.proponer(resultado, enc.tercero_id)
        requiere_revision = any(
            it.estado_homologacion != ESTADO_VINCULADO for it in resultado.items
        )

        payload: dict = {
            "tipo_de_documento": tipo_documento.id,
            "prefijo": prefijo,
            "fecha": cls._parse_fecha(enc.fecha, fecha_correo=fecha_correo).isoformat(),
            "modo_detalle": modo,
            "clasificacion_compra_estado": clasif,
            "requiere_revision_correo": requiere_revision,
        }
        if tercero:
            payload["tercero"] = tercero.id
        if enc.numero_documento_externo:
            payload["documento_externo"] = enc.numero_documento_externo
        if enc.observacion:
            payload["observaciones"] = enc.observacion

        documento = cls._crear_documento_correo(
            user=user,
            payload=payload,
            message_id=message_id,
        )
        if (
            documento.documentos_items.exists()
            or GastoDocumento.objects.filter(documento_id=documento.id).exists()
        ):
            return documento

        cls._crear_lineas(user, documento, resultado)
        cls._notificar(empresa_id, documento, tercero)
        return documento

    @staticmethod
    def _observacion_item_correo(it, *, sin_homologar: bool = False) -> str:
        prefijo = "CORREO|SIN_HOMOLOGAR" if sin_homologar else "CORREO"
        codigo = (it.codigo_proveedor or "").strip()
        descripcion = (it.descripcion_factura or "").strip()[:200]
        if codigo:
            return f"{prefijo}|COD:{codigo}|{descripcion}"
        return f"{prefijo}|{descripcion}"

    @classmethod
    def _crear_linea_gasto_vinculada(cls, user: Any, documento: Documento, it) -> None:
        if it.tipo_linea != TIPO_LINEA_GASTO or not it.gasto_id:
            return
        if it.estado_homologacion != ESTADO_VINCULADO:
            return
        base = (it.cantidad or Decimal("1")) * (it.valor_unitario or Decimal("0"))
        GastoDocumentoService.adicionar(
            user,
            {
                "documento_id": documento.id,
                "gasto_id": it.gasto_id,
                "valor_base": str(base),
                "porcentaje_iva": str(it.impuesto_porcentaje or 0),
                "observacion": it.descripcion_factura or "",
            },
        )

    @classmethod
    def _crear_linea_gasto_pendiente(cls, user: Any, documento: Documento, it) -> None:
        gasto = CorreoFacturaCatalogoPendienteService.resolver_gasto_pendiente()
        base = (it.cantidad or Decimal("1")) * (it.valor_unitario or Decimal("0"))
        GastoDocumentoService.adicionar(
            user,
            {
                "documento_id": documento.id,
                "gasto_id": gasto.id,
                "valor_base": str(base),
                "porcentaje_iva": str(it.impuesto_porcentaje or 0),
                "observacion": cls._observacion_item_correo(it, sin_homologar=True),
            },
        )

    @classmethod
    def _crear_linea_producto_vinculada(
        cls, user: Any, documento: Documento, it, *, bodega_id: int
    ) -> None:
        if not it.producto_id or it.estado_homologacion != ESTADO_VINCULADO:
            return
        payload = {
            "documento": documento.id,
            "bodega": bodega_id,
            "producto": it.producto_id,
            "cantidad": str(it.cantidad or 1),
            "costo_unitario": str(it.valor_unitario or 0),
            "descuento_valor": "0",
            "observaciones": cls._observacion_item_correo(it),
        }
        DocumentoItemService.crear_item(user, _PayloadSerializer(payload))

    @classmethod
    def _crear_linea_producto_pendiente(
        cls, user: Any, documento: Documento, it, *, bodega_id: int
    ) -> None:
        producto = CorreoFacturaCatalogoPendienteService.resolver_producto_pendiente()
        payload = {
            "documento": documento.id,
            "bodega": bodega_id,
            "producto": producto.id,
            "cantidad": str(it.cantidad or 1),
            "costo_unitario": str(it.valor_unitario or 0),
            "descuento_valor": "0",
            "observaciones": cls._observacion_item_correo(it, sin_homologar=True),
        }
        DocumentoItemService.crear_item(user, _PayloadSerializer(payload))

    @classmethod
    def _crear_lineas(
        cls, user: Any, documento: Documento, resultado: FacturaLecturaResultado
    ) -> None:
        items = resultado.items or []
        vinculados = [it for it in items if it.estado_homologacion == ESTADO_VINCULADO]
        pendientes = [
            it
            for it in items
            if it.estado_homologacion != ESTADO_VINCULADO
            and (it.descripcion_factura or "").strip()
        ]

        if documento.modo_detalle == ModoDetalleDocumentoChoices.GASTO:
            for it in vinculados:
                cls._crear_linea_gasto_vinculada(user, documento, it)
            if pendientes and not documento.documentos_items.exists():
                for it in pendientes:
                    cls._crear_linea_gasto_pendiente(user, documento, it)
            return

        bodega = DocumentoDesdeXmlService._resolver_bodega_para_items(documento)
        for it in vinculados:
            cls._crear_linea_producto_vinculada(
                user, documento, it, bodega_id=bodega.id
            )

        if not pendientes:
            return

        usar_gasto_pendiente = (
            all(it.tipo_linea == TIPO_LINEA_GASTO for it in pendientes)
            and not documento.documentos_items.exists()
        )
        if usar_gasto_pendiente:
            for it in pendientes:
                cls._crear_linea_gasto_pendiente(user, documento, it)
            return

        for it in pendientes:
            cls._crear_linea_producto_pendiente(
                user, documento, it, bodega_id=bodega.id
            )

    @classmethod
    def _crear_stub_revision(
        cls,
        *,
        user: Any,
        config: CorreoFacturaCompraConfig,
        message_id: str,
        motivo: str,
        empresa_id: int,
        fecha_correo: Optional[datetime] = None,
    ) -> Documento:
        tipo_documento = cls._resolver_tipo_documento(config)
        prefijo = DocumentoDesdeXmlService._resolver_prefijo_erp(tipo_documento)
        payload = {
            "tipo_de_documento": tipo_documento.id,
            "prefijo": prefijo,
            "fecha": cls._parse_fecha(None, fecha_correo=fecha_correo).isoformat(),
            "observaciones": (
                f"Factura recibida por correo — requiere revisión manual. {motivo}"
            ),
            "requiere_revision_correo": True,
            "clasificacion_compra_estado": ClasificacionCompraEstadoChoices.SIN_CLASIFICAR,
        }
        documento = cls._crear_documento_correo(
            user=user,
            payload=payload,
            message_id=message_id,
        )
        cls._notificar(empresa_id, documento, None)
        return documento

    @staticmethod
    def _notificar(
        empresa_id: int, documento: Documento, tercero: Optional[Tercero]
    ) -> None:
        proveedor = (tercero.descripcion if tercero else "") or "proveedor"
        enviar_notificacion_empresa(
            empresa_id,
            titulo="Factura recibida por correo",
            mensaje=(
                f"FC {documento.prefijo}-{documento.numero_documento} de {proveedor}. "
                "Requiere revisión. Pulse para abrir."
            ),
            nivel="info",
            evento="factura_correo_recibida",
            documento_id=documento.id,
            tipo_documento_id=documento.tipo_de_documento_id,
            prefijo=documento.prefijo,
            numero_documento=documento.numero_documento,
        )
