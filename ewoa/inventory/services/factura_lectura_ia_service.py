"""Servicio orquestador para lectura de facturas de compra con IA Vision.

Flujo:
  1. Verificar cupo mensual OCR compartido (FacturaOcrCupoService / admin).
  2. Pre-extraer texto e imagen (PDF) o convertir imagen a base64.
  3. Llamar a OpenAI Vision para extraer datos estructurados.
  4. Buscar tercero por NIT en la BD.
  5. Homologar ítems contra el catálogo (sin forzar match).
  6. Registrar auditoría (counts_for_quota=True).
  7. Retornar FacturaLecturaResultado.

El servicio NO crea ningún Documento ni DocumentoItem.
"""

from __future__ import annotations

import base64
import logging
import re
from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation
from typing import Any, Dict, List, Optional

from django.core.files.uploadedfile import UploadedFile
from django.utils import timezone

from ewoa.common.models.tercero import Tercero
from ewoa.core.tenant_transaction import resolve_ia_db_alias
from ewoa.ia.models.auditoria import IaCanal
from ewoa.inventory.services.factura_homologacion_service import (
    FacturaHomologacionService,
)
from ewoa.inventory.services.factura_ocr_admin_config_service import (
    FacturaOcrAdminConfig,
    FacturaOcrAdminConfigService,
)
from ewoa.inventory.services.factura_ocr_cupo_service import FacturaOcrCupoService
from ewoa.inventory.services.factura_ocr_vision_service import FacturaOcrVisionService
from ewoa.inventory.services.factura_pdf_to_image_service import (
    FacturaPdfProcesamientoError,
    FacturaPdfToImageService,
)

logger = logging.getLogger(__name__)

_SOLO_DIGITOS = re.compile(r"\D+")
_VALORES_TEXTO_VACIO = frozenset({"none", "null", "n/a", "na", "undefined"})
_NON_FACTURA_COMPRA_CORREO = re.compile(
    r"\b("
    r"apple|google\s+llc|google\s+one|google\s+play|app\s+store|itunes|"
    r"microsoft\s+store|amazon\s+appstore|"
    r"suscripci[oó]n|subscription|recibo\s+de\s+la\s+tienda|"
    r"confirmaci[oó]n\s+de\s+suscripci[oó]n|subscription\s+confirmed"
    r")\b",
    re.IGNORECASE,
)
_NIT_MIN_DIGITOS_CORREO = 9

_LIMITE_DEFAULT = 10
_EXTENSIONES_IMAGEN = {"jpg", "jpeg", "png", "webp"}
_EXTENSIONES_PDF = {"pdf"}


class FacturaLecturaError(Exception):
    """Error de negocio durante la lectura de factura."""

    def __init__(self, mensaje: str, status_code: int = 400):
        self.mensaje = mensaje
        self.status_code = status_code
        super().__init__(mensaje)


class FacturaCupoAgotadoError(FacturaLecturaError):
    def __init__(self, consumo: int, limite: int):
        super().__init__(
            f"Ha alcanzado el límite mensual de {limite} lecturas de factura. "
            f"Lleva {consumo} este mes.",
            status_code=429,
        )


class FacturaLecturaInactivaError(FacturaLecturaError):
    def __init__(self):
        super().__init__(
            "La lectura de facturas con IA no está habilitada para su empresa.",
            status_code=403,
        )


@dataclass
class ItemLecturaResultado:
    descripcion_factura: str
    cantidad: Decimal
    valor_unitario: Decimal
    impuesto_porcentaje: Optional[Decimal]
    codigo_proveedor: Optional[str]
    estado_homologacion: str
    tipo_linea: str
    producto_id: Optional[int]
    producto_codigo: Optional[str]
    producto_nombre_erp: Optional[str]
    gasto_id: Optional[int]
    gasto_codigo: Optional[str]
    gasto_nombre: Optional[str]


@dataclass
class TerceroLecturaMatch:
    id: int
    telefono: Optional[str] = None
    correo: Optional[str] = None


@dataclass
class EncabezadoLecturaResultado:
    proveedor_nombre: Optional[str]
    proveedor_nit: Optional[str]
    proveedor_telefono: Optional[str]
    proveedor_correo: Optional[str]
    numero_documento_externo: Optional[str]
    fecha: Optional[str]
    subtotal: Optional[Decimal]
    impuestos: Optional[Decimal]
    total: Optional[Decimal]
    observacion: Optional[str]
    tercero_id: Optional[int]


@dataclass
class CupoLecturaResultado:
    limite_mensual: int
    consumo_mes: int
    disponibles: int


@dataclass
class FacturaLecturaResultado:
    encabezado: EncabezadoLecturaResultado
    items: List[ItemLecturaResultado]
    cupo: CupoLecturaResultado
    advertencias: List[str] = field(default_factory=list)


class FacturaLecturaIaService:
    @classmethod
    def leer_factura(cls, archivo: UploadedFile, user: Any) -> FacturaLecturaResultado:
        return cls.leer_factura_desde_archivo(archivo, user, canal_correo=False)

    @classmethod
    def leer_factura_desde_archivo(
        cls,
        archivo: UploadedFile,
        user: Any,
        *,
        canal_correo: bool = False,
        ocr_config: Optional[FacturaOcrAdminConfig] = None,
    ) -> FacturaLecturaResultado:
        """
        Lee una factura de compra (imagen o PDF) y retorna datos pre-llenados.

        No crea ningún Documento ni DocumentoItem.
        """
        db_alias = resolve_ia_db_alias(user)

        ocr_config = ocr_config or FacturaOcrAdminConfigService.obtener_config(user)
        if not ocr_config.activo:
            if ocr_config.fuente in ("admin_api", "admin_db"):
                raise FacturaLecturaInactivaError()

        limite, consumo = cls._obtener_estado_cupo(
            db_alias, user, ocr_config=ocr_config
        )
        if consumo >= limite:
            raise FacturaCupoAgotadoError(consumo=consumo, limite=limite)

        advertencias: List[str] = []
        imagen_base64, mime, texto_crudo = cls._procesar_archivo(archivo, advertencias)

        datos_raw = FacturaOcrVisionService.extraer_datos_factura(
            imagen_base64=imagen_base64,
            mime=mime,
            texto_crudo=texto_crudo,
        )

        cls._validar_coherencia_totales(datos_raw, advertencias)

        if canal_correo:
            cls._validar_factura_compra_correo(datos_raw)

        proveedor_nombre = cls._limpiar_texto(datos_raw.get("proveedor_nombre"))
        proveedor_nit = cls._normalizar_nit_proveedor(datos_raw.get("proveedor_nit"))
        if canal_correo:
            tercero_match = cls._buscar_tercero_por_nit(proveedor_nit, estricto=True)
            if not tercero_match:
                advertencias.append(
                    "No se encontró proveedor registrado con el NIT extraído. "
                    "Seleccione el tercero manualmente."
                )
        else:
            tercero_match = cls._buscar_tercero_por_nit(proveedor_nit)
            if not tercero_match and proveedor_nombre:
                tercero_match = cls._buscar_tercero_por_nombre(proveedor_nombre)
        tercero_id = tercero_match.id if tercero_match else None

        proveedor_telefono = cls._limpiar_texto(datos_raw.get("proveedor_telefono"))
        proveedor_correo = cls._limpiar_texto(datos_raw.get("proveedor_correo"))
        if tercero_match:
            if tercero_match.telefono:
                proveedor_telefono = tercero_match.telefono
            if tercero_match.correo:
                proveedor_correo = tercero_match.correo

        items_raw: List[Dict[str, Any]] = cls._sanitizar_items_raw(
            datos_raw.get("items") or []
        )
        items_homologados = FacturaHomologacionService.homologar_items(
            items=items_raw,
            tercero_id=tercero_id,
        )

        canal = IaCanal.CORREO if canal_correo else IaCanal.ERP
        cls._registrar_auditoria(
            user=user,
            db_alias=db_alias,
            nombre_archivo=archivo.name or "factura",
            total_items=len(items_homologados),
            canal=canal,
        )

        consumo_nuevo = consumo + 1
        disponibles = max(limite - consumo_nuevo, 0)

        encabezado = EncabezadoLecturaResultado(
            proveedor_nombre=proveedor_nombre,
            proveedor_nit=proveedor_nit,
            proveedor_telefono=proveedor_telefono,
            proveedor_correo=proveedor_correo,
            numero_documento_externo=cls._limpiar_texto(
                datos_raw.get("numero_factura")
            ),
            fecha=cls._limpiar_texto(datos_raw.get("fecha")),
            subtotal=cls._a_decimal(datos_raw.get("subtotal")),
            impuestos=cls._a_decimal(datos_raw.get("impuestos")),
            total=cls._a_decimal(datos_raw.get("total")),
            observacion=cls._limpiar_texto(datos_raw.get("observacion")),
            tercero_id=tercero_id,
        )

        items = [
            ItemLecturaResultado(
                descripcion_factura=it.get("descripcion") or "",
                cantidad=cls._a_decimal(it.get("cantidad")) or Decimal("1"),
                valor_unitario=cls._a_decimal(it.get("valor_unitario")) or Decimal("0"),
                impuesto_porcentaje=cls._a_decimal(it.get("impuesto_porcentaje")),
                codigo_proveedor=it.get("codigo_proveedor") or None,
                estado_homologacion=it.get("estado_homologacion", "sin_homologar"),
                tipo_linea=it.get("tipo_linea") or "producto",
                producto_id=it.get("producto_id"),
                producto_codigo=it.get("producto_codigo"),
                producto_nombre_erp=it.get("producto_nombre_erp"),
                gasto_id=it.get("gasto_id"),
                gasto_codigo=it.get("gasto_codigo"),
                gasto_nombre=it.get("gasto_nombre"),
            )
            for it in items_homologados
        ]

        sin_homologar = sum(
            1 for it in items if it.estado_homologacion == "sin_homologar"
        )
        if sin_homologar:
            advertencias.append(
                f"{sin_homologar} ítem(s) no se encontraron en el catálogo. "
                "Deberás vincularlos o crear los productos manualmente."
            )

        return FacturaLecturaResultado(
            encabezado=encabezado,
            items=items,
            cupo=CupoLecturaResultado(
                limite_mensual=limite,
                consumo_mes=consumo_nuevo,
                disponibles=disponibles,
            ),
            advertencias=advertencias,
        )

    @staticmethod
    def _resolver_limite_mensual(
        user: Any,
        ocr_config: Optional[FacturaOcrAdminConfig] = None,
    ) -> int:
        config = ocr_config or FacturaOcrAdminConfigService.obtener_config(user)
        if config.limite_mensual is not None and config.limite_mensual > 0:
            return int(config.limite_mensual)
        fallback = FacturaOcrAdminConfigService._limite_fallback_settings()
        return fallback if fallback is not None else _LIMITE_DEFAULT

    @staticmethod
    def _obtener_estado_cupo(
        db_alias: str,
        user: Any,
        ocr_config: Optional[FacturaOcrAdminConfig] = None,
    ) -> tuple[int, int]:
        """Retorna (limite, consumo_mes_actual) — cupo OCR compartido con extractos."""
        limite = FacturaLecturaIaService._resolver_limite_mensual(
            user, ocr_config=ocr_config
        )
        consumo = FacturaOcrCupoService.consumo_mes(db_alias)
        return limite, consumo

    @staticmethod
    def _procesar_archivo(
        archivo: UploadedFile,
        advertencias: List[str],
    ) -> tuple[str, str, Optional[str]]:
        """
        Retorna (imagen_base64, mime, texto_crudo).

        Para PDFs usa FacturaPdfToImageService para pre-extraer texto (doble verificación).
        Para imágenes convierte directo a base64.
        """
        nombre = (archivo.name or "").lower()
        extension = nombre.rsplit(".", 1)[-1] if "." in nombre else ""

        if extension in _EXTENSIONES_PDF or archivo.content_type == "application/pdf":
            try:
                imagen_base64, texto_crudo = FacturaPdfToImageService.procesar_pdf(
                    archivo
                )
            except FacturaPdfProcesamientoError as exc:
                raise FacturaLecturaError(exc.mensaje) from exc
            return imagen_base64, "image/png", texto_crudo

        mime_map = {
            "jpg": "image/jpeg",
            "jpeg": "image/jpeg",
            "png": "image/png",
            "webp": "image/webp",
        }
        mime = mime_map.get(extension) or (archivo.content_type or "image/jpeg")

        archivo.seek(0)
        imagen_base64 = base64.b64encode(archivo.read()).decode("utf-8")
        archivo.seek(0)
        return imagen_base64, mime, None

    @staticmethod
    def _normalizar_nit_proveedor(nit: Optional[str]) -> Optional[str]:
        """NIT colombiano sin dígito de verificación ni separadores."""
        if not nit:
            return None
        nit_str = str(nit).strip()
        if not nit_str:
            return None
        base = nit_str.split("-", 1)[0].strip()
        base = base.replace(".", "").replace(" ", "")
        return base or None

    @staticmethod
    def _limpiar_texto(valor: Any) -> Optional[str]:
        if valor is None:
            return None
        texto = str(valor).strip()
        if not texto or texto.lower() in _VALORES_TEXTO_VACIO:
            return None
        return texto

    @staticmethod
    def _sanitizar_items_raw(items: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        sanitizados: List[Dict[str, Any]] = []
        for item in items:
            if not isinstance(item, dict):
                continue
            sanitizados.append(
                {
                    **item,
                    "descripcion": FacturaLecturaIaService._limpiar_texto(
                        item.get("descripcion")
                    )
                    or "",
                    "codigo_proveedor": FacturaLecturaIaService._limpiar_texto(
                        item.get("codigo_proveedor")
                    ),
                }
            )
        return sanitizados

    @staticmethod
    def _normalizar_nit_digitos(nit: Optional[str]) -> Optional[str]:
        if not nit:
            return None
        digitos = _SOLO_DIGITOS.sub("", str(nit).strip())
        return digitos or None

    @staticmethod
    def _tercero_a_match(tercero: Tercero) -> TerceroLecturaMatch:
        telefono_obj = next(iter(tercero.telefonos_tercero.all()), None)
        correo_obj = next(iter(tercero.emails_tercero.all()), None)
        return TerceroLecturaMatch(
            id=tercero.id,
            telefono=telefono_obj.telefono if telefono_obj else None,
            correo=correo_obj.email if correo_obj else None,
        )

    @staticmethod
    def _query_terceros():
        return Tercero.objects.filter(activo=True).prefetch_related(
            "telefonos_tercero", "emails_tercero"
        )

    @classmethod
    def _validar_factura_compra_correo(cls, datos_raw: Dict[str, Any]) -> None:
        """Rechaza recibos digitales que no son facturas de compra colombianas."""
        proveedor_nombre = cls._limpiar_texto(datos_raw.get("proveedor_nombre")) or ""
        observacion = cls._limpiar_texto(datos_raw.get("observacion")) or ""
        texto = f"{proveedor_nombre} {observacion}".strip()
        if texto and _NON_FACTURA_COMPRA_CORREO.search(texto):
            raise FacturaLecturaError(
                "El adjunto no es una factura de compra de proveedor colombiano "
                "(parece recibo digital o suscripción)."
            )

        proveedor_nit = cls._normalizar_nit_proveedor(datos_raw.get("proveedor_nit"))
        nit_digitos = cls._normalizar_nit_digitos(datos_raw.get("proveedor_nit"))
        nit_len = len(nit_digitos or proveedor_nit or "")
        if nit_len < _NIT_MIN_DIGITOS_CORREO:
            raise FacturaLecturaError(
                "No se encontró NIT colombiano del proveedor en el documento. "
                "Verifique que el adjunto sea una factura de compra válida."
            )

    @staticmethod
    def _buscar_tercero_por_nit(
        nit: Optional[str],
        *,
        estricto: bool = False,
    ) -> Optional[TerceroLecturaMatch]:
        nit_base = FacturaLecturaIaService._normalizar_nit_proveedor(nit)
        nit_digitos = FacturaLecturaIaService._normalizar_nit_digitos(nit)
        if not nit_base and not nit_digitos:
            return None

        qs = FacturaLecturaIaService._query_terceros()

        if nit_base:
            tercero = qs.filter(identificacion=nit_base).first()
            if tercero:
                return FacturaLecturaIaService._tercero_a_match(tercero)

            tercero = qs.filter(identificacion__startswith=f"{nit_base}-").first()
            if tercero:
                return FacturaLecturaIaService._tercero_a_match(tercero)

        if estricto:
            return None

        if nit_digitos and nit_digitos != nit_base:
            tercero = qs.filter(identificacion=nit_digitos).first()
            if tercero:
                return FacturaLecturaIaService._tercero_a_match(tercero)

        if nit_digitos and len(nit_digitos) >= 6:
            base, dv = nit_digitos[:-1], nit_digitos[-1]
            tercero = qs.filter(identificacion=base, digito_verificacion=dv).first()
            if tercero:
                return FacturaLecturaIaService._tercero_a_match(tercero)

            tercero = qs.filter(identificacion=base).first()
            if tercero:
                return FacturaLecturaIaService._tercero_a_match(tercero)

            tercero = qs.filter(identificacion__startswith=base).first()
            if tercero:
                return FacturaLecturaIaService._tercero_a_match(tercero)

        prefijo = (nit_base or nit_digitos or "")[:6]
        if len(prefijo) >= 6:
            for tercero in qs.filter(identificacion__icontains=prefijo).iterator():
                db_digitos = _SOLO_DIGITOS.sub("", tercero.identificacion or "")
                if not db_digitos:
                    continue
                if db_digitos == nit_digitos or db_digitos.startswith(nit_base or ""):
                    return FacturaLecturaIaService._tercero_a_match(tercero)
                db_base = db_digitos[:-1] if len(db_digitos) > 1 else db_digitos
                if nit_base and db_base == nit_base:
                    return FacturaLecturaIaService._tercero_a_match(tercero)

        return None

    @staticmethod
    def _buscar_tercero_por_nombre(
        nombre: Optional[str],
    ) -> Optional[TerceroLecturaMatch]:
        nombre_limpio = FacturaLecturaIaService._limpiar_texto(nombre)
        if not nombre_limpio or len(nombre_limpio) < 3:
            return None

        tercero = (
            FacturaLecturaIaService._query_terceros()
            .filter(
                descripcion__icontains=nombre_limpio[:80],
                es_proveedor=True,
            )
            .first()
        )
        if not tercero:
            return None
        return FacturaLecturaIaService._tercero_a_match(tercero)

    @staticmethod
    def _validar_coherencia_totales(
        datos_raw: Dict[str, Any],
        advertencias: List[str],
    ) -> None:
        subtotal = FacturaLecturaIaService._a_decimal(datos_raw.get("subtotal"))
        impuestos = FacturaLecturaIaService._a_decimal(datos_raw.get("impuestos"))
        total = FacturaLecturaIaService._a_decimal(datos_raw.get("total"))

        if subtotal is None or impuestos is None or total is None:
            return

        esperado = subtotal + impuestos
        diferencia = abs(esperado - total)
        if diferencia > Decimal("1"):
            advertencias.append(
                f"Los totales no cuadran (subtotal + IVA = {esperado}, total leído = {total}). "
                "Revisa antes de confirmar."
            )

    @staticmethod
    def _registrar_auditoria(
        user: Any,
        db_alias: str,
        nombre_archivo: str,
        total_items: int,
        canal=IaCanal.ERP,
    ) -> None:
        FacturaOcrCupoService.registrar_lectura_factura(
            user,
            db_alias,
            nombre_archivo=nombre_archivo,
            total_items=total_items,
            canal=canal,
        )

    @staticmethod
    def _a_decimal(valor: Any) -> Optional[Decimal]:
        if valor is None:
            return None
        try:
            return Decimal(str(valor))
        except InvalidOperation:
            return None
