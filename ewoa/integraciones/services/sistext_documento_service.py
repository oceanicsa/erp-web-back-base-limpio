"""
Aplica documentos de entrada con DocumentoSerializer + DocumentoItemSerializer (ERP).
"""

from __future__ import annotations

from typing import Any

from django.db import DatabaseError, OperationalError, transaction

from ewoa.integraciones.constants import OPERACION_DOCUMENTOS_CREAR
from ewoa.integraciones.errors.errores_integracion import (
    IntegracionNegocioError,
    IntegracionTransitorioError,
)
from ewoa.integraciones.models.cliente import IntegracionCliente
from ewoa.integraciones.services.error_detalle_util import (
    mensaje_usuario_desde_excepcion,
)
from ewoa.integraciones.services.integracion_entrada_documento_payload import (
    DEFAULT_TIPO_OPERACION_DIAN_ID,
    DOCUMENTO_EXTERNO_PREFIX,
    documento_externo_ref,
    lista_items_raw,
    normalizar_payload_documento_entrada,
    preparar_cabecera_documento,
    preparar_item_documento,
)
from ewoa.integraciones.services.integracion_usuario_service import (
    obtener_usuario_para_integracion,
)
from ewoa.integraciones.services.tenant_ejecucion import alias_bd_empresa
from ewoa.inventory.errors.errores_documento import DocumentoError
from ewoa.inventory.errors.errores_documento_item import DocumentoItemError
from ewoa.inventory.models.documentos import Documento
from ewoa.inventory.models.tipo_documento import TipoDocumento
from ewoa.inventory.serializers.documentos import (
    DocumentoItemSerializer,
    DocumentoSerializer,
)
from ewoa.inventory.services.documento_item_services import DocumentoItemService
from ewoa.inventory.services.documento_services import DocumentoService

# Re-export para tests y compatibilidad
__all__ = [
    "DOCUMENTO_EXTERNO_PREFIX",
    "DEFAULT_TIPO_OPERACION_DIAN_ID",
    "SistextDocumentoService",
    "documento_externo_ref",
]


class SistextDocumentoService:
    """
    Procesa lotes de documentos (formato API o legacy sistext).
    """

    documento_externo_ref = staticmethod(documento_externo_ref)

    @classmethod
    def aplicar_mensaje(
        cls,
        *,
        cliente: IntegracionCliente,
        llave_idempotencia: str,
        documentos: list[dict[str, Any]],
    ) -> dict[str, Any]:
        if not documentos:
            raise IntegracionNegocioError("Payload sin documentos")

        db_alias = alias_bd_empresa(cliente.empresa_id)
        user = obtener_usuario_para_integracion(
            cliente,
            db_alias=db_alias,
            operacion=OPERACION_DOCUMENTOS_CREAR,
        )
        creados: list[int] = []

        with transaction.atomic(using=db_alias):
            for idx, raw in enumerate(documentos):
                doc_id = cls._aplicar_un_documento(
                    user=user,
                    cliente=cliente,
                    llave_idempotencia=llave_idempotencia,
                    indice=idx,
                    raw=raw,
                    db_alias=db_alias,
                )
                creados.append(doc_id)

        primero = creados[0]
        documento = Documento.objects.using(db_alias).get(pk=primero)
        return {
            "tipo": documento.tipo_de_documento.codigo,
            "documento_id": primero,
            "recurso_id": primero,
            "numero": f"{documento.prefijo}-{documento.numero_documento}",
            "documentos_creados": creados,
        }

    @classmethod
    def _aplicar_un_documento(  # pylint: disable=too-many-arguments,too-many-locals
        cls,
        *,
        user,
        cliente: IntegracionCliente,
        llave_idempotencia: str,
        indice: int,
        raw: dict[str, Any],
        db_alias: str,
    ) -> int:
        ref = documento_externo_ref(
            cliente.client_id,
            llave_idempotencia,
            indice,
        )
        existente_ref = (
            Documento.objects.using(db_alias).filter(documento_externo=ref).first()
        )
        if existente_ref:
            return existente_ref.id

        from ewoa.users.utils import bodega_desde_fk_usuario

        bodega = bodega_desde_fk_usuario(user)
        if bodega is None:
            raise IntegracionNegocioError(
                "El usuario de integración no tiene bodega asignada",
                code="INTEGRACION_SIN_BODEGA",
            )

        raw_doc = normalizar_payload_documento_entrada(raw)
        items_raw = lista_items_raw(raw_doc)
        cabecera = preparar_cabecera_documento(
            raw_doc,
            db_alias=db_alias,
            client_id=cliente.client_id,
            llave_idempotencia=llave_idempotencia,
            indice=indice,
            prefijo_bodega=str(bodega.prefijo),
        )

        tipo = TipoDocumento.objects.using(db_alias).get(
            pk=int(cabecera["tipo_de_documento"])
        )
        prefijo = str(cabecera.get("prefijo") or bodega.prefijo)
        cabecera["prefijo"] = prefijo
        numero = int(cabecera["numero_documento"])
        dup = (
            Documento.objects.using(db_alias)
            .filter(
                tipo_de_documento=tipo.id,
                prefijo=prefijo,
                numero_documento=numero,
                anulado=False,
            )
            .first()
        )
        if dup is not None:
            raise IntegracionNegocioError(
                (
                    f"Ya existe documento {tipo.codigo} {prefijo}-{numero} "
                    f"(id={dup.id})"
                ),
                code="INTEGRACION_DOCUMENTO_DUPLICADO",
            )

        try:
            DocumentoService.validate_tercero(cabecera.get("tercero"), tipo)
            DocumentoService.validate_vendedor(cabecera.get("vendedor") or 0, tipo)
        except DocumentoError as exc:
            raise IntegracionNegocioError(
                mensaje_usuario_desde_excepcion(exc),
                code="INTEGRACION_DOCUMENTO",
            ) from exc

        serializer = DocumentoSerializer(data=cabecera)
        try:
            doc_result = DocumentoService.crear_documento(user, serializer)
        except DocumentoError as exc:
            raise IntegracionNegocioError(
                mensaje_usuario_desde_excepcion(exc),
                code="INTEGRACION_DOCUMENTO",
            ) from exc
        except (OperationalError, DatabaseError) as exc:
            raise IntegracionTransitorioError(str(exc)) from exc

        documento_id = doc_result.get("data", {}).get("id")
        if not documento_id:
            raise IntegracionNegocioError("No se pudo crear la cabecera del documento")

        for item_raw in items_raw:
            item_data = preparar_item_documento(
                item_raw,
                documento_id=int(documento_id),
                bodega_id=bodega.id,
                db_alias=db_alias,
                codigo_tipo_documento=str(tipo.codigo),
            )
            item_serializer = DocumentoItemSerializer(data=item_data)
            try:
                DocumentoItemService.crear_item(user, item_serializer)
            except DocumentoItemError as exc:
                raise IntegracionNegocioError(
                    mensaje_usuario_desde_excepcion(exc),
                    code="INTEGRACION_ITEM",
                ) from exc

        return int(documento_id)
