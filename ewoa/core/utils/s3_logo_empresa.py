"""
Logo de empresa en S3 (header ERP / configuración general).

En ``ConfiguracionGeneral`` (``configuracion=logo_empresa``) se guarda la **key** de S3,
no la URL. Para mostrar en el navegador se usa URL prefirmada (``get_logo_empresa_presigned_url``).
"""

from __future__ import annotations

import base64
import logging
import mimetypes
import uuid
from io import BytesIO
from typing import Optional, Tuple

import boto3
from django.conf import settings
from django.core.files.storage import default_storage
from django.core.files.uploadedfile import UploadedFile

LOGGER = logging.getLogger(__name__)

DATA_CLIENTS_PREFIX = "data_clients"
BRANDING_FOLDER = "branding"


def _get_s3_client():
    return boto3.client(
        "s3",
        aws_access_key_id=getattr(settings, "AWS_ACCESS_KEY_ID", None),
        aws_secret_access_key=getattr(settings, "AWS_SECRET_ACCESS_KEY", None),
        region_name=getattr(settings, "AWS_REGION", None),
    )


def _get_bucket_name() -> Optional[str]:
    bucket_name = getattr(settings, "AWS_STORAGE_BUCKET_NAME", None)
    if not bucket_name:
        LOGGER.error("No se ha configurado AWS_STORAGE_BUCKET_NAME")
    return bucket_name


def _get_empresa_suscriptor_ids(user) -> Optional[tuple[int, int]]:
    empresa = getattr(user, "empresa", None)
    if not empresa:
        return None
    empresa_id = getattr(empresa, "id", None)
    suscriptor_id = getattr(empresa, "suscriptor_id", None)
    if suscriptor_id is None:
        suscriptor_obj = getattr(empresa, "suscriptor", None)
        suscriptor_id = getattr(suscriptor_obj, "id", None)
    if not empresa_id or not suscriptor_id:
        return None
    return int(empresa_id), int(suscriptor_id)


def is_s3_logo_empresa_key(value: Optional[str]) -> bool:
    if not value or not isinstance(value, str):
        return False
    s = value.strip()
    return s.startswith(f"{DATA_CLIENTS_PREFIX}/") and f"/{BRANDING_FOLDER}/" in s


def _ext_and_content_type_from_upload(file: UploadedFile) -> tuple[str, str]:
    name = (getattr(file, "name", None) or "") or "logo.png"
    ext = name.rsplit(".", 1)[-1].lower() if "." in name else "png"
    django_ct = (getattr(file, "content_type", None) or "").lower()

    if ext not in ("png", "jpg", "jpeg", "webp", "gif", "svg"):
        if django_ct == "image/svg+xml" or ext == "svg":
            ext = "svg"
        elif "svg" in django_ct:
            ext = "svg"
        else:
            ext = "png"

    if ext == "svg":
        return "svg", "image/svg+xml"

    if ext in ("jpg", "jpeg"):
        content_type = "image/jpeg"
        ext = "jpg"
        return ext, content_type

    mime, _ = mimetypes.guess_type(f"logo.{ext}")
    content_type = mime or f"image/{ext}"
    return ext, content_type


def _build_logo_s3_key(user, extension: str) -> Optional[str]:
    token = uuid.uuid4().hex
    pair = _get_empresa_suscriptor_ids(user)
    if not pair:
        return None
    empresa_id, suscriptor_id = pair
    return (
        f"{DATA_CLIENTS_PREFIX}/suscriptor_{suscriptor_id}/"
        f"empresa_{empresa_id}/{BRANDING_FOLDER}/logo_{token}.{extension}"
    )


def upload_logo_empresa_file_to_s3(user, file: UploadedFile) -> Optional[str]:
    """
    Sube un archivo de imagen y devuelve la key en S3, o None si falla o no hay bucket.
    """
    try:
        bucket = _get_bucket_name()
        if not bucket:
            return None
        ext, content_type = _ext_and_content_type_from_upload(file)
        s3_key = _build_logo_s3_key(user, ext)
        if not s3_key:
            LOGGER.warning("upload_logo_empresa: usuario sin empresa/suscriptor")
            return None
        body = file.read()
        if not body:
            return None
        client = _get_s3_client()
        client.put_object(
            Bucket=bucket,
            Key=s3_key,
            Body=body,
            ContentType=content_type,
        )
        return s3_key
    except Exception as exc:
        LOGGER.error("Error subiendo logo de empresa a S3: %s", exc, exc_info=True)
        return None


def delete_logo_empresa_from_s3(s3_key: Optional[str]) -> bool:
    if not is_s3_logo_empresa_key(s3_key):
        return True
    try:
        bucket = _get_bucket_name()
        if not bucket:
            return False
        _get_s3_client().delete_object(Bucket=bucket, Key=s3_key.strip())
        return True
    except Exception as exc:
        LOGGER.error("Error eliminando logo de empresa en S3: %s", exc, exc_info=True)
        return False


def get_logo_empresa_presigned_url(
    s3_key: Optional[str], *, expires_in: int = 86400
) -> Optional[str]:
    """
    URL temporal para <img src="...">. Por defecto 24 h.
    """
    if not is_s3_logo_empresa_key(s3_key):
        return None
    try:
        bucket = _get_bucket_name()
        if not bucket:
            return None
        return _get_s3_client().generate_presigned_url(
            "get_object",
            Params={"Bucket": bucket, "Key": s3_key.strip()},
            ExpiresIn=expires_in,
        )
    except Exception as exc:
        LOGGER.error("Error generando presigned URL del logo: %s", exc, exc_info=True)
        return None


def download_logo_empresa_bytes_from_s3(
    s3_key: Optional[str],
) -> Optional[Tuple[bytes, str]]:
    """Descarga el logo desde S3. Devuelve (bytes, content_type) o None."""
    if not is_s3_logo_empresa_key(s3_key):
        return None
    try:
        bucket = _get_bucket_name()
        if not bucket:
            return None
        response = _get_s3_client().get_object(Bucket=bucket, Key=s3_key.strip())
        body = response["Body"].read()
        if not body:
            return None
        content_type = (
            response.get("ContentType")
            or mimetypes.guess_type(s3_key)[0]
            or "image/png"
        )
        return body, content_type
    except Exception as exc:
        LOGGER.error(
            "Error descargando logo de empresa desde S3: %s", exc, exc_info=True
        )
        return None


def _read_logo_empresa_local_bytes(valor: str) -> Optional[bytes]:
    """Lee el logo almacenado en MEDIA (legacy sin S3)."""
    path_rel = valor
    if "/media/" in valor:
        path_rel = valor.split("/media/", 1)[-1]
    path_rel = path_rel.lstrip("/")
    if not path_rel or not default_storage.exists(path_rel):
        return None
    with default_storage.open(path_rel, "rb") as stored:
        return stored.read()


def _encode_logo_bytes_for_pdf(body: bytes, source_hint: str = "") -> Tuple[str, str]:
    """
    Codifica bytes de imagen para incrustar en PDF/HTML.
    Raster se normaliza a PNG; SVG se conserva como SVG.
    """
    hint = (source_hint or "").lower()
    head = body[:512].lower()
    is_svg = (
        hint.endswith(".svg")
        or b"<svg" in head
        or (head.strip().startswith(b"<?xml") and b"svg" in head)
    )
    if is_svg:
        return base64.b64encode(body).decode("ascii"), "image/svg+xml"

    try:
        from PIL import Image

        image = Image.open(BytesIO(body))
        if image.mode in ("RGBA", "LA", "P"):
            image = image.convert("RGBA")
        else:
            image = image.convert("RGB")
        buffer = BytesIO()
        image.save(buffer, format="PNG")
        return base64.b64encode(buffer.getvalue()).decode("ascii"), "image/png"
    except Exception:
        return base64.b64encode(body).decode("ascii"), "image/png"


def get_logo_empresa_for_pdf() -> Optional[Tuple[str, str]]:
    """
    Logo configurado en ConfiguracionGeneral (misma fuente que el header ERP).

    Returns:
        Tupla (base64, mime_type) o None si no hay logo configurado.
    """
    from ewoa.core.models.configuracion_general import ConfiguracionGeneral

    logo_key_cfg = ConfiguracionGeneral.logo_empresa_s3_key()
    row = ConfiguracionGeneral.objects.filter(configuracion=logo_key_cfg).first()
    raw = (row.valor_texto or "").strip() if row else ""
    if not raw:
        return None

    body: Optional[bytes] = None
    source_hint = raw

    if is_s3_logo_empresa_key(raw):
        downloaded = download_logo_empresa_bytes_from_s3(raw)
        if downloaded:
            body, _content_type = downloaded
            source_hint = raw
    elif raw.startswith("http://") or raw.startswith("https://"):
        return None
    else:
        body = _read_logo_empresa_local_bytes(raw)
        source_hint = raw

    if not body:
        return None

    return _encode_logo_bytes_for_pdf(body, source_hint)
