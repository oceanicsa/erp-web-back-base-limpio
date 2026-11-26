"""Utilidades S3 para archivos de nómina (foto empleado / PDF contrato)."""

from __future__ import annotations

import base64
import logging
import re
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
NOMINA_FOLDER = "nomina"
USUARIOS_SIN_EMPRESA_FOLDER = "usuarios_sin_empresa"
MAX_PDF_BYTES = 10 * 1024 * 1024

__all__ = [
    "delete_nomina_archivo_from_s3",
    "is_base64_image",
    "is_base64_pdf",
    "is_s3_key",
    "resolver_url_archivo",
    "upload_empleado_foto_base64_to_s3",
    "upload_contrato_pdf_base64_to_s3",
]


def _get_s3_client():
    return boto3.client(
        "s3",
        aws_access_key_id=getattr(settings, "AWS_ACCESS_KEY_ID", None),
        aws_secret_access_key=getattr(settings, "AWS_SECRET_ACCESS_KEY", None),
        region_name=getattr(settings, "AWS_REGION", None),
    )


def _get_bucket_name() -> Optional[str]:
    return getattr(settings, "AWS_STORAGE_BUCKET_NAME", None) or None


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


def _prefijo_nomina(user, carpeta: str, recurso_id: int) -> str:
    ids = _get_empresa_suscriptor_ids(user)
    if ids is None:
        user_id = getattr(user, "id", "unknown")
        return (
            f"{DATA_CLIENTS_PREFIX}/{USUARIOS_SIN_EMPRESA_FOLDER}/"
            f"user_{user_id}/{NOMINA_FOLDER}/{carpeta}/{recurso_id}/"
        )
    empresa_id, suscriptor_id = ids
    return (
        f"{DATA_CLIENTS_PREFIX}/suscriptor_{suscriptor_id}/"
        f"empresa_{empresa_id}/{NOMINA_FOLDER}/{carpeta}/{recurso_id}/"
    )


def is_base64_pdf(value: Optional[str]) -> bool:
    if not value or not isinstance(value, str):
        return False
    text = value.strip()
    if text.startswith("data:application/pdf;base64,"):
        return True
    # Raw base64 without prefix — detect PDF magic after decode attempt
    payload = text
    if ";base64," in text:
        payload = text.split(";base64,", 1)[1]
    try:
        raw = base64.b64decode(payload[:64] + "==", validate=False)
        return raw.startswith(b"%PDF")
    except Exception:
        return False


def _strip_data_url(value: str) -> tuple[str, str]:
    match = re.match(r"^data:([^;]+);base64,(.+)$", value.strip(), re.DOTALL)
    if match:
        return match.group(1), match.group(2)
    return "", value.strip()


def upload_empleado_foto_base64_to_s3(
    *, foto_base64: str, user, empleado_id: int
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
        token = uuid.uuid4().hex
        s3_key = (
            f"{_prefijo_nomina(user, 'empleados', empleado_id)}"
            f"foto_{token}.{extension}"
        )
        _get_s3_client().put_object(
            Bucket=bucket_name,
            Key=s3_key,
            Body=image_bytes,
            ContentType=content_type,
        )
        return s3_key
    except Exception as exc:
        LOGGER.error("Error subiendo foto de empleado a S3: %s", exc)
        return None


def upload_contrato_pdf_base64_to_s3(
    *, pdf_base64: str, user, contrato_id: int
) -> Optional[str]:
    try:
        bucket_name = _get_bucket_name()
        if not bucket_name:
            return None
        content_type, payload = _strip_data_url(pdf_base64)
        if not content_type:
            content_type = "application/pdf"
        pdf_bytes = base64.b64decode(payload, validate=False)
        if not pdf_bytes or len(pdf_bytes) > MAX_PDF_BYTES:
            return None
        token = uuid.uuid4().hex
        s3_key = (
            f"{_prefijo_nomina(user, 'contratos', contrato_id)}" f"contrato_{token}.pdf"
        )
        _get_s3_client().put_object(
            Bucket=bucket_name,
            Key=s3_key,
            Body=pdf_bytes,
            ContentType=content_type or "application/pdf",
        )
        return s3_key
    except Exception as exc:
        LOGGER.error("Error subiendo PDF de contrato a S3: %s", exc)
        return None


def delete_nomina_archivo_from_s3(s3_key: Optional[str]) -> bool:
    try:
        if not is_s3_key(s3_key):
            return True
        bucket_name = _get_bucket_name()
        if not bucket_name:
            return False
        _get_s3_client().delete_object(Bucket=bucket_name, Key=s3_key)
        return True
    except Exception as exc:
        LOGGER.error("Error eliminando archivo nómina en S3: %s", exc)
        return False


def resolver_url_archivo(
    value: Optional[str], *, as_pdf: bool = False
) -> Optional[str]:
    """Devuelve data-URL o URL firmada para preview/descarga."""
    if not value:
        return None
    text = str(value).strip()
    if text.startswith("data:"):
        return text
    if is_s3_key(text):
        try:
            bucket_name = _get_bucket_name()
            if not bucket_name:
                return None
            return _get_s3_client().generate_presigned_url(
                "get_object",
                Params={"Bucket": bucket_name, "Key": text},
                ExpiresIn=3600,
            )
        except Exception as exc:
            LOGGER.error("Error generando URL firmada nómina: %s", exc)
            return None
    # Base64 sin prefijo
    if as_pdf and is_base64_pdf(text):
        _, payload = _strip_data_url(text)
        return f"data:application/pdf;base64,{payload}"
    if is_base64_image(text):
        if text.startswith("data:"):
            return text
        return f"data:image/jpeg;base64,{text}"
    return None
