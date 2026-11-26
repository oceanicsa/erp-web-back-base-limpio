"""
Utilidades S3 para imágenes del catálogo de gastos.

Misma estructura que productos:
``data_clients/suscriptor_{id}/empresa_{id}/gastos/gasto_{id}/foto_{token}.{ext}``
"""

from __future__ import annotations

import base64
import logging
import uuid
from typing import Optional

import boto3
from django.conf import settings

from ewoa.inventory.utils.s3_productos import (
    _guess_extension_and_content_type,
    is_base64_image,
    is_s3_key,
)

LOGGER = logging.getLogger(__name__)

DATA_CLIENTS_PREFIX = "data_clients"
GASTOS_FOLDER = "gastos"
USUARIOS_SIN_EMPRESA_FOLDER = "usuarios_sin_empresa"
# Límite alineado a cargas de captura de imagen en catálogos.
MAX_FOTO_BYTES = 5 * 1024 * 1024

__all__ = [
    "delete_gasto_foto_from_s3",
    "get_gasto_foto_presigned_url",
    "is_base64_image",
    "is_s3_key",
    "is_s3_key_gasto_del_tenant",
    "prefijo_gasto_s3",
    "upload_gasto_foto_base64_to_s3",
]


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


def prefijo_gasto_s3(user, gasto_id: int) -> str:
    """Prefijo de carpeta S3 del gasto para el tenant del usuario."""
    empresa_suscriptor = _get_empresa_suscriptor_ids(user)
    if empresa_suscriptor is None:
        user_id = getattr(user, "id", "unknown")
        return (
            f"{DATA_CLIENTS_PREFIX}/{USUARIOS_SIN_EMPRESA_FOLDER}/"
            f"user_{user_id}/{GASTOS_FOLDER}/gasto_{gasto_id}/"
        )
    empresa_id, suscriptor_id = empresa_suscriptor
    return (
        f"{DATA_CLIENTS_PREFIX}/suscriptor_{suscriptor_id}/"
        f"empresa_{empresa_id}/{GASTOS_FOLDER}/gasto_{gasto_id}/"
    )


def is_s3_key_gasto_del_tenant(
    value: Optional[str],
    user,
    gasto_id: int,
) -> bool:
    """True solo si la key pertenece al prefijo del gasto en el tenant actual."""
    if not is_s3_key(value):
        return False
    key = str(value).strip()
    return key.startswith(prefijo_gasto_s3(user, gasto_id))


def _build_gasto_s3_key(user, gasto_id: int, extension: str) -> str:
    token = uuid.uuid4().hex
    return f"{prefijo_gasto_s3(user, gasto_id)}foto_{token}.{extension}"


def upload_gasto_foto_base64_to_s3(
    *,
    foto_base64: str,
    user,
    gasto_id: int,
) -> Optional[str]:
    try:
        bucket_name = _get_bucket_name()
        if not bucket_name:
            return None

        extension, content_type, payload = _guess_extension_and_content_type(
            foto_base64
        )
        image_bytes = base64.b64decode(payload, validate=True)
        if not image_bytes:
            return None
        if len(image_bytes) > MAX_FOTO_BYTES:
            LOGGER.error("Imagen de gasto supera el límite de %s bytes", MAX_FOTO_BYTES)
            return None

        s3_key = _build_gasto_s3_key(user, gasto_id, extension)
        s3_client = _get_s3_client()
        s3_client.put_object(
            Bucket=bucket_name,
            Key=s3_key,
            Body=image_bytes,
            ContentType=content_type,
        )
        return s3_key
    except Exception as exc:
        LOGGER.error("Error subiendo imagen de gasto a S3: %s", str(exc))
        return None


def delete_gasto_foto_from_s3(s3_key: Optional[str]) -> bool:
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
        LOGGER.error("Error eliminando imagen de gasto en S3: %s", str(exc))
        return False


def get_gasto_foto_presigned_url(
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
        LOGGER.error("Error generando URL firmada de imagen de gasto: %s", str(exc))
        return None
