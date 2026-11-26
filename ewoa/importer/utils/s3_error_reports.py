import logging
import re
from datetime import datetime
from io import BytesIO
from typing import Any, Dict, List, Optional

import boto3
from django.conf import settings

from ewoa.core.utils.exporter_excel_pdf import ExcelGenerator, ExportarColumnaProp

LOGGER = logging.getLogger(__name__)

_COLUMNAS_ERRORES_IMPORT = [
    ExportarColumnaProp(llave="fila", titulo="Fila"),
    ExportarColumnaProp(llave="columna", titulo="Columna"),
    ExportarColumnaProp(llave="error", titulo="Descripción del Error"),
]


def _nombre_archivo_errores(nombre_modelo: str) -> str:
    limpio = re.sub(r"[^\w\-]+", "_", str(nombre_modelo).strip())
    limpio = limpio.strip("_") or "importacion"
    return f"errores_{limpio}.xlsx"


def create_error_excel(
    errores_detalle: List[Dict[str, Any]],
    nombre_modelo: str,
    request: Optional[object] = None,
) -> BytesIO:
    """Crea un archivo Excel con los errores de importación (diseño Unno).

    Args:
        errores_detalle: Lista de errores con fila, columna, valor, error, tipo_error
        nombre_modelo: Nombre del modelo que se estaba importando
        request: Petición HTTP opcional (meta empresa/usuario en cabecera)

    Returns:
        BytesIO: Archivo Excel en memoria
    """
    titulo = f"Errores al importar {nombre_modelo}"
    excel = ExcelGenerator(file_name=_nombre_archivo_errores(nombre_modelo))
    response = excel.generar(
        header=titulo,
        columnas=_COLUMNAS_ERRORES_IMPORT,
        data_source=errores_detalle,
        mostrar_fecha_hora_generacion=False,
        request=request,
        nombre_hoja="Errores de Importación",
        encabezado_unno=True,
    )
    excel_buffer = BytesIO(response.content)
    excel_buffer.seek(0)
    return excel_buffer


def _print_errors_to_console(
    errores_detalle: List[Dict[str, Any]],
    nombre_modelo: str,
    motivo: str = "",
) -> None:
    """
    Imprime errores de importación en consola (útil sin S3 en local/testing).
    """
    lineas = [f"--- Errores de importación ({nombre_modelo}) ---"]
    if motivo:
        lineas.append(motivo)
    for error in errores_detalle:
        fila = error.get("fila", "N/A")
        columna = error.get("columna", "N/A")
        mensaje = error.get("error", "Error desconocido")
        lineas.append(f"  Fila {fila} | {columna}: {mensaje}")
    lineas.append(f"--- Total: {len(errores_detalle)} error(es) ---")
    salida = "\n".join(lineas)
    LOGGER.warning(salida)
    print(salida, flush=True)


def upload_to_s3(
    file_buffer: BytesIO, filename: str, bucket_name: Optional[str] = None
) -> Optional[str]:
    """Sube un archivo a S3 y retorna la URL.

    Args:
        file_buffer: Archivo en memoria
        filename: Nombre del archivo en S3
        bucket_name: Nombre del bucket (opcional, usa settings si no se proporciona)

    Returns:
        str: URL del archivo en S3 o None si falla
    """
    try:
        # Configurar S3
        if not bucket_name:
            bucket_name = getattr(settings, "AWS_STORAGE_BUCKET_NAME", None)

        if not bucket_name:
            LOGGER.error("No se ha configurado AWS_STORAGE_BUCKET_NAME")
            return None

        s3_client = boto3.client(
            "s3",
            aws_access_key_id=getattr(settings, "AWS_ACCESS_KEY_ID", None),
            aws_secret_access_key=getattr(settings, "AWS_SECRET_ACCESS_KEY", None),
            region_name=getattr(settings, "AWS_REGION", None),
        )

        # Subir archivo
        s3_client.upload_fileobj(
            file_buffer,
            bucket_name,
            filename,
            ExtraArgs={
                "ContentType": (
                    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
                ),
                "ContentDisposition": f'attachment; filename="{filename}"',
            },
        )

        # Generar URL firmada que expire en 1 hora
        try:
            url = s3_client.generate_presigned_url(
                "get_object",
                Params={"Bucket": bucket_name, "Key": filename},
                ExpiresIn=3600,  # 1 hora
            )
            return url
        except Exception as e:
            LOGGER.error(f"Error generando URL firmada: {str(e)}")
            # Fallback a URL pública
            url = f"https://{bucket_name}.s3.amazonaws.com/{filename}"
            return url

    except Exception as e:
        LOGGER.error(f"Error al subir archivo a S3: {str(e)}")
        return None


def generate_error_report_s3(
    errores_detalle: List[Dict[str, Any]],
    nombre_modelo: str,
    request: Optional[object] = None,
) -> Optional[str]:
    """Genera un reporte de errores en Excel y lo sube a S3.

    Args:
        errores_detalle: Lista de errores
        nombre_modelo: Nombre del modelo
        request: Petición HTTP opcional (cabecera Unno con empresa/usuario)

    Returns:
        str: URL del archivo en S3 o None si falla
    """
    try:
        if not errores_detalle:
            return None

        # Crear nombre único para el archivo
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        filename = f"import_errors/{nombre_modelo}_{timestamp}.xlsx"

        # Crear Excel
        excel_buffer = create_error_excel(errores_detalle, nombre_modelo, request)

        # Subir a S3
        url = upload_to_s3(excel_buffer, filename)

        if url:
            LOGGER.info(f"Reporte de errores creado exitosamente: {url}")
        else:
            _print_errors_to_console(
                errores_detalle,
                nombre_modelo,
                "No se pudo generar el archivo de errores en S3 "
                "(verifique AWS_STORAGE_BUCKET_NAME y credenciales AWS).",
            )

        return url

    except Exception as e:
        LOGGER.error(f"Error al generar reporte de errores: {str(e)}")
        return None
