"""
Almacenamiento y procesamiento de imágenes de firmas para informes contables.

Guarda la referencia en ``ConfiguracionGeneral`` (ej. ``representante_legal_firma``).
En S3 se guarda la key; en almacenamiento local se guarda la ruta relativa en ``MEDIA``.
Para el PDF se convierte a base64 para que WeasyPrint lo renderice sin requerir acceso de red.
"""

from __future__ import annotations
from django.utils.translation import gettext as _

import base64
import logging
import mimetypes
import uuid
from io import BytesIO
from typing import Optional, Tuple

from django.conf import settings
from django.core.files.base import ContentFile
from django.core.files.storage import default_storage
from django.core.files.uploadedfile import UploadedFile

from ewoa.core.models.configuracion_general import ConfiguracionGeneral
from ewoa.core.utils.s3_logo_empresa import (
    DATA_CLIENTS_PREFIX,
    _get_bucket_name,
    _get_empresa_suscriptor_ids,
    _get_s3_client,
)

LOGGER = logging.getLogger(__name__)

FIRMAS_FOLDER = "firmas_contabilidad"
MAX_FIRMA_BYTES = 5 * 1024 * 1024  # 5 MB
SLUGS_VALIDOS = ("representante_legal", "contador", "revisor_fiscal")


def _clave_firma_por_slug(slug: str) -> str:
    return f"{slug}_firma"


def _ext_and_content_type(file: UploadedFile) -> tuple[str, str]:
    name = (getattr(file, "name", None) or "") or "firma.png"
    ext = name.rsplit(".", 1)[-1].lower() if "." in name else "png"
    if ext not in ("png", "jpg", "jpeg", "webp"):
        ext = "png"
    mime, _ = mimetypes.guess_type(f"firma.{ext}")
    content_type = mime or f"image/{ext}"
    return ext, content_type


def _is_s3_firma_key(value: Optional[str]) -> bool:
    if not value or not isinstance(value, str):
        return False
    s = value.strip()
    return s.startswith(f"{DATA_CLIENTS_PREFIX}/")


def upload_firma_file(user, slug: str, file: UploadedFile) -> str:
    """
    Guarda la imagen de firma en S3 o almacenamiento local según configuración
    y actualiza la clave correspondiente en ``ConfiguracionGeneral``.
    """
    if slug not in SLUGS_VALIDOS:
        raise ValueError(f"Slug de firma inválido: {slug}")

    ext, content_type = _ext_and_content_type(file)
    body = file.read()
    if not body:
        raise ValueError(_("El archivo de firma está vacío."))

    clave = _clave_firma_por_slug(slug)
    # Limpiar archivo previo si existía
    delete_firma_file(user, slug, delete_config_row=False)

    bucket = _get_bucket_name()
    if bucket:
        pair = _get_empresa_suscriptor_ids(user)
        token = uuid.uuid4().hex[:8]
        if pair:
            empresa_id, suscriptor_id = pair
            s3_key = (
                f"{DATA_CLIENTS_PREFIX}/suscriptor_{suscriptor_id}/"
                f"empresa_{empresa_id}/{FIRMAS_FOLDER}/firma_{slug}_{token}.{ext}"
            )
        else:
            s3_key = f"{DATA_CLIENTS_PREFIX}/{FIRMAS_FOLDER}/{slug}_{token}.{ext}"

        client = _get_s3_client()
        client.put_object(
            Bucket=bucket,
            Key=s3_key,
            Body=body,
            ContentType=content_type,
        )
        nuevo_valor = s3_key
    else:
        token = uuid.uuid4().hex[:8]
        nombre_relativo = f"{FIRMAS_FOLDER}/firma_{slug}_{token}.{ext}"
        if default_storage.exists(nombre_relativo):
            default_storage.delete(nombre_relativo)
        ruta_guardada = default_storage.save(nombre_relativo, ContentFile(body))
        nuevo_valor = ruta_guardada

    # Guardar en ConfiguracionGeneral
    cfg = ConfiguracionGeneral.objects.filter(configuracion=clave).first()
    if cfg:
        cfg.valor_texto = nuevo_valor[:100]
        cfg.save(update_fields=["valor_texto"])
    else:
        ConfiguracionGeneral.objects.create(
            configuracion=clave,
            valor_texto=nuevo_valor[:100],
        )

    return nuevo_valor


def delete_firma_file(user, slug: str, delete_config_row: bool = True) -> None:
    """Elimina el archivo de firma en S3 o local y opcionalmente borra la fila de configuración."""
    if slug not in SLUGS_VALIDOS:
        return

    clave = _clave_firma_por_slug(slug)
    cfg = ConfiguracionGeneral.objects.filter(configuracion=clave).first()
    if not cfg:
        return

    valor = (cfg.valor_texto or "").strip()
    if valor:
        bucket = _get_bucket_name()
        if bucket and _is_s3_firma_key(valor):
            try:
                client = _get_s3_client()
                client.delete_object(Bucket=bucket, Key=valor)
            except Exception as exc:
                LOGGER.warning("Error eliminando firma de S3 (%s): %s", valor, exc)
        else:
            try:
                # Quitar posible prefijo MEDIA_URL
                media_url = getattr(settings, "MEDIA_URL", "/media/")
                ruta = valor[len(media_url) :] if valor.startswith(media_url) else valor
                if default_storage.exists(ruta):
                    default_storage.delete(ruta)
            except Exception as exc:
                LOGGER.warning(
                    "Error eliminando firma de almacenamiento local (%s): %s",
                    valor,
                    exc,
                )

    if delete_config_row:
        cfg.delete()


def get_firma_url(slug: str) -> str:
    """Obtiene la URL pública o prefirmada de la firma para mostrar en el frontend."""
    if slug not in SLUGS_VALIDOS:
        return ""

    clave = _clave_firma_por_slug(slug)
    valor = ConfiguracionGeneral.get_text(clave, default="").strip()
    if not valor:
        return ""

    if _is_s3_firma_key(valor):
        bucket = _get_bucket_name()
        if bucket:
            try:
                client = _get_s3_client()
                return client.generate_presigned_url(
                    "get_object",
                    Params={"Bucket": bucket, "Key": valor},
                    ExpiresIn=3600,
                )
            except Exception as exc:
                LOGGER.warning(
                    "Error generando presigned URL de firma (%s): %s", valor, exc
                )
                return ""
        return ""

    if valor.startswith("http://") or valor.startswith("https://"):
        return valor

    media_url = getattr(settings, "MEDIA_URL", "/media/")
    if valor.startswith(media_url):
        return valor
    return f"{media_url}{valor}"


def get_firma_for_pdf(slug: str) -> Optional[Tuple[str, str]]:
    """
    Obtiene la imagen de la firma en base64 para incrustar en plantillas PDF.

    Returns:
        Tupla (base64_str, mime_type) o None si no hay firma configurada.
    """
    if slug not in SLUGS_VALIDOS:
        return None

    clave = _clave_firma_por_slug(slug)
    valor = ConfiguracionGeneral.get_text(clave, default="").strip()
    if not valor:
        return None

    body: Optional[bytes] = None

    if _is_s3_firma_key(valor):
        bucket = _get_bucket_name()
        if bucket:
            try:
                client = _get_s3_client()
                response = client.get_object(Bucket=bucket, Key=valor)
                body = response["Body"].read()
            except Exception as exc:
                LOGGER.warning(
                    "Error descargando firma de S3 para PDF (%s): %s", valor, exc
                )
                return None
    else:
        try:
            path_rel = valor
            if "/media/" in valor:
                path_rel = valor.split("/media/", 1)[-1]
            path_rel = path_rel.lstrip("/")
            if default_storage.exists(path_rel):
                with default_storage.open(path_rel, "rb") as f:
                    body = f.read()
        except Exception as exc:
            LOGGER.warning("Error leyendo firma local para PDF (%s): %s", valor, exc)
            return None

    if not body:
        return None

    try:
        from PIL import Image

        img = Image.open(BytesIO(body))
        if img.mode in ("RGBA", "LA", "P"):
            img = img.convert("RGBA")
        else:
            img = img.convert("RGB")
        buf = BytesIO()
        img.save(buf, format="PNG")
        return base64.b64encode(buf.getvalue()).decode("ascii"), "image/png"
    except Exception:
        return base64.b64encode(body).decode("ascii"), "image/png"
