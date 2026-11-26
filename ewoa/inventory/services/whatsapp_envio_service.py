"""Envío de documento electrónico por WhatsApp (acción explícita desde el front)."""

from __future__ import annotations

import logging
import re
import unicodedata
from typing import TYPE_CHECKING, Any, Dict, List, Optional

from django.contrib.auth.models import AbstractUser

from ewoa.common.models.tercero import TerceroTelefono
from ewoa.core.services.company_db_resolver import get_company_db_name
from ewoa.inventory.errors.errores_documento import (
    DocumentoNotFoundError,
    DocumentoPermissionError,
    DocumentoWhatsappLimiteAgotadoError,
    DocumentoWhatsappMicroservicioError,
    DocumentoWhatsappNoEnviadoDianError,
    DocumentoWhatsappSinTelefonoError,
    DocumentoWhatsappYaEnviadoError,
)
from ewoa.inventory.models.documentos import (
    Documento,
    DocumentoElectronico,
    DocumentoElectronicoEnvioWhatsapp,
    EstadoEnvioChoices,
)
from ewoa.inventory.services.documento_impresion_service import (
    DocumentoImpresionService,
)
from ewoa.inventory.services.documento_services import DocumentoService
from ewoa.inventory.services.whatsapp_cupo_service import obtener_cupo_whatsapp
from ewoa.inventory.services.whatsapp_microservice_client import (
    enviar_documento_whatsapp,
    respuesta_es_exitosa,
)

if TYPE_CHECKING:
    from django.http import HttpRequest

logger = logging.getLogger(__name__)


def _documento_es_electronico(documento: Documento) -> bool:
    return DocumentoImpresionService._documento_es_electronico(documento)


def _whatsapp_ya_enviado_exitoso(
    db_alias: str,
    documento_id: int,
) -> bool:
    return (
        DocumentoElectronicoEnvioWhatsapp.objects.using(db_alias)
        .filter(documento_id=documento_id, exito=True)
        .exists()
    )


def _inyectar_titulo_pdf(pdf_bytes: bytes, titulo: str) -> bytes:
    """
    Escribe /Title en el PDF vía actualización incremental (sin dependencias extra).
    WeasyPrint referencia Info pero no rellena Title; Meta/lectores sí leen este campo.
    """
    titulo = (titulo or "").strip()
    if not pdf_bytes or not titulo:
        return pdf_bytes

    titulo_utf16 = b"\xfe\xff" + titulo.encode("utf-16-be")
    title_token = f"/Title <{titulo_utf16.hex().upper()}>".encode("ascii")

    roots = re.findall(rb"/Root\s+(\d+)\s+0\s+R", pdf_bytes)
    sizes = re.findall(rb"/Size\s+(\d+)", pdf_bytes)
    if not roots or not sizes:
        return pdf_bytes

    root_obj = int(roots[-1])
    new_obj_num = max(int(s) for s in sizes)

    idx = pdf_bytes.rfind(b"startxref")
    if idx < 0:
        return pdf_bytes
    after = pdf_bytes[idx + len(b"startxref") :].lstrip(b"\r\n")
    try:
        prev_xref = int(after.split()[0])
    except (ValueError, IndexError):
        return pdf_bytes

    base = pdf_bytes if pdf_bytes.endswith(b"\n") else pdf_bytes + b"\n"
    obj_offset = len(base)
    info_obj = (
        f"{new_obj_num} 0 obj\n<< ".encode("ascii") + title_token + b" >>\nendobj\n"
    )
    xref_offset = obj_offset + len(info_obj)
    xref = (
        f"xref\n0 1\n0000000000 65535 f \n"
        f"{new_obj_num} 1\n{obj_offset:010d} 00000 n \n"
    ).encode("ascii")
    trailer = (
        f"trailer\n"
        f"<< /Size {new_obj_num + 1} /Root {root_obj} 0 R "
        f"/Prev {prev_xref} /Info {new_obj_num} 0 R >>\n"
        f"startxref\n{xref_offset}\n%%EOF\n"
    ).encode("ascii")
    return base + info_obj + xref + trailer


def _normalizar_telefono(raw: str) -> Optional[str]:
    digits = re.sub(r"\D", "", (raw or "").strip())
    if not digits:
        return None
    if digits.startswith("57") and len(digits) >= 12:
        return f"+{digits}"
    if len(digits) == 10 and digits.startswith("3"):
        return f"+57{digits}"
    if len(digits) >= 10:
        return f"+{digits}"
    return None


def listar_telefonos_tercero(
    tercero_id: int,
    using_db: str,
) -> List[str]:
    # Preferimos el teléfono marcado como WhatsApp, pero hacemos fallback
    # al primer teléfono válido cuando no exista marca es_whatsapp.
    registros = (
        TerceroTelefono.objects.using(using_db)
        .filter(tercero_id=tercero_id)
        .order_by("-es_whatsapp", "id")
    )
    telefonos: List[str] = []
    vistos = set()
    for registro in registros:
        telefono = _normalizar_telefono(registro.telefono)
        if telefono and telefono not in vistos:
            vistos.add(telefono)
            telefonos.append(telefono)
    return telefonos


def resolver_telefono_whatsapp_tercero(
    tercero_id: int,
    using_db: str,
    telefono_preferido: Optional[str] = None,
) -> Optional[str]:
    telefonos = listar_telefonos_tercero(tercero_id=tercero_id, using_db=using_db)
    if not telefonos:
        return None
    if telefono_preferido:
        preferido = _normalizar_telefono(telefono_preferido)
        if preferido and preferido in telefonos:
            return preferido
        return None
    return telefonos[0]


class WhatsappEnvioService:
    @staticmethod
    def obtener_disponibilidad(
        user: AbstractUser,
        documento_id: int,
    ) -> Dict[str, Any]:
        DocumentoService.validate_permissions(user, "read")
        db_alias = WhatsappEnvioService._db_alias(user)
        try:
            documento = (
                Documento.objects.using(db_alias)
                .select_related("tercero", "tipo_de_documento")
                .get(id=documento_id)
            )
        except Documento.DoesNotExist:
            raise DocumentoNotFoundError()

        telefono = None
        telefonos_disponibles: List[str] = []
        if documento.tercero_id:
            telefonos_disponibles = listar_telefonos_tercero(
                documento.tercero_id, db_alias
            )
            telefono = telefonos_disponibles[0] if telefonos_disponibles else None

        empresa = getattr(user, "empresa", None)
        empresa_id = empresa.id if empresa else 0
        cupo = obtener_cupo_whatsapp(empresa_id=empresa_id, using_db=db_alias)
        es_electronico = _documento_es_electronico(documento)
        doc_electronico = (
            DocumentoElectronico.objects.using(db_alias)
            .filter(documento_id=documento_id)
            .order_by("-created_at")
            .first()
        )
        enviado_dian = bool(
            doc_electronico
            and doc_electronico.estado_envio == EstadoEnvioChoices.ENVIADO
            and (doc_electronico.cufe or "").strip()
        )
        requiere_envio_dian = es_electronico
        dian_ok = (not requiere_envio_dian) or enviado_dian
        ya_enviado = _whatsapp_ya_enviado_exitoso(db_alias, documento_id)

        puede_enviar = (
            bool(telefono)
            and cupo.activo
            and cupo.puede_enviar
            and dian_ok
            and not ya_enviado
        )

        return {
            "message": "Disponibilidad WhatsApp",
            "data": {
                "tiene_telefono_whatsapp": bool(telefono),
                "telefono": telefono,
                "telefonos_disponibles": telefonos_disponibles,
                "documento_electronico": es_electronico,
                "requiere_envio_dian": requiere_envio_dian,
                "enviado_dian": enviado_dian,
                "ya_enviado_whatsapp": ya_enviado,
                "whatsapp_activo": cupo.activo,
                "cupo": {
                    "limite": cupo.limite,
                    "consumo": cupo.consumo,
                    "disponibles": cupo.disponibles,
                },
                "puede_enviar": puede_enviar,
            },
        }

    @staticmethod
    def enviar(
        user: AbstractUser,
        documento_id: int,
        request: "HttpRequest",
        telefono_destino: Optional[str] = None,
    ) -> Dict[str, Any]:
        DocumentoService.validate_permissions(user, "read")
        db_alias = WhatsappEnvioService._db_alias(user)

        try:
            documento = (
                Documento.objects.using(db_alias)
                .select_related("tercero", "tipo_de_documento")
                .get(id=documento_id)
            )
        except Documento.DoesNotExist:
            raise DocumentoNotFoundError()

        if not documento.tercero_id:
            raise DocumentoWhatsappSinTelefonoError()

        telefono = resolver_telefono_whatsapp_tercero(
            documento.tercero_id,
            db_alias,
            telefono_preferido=telefono_destino,
        )
        if not telefono:
            if telefono_destino:
                raise DocumentoWhatsappSinTelefonoError(
                    detail={
                        "message": "No se puede enviar por WhatsApp",
                        "errors": [
                            {
                                "code": "DOCINV_WA_001",
                                "message": "El número seleccionado no pertenece al tercero",
                                "solution": "Seleccione un número disponible del tercero",
                                "field": "telefono",
                            }
                        ],
                    }
                )
            raise DocumentoWhatsappSinTelefonoError()

        doc_electronico = (
            DocumentoElectronico.objects.using(db_alias)
            .filter(documento_id=documento_id)
            .order_by("-created_at")
            .first()
        )
        es_electronico = _documento_es_electronico(documento)
        if es_electronico:
            if not doc_electronico:
                raise DocumentoWhatsappNoEnviadoDianError()

            if (
                doc_electronico.estado_envio != EstadoEnvioChoices.ENVIADO
                or not (doc_electronico.cufe or "").strip()
            ):
                raise DocumentoWhatsappNoEnviadoDianError()

        if _whatsapp_ya_enviado_exitoso(db_alias, documento_id):
            raise DocumentoWhatsappYaEnviadoError()

        empresa = getattr(user, "empresa", None)
        empresa_id = empresa.id if empresa else 0
        cupo = obtener_cupo_whatsapp(empresa_id=empresa_id, using_db=db_alias)
        if not cupo.activo:
            raise DocumentoWhatsappLimiteAgotadoError(
                limite=0,
                consumo=cupo.consumo,
            )
        if not cupo.puede_enviar:
            raise DocumentoWhatsappLimiteAgotadoError(
                limite=cupo.limite,
                consumo=cupo.consumo,
            )

        try:
            pdf_bytes, _nombre_default = DocumentoImpresionService.obtener_pdf_bytes(
                documento_id=documento_id,
                request=request,
            )
        except (DocumentoNotFoundError, DocumentoPermissionError):
            raise
        except ValueError as exc:
            logger.warning(
                "Error generando PDF para WhatsApp documento_id=%s: %s",
                documento_id,
                exc,
            )
            raise DocumentoWhatsappMicroservicioError(
                solucion="Verifique el documento e intente nuevamente",
            ) from exc
        except Exception as exc:
            logger.exception(
                "Error generando PDF para WhatsApp documento_id=%s",
                documento_id,
            )
            raise DocumentoWhatsappMicroservicioError() from exc

        nombre_archivo = WhatsappEnvioService._nombre_archivo_whatsapp(documento)
        titulo_pdf = (
            nombre_archivo[:-4]
            if nombre_archivo.lower().endswith(".pdf")
            else nombre_archivo
        )
        pdf_bytes = _inyectar_titulo_pdf(pdf_bytes, titulo_pdf)
        mensaje_whatsapp = WhatsappEnvioService._mensaje_whatsapp(
            user=user,
            request=request,
        )

        log = DocumentoElectronicoEnvioWhatsapp.objects.using(db_alias).create(
            documento=documento,
            documento_electronico=doc_electronico,
            telefono_destino=telefono,
            exito=False,
            mensaje="En proceso",
        )

        try:
            respuesta_ms = enviar_documento_whatsapp(
                telefono=telefono,
                pdf_bytes=pdf_bytes,
                filename=nombre_archivo,
                mensaje=mensaje_whatsapp,
            )
            exito = respuesta_es_exitosa(respuesta_ms)
            mensaje_log = (
                respuesta_ms.get("message")
                or respuesta_ms.get("mensaje")
                or respuesta_ms.get("error")
                or (
                    "Enviado correctamente" if exito else "Error al enviar por WhatsApp"
                )
            )
            detalles = respuesta_ms.get("details") or respuesta_ms.get("detail")
            if not exito:
                if detalles:
                    mensaje_log = f"{mensaje_log}: {detalles}"
                logger.warning(
                    "[WhatsApp] Microservicio rechazó envío documento_id=%s: %s",
                    documento_id,
                    mensaje_log,
                )
        except ValueError as exc:
            log.mensaje = str(exc)[:2000]
            log.save(using=db_alias, update_fields=["mensaje", "updated_at"])
            logger.warning(
                "[WhatsApp] Error de configuración/validación documento_id=%s: %s",
                documento_id,
                exc,
            )
            raise DocumentoWhatsappMicroservicioError() from exc
        except Exception as exc:
            log.mensaje = str(exc)[:2000]
            log.save(using=db_alias, update_fields=["mensaje", "updated_at"])
            logger.exception(
                "Error llamando microservicio WhatsApp documento_id=%s: %s",
                documento_id,
                exc,
            )
            raise DocumentoWhatsappMicroservicioError() from exc

        log.exito = exito
        log.mensaje = str(mensaje_log)[:2000]
        log.save(using=db_alias, update_fields=["exito", "mensaje", "updated_at"])

        if not exito:
            raise DocumentoWhatsappMicroservicioError()

        return {
            "message": "Documento enviado por WhatsApp",
            "data": {
                "exito": True,
                "telefono": telefono,
                "mensaje": mensaje_log,
                "envio_id": log.id,
            },
        }

    @staticmethod
    def _nombre_empresa_whatsapp(user: AbstractUser, request: "HttpRequest") -> str:
        empresa = getattr(user, "empresa", None)
        nombre = str(getattr(empresa, "razon_social", None) or "").strip()
        if nombre:
            return nombre
        try:
            datos = DocumentoImpresionService.get_datos_empresa(request)
            nombre = str((datos or {}).get("razon_social") or "").strip()
            if nombre and nombre != "N/A":
                return nombre
        except Exception:
            pass
        return "la empresa"

    @staticmethod
    def _mensaje_whatsapp(user: AbstractUser, request: "HttpRequest") -> str:
        """
        Texto / caption del mensaje WhatsApp.
        [Nombre Empresa] = razón social del tenant (no 'Oceanic software empresarial').
        """
        nombre_empresa = WhatsappEnvioService._nombre_empresa_whatsapp(user, request)
        return f"Factura emitida por {nombre_empresa} y enviada por Oceanic Unno."

    @staticmethod
    def _sanear_nombre_archivo_whatsapp(texto: str) -> str:
        """
        Meta/WhatsApp suele responder Bad Request con acentos, puntos sueltos, etc.
        Deja ASCII legible: letras, números, espacio, guion y guion bajo.
        """
        nfkd = unicodedata.normalize("NFKD", texto or "")
        sin_tildes = "".join(c for c in nfkd if not unicodedata.combining(c))
        limpio = re.sub(r"[^A-Za-z0-9 _-]+", " ", sin_tildes)
        return " ".join(limpio.split())

    @staticmethod
    def _nombre_archivo_whatsapp(documento: Documento) -> str:
        """
        Nombre visible del adjunto, ej. "Factura de Venta FV-2114.pdf".
        """
        tipo = getattr(documento, "tipo_de_documento", None)
        titulo = str(getattr(tipo, "descripcion", None) or "").strip()
        if not titulo:
            titulo = "Documento"
        titulo = (
            WhatsappEnvioService._sanear_nombre_archivo_whatsapp(titulo) or "Documento"
        )

        # Prefijos tipo "." / ".." (comunes en FE) no son útiles y generan ".-181.pdf".
        prefijo = (getattr(documento, "prefijo", None) or "").strip()
        prefijo = prefijo.strip(".")
        prefijo = WhatsappEnvioService._sanear_nombre_archivo_whatsapp(prefijo)
        numero = getattr(documento, "numero_documento", None)
        if prefijo and numero is not None:
            numero_txt = f"{prefijo}-{numero}"
        elif numero is not None:
            numero_txt = str(numero)
        else:
            numero_txt = str(documento.id)

        return f"{titulo} {numero_txt}.pdf"

    @staticmethod
    def _db_alias(user: AbstractUser) -> str:
        empresa = getattr(user, "empresa", None)
        if not empresa:
            raise DocumentoPermissionError()
        db_alias = get_company_db_name(empresa.id)
        if not db_alias:
            raise DocumentoPermissionError()
        return db_alias
