"""
Utilidades para manejar adjuntos de documentos en S3.
Los archivos se almacenan en el prefijo 'documentos-adjuntos/' que NO debe ser eliminado
por la Lifecycle Policy de S3.
"""
from django.utils.translation import gettext as _

import logging
from io import BytesIO
from typing import Optional, Tuple, Union

import boto3
from botocore.exceptions import ClientError
from django.conf import settings
from django.core.files.uploadedfile import UploadedFile

from ewoa.inventory.models.documentos import DocumentosAdjuntos

LOGGER = logging.getLogger(__name__)

# Prefijo raíz para data por cliente (NO debe ser eliminado por Lifecycle Policy)
DATA_CLIENTS_PREFIX = "data_clients"
DOCS_ADJUNTOS_FOLDER = "docs-adjuntos"
USUARIOS_SIN_EMPRESA_FOLDER = "usuarios_sin_empresa"


def _get_s3_client():
    """
    Obtiene el cliente de S3 configurado.

    Returns:
        boto3.client: Cliente de S3
    """
    return boto3.client(
        "s3",
        aws_access_key_id=getattr(settings, "AWS_ACCESS_KEY_ID", None),
        aws_secret_access_key=getattr(settings, "AWS_SECRET_ACCESS_KEY", None),
        region_name=getattr(settings, "AWS_REGION", None),
    )


def _get_bucket_name() -> Optional[str]:
    """
    Obtiene el nombre del bucket S3 desde settings.

    Returns:
        str: Nombre del bucket o None si no está configurado
    """
    bucket_name = getattr(settings, "AWS_STORAGE_BUCKET_NAME", None)
    if not bucket_name:
        LOGGER.error("No se ha configurado AWS_STORAGE_BUCKET_NAME")
    return bucket_name


def _get_empresa_suscriptor_ids(user) -> Union[Tuple[int, int], None]:
    """
    Obtener empresa_id y suscriptor_id desde el usuario.

    Regla de negocio:
    - El suscriptor_id se obtiene desde la empresa del usuario (user.empresa.suscriptor_id).
    - Si el usuario NO tiene empresa asignada, solo permitimos a admins (staff/superuser)
      subir a una carpeta especial para pruebas: data_clients/usuarios_sin_empresa/
    """
    empresa = getattr(user, "empresa", None)
    if not empresa:
        return None

    empresa_id = getattr(empresa, "id", None)
    # En Django una FK expone `suscriptor` (objeto) y `suscriptor_id` (id).
    # Preferimos el id por eficiencia, pero soportamos ambos.
    suscriptor_id = getattr(empresa, "suscriptor_id", None)
    if suscriptor_id is None:
        suscriptor_obj = getattr(empresa, "suscriptor", None)
        suscriptor_id = getattr(suscriptor_obj, "id", None)

    if not empresa_id or not suscriptor_id:
        raise ValueError(
            _("No se pudo determinar empresa_id o suscriptor_id del usuario")
        )

    return int(empresa_id), int(suscriptor_id)


def _sanitize_filename(filename: str) -> str:
    """
    Normaliza el nombre del archivo manteniendo el nombre real (sin UUID).
    Estructura final: {documento_id}_{nombre-real-doc}.ext
    """
    extension = filename.split(".")[-1] if "." in filename else ""
    base_name = filename.rsplit(".", 1)[0] if "." in filename else filename
    safe_base = "".join(c for c in base_name if c.isalnum() or c in (" ", "-", "_"))
    safe_base = safe_base.strip().replace(" ", "_")
    if extension:
        safe_ext = "".join(c for c in extension if c.isalnum()).lower()
        return f"{safe_base}.{safe_ext}" if safe_base else f"archivo.{safe_ext}"
    return safe_base or "archivo"


def _generate_s3_key(user, documento_id: int, filename: str) -> str:
    """
    Genera la clave (path) en S3 para un adjunto.
    Estructura:
      data_clients/suscriptor_{suscriptor_id}/empresa_{empresa_id}/docs-adjuntos/{documento_id}_{nombre-real-doc}.ext

    Args:
        user: Usuario autenticado (para obtener empresa/suscriptor)
        documento_id: ID del documento
        filename: Nombre del archivo (con extensión)

    Returns:
        str: Clave completa en S3
    """
    empresa_suscriptor = _get_empresa_suscriptor_ids(user)
    sanitized = _sanitize_filename(filename)

    if empresa_suscriptor is None:
        # Caso admin sin empresa (solo pruebas)
        user_id = getattr(user, "id", "unknown")
        prefix = (
            f"{DATA_CLIENTS_PREFIX}/{USUARIOS_SIN_EMPRESA_FOLDER}/"
            f"user_{user_id}/{DOCS_ADJUNTOS_FOLDER}/"
        )
    else:
        empresa_id, suscriptor_id = empresa_suscriptor
        prefix = (
            f"{DATA_CLIENTS_PREFIX}/suscriptor_{suscriptor_id}/"
            f"empresa_{empresa_id}/{DOCS_ADJUNTOS_FOLDER}/"
        )

    # Construir filename final asegurando que la key completa no exceda 255 (campo recurso)
    # Regla: mantener siempre `{documento_id}_` + (nombre_real recortado) + `.ext` (si hay ext)
    max_key_len = 255
    max_filename_len = max_key_len - len(prefix)
    if max_filename_len <= 0:
        raise ValueError(
            "El prefijo excede el tamaño máximo permitido para recurso (255)"
        )

    doc_prefix = f"{documento_id}_"
    if "." in sanitized:
        base_name, ext = sanitized.rsplit(".", 1)
        ext = ext.lower()
        suffix = f".{ext}"
    else:
        base_name, suffix = sanitized, ""

    fixed_len = len(doc_prefix) + len(suffix)
    allowed_base_len = max(0, max_filename_len - fixed_len)
    base_name = base_name[:allowed_base_len]
    final_filename = f"{doc_prefix}{base_name}{suffix}"

    return f"{prefix}{final_filename}"


def upload_adjunto_to_s3(
    file: UploadedFile,
    user,
    documento_id: int,
    original_filename: Optional[str] = None,
) -> Optional[str]:
    """
    Sube un adjunto a S3 en el prefijo raíz 'data_clients/' que NO se elimina.
    Estructura:
      data_clients/suscriptor_{suscriptor_id}/empresa_{empresa_id}/docs-adjuntos/{documento_id}_{nombre-real-doc}.ext

    Args:
        file: Archivo subido (UploadedFile de Django)
        user: Usuario autenticado (para obtener empresa/suscriptor)
        documento_id: ID del documento
        original_filename: Nombre original del archivo (opcional, usa file.name si no se proporciona)

    Returns:
        str: Clave (path) del archivo en S3 o None si falla
    """
    try:
        bucket_name = _get_bucket_name()
        if not bucket_name:
            return None

        # Usar nombre original o el del archivo
        filename = original_filename or file.name
        s3_key = _generate_s3_key(user, documento_id, filename)

        s3_client = _get_s3_client()

        # Determinar ContentType basado en extensión
        content_type = "application/octet-stream"  # Default
        if hasattr(file, "content_type") and file.content_type:
            content_type = file.content_type
        else:
            extension = filename.split(".")[-1].lower() if "." in filename else ""
            content_types = {
                "pdf": "application/pdf",
                "jpg": "image/jpeg",
                "jpeg": "image/jpeg",
                "png": "image/png",
                "gif": "image/gif",
                "doc": "application/msword",
                "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                "xls": "application/vnd.ms-excel",
                "xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                "zip": "application/zip",
                "txt": "text/plain",
                "xml": "application/xml",
            }
            content_type = content_types.get(extension, "application/octet-stream")

        # Subir archivo
        file.seek(0)  # Asegurar que estamos al inicio del archivo
        s3_client.upload_fileobj(
            file,
            bucket_name,
            s3_key,
            ExtraArgs={
                "ContentType": content_type,
                "ContentDisposition": f'attachment; filename="{filename}"',
            },
        )

        LOGGER.info(f"Adjunto subido exitosamente a S3: {s3_key}")
        return s3_key

    except Exception as e:
        LOGGER.error(f"Error al subir adjunto a S3: {str(e)}")
        return None


def download_adjunto_from_s3(s3_key: str) -> Optional[BytesIO]:
    """
    Descarga un adjunto desde S3 usando la clave (s3_key).

    Args:
        s3_key: Clave (path) del archivo en S3 (campo 'recurso' del modelo)

    Returns:
        BytesIO: Contenido del archivo en memoria o None si falla
    """
    try:
        bucket_name = _get_bucket_name()
        if not bucket_name:
            return None

        s3_client = _get_s3_client()

        # Descargar archivo a memoria
        file_buffer = BytesIO()
        s3_client.download_fileobj(bucket_name, s3_key, file_buffer)
        file_buffer.seek(0)

        LOGGER.info(f"Adjunto descargado exitosamente de S3: {s3_key}")
        return file_buffer

    except ClientError as e:
        error_code = e.response.get("Error", {}).get("Code", "")
        if error_code == "NoSuchKey" or error_code == "404":
            LOGGER.error(f"Archivo no encontrado en S3: {s3_key}")
        else:
            LOGGER.error(f"Error de S3 al descargar adjunto: {str(e)}")
        return None
    except Exception as e:
        LOGGER.error(f"Error al descargar adjunto de S3: {str(e)}")
        return None


def download_adjunto_by_id(adjunto_id: int) -> Optional[BytesIO]:
    """
    Descarga un adjunto desde S3 usando el ID del adjunto.
    Obtiene el s3_key desde el campo 'recurso' del modelo.

    Args:
        adjunto_id: ID del adjunto en la base de datos

    Returns:
        BytesIO: Contenido del archivo en memoria o None si falla
    """
    try:

        # Obtener el adjunto de la BD
        adjunto = DocumentosAdjuntos.objects.get(id=adjunto_id)

        # El campo 'recurso' contiene el s3_key
        s3_key = adjunto.recurso

        if not s3_key:
            LOGGER.error(f"Adjunto {adjunto_id} no tiene recurso (s3_key) asignado")
            return None

        # Descargar usando el s3_key
        return download_adjunto_from_s3(s3_key)

    except DocumentosAdjuntos.DoesNotExist:
        LOGGER.error(f"Adjunto con ID {adjunto_id} no existe")
        return None
    except Exception as e:
        LOGGER.error(f"Error al descargar adjunto por ID {adjunto_id}: {str(e)}")
        return None


def delete_adjunto_from_s3(s3_key: str) -> bool:
    """
    Elimina un adjunto de S3 usando la clave (s3_key).

    Args:
        s3_key: Clave (path) del archivo en S3 (campo 'recurso' del modelo)

    Returns:
        bool: True si se eliminó exitosamente, False en caso contrario
    """
    try:
        bucket_name = _get_bucket_name()
        if not bucket_name:
            return False

        s3_client = _get_s3_client()

        # Eliminar archivo
        s3_client.delete_object(Bucket=bucket_name, Key=s3_key)

        LOGGER.info(f"Adjunto eliminado exitosamente de S3: {s3_key}")
        return True

    except Exception as e:
        LOGGER.error(f"Error al eliminar adjunto de S3: {str(e)}")
        return False


def delete_adjunto_by_id(adjunto_id: int) -> bool:
    """
    Elimina un adjunto de S3 usando el ID del adjunto.
    Obtiene el s3_key desde el campo 'recurso' del modelo.

    Args:
        adjunto_id: ID del adjunto en la base de datos

    Returns:
        bool: True si se eliminó exitosamente, False en caso contrario
    """
    try:
        # Obtener el adjunto de la BD
        adjunto = DocumentosAdjuntos.objects.get(id=adjunto_id)

        # El campo 'recurso' contiene el s3_key
        s3_key = adjunto.recurso

        if not s3_key:
            LOGGER.error(f"Adjunto {adjunto_id} no tiene recurso (s3_key) asignado")
            return False

        # Eliminar usando el s3_key
        return delete_adjunto_from_s3(s3_key)

    except DocumentosAdjuntos.DoesNotExist:
        LOGGER.error(f"Adjunto con ID {adjunto_id} no existe")
        return False
    except Exception as e:
        LOGGER.error(f"Error al eliminar adjunto por ID {adjunto_id}: {str(e)}")
        return False


def get_adjunto_presigned_url(s3_key: str, expires_in: int = 3600) -> Optional[str]:
    """
    Genera una URL firmada (presigned URL) para descargar un adjunto.

    Args:
        s3_key: Clave (path) del archivo en S3
        expires_in: Tiempo de expiración en segundos (default: 1 hora)

    Returns:
        str: URL firmada o None si falla
    """
    try:
        bucket_name = _get_bucket_name()
        if not bucket_name:
            return None

        s3_client = _get_s3_client()

        url = s3_client.generate_presigned_url(
            "get_object",
            Params={"Bucket": bucket_name, "Key": s3_key},
            ExpiresIn=expires_in,
        )

        return url

    except Exception as e:
        LOGGER.error(f"Error generando URL firmada para adjunto: {str(e)}")
        return None
