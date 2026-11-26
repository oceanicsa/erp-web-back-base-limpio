"""
Utilidades S3 para fotos de activos fijos.

Misma estrategia que productos:
- En DB (``ActivoFijo.foto``) se guarda la key en S3.
- En respuestas API se expone ``foto_url`` (presigned URL).
"""

from __future__ import annotations

import base64
import logging
import uuid
from typing import Optional

import boto3
from django.conf import settings

LOGGER = logging.getLogger(__name__)

DATA_CLIENTS_PREFIX = "data_clients"
ACTIVOS_FIJOS_FOLDER = "activos_fijos"
USUARIOS_SIN_EMPRESA_FOLDER = "usuarios_sin_empresa"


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


def _get_empresa_suscriptor_ids(user):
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


def _guess_extension_and_content_type(base64_input: str) -> tuple[str, str, str]:
    s = (base64_input or "").strip()
    content_type = "image/png"
    extension = "png"

    if s.startswith("data:image/"):
        header, payload = s.split(",", 1)
        mime = header.split(";")[0].replace("data:", "").strip().lower()
        if mime == "image/jpeg":
            extension = "jpg"
            content_type = "image/jpeg"
        elif mime == "image/webp":
            extension = "webp"
            content_type = "image/webp"
        elif mime == "image/gif":
            extension = "gif"
            content_type = "image/gif"
        else:
            extension = "png"
            content_type = "image/png"
        return extension, content_type, payload

    return extension, content_type, s


def is_base64_image(value: Optional[str]) -> bool:
    if not value or not isinstance(value, str):
        return False
    s = value.strip()
    if s.startswith("data:image/"):
        return ";base64," in s
    try:
        base64.b64decode(s, validate=True)
        return True
    except Exception:
        return False


def is_s3_key(value: Optional[str]) -> bool:
    if not value or not isinstance(value, str):
        return False
    s = value.strip()
    return s.startswith(f"{DATA_CLIENTS_PREFIX}/") and "/" in s


def _build_activo_fijo_s3_key(user, activo_fijo_id: int, extension: str) -> str:
    empresa_suscriptor = _get_empresa_suscriptor_ids(user)
    token = uuid.uuid4().hex

    if empresa_suscriptor is None:
        user_id = getattr(user, "id", "unknown")
        prefix = (
            f"{DATA_CLIENTS_PREFIX}/{USUARIOS_SIN_EMPRESA_FOLDER}/"
            f"user_{user_id}/{ACTIVOS_FIJOS_FOLDER}/activo_fijo_{activo_fijo_id}/"
        )
    else:
        empresa_id, suscriptor_id = empresa_suscriptor
        prefix = (
            f"{DATA_CLIENTS_PREFIX}/suscriptor_{suscriptor_id}/"
            f"empresa_{empresa_id}/{ACTIVOS_FIJOS_FOLDER}/"
            f"activo_fijo_{activo_fijo_id}/"
        )

    return f"{prefix}foto_{token}.{extension}"


def upload_activo_fijo_foto_base64_to_s3(
    *,
    foto_base64: str,
    user,
    activo_fijo_id: int,
) -> Optional[str]:
    try:
        bucket_name = _get_bucket_name()
        if not bucket_name:
            return None

        extension, content_type, payload = _guess_extension_and_content_type(
            foto_base64
        )
        image_bytes = base64.b64decode(payload, validate=False)
        if not image_bytes:
            return None

        s3_key = _build_activo_fijo_s3_key(user, activo_fijo_id, extension)
        s3_client = _get_s3_client()
        s3_client.put_object(
            Bucket=bucket_name,
            Key=s3_key,
            Body=image_bytes,
            ContentType=content_type,
        )
        return s3_key
    except Exception as exc:
        LOGGER.error("Error subiendo foto de activo fijo a S3: %s", str(exc))
        return None


def delete_activo_fijo_foto_from_s3(s3_key: Optional[str]) -> bool:
    try:
        if not is_s3_key(s3_key):
            return True
        bucket_name = _get_bucket_name()
        if not bucket_name:
            return False
        s3_client = _get_s3_client()
        s3_client.delete_object(Bucket=bucket_name, Key=s3_key)
        return True
    except Exception as exc:
        LOGGER.error("Error eliminando foto de activo fijo en S3: %s", str(exc))
        return False


def get_activo_fijo_foto_presigned_url(
    s3_key: Optional[str], expires_in: int = 3600
) -> Optional[str]:
    try:
        if not is_s3_key(s3_key):
            return None
        bucket_name = _get_bucket_name()
        if not bucket_name:
            return None
        s3_client = _get_s3_client()
        return s3_client.generate_presigned_url(
            "get_object",
            Params={"Bucket": bucket_name, "Key": s3_key},
            ExpiresIn=expires_in,
        )
    except Exception as exc:
        LOGGER.error("Error generando URL firmada de foto de activo fijo: %s", str(exc))
        return None
