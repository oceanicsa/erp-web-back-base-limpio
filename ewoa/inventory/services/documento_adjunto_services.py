"""
Servicios para el modelo DocumentosAdjuntos
"""

from typing import TYPE_CHECKING, Any, Dict, List

from django.core.files.uploadedfile import UploadedFile
from django.db import transaction
from rest_framework.serializers import ValidationError

from ewoa.audit.utils import create_log_manual
from ewoa.core.models.configuracion_general import ConfiguracionGeneral
from ewoa.inventory.errors.errores_adjunto import (
    AdjuntoInvalidError,
    AdjuntoNotFoundError,
    AdjuntoPermissionError,
)
from ewoa.inventory.errors.errores_documento import (
    DocumentoAnuladoError,
    DocumentoEstadoEdicionCerradaError,
    DocumentoNotFoundError,
)
from ewoa.inventory.models.documentos import Documento, DocumentosAdjuntos
from ewoa.inventory.serializers.documentos import (
    DocumentoAdjuntoReadSerializer,
    DocumentoAdjuntoSerializer,
)
from ewoa.inventory.utils.s3_adjuntos import (
    delete_adjunto_by_id,
    download_adjunto_by_id,
    upload_adjunto_to_s3,
)

# Importar solo para sugerencias de tipo; evita importaciones circulares en tiempo de ejecución
if TYPE_CHECKING:
    from django.contrib.auth.models import AbstractUser

# Peso máximo por defecto en bytes (10 MB)
DEFAULT_MAX_FILE_SIZE = 10 * 1024 * 1024  # 10 MB

# Extensiones de archivo permitidas por defecto
DEFAULT_ALLOWED_EXTENSIONS = {
    "pdf",
    "jpg",
    "jpeg",
    "png",
    "gif",
    "doc",
    "docx",
    "xls",
    "xlsx",
    "zip",
    "txt",
}


class DocumentoAdjuntoService:
    """Servicio para gestionar adjuntos de documentos"""

    @staticmethod
    def _obtener_tamano_maximo() -> int:
        """
        Obtener el tamaño máximo de archivo desde ConfiguracionGeneral.
        Si no existe, retorna el valor por defecto (10 MB).

        Returns:
            int: Tamaño máximo en bytes
        """
        config = ConfiguracionGeneral.objects.filter(
            configuracion="adjunto_tamano_maximo_mb"
        ).first()

        if config and config.valor_numero:
            # Convertir MB a bytes
            return config.valor_numero * 1024 * 1024

        return DEFAULT_MAX_FILE_SIZE

    @staticmethod
    def _obtener_extensiones_permitidas() -> set:
        """
        Obtener las extensiones de archivo permitidas desde ConfiguracionGeneral.
        Si no existe, retorna las extensiones por defecto.

        Returns:
            set: Conjunto de extensiones permitidas (sin punto, en minúsculas)
        """
        config = ConfiguracionGeneral.objects.filter(
            configuracion="adjunto_extensiones_permitidas"
        ).first()

        if config and config.valor_texto:
            # Parsear extensiones separadas por comas
            extensiones = [
                ext.strip().lower().lstrip(".") for ext in config.valor_texto.split(",")
            ]
            return set(extensiones)

        return DEFAULT_ALLOWED_EXTENSIONS

    @staticmethod
    def validate_permissions(user: "AbstractUser", action: str) -> None:
        """
        Validar permisos del usuario para la acción especificada.

        Args:
            user: Usuario autenticado
            action: Acción a validar (create, read, update, delete)

        Raises:
            AdjuntoPermissionError: Si no tiene permisos
        """
        if not user.is_authenticated:
            raise AdjuntoPermissionError()

        permission_map = {
            "create": "inventory.change_documento",
            "read": "inventory.view_documento",
            "update": "inventory.change_documento",
            "delete": "inventory.change_documento",
        }

        permission = permission_map.get(action)
        if permission and not user.has_perm(permission):
            raise AdjuntoPermissionError(action=action)

    @staticmethod
    def _validar_documento_para_adjuntar(documento: Documento) -> None:
        """
        Validar que el documento puede recibir adjuntos.

        Args:
            documento: Documento a validar

        Raises:
            DocumentoNotFoundError: Si el documento no existe
            DocumentoAnuladoError: Si el documento está anulado
            DocumentoEstadoEdicionCerradaError: Si el documento está cerrado
        """
        if documento.esta_anulado():
            raise DocumentoAnuladoError(accion="adjuntar archivos")

        if not documento.en_estado_edicion():
            raise DocumentoEstadoEdicionCerradaError()

    @staticmethod
    def _validar_archivo(archivo: UploadedFile) -> None:
        """
        Validar que el archivo cumple con los requisitos (tipo y tamaño).

        Args:
            archivo: Archivo a validar

        Raises:
            AdjuntoInvalidError: Si el archivo no es válido (tipo no permitido o peso máximo)
        """
        # Obtener extensión del archivo
        extension = DocumentoAdjuntoService._obtener_extension(archivo)

        # Validar extensión permitida
        extensiones_permitidas = (
            DocumentoAdjuntoService._obtener_extensiones_permitidas()
        )
        if extension and extension.lower() not in extensiones_permitidas:
            extensiones_str = ", ".join(sorted(extensiones_permitidas))
            raise AdjuntoInvalidError(
                mensaje=f"El tipo de archivo '{extension}' no está permitido. Extensiones permitidas: {extensiones_str}."
            )

        # Obtener tamaño máximo desde configuración
        max_file_size = DocumentoAdjuntoService._obtener_tamano_maximo()
        max_file_size_mb = max_file_size / (1024 * 1024)
        archivo_size_mb = archivo.size / (1024 * 1024)

        # Validar peso máximo
        if archivo.size > max_file_size:
            raise AdjuntoInvalidError(
                mensaje=f"El peso máximo debe ser de {max_file_size_mb:.0f} MB. El archivo tiene {archivo_size_mb:.2f} MB."
            )

    @staticmethod
    def _obtener_extension(archivo: UploadedFile) -> str:
        """
        Obtener la extensión del archivo.

        Args:
            archivo: Archivo subido

        Returns:
            str: Extensión del archivo (sin punto)
        """
        nombre = archivo.name
        if "." in nombre:
            return nombre.rsplit(".", 1)[1].lower()
        return ""

    @staticmethod
    def _obtener_titulo(archivo: UploadedFile) -> str:
        """
        Obtener el título (nombre) del archivo sin extensión.

        Args:
            archivo: Archivo subido

        Returns:
            str: Nombre del archivo sin extensión
        """
        nombre = archivo.name
        if "." in nombre:
            return nombre.rsplit(".", 1)[0]
        return nombre

    @staticmethod
    @transaction.atomic
    def adjuntar_archivos(
        user,
        documento_id: int,
        archivos: List[UploadedFile],
        observaciones: str = None,
        request=None,
    ) -> Dict[str, Any]:
        """
        Adjuntar archivos a un documento.

        Args:
            user: Usuario autenticado
            documento_id: ID del documento
            archivos: Lista de archivos a adjuntar
            observaciones: Observaciones opcionales
            request: Request HTTP (opcional, para log)

        Returns:
            Dict con los datos de los adjuntos creados

        Raises:
            AdjuntoPermissionError: Si no tiene permisos
            DocumentoNotFoundError: Si el documento no existe
            DocumentoAnuladoError: Si el documento está anulado
            DocumentoEstadoEdicionCerradaError: Si el documento está cerrado
            AdjuntoInvalidError: Si algún archivo excede el peso máximo
        """
        # Validar permisos
        DocumentoAdjuntoService.validate_permissions(user, "delete")

        # Obtener documento
        try:
            documento = Documento.objects.get(id=documento_id)
        except Documento.DoesNotExist:
            raise DocumentoNotFoundError()

        # Validar documento
        DocumentoAdjuntoService._validar_documento_para_adjuntar(documento)

        # Validar y procesar cada archivo
        adjuntos_creados = []
        for archivo in archivos:
            # Validar archivo
            DocumentoAdjuntoService._validar_archivo(archivo)

            # Obtener datos del archivo
            extension = DocumentoAdjuntoService._obtener_extension(archivo)
            titulo = DocumentoAdjuntoService._obtener_titulo(archivo)

            # Subir a S3
            s3_key = upload_adjunto_to_s3(
                file=archivo,
                user=user,
                documento_id=documento_id,
                original_filename=archivo.name,
            )

            if not s3_key:
                raise AdjuntoInvalidError(
                    mensaje=f"Error al subir el archivo {archivo.name} a S3"
                )

            # Crear registro en BD
            adjunto = DocumentosAdjuntos.objects.create(
                documento=documento,
                titulo=titulo,
                extension=extension,
                recurso=s3_key,  # Guardar el s3_key en recurso
                observaciones=observaciones or "",
                usuario=user,
            )

            adjuntos_creados.append(adjunto)

        # Registrar log
        if request and adjuntos_creados:
            numero_archivos = len(adjuntos_creados)
            tipo_doc = documento.tipo_de_documento.codigo
            prefijo = documento.prefijo
            numero = documento.numero_documento
            identificador = f"{tipo_doc} - {prefijo} - {numero}"

            create_log_manual(
                request=request,
                action_description=f"Adjunto {numero_archivos} archivo(s) al documento {identificador}",
                additional_data={
                    "documento_id": documento_id,
                    "numero_archivos": numero_archivos,
                },
            )

        # Serializar respuesta
        adjuntos_serializer = DocumentoAdjuntoReadSerializer(
            adjuntos_creados, many=True
        )
        return {
            "message": "Adjuntos registrados exitosamente",
            "data": {
                "documento": documento.id,
                "adjuntos": adjuntos_serializer.data,
            },
        }

    @staticmethod
    @transaction.atomic
    def actualizar_adjunto(
        user, adjunto_id: int, data: Dict[str, Any], request=None
    ) -> Dict[str, Any]:
        """
        Actualizar datos de un adjunto.

        Args:
            user: Usuario autenticado
            adjunto_id: ID del adjunto
            data: Datos a actualizar (titulo, observaciones)
            request: Request HTTP (opcional, para log)

        Returns:
            Dict con los datos del adjunto actualizado

        Raises:
            AdjuntoPermissionError: Si no tiene permisos
            AdjuntoNotFoundError: Si el adjunto no existe
            DocumentoNotFoundError: Si el documento no existe
            DocumentoAnuladoError: Si el documento está anulado
            DocumentoEstadoEdicionCerradaError: Si el documento está cerrado
        """
        # Validar permisos
        DocumentoAdjuntoService.validate_permissions(user, "update")

        # Obtener adjunto
        try:
            adjunto = DocumentosAdjuntos.objects.select_related("documento").get(
                id=adjunto_id
            )
        except DocumentosAdjuntos.DoesNotExist:
            raise AdjuntoNotFoundError(adjunto_id=adjunto_id)

        documento = adjunto.documento

        # Validar documento
        DocumentoAdjuntoService._validar_documento_para_adjuntar(documento)

        # Validar datos
        serializer = DocumentoAdjuntoSerializer(adjunto, data=data, partial=True)
        if not serializer.is_valid():
            raise ValidationError(serializer.errors)

        # Guardar cambios anteriores para el log
        titulo_anterior = adjunto.titulo
        observaciones_anterior = adjunto.observaciones

        # Actualizar
        if "titulo" in data and data["titulo"]:
            adjunto.titulo = data["titulo"]
        if "observaciones" in data:
            adjunto.observaciones = data.get("observaciones", "")

        adjunto.save(update_fields=["titulo", "observaciones", "updated_at"])

        # Registrar log
        if request:
            cambios = []
            if titulo_anterior != adjunto.titulo:
                cambios.append(f"titulo: {titulo_anterior} => {adjunto.titulo}")
            if observaciones_anterior != adjunto.observaciones:
                cambios.append(
                    f"observaciones: {observaciones_anterior} => {adjunto.observaciones}"
                )

            create_log_manual(
                request=request,
                action_description=f"Modificar datos del adjunto: {', '.join(cambios)}",
                additional_data={
                    "documento_id": documento.id,
                    "adjunto_id": adjunto_id,
                    "cambios": cambios,
                },
            )

        # Serializar respuesta
        adjunto_serializer = DocumentoAdjuntoReadSerializer(adjunto)
        return {
            "message": "Adjunto actualizado exitosamente",
            "data": {
                "documento": documento.id,
                "adjunto": adjunto_serializer.data,
            },
        }

    @staticmethod
    @transaction.atomic
    def eliminar_adjunto(user, adjunto_id: int, request=None) -> Dict[str, Any]:
        """
        Eliminar un adjunto.

        Args:
            user: Usuario autenticado
            adjunto_id: ID del adjunto
            request: Request HTTP (opcional, para log)

        Returns:
            Dict con los datos del adjunto eliminado

        Raises:
            AdjuntoPermissionError: Si no tiene permisos
            AdjuntoNotFoundError: Si el adjunto no existe
            DocumentoNotFoundError: Si el documento no existe
            DocumentoAnuladoError: Si el documento está anulado
            DocumentoEstadoEdicionCerradaError: Si el documento está cerrado
        """
        # Validar permisos
        DocumentoAdjuntoService.validate_permissions(user, "delete")

        # Obtener adjunto
        try:
            adjunto = DocumentosAdjuntos.objects.select_related("documento").get(
                id=adjunto_id
            )
        except DocumentosAdjuntos.DoesNotExist:
            raise AdjuntoNotFoundError(adjunto_id=adjunto_id)

        documento = adjunto.documento
        titulo_adjunto = adjunto.titulo

        # Validar documento
        DocumentoAdjuntoService._validar_documento_para_adjuntar(documento)

        # Guardar datos antes de eliminar (para respuesta)
        adjunto_data = DocumentoAdjuntoReadSerializer(adjunto).data

        # Eliminar de S3
        if adjunto.recurso:
            delete_adjunto_by_id(adjunto_id)

        # Eliminar de BD
        adjunto.delete()

        # Registrar log
        if request:
            create_log_manual(
                request=request,
                action_description=f"Elimina el adjunto {titulo_adjunto}",
                additional_data={
                    "documento_id": documento.id,
                    "adjunto_id": adjunto_id,
                    "titulo": titulo_adjunto,
                },
            )

        return {
            "message": "Adjunto eliminado exitosamente",
            "data": {
                "documento": documento.id,
                "adjunto": adjunto_data,
            },
        }

    @staticmethod
    def obtener_adjuntos_documento(user, documento_id: int) -> Dict[str, Any]:
        """
        Obtener todos los adjuntos de un documento.

        Args:
            user: Usuario autenticado
            documento_id: ID del documento

        Returns:
            Dict con los datos de los adjuntos

        Raises:
            AdjuntoPermissionError: Si no tiene permisos
            DocumentoNotFoundError: Si el documento no existe
        """
        # Validar permisos
        DocumentoAdjuntoService.validate_permissions(user, "read")

        # Verificar que el documento existe
        try:
            documento = Documento.objects.get(id=documento_id)
        except Documento.DoesNotExist:
            raise DocumentoNotFoundError()

        # Obtener adjuntos
        adjuntos = DocumentosAdjuntos.objects.filter(documento=documento).order_by(
            "-created_at"
        )

        # Serializar respuesta
        adjuntos_serializer = DocumentoAdjuntoReadSerializer(adjuntos, many=True)
        return {
            "message": "Adjuntos del documento",
            "data": {
                "documento": documento.id,
                "adjuntos": adjuntos_serializer.data,
            },
        }

    @staticmethod
    def _obtener_content_type(extension: str) -> str:
        """
        Obtener el content type según la extensión del archivo.

        Args:
            extension: Extensión del archivo (sin punto)

        Returns:
            str: Content type del archivo
        """
        if not extension:
            return "application/octet-stream"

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
        }
        return content_types.get(extension.lower(), "application/octet-stream")

    @staticmethod
    def _obtener_filename(adjunto: DocumentosAdjuntos) -> str:
        """
        Obtener el nombre del archivo para descarga.

        Args:
            adjunto: Instancia de DocumentosAdjuntos

        Returns:
            str: Nombre del archivo con extensión
        """
        extension = adjunto.extension or ""
        if extension:
            return f"{adjunto.titulo}.{extension}"
        return adjunto.titulo

    @staticmethod
    def descargar_adjunto(user, adjunto_id: int):
        """
        Descargar un adjunto desde S3.

        Args:
            user: Usuario autenticado
            adjunto_id: ID del adjunto

        Returns:
            tuple: (file_buffer, filename, content_type)

        Raises:
            AdjuntoPermissionError: Si no tiene permisos
            AdjuntoNotFoundError: Si el adjunto no existe
        """
        # Validar permisos
        DocumentoAdjuntoService.validate_permissions(user, "read")

        # Verificar que el adjunto existe
        try:
            adjunto = DocumentosAdjuntos.objects.select_related("documento").get(
                id=adjunto_id
            )
        except DocumentosAdjuntos.DoesNotExist:
            raise AdjuntoNotFoundError(adjunto_id=adjunto_id)

        # Descargar desde S3
        file_buffer = download_adjunto_by_id(adjunto_id)

        if not file_buffer:
            raise AdjuntoNotFoundError(
                adjunto_id=adjunto_id,
                titulo=adjunto.titulo,
                documento=f"{adjunto.documento.tipo_de_documento.codigo} - {adjunto.documento.prefijo} - {adjunto.documento.numero_documento}",
            )

        # Obtener nombre del archivo y content type
        filename = DocumentoAdjuntoService._obtener_filename(adjunto)
        content_type = DocumentoAdjuntoService._obtener_content_type(
            adjunto.extension or ""
        )

        return file_buffer, filename, content_type
