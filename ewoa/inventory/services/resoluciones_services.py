"""
Servicios para el modelo Resolucion.
"""

import logging
import time
from datetime import date, timedelta
from typing import TYPE_CHECKING, Any, Dict, Optional, Tuple

logger = logging.getLogger(__name__)

from dateutil.relativedelta import relativedelta
from django.conf import settings
from django.db import IntegrityError

from ewoa.common.errors.errores_generales import AccionInvalidaError
from ewoa.common.services.delete_all_service import DeleteAllService
from ewoa.core.models.configuracion_general import ConfiguracionGeneral
from ewoa.core.services.company_db_resolver import (
    CompanyDbResolver,
    get_company_db_name,
)
from ewoa.inventory.constants.documento_electronico_constants import (
    CONFIG_FACLATAM_SOFTWARE_ID_EMPRESA_PREFIX,
    ENDPOINT_NUMBERING_RANGE,
    ENDPOINT_REGISTRAR_RESOLUCION,
    FACLATAM_RESOLUCION_NOTA_AUTO_FROM,
    FACLATAM_RESOLUCION_NOTA_AUTO_TO,
    METHOD_PUT,
    MSG_TECHNICAL_KEY_OBLIGATORIO,
    ORIGEN_CONSULTA_CREAR_RESOLUCIONES,
    PAYLOAD_FACLATAM_DATE_FROM,
    PAYLOAD_FACLATAM_DATE_TO,
    PAYLOAD_FACLATAM_FROM,
    PAYLOAD_FACLATAM_PREFIX,
    PAYLOAD_FACLATAM_RESOLUTION,
    PAYLOAD_FACLATAM_RESOLUTION_DATE,
    PAYLOAD_FACLATAM_TO,
    PAYLOAD_FACLATAM_TYPE_DOCUMENT_ID,
    TYPE_DOCUMENT_IDS_REQUIEREN_TECHNICAL_KEY,
    DocumentoInfo,
    ResolucionRegistroFaclatam,
)
from ewoa.inventory.constants.tipo_documento_constants import TipoDocumentoConstants
from ewoa.inventory.errors.errores_faclatam import (
    FaclatamEmpresaRequiredError,
    FaclatamError,
)
from ewoa.inventory.errors.errores_resoluciones import (
    ResolucionesAlreadyExistsError,
    ResolucionesCreateError,
    ResolucionesDeleteError,
    ResolucionesInUseError,
    ResolucionesNotFoundError,
    ResolucionesPermissionError,
    ResolucionesRequiredFieldError,
    ResolucionesUpdateError,
    ResolucionesValidationError,
)
from ewoa.inventory.models.bodega import Bodega
from ewoa.inventory.models.faclatam import FaclatamPeticion, FaclatamPeticionEstado
from ewoa.inventory.models.resoluciones import Resolucion, TipoResolucionChoices
from ewoa.inventory.models.tipo_documento import TipoDocumento
from ewoa.inventory.serializers.resoluciones import ResolucionesSerializer
from ewoa.inventory.services.faclatam_service import FaclatamService
from ewoa.inventory.utils.faclatam_prefijos import (
    prefijo_base_para_notas_faclatam,
    prefijo_para_nc_faclatam,
    prefijo_para_nd_faclatam,
)
from ewoa.utils.date_utils import safe_parse_date

if TYPE_CHECKING:
    from django.contrib.auth.models import AbstractUser


OMITIR_CREACION_RESOLUCION_ERP = "omitir_creacion_resolucion_erp"


class ResolucionesService:
    """
    Servicio para manejar la lógica de negocio de Resolucion.
    """

    DAYS_PER_MONTH = 30
    YEARS_RANGE_LIMIT = 5
    CLASES_DOCUMENTO_ELECTRONICO_RESOLUCION = (1, 7, 20, 25, 26)
    CLASE_DOCUMENTO_DISPLAY_EXTRA = {
        20: "Documento equivalente POS",
        25: "Nota débito equivalente POS",
        26: "Nota crédito equivalente POS",
    }

    @classmethod
    def _solucion_tipos_documento_electronico_resolucion(cls) -> str:
        """
        Mensaje de ayuda con clases y nombres legibles para Faclatam.
        """
        etiquetas = []
        for clase in cls.CLASES_DOCUMENTO_ELECTRONICO_RESOLUCION:
            nombre = cls.CLASE_DOCUMENTO_DISPLAY_EXTRA.get(clase) or (
                TipoDocumentoConstants.get_clase_documento_display(clase)
            )
            etiquetas.append(nombre)
        return "Use un tipo de documento compatible con Faclatam: " + ", ".join(
            etiquetas
        )

    @staticmethod
    def validate_permissions(user: "AbstractUser", action: str) -> None:
        """
        Validar permisos del usuario para la acción especificada.
        """
        if not user.is_authenticated:
            raise ResolucionesPermissionError()

        permission_map = {
            "create": "inventory.add_resoluciones",
            "read": "inventory.view_resoluciones",
            "update": "inventory.change_resoluciones",
            "delete": "inventory.delete_resoluciones",
        }

        permission = permission_map.get(action)

        if not permission:
            raise AccionInvalidaError(action)

        if permission and not user.has_perm(permission):
            raise ResolucionesPermissionError()

    @staticmethod
    def validate_required_fields(data: Dict[str, Any]) -> None:
        """
        Validar campos requeridos.
        """
        campos_requeridos = [
            "tipo_documento",
            "bodega",
            "numero_resolucion",
            "tipo",
            "fecha_expedicion",
            "vigencia",
            "factura_inicial",
            "factura_final",
        ]

        for campo in campos_requeridos:
            if campo not in data or data[campo] is None or data[campo] == "":
                raise ResolucionesRequiredFieldError(campo=campo)

    @staticmethod
    def validate_unique_fields(data: Dict[str, Any], exclude: int = None) -> None:
        """
        Validar campos únicos.
        """
        numero_resolucion = data.get("numero_resolucion")
        if numero_resolucion:
            if (
                Resolucion.objects.filter(numero_resolucion=numero_resolucion)
                .exclude(id=exclude)
                .exists()
            ):
                raise ResolucionesAlreadyExistsError(
                    numero_resolucion=numero_resolucion
                )

    @staticmethod
    def validate_foreign_keys(data: Dict[str, Any]) -> None:
        """
        Validar existencia de llaves foráneas.
        """
        if data.get("tipo_documento"):
            if not TipoDocumento.objects.filter(id=data["tipo_documento"]).exists():
                raise ResolucionesValidationError(
                    mensaje="El tipo de documento especificado no existe",
                    solucion="Verificar que el tipo de documento existe en el sistema",
                )

        if data.get("bodega"):
            if not Bodega.objects.filter(id=data["bodega"]).exists():
                raise ResolucionesValidationError(
                    mensaje="La bodega especificada no existe",
                    solucion="Verificar que la bodega existe en el sistema",
                )

    @staticmethod
    def validar_vigencia(data: Dict[str, Any]) -> None:
        """
        Validar que la vigencia sea mayor a cero.
        """
        vigencia = data.get("vigencia")
        if vigencia is not None and vigencia <= 0:
            raise ResolucionesValidationError(
                mensaje="La vigencia debe ser mayor a cero",
                solucion="Proporcione un valor de vigencia válido mayor a cero",
            )

    @staticmethod
    def validar_facturas(data: Dict[str, Any]) -> None:
        """
        Validar que las facturas inicial y final sean válidas.
        """
        factura_inicial = data.get("factura_inicial")
        factura_final = data.get("factura_final")

        if factura_inicial is not None and factura_inicial <= 0:
            raise ResolucionesValidationError(
                mensaje="La factura inicial debe ser mayor a cero",
                solucion="Proporcione un valor de factura inicial válido mayor a cero",
            )

        if factura_final is not None and factura_final <= 0:
            raise ResolucionesValidationError(
                mensaje="La factura final debe ser mayor a cero",
                solucion="Proporcione un valor de factura final válido mayor a cero",
            )

        if (
            factura_inicial is not None
            and factura_final is not None
            and factura_final < factura_inicial
        ):
            raise ResolucionesValidationError(
                mensaje="La factura final debe ser mayor o igual a la factura inicial",
                solucion="Proporcione un valor de factura final válido mayor o igual a la factura inicial",
            )

    @staticmethod
    def validar_tipo(data: Dict[str, Any]) -> None:
        """
        Validar que el tipo sea AUTORIZACIÓN o HABILITACIÓN.
        """
        tipo = data.get("tipo")
        if tipo is not None and tipo not in [
            TipoResolucionChoices.AUTORIZACIÓN,
            TipoResolucionChoices.HABILITACIÓN,
        ]:
            raise ResolucionesValidationError(
                mensaje="El tipo debe ser AUTORIZACIÓN o HABILITACIÓN",
                solucion="Proporcione un valor de tipo válido: AUTORIZACIÓN o HABILITACIÓN",
            )

    @staticmethod
    def validar_rango_fecha_expedicion(fecha_expedicion: date) -> None:
        """
        Validar que la fecha de expedición esté dentro del rango de 5 años.
        """
        fecha_actual = date.today()
        fecha_limite_inferior = fecha_actual - timedelta(
            days=ResolucionesService.YEARS_RANGE_LIMIT * 365
        )
        fecha_limite_superior = fecha_actual + timedelta(
            days=ResolucionesService.YEARS_RANGE_LIMIT * 365
        )

        if (
            fecha_expedicion < fecha_limite_inferior
            or fecha_expedicion > fecha_limite_superior
        ):
            raise ResolucionesValidationError(
                mensaje="La fecha de expedición no puede ser mayor o menor a 5 años de la fecha del sistema",
                solucion="Proporcione una fecha de expedición dentro del rango permitido (5 años antes o después de hoy)",
            )

    @staticmethod
    def validar_fecha_expedicion_no_futura(fecha_expedicion: date) -> None:
        """
        Validar que la fecha de expedición no sea futura.
        """
        fecha_actual = date.today()

        if fecha_expedicion > fecha_actual:
            raise ResolucionesValidationError(
                mensaje="La fecha de expedición no puede ser mayor a la fecha del sistema",
                solucion="Proporcione una fecha de expedición menor o igual a la fecha actual",
            )

    @staticmethod
    def validar_resolucion_vigente(fecha_expedicion: date, vigencia: int) -> None:
        """
        Validar que la resolución esté vigente (fecha + vigencia > fecha actual)
        """
        fecha_actual = date.today()

        dias_vigencia = vigencia * ResolucionesService.DAYS_PER_MONTH
        fecha_vencimiento = fecha_expedicion + timedelta(days=dias_vigencia)

        if fecha_vencimiento <= fecha_actual:
            raise ResolucionesValidationError(
                mensaje="La resolución está vencida (fecha de expedición + vigencia debe ser mayor a la fecha actual)",
                solucion="Proporcione una fecha de expedición o vigencia que mantenga la resolución vigente",
            )

    @staticmethod
    def validar_fechas_expedicion(data: Dict[str, Any]) -> None:
        """
        Validar todas las reglas de fecha de expedición.
        """
        fecha_expedicion = data.get("fecha_expedicion")
        if not fecha_expedicion:
            return

        try:
            fecha_expedicion = safe_parse_date(fecha_expedicion)
        except ValueError as e:
            raise ResolucionesValidationError(
                mensaje=str(e), solucion="Proporcione una fecha en formato YYYY-MM-DD"
            )

        ResolucionesService.validar_rango_fecha_expedicion(fecha_expedicion)

        ResolucionesService.validar_fecha_expedicion_no_futura(fecha_expedicion)

        vigencia = data.get("vigencia")
        if vigencia:
            ResolucionesService.validar_resolucion_vigente(fecha_expedicion, vigencia)

    @staticmethod
    def validate_business_rules(data: Dict[str, Any]) -> None:
        """
        Validar reglas de negocio.
        """
        ResolucionesService.validar_vigencia(data)

        ResolucionesService.validar_facturas(data)

        ResolucionesService.validar_tipo(data)

        ResolucionesService.validar_fechas_expedicion(data)

    @staticmethod
    def validate_unique_resolution_por_bodega_tipo_fecha(
        data: Dict[str, Any], exclude: int = None
    ) -> None:
        """
        Validar que no haya una resolución diferente para la misma bodega, tipo de
        documento y fecha de expedición.
        """
        bodega = data.get("bodega")
        tipo_documento = data.get("tipo_documento")
        fecha_expedicion = data.get("fecha_expedicion")

        if bodega and tipo_documento and fecha_expedicion:
            queryset = Resolucion.objects.filter(
                bodega=bodega,
                tipo_documento=tipo_documento,
                fecha_expedicion=fecha_expedicion,
            )
            if exclude:
                queryset = queryset.exclude(id=exclude)

            if queryset.exists():
                raise ResolucionesValidationError(
                    mensaje="Ya existe una resolución para esta bodega, tipo de documento y fecha de expedición",
                    solucion="Proporcione una fecha de expedición diferente o modifique la resolución existente",
                )

    @staticmethod
    def _construir_json_faclatam_para_cola(
        validated: Dict[str, Any], type_document_id: int
    ) -> Dict[str, Any]:
        """Arma el JSON que Faclatam acepta en config/resolution; el esquema depende del
        type_document_id.

        Grupo A (solo prefix, from, to) – La DIAN no las emite; Faclatam solo pide estos
        campos:   type_document_id 4 (Nota crédito), 5 (Nota débito), 13 (Nota ajuste
        DS),   25 (Nota débito Equiv. POS), 26 (Nota crédito Equiv. POS).

        Grupo B (completo: resolution, resolution_date, from, to, date_from, date_to):
        type_document_id 1 (Factura venta), 2 (Factura exportación), 3 (Factura
        contingencia),   11 (Documento soporte) → sin technical_key (DIAN puede devolver
        TechnicalKey nil).   type_document_id 15 (Equivalente POS) → mismo JSON pero sin
        technical_key.
        """
        fecha_expedicion = validated.get("fecha_expedicion")
        fecha_expedicion_str = (
            fecha_expedicion.strftime("%Y-%m-%d")
            if hasattr(fecha_expedicion, "strftime")
            else str(fecha_expedicion)
        )
        vigencia_meses = validated.get("vigencia", 0) or 0
        if hasattr(fecha_expedicion, "strftime") and vigencia_meses:
            fecha_fin_vigencia = fecha_expedicion + relativedelta(months=vigencia_meses)
        else:
            fecha_fin_vigencia = fecha_expedicion
        date_to_str = (
            fecha_fin_vigencia.strftime("%Y-%m-%d")
            if hasattr(fecha_fin_vigencia, "strftime")
            else fecha_expedicion_str
        )
        bodega = validated["bodega"]
        prefix = validated.get("prefijo_facturacion") or getattr(bodega, "prefijo", "")
        numero_resolucion = validated.get("numero_resolucion", "")
        factura_inicial = validated.get("factura_inicial", 0)
        factura_final = validated.get("factura_final", 0)

        solo_nc_nd = type_document_id in (
            DocumentoInfo.ID_TIPO_DOC_NOTA_CREDITO,
            DocumentoInfo.ID_TIPO_DOC_NOTA_DEBITO,
            DocumentoInfo.ID_TIPO_DOC_NOTA_AJUSTE_DOC_SOPORTE,
            DocumentoInfo.ID_TIPO_DOC_EQUIVALENTE_POS_NOTA_DEB,
            DocumentoInfo.ID_TIPO_DOC_EQUIVALENTE_POS_NOTA_CRE,
        )
        if solo_nc_nd:
            return {
                PAYLOAD_FACLATAM_TYPE_DOCUMENT_ID: type_document_id,
                PAYLOAD_FACLATAM_PREFIX: prefix,
                PAYLOAD_FACLATAM_FROM: factura_inicial,
                PAYLOAD_FACLATAM_TO: factura_final,
            }
        return {
            PAYLOAD_FACLATAM_TYPE_DOCUMENT_ID: type_document_id,
            PAYLOAD_FACLATAM_PREFIX: prefix,
            PAYLOAD_FACLATAM_RESOLUTION: numero_resolucion,
            PAYLOAD_FACLATAM_RESOLUTION_DATE: fecha_expedicion_str,
            PAYLOAD_FACLATAM_FROM: factura_inicial,
            PAYLOAD_FACLATAM_TO: factura_final,
            PAYLOAD_FACLATAM_DATE_FROM: fecha_expedicion_str,
            PAYLOAD_FACLATAM_DATE_TO: date_to_str,
        }

    @staticmethod
    def _construir_contexto_callback_resolucion(
        validated: Dict[str, Any], type_document_id: int
    ) -> Dict[str, Any]:
        """
        Contexto para crear la Resolucion en el ERP cuando el callback indique éxito.
        """
        fecha_expedicion = validated.get("fecha_expedicion")
        fecha_expedicion_str = (
            fecha_expedicion.strftime("%Y-%m-%d")
            if hasattr(fecha_expedicion, "strftime")
            else str(fecha_expedicion)
        )
        vigencia_meses = validated.get("vigencia", 0) or 0
        if hasattr(fecha_expedicion, "strftime") and vigencia_meses:
            fecha_fin_vigencia = fecha_expedicion + relativedelta(months=vigencia_meses)
        else:
            fecha_fin_vigencia = fecha_expedicion
        date_to_str = (
            fecha_fin_vigencia.strftime("%Y-%m-%d")
            if hasattr(fecha_fin_vigencia, "strftime")
            else fecha_expedicion_str
        )
        bodega = validated["bodega"]
        prefix = validated.get("prefijo_facturacion") or getattr(bodega, "prefijo", "")
        return {
            "tipo_documento_id": validated["tipo_documento"].id,
            "bodega_id": bodega.id,
            "vigencia": validated["vigencia"],
            "tipo": validated["tipo"],
            PAYLOAD_FACLATAM_TYPE_DOCUMENT_ID: type_document_id,
            PAYLOAD_FACLATAM_PREFIX: prefix,
            PAYLOAD_FACLATAM_RESOLUTION: validated.get("numero_resolucion", ""),
            PAYLOAD_FACLATAM_RESOLUTION_DATE: fecha_expedicion_str,
            PAYLOAD_FACLATAM_FROM: validated.get("factura_inicial", 0),
            PAYLOAD_FACLATAM_TO: validated.get("factura_final", 0),
            PAYLOAD_FACLATAM_DATE_FROM: fecha_expedicion_str,
            PAYLOAD_FACLATAM_DATE_TO: date_to_str,
        }

    @staticmethod
    def _validated_para_resolucion_nota(
        validated: Dict[str, Any], type_document_id: int
    ) -> Dict[str, Any]:
        """
        Reusa los datos de la FV y cambia solo el prefijo de la nota en FacLatam.
        """
        bodega = validated["bodega"]
        prefijo_base = prefijo_base_para_notas_faclatam(
            validated.get("prefijo_facturacion"),
            getattr(bodega, "prefijo", ""),
        )
        if type_document_id == DocumentoInfo.ID_TIPO_DOC_NOTA_CREDITO:
            prefijo = prefijo_para_nc_faclatam(prefijo_base)
        else:
            prefijo = prefijo_para_nd_faclatam(prefijo_base)
        return {
            **validated,
            "prefijo_facturacion": prefijo,
            "factura_inicial": FACLATAM_RESOLUCION_NOTA_AUTO_FROM,
            "factura_final": FACLATAM_RESOLUCION_NOTA_AUTO_TO,
        }

    @staticmethod
    def _encolar_resoluciones_nc_nd_factura_venta(
        user: "AbstractUser", validated: Dict[str, Any]
    ) -> list[Dict[str, Any]]:
        """
        Registra en FacLatam los rangos NC/ND asociados a una resolucion FV.
        """
        resultados = []
        for type_document_id, etiqueta in (
            (DocumentoInfo.ID_TIPO_DOC_NOTA_CREDITO, "NC"),
            (DocumentoInfo.ID_TIPO_DOC_NOTA_DEBITO, "ND"),
        ):
            validated_nota = ResolucionesService._validated_para_resolucion_nota(
                validated, type_document_id
            )
            contexto_callback = {
                **ResolucionesService._construir_contexto_callback_resolucion(
                    validated_nota, type_document_id
                ),
                OMITIR_CREACION_RESOLUCION_ERP: True,
            }
            payload_para_cola = ResolucionesService._construir_json_faclatam_para_cola(
                validated_nota, type_document_id
            )
            result = ResolucionesService._encolar_registro_resolucion_faclatam(
                user,
                contexto_callback,
                payload_para_cola,
                ENDPOINT_REGISTRAR_RESOLUCION,
                METHOD_PUT,
            )
            resultados.append(
                {
                    "tipo": etiqueta,
                    "type_document_id": type_document_id,
                    "prefix": payload_para_cola.get(PAYLOAD_FACLATAM_PREFIX),
                    "peticion_id": result["id"],
                    "estado": result["estado"],
                    "sqs_message_id": result["sqs_message_id"],
                }
            )
        return resultados

    @staticmethod
    def _type_document_id_requiere_technical_key(
        type_document_ids: list,
    ) -> Optional[int]:
        if not type_document_ids:
            return None
        return next(
            (
                tid
                for tid in type_document_ids
                if tid in TYPE_DOCUMENT_IDS_REQUIEREN_TECHNICAL_KEY
            ),
            None,
        )

    @staticmethod
    def _technical_key_desde_respuesta_numbering(response_data: dict) -> str:
        tech = (
            response_data.get("technical_key")
            or response_data.get("technicalKey")
            or ""
        )
        return (tech.strip() if isinstance(tech, str) else "") or ""

    @staticmethod
    def _error_technical_key_obligatoria_resolucion(
        tid_requiere: int, mensaje_detalle: str
    ) -> None:
        raise ResolucionesValidationError(
            detail={
                "message": "The given data was invalid.",
                "errors": {
                    "technical_key": [
                        f"El campo technical key es obligatorio cuando type document id es {tid_requiere}. "
                        f"{mensaje_detalle}"
                    ]
                },
            }
        )

    @staticmethod
    def validar_respuesta_numbering_para_resolucion(
        type_document_ids: list, response_data: dict
    ) -> None:
        """Valida que, si la resolución requiere technical_key (tipos 1, 2, 3), la
        respuesta del callback traiga technical_key.

        El Lambda DEBE llamar al endpoint numbering-range, ESPERAR la respuesta, obtener
        technical_key si existe, y enviarla en el body del callback. Si no existe, el
        Lambda debe devolver error antes de llamar al callback. Lanza
        ResolucionesValidationError si no viene technical_key cuando es obligatoria.
        """
        tid_requiere = ResolucionesService._type_document_id_requiere_technical_key(
            type_document_ids
        )
        if tid_requiere is None:
            return
        if not response_data or not isinstance(response_data, dict):
            ResolucionesService._error_technical_key_obligatoria_resolucion(
                tid_requiere,
                "El Lambda debe llamar al endpoint numbering-range, esperar la "
                "respuesta e incluir technical_key en el callback.",
            )
        tech = ResolucionesService._technical_key_desde_respuesta_numbering(
            response_data
        )
        if not tech:
            ResolucionesService._error_technical_key_obligatoria_resolucion(
                tid_requiere,
                "Registre la resolución en la DIAN o verifique que el Lambda llame a "
                "numbering-range y envíe technical_key en la respuesta.",
            )

    # --- Callback Faclatam: reutilizables desde la vista de callback ---

    @staticmethod
    def _contexto_desde_peticion_resolucion(
        peticion: FaclatamPeticion,
    ) -> Tuple[Dict[str, Any], Dict[str, Any]]:
        """
        Extrae contexto_callback y resolution_payload del payload de una petición de
        resolución.
        """
        payload = peticion.payload or {}
        context = payload.get("contexto_callback") or payload
        resolution_payload = (payload.get("payload_enviado_cola") or {}).get(
            "resolution_payload"
        ) or {}
        return context, resolution_payload

    @staticmethod
    def _valor_contexto(context: Dict[str, Any], key: str, *alternativas: str) -> str:
        """
        Obtiene un valor del contexto por clave principal o alternativas (strip).
        """
        v = context.get(key)
        for alt in alternativas:
            if v is None:
                v = context.get(alt)
            else:
                break
        return (str(v).strip() if v is not None else "") or ""

    @staticmethod
    def encolar_config_resolution_desde_callback_numbering(
        db_name: str, peticion: FaclatamPeticion, response_data: dict
    ) -> None:
        """Callback de numbering-range: extrae technical_key, encola segundo mensaje a
        config/resolution (PUT).

        Documento soporte (11) puede seguir sin clave técnica.
        """
        context, resolution_payload = (
            ResolucionesService._contexto_desde_peticion_resolucion(peticion)
        )
        numero = ResolucionesService._valor_contexto(
            context, "resolution", "numero_resolucion"
        )
        prefix = ResolucionesService._valor_contexto(
            context, "prefix", "prefijo_facturacion"
        )
        type_document_id = context.get(PAYLOAD_FACLATAM_TYPE_DOCUMENT_ID)
        technical_key = FaclatamService.get_technical_key_para_resolucion(
            response_data, numero, prefix
        )
        technical_key_str = str(technical_key).strip() if technical_key else ""
        if not technical_key_str:
            es_doc_soporte = type_document_id == DocumentoInfo.ID_TIPO_DOC_SOPORTE
            item_dian = FaclatamService.encontrar_item_resolucion_numbering_range(
                response_data, numero, prefix
            )
            if es_doc_soporte and item_dian:
                body = {**resolution_payload}
                context_con_key = {**context, "technical_key": ""}
            else:
                raise ResolucionesValidationError(
                    detail={
                        "message": (
                            f"No se encontro la resolucion {numero} en la DIAN."
                        ),
                        "errors": {"technical_key": [MSG_TECHNICAL_KEY_OBLIGATORIO]},
                    }
                )
        else:
            body = {**resolution_payload, "technical_key": technical_key_str}
            context_con_key = {**context, "technical_key": technical_key_str}
        new_peticion = FaclatamPeticion.objects.using(db_name).create(
            company_id=peticion.company_id,
            documento=None,
            estado=FaclatamPeticionEstado.PENDIENTE,
            payload={"contexto_callback": context_con_key},
            endpoint=ENDPOINT_REGISTRAR_RESOLUCION,
        )
        result = FaclatamService().enviar_a_cola(
            payload=body,
            endpoint=ENDPOINT_REGISTRAR_RESOLUCION,
            method=METHOD_PUT,
            company_id=peticion.company_id,
            peticion_id=str(new_peticion.id),
        )
        new_peticion.sqs_message_id = result.get("sqs_message_id") or ""
        new_peticion.save(using=db_name, update_fields=["sqs_message_id", "updated_at"])
        logger.info(
            "[CALLBACK] Segundo envío a cola config/resolution - peticion_id=%s, sqs_message_id=%s",
            new_peticion.id,
            new_peticion.sqs_message_id,
        )

    @staticmethod
    def crear_resolucion_desde_callback_faclatam(
        db_name: str, peticion: FaclatamPeticion, response_data: dict
    ) -> None:
        """
        Callback de config/resolution: normaliza technical_key en response_data, valida
        y crea la Resolucion en la BD de la empresa.
        """
        context, _ = ResolucionesService._contexto_desde_peticion_resolucion(peticion)
        if context.get(OMITIR_CREACION_RESOLUCION_ERP):
            logger.info(
                "[CALLBACK] Resolucion registrada solo en FacLatam - type_document_id=%s, DB=%s",
                context.get(PAYLOAD_FACLATAM_TYPE_DOCUMENT_ID),
                db_name,
            )
            return
        type_document_id = context.get(PAYLOAD_FACLATAM_TYPE_DOCUMENT_ID)
        type_document_ids = [type_document_id] if type_document_id is not None else []
        numero = ResolucionesService._valor_contexto(
            context, "resolution", "numero_resolucion"
        )
        prefix = ResolucionesService._valor_contexto(
            context, "prefix", "prefijo_facturacion"
        )
        if isinstance(response_data, dict):
            tk = FaclatamService.get_technical_key_para_resolucion(
                response_data, numero, prefix
            )
            response_data = {**response_data, "technical_key": tk or ""}
        ResolucionesService.validar_respuesta_numbering_para_resolucion(
            type_document_ids, response_data
        )
        fecha_expedicion = context.get("resolution_date") or context.get(
            "fecha_expedicion"
        )
        if isinstance(fecha_expedicion, str):
            try:
                fecha_expedicion = safe_parse_date(fecha_expedicion)
            except (ValueError, TypeError):
                logger.warning(
                    "[CALLBACK] No se pudo parsear fecha para resolución: %s", numero
                )
                return
        if not fecha_expedicion:
            logger.warning(
                "[CALLBACK] Falta resolution_date/fecha_expedicion en payload para crear Resolucion"
            )
            return
        factura_inicial = context.get("from")
        if factura_inicial is None:
            factura_inicial = context.get("factura_inicial", 0)
        factura_final = context.get("to")
        if factura_final is None:
            factura_final = context.get("factura_final", 0)
        prefijo_facturacion = (
            ResolucionesService._valor_contexto(
                context, "prefix", "prefijo_facturacion"
            )
            or ""
        )
        clave_tecnica = (
            (
                response_data.get("technical_key")
                if isinstance(response_data, dict)
                else ""
            )
            or context.get("technical_key")
            or ""
        )
        try:
            Resolucion.objects.using(db_name).create(
                tipo_documento_id=context.get("tipo_documento_id"),
                bodega_id=context.get("bodega_id"),
                numero_resolucion=numero,
                fecha_expedicion=fecha_expedicion,
                vigencia=context.get("vigencia", 0),
                factura_inicial=factura_inicial,
                factura_final=factura_final,
                prefijo_facturacion=prefijo_facturacion,
                tipo=context.get("tipo", 0),
                clave_tecnica=clave_tecnica,
            )
            logger.info(
                "[CALLBACK] Resolucion creada en ERP - numero_resolucion=%s, DB=%s",
                numero,
                db_name,
            )
        except IntegrityError as e:
            logger.info(
                "[CALLBACK] Resolucion ya existe (idempotente) - numero_resolucion=%s, DB=%s: %s",
                numero,
                db_name,
                e,
            )

    @staticmethod
    def _encolar_registro_resolucion_faclatam(
        user: "AbstractUser",
        contexto_callback: Dict[str, Any],
        payload_para_cola: Dict[str, Any],
        endpoint: str,
        method: str,
        *,
        origen_consulta_crear: bool = False,
    ) -> Dict[str, Any]:
        """Encola la petición: a la cola va endpoint + payload_para_cola.

        Si el tipo requiere technical_key (1,2,3,11), endpoint=numbering-range y el Lambda
        solo llama a esa API y espera la respuesta. Si no, endpoint=config/resolution.
        origen_consulta_crear: si True, se marca en contexto_callback para identificar
        peticiones desde el endpoint "consultar y crear resoluciones DIAN".
        """
        if origen_consulta_crear:
            contexto_callback = {
                **contexto_callback,
                ORIGEN_CONSULTA_CREAR_RESOLUCIONES: True,
            }
        payload_guardado = {
            "contexto_callback": contexto_callback,
            "payload_enviado_cola": payload_para_cola,
        }
        service = FaclatamService()
        return service.crear_peticion_y_enviar_a_cola(
            payload=payload_guardado,
            endpoint=endpoint,
            company_id=user.empresa.id,
            documento_id=None,
            method=method,
            payload_para_cola=payload_para_cola,
        )

    @staticmethod
    def create_resolucion(user: "AbstractUser", serializer) -> Dict[str, Any]:
        """Crea una resolución:

        - Tipo documento electrónico: encola en Faclatam (SQS) y se crea en ERP por callback.
        - Tipo documento no electrónico: crea directamente en ERP.
        """
        try:
            ResolucionesService.validate_permissions(user, "create")

            data = serializer.initial_data
            ResolucionesService.validate_required_fields(data)
            ResolucionesService.validate_unique_fields(data)
            ResolucionesService.validate_foreign_keys(data)
            ResolucionesService.validate_business_rules(data)
            ResolucionesService.validate_unique_resolution_por_bodega_tipo_fecha(data)

            serializer.is_valid(raise_exception=True)
            validated = serializer.validated_data

            tipo_documento = validated.get("tipo_documento")
            if not tipo_documento:
                raise ResolucionesValidationError(
                    mensaje="El tipo de documento es requerido para crear la resolución",
                    solucion="Seleccione un tipo de documento válido",
                )
            es_documento_electronico = bool(
                getattr(tipo_documento, "es_documento_electronico", False)
            )

            # Para tipos no electrónicos, no se integra con Faclatam.
            if not es_documento_electronico:
                resolucion = serializer.save()
                response_serializer = ResolucionesSerializer(resolucion)
                return {
                    "message": "Resolución creada exitosamente",
                    "data": response_serializer.data,
                }

            if not getattr(user, "empresa", None) or not user.empresa:
                raise FaclatamEmpresaRequiredError()

            clase_documento = getattr(tipo_documento, "clase_documento", None)
            if (
                clase_documento is None
                or not ResolucionRegistroFaclatam.soporta_registro(clase_documento)
            ):
                raise ResolucionesValidationError(
                    mensaje="El tipo de documento no está soportado para registro de resolución en Faclatam",
                    solucion=ResolucionesService._solucion_tipos_documento_electronico_resolucion(),
                )

            type_document_id = ResolucionRegistroFaclatam.get_type_document_id(
                clase_documento
            )
            if type_document_id is None:
                raise ResolucionesValidationError(
                    mensaje="El tipo de documento no tiene type_document_id asociado para Faclatam",
                    solucion="Use un tipo de documento electrónico válido para facturación ante DIAN.",
                )

            contexto_callback = (
                ResolucionesService._construir_contexto_callback_resolucion(
                    validated, type_document_id
                )
            )
            if type_document_id in TYPE_DOCUMENT_IDS_REQUIEREN_TECHNICAL_KEY:
                company_id = user.empresa.id
                using_db = get_company_db_name(company_id) or "default"
                id_software = (
                    ConfiguracionGeneral.get_text(
                        CONFIG_FACLATAM_SOFTWARE_ID_EMPRESA_PREFIX,
                        default="",
                        using_db=using_db,
                    ).strip()
                    or getattr(settings, "FACLATAM_ID_SOFTWARE", "")
                    or ""
                )
                resolution_payload = (
                    ResolucionesService._construir_json_faclatam_para_cola(
                        validated, type_document_id
                    )
                )
                payload_para_cola = {
                    "IDSoftware": id_software,
                    "resolution_payload": resolution_payload,
                }
                endpoint = ENDPOINT_NUMBERING_RANGE
                method = "POST"
            else:
                payload_para_cola = (
                    ResolucionesService._construir_json_faclatam_para_cola(
                        validated, type_document_id
                    )
                )
                endpoint = ENDPOINT_REGISTRAR_RESOLUCION
                method = METHOD_PUT
            result = ResolucionesService._encolar_registro_resolucion_faclatam(
                user, contexto_callback, payload_para_cola, endpoint, method
            )
            resoluciones_notas = []
            resoluciones_notas_error = None
            if clase_documento == TipoDocumentoConstants.CLASE_FACTURA_VENTA:
                try:
                    resoluciones_notas = (
                        ResolucionesService._encolar_resoluciones_nc_nd_factura_venta(
                            user, validated
                        )
                    )
                except FaclatamError as exc:
                    resoluciones_notas_error = str(exc)
                    logger.warning(
                        "Resolucion FV encolada, pero fallo el registro NC/ND en FacLatam: %s",
                        exc,
                    )

            out = {
                "message": "Resolución en proceso de registro en Faclatam. Se creará en el ERP al completar.",
                "peticion_id": result["id"],
                "data": {
                    "id": result["id"],
                    "estado": result["estado"],
                    "sqs_message_id": result["sqs_message_id"],
                    "created_at": result["created_at"],
                },
            }
            if resoluciones_notas:
                out["data"]["resoluciones_notas"] = resoluciones_notas
            if resoluciones_notas_error:
                out["data"]["resoluciones_notas_error"] = resoluciones_notas_error

            # Opcional: esperar N segundos y consultar la petición en FaclatamPeticion (ahí queda la respuesta).
            wait_seconds = (
                int(serializer.context.get("wait_seconds") or 0)
                if getattr(serializer, "context", None)
                else 0
            )
            if wait_seconds > 0 and wait_seconds <= 60:
                time.sleep(wait_seconds)

                try:
                    db_name = CompanyDbResolver.resolve_company_db(user.empresa.id)
                    peticion = FaclatamPeticion.objects.using(db_name).get(
                        id=result["id"]
                    )
                    out["peticion_consultada"] = {
                        "id": peticion.id,
                        "estado": peticion.estado,
                        "respuesta": peticion.respuesta,
                        "error_mensaje": getattr(peticion, "error_mensaje", None) or "",
                        "procesado_at": (
                            peticion.procesado_at.isoformat()
                            if getattr(peticion, "procesado_at", None)
                            else None
                        ),
                    }
                except Exception:
                    out["peticion_consultada"] = {
                        "error": "No se pudo cargar la petición tras la espera."
                    }

            return out

        except (
            ResolucionesPermissionError,
            ResolucionesRequiredFieldError,
            ResolucionesAlreadyExistsError,
            ResolucionesValidationError,
            FaclatamEmpresaRequiredError,
            FaclatamError,
        ):
            raise
        except Exception as e:
            raise ResolucionesCreateError(str(e))

    @staticmethod
    def _vigencia_meses_desde_fechas(
        fecha_desde: Any, fecha_hasta: Any
    ) -> Optional[int]:
        """
        Calcula vigencia en meses entre dos fechas (str YYYY-MM-DD o date).
        """
        if not fecha_desde or not fecha_hasta:
            return None
        try:
            from datetime import datetime as dt

            s_from = (
                fecha_desde.strftime("%Y-%m-%d")
                if hasattr(fecha_desde, "strftime")
                else str(fecha_desde).strip()[:10]
            )
            s_to = (
                fecha_hasta.strftime("%Y-%m-%d")
                if hasattr(fecha_hasta, "strftime")
                else str(fecha_hasta).strip()[:10]
            )
            d_from = dt.strptime(s_from, "%Y-%m-%d").date()
            d_to = dt.strptime(s_to, "%Y-%m-%d").date()
            return (d_to.year - d_from.year) * 12 + (d_to.month - d_from.month)
        except (ValueError, TypeError, AttributeError):
            return None

    @staticmethod
    def _dian_item_a_formato_creacion_resolucion(
        item: Dict[str, Any],
    ) -> Dict[str, Any]:
        """Convierte un ítem normalizado de numbering-range (DIAN) al formato que espera
        la vista de creación de resoluciones (ResolucionesSerializer).

        Usa vigencia del ítem si viene; si no, la calcula desde fecha_desde y
        fecha_hasta (meses).
        """
        numero = (item.get("numero_resolucion") or "").strip()
        prefijo = (item.get("prefijo") or "").strip()
        clave = (item.get("technical_key") or "").strip()
        fecha_desde = item.get("fecha_desde")
        fecha_hasta = item.get("fecha_hasta")
        if hasattr(fecha_desde, "strftime"):
            fecha_expedicion = fecha_desde.strftime("%Y-%m-%d")
        elif isinstance(fecha_desde, str):
            fecha_expedicion = fecha_desde[:10] if fecha_desde else None
        else:
            fecha_expedicion = None
        if hasattr(fecha_hasta, "strftime"):
            fecha_hasta_str = fecha_hasta.strftime("%Y-%m-%d")
        elif isinstance(fecha_hasta, str):
            fecha_hasta_str = fecha_hasta[:10] if fecha_hasta else None
        else:
            fecha_hasta_str = None

        vigencia = item.get("vigencia")
        if vigencia is None or (isinstance(vigencia, int) and vigencia == 0):
            vigencia = ResolucionesService._vigencia_meses_desde_fechas(
                fecha_desde, fecha_hasta
            )
        vigencia = int(vigencia) if vigencia is not None else 0

        try:
            fi = item.get("factura_inicial")
            factura_inicial = int(fi) if fi is not None else 0
        except (TypeError, ValueError):
            factura_inicial = 0
        try:
            ff = item.get("factura_final")
            factura_final = int(ff) if ff is not None else 0
        except (TypeError, ValueError):
            factura_final = 0
        return {
            "numero_resolucion": numero,
            "prefijo_facturacion": (prefijo or "")[:5],
            "factura_inicial": factura_inicial,
            "factura_final": factura_final,
            "clave_tecnica": (clave or "")[:250],
            "fecha_expedicion": fecha_expedicion,
            "fecha_hasta": fecha_hasta_str,
            "tipo": 0,
            "vigencia": vigencia,
            "tipo_documento": None,
            "bodega": None,
        }

    @staticmethod
    def consultar_resoluciones_dian_no_creadas_en_erp(
        user: "AbstractUser",
    ) -> Dict[str, Any]:
        """GET: Resoluciones que devuelve la DIAN (numbering-range) y que aún NO existen
        en el ERP.

        Cada ítem viene en el formato esperado por la vista de creación de resoluciones
        (tipo_documento y bodega van null; el front debe completarlos).
        """
        if not getattr(user, "empresa", None) or not user.empresa:
            raise FaclatamEmpresaRequiredError()
        company_id = user.empresa.id
        db_name = CompanyDbResolver.resolve_company_db(company_id)
        if not db_name:
            raise ResolucionesValidationError(
                mensaje="No se pudo resolver la base de datos de la empresa.",
                solucion="Verifique que la empresa esté configurada.",
            )

        lista_dian = FaclatamService.consultar_resoluciones_desde_numbering_range(
            company_id=company_id,
        )
        numeros_en_erp = set(
            Resolucion.objects.using(db_name).values_list(
                "numero_resolucion", flat=True
            )
        )
        solo_no_creadas = [
            ResolucionesService._dian_item_a_formato_creacion_resolucion(item)
            for item in lista_dian
            if (item.get("numero_resolucion") or "").strip() not in numeros_en_erp
        ]
        return {"resoluciones": solo_no_creadas}

    @staticmethod
    def encolar_registro_faclatam_desde_validated(
        user: "AbstractUser",
        validated: Dict[str, Any],
        *,
        origen_consulta_crear: bool = False,
        origen_habilitacion_dian: bool = False,
    ) -> Dict[str, Any]:
        """
        Encola numbering-range o config/resolution (mismo flujo que create_resolucion).
        """
        if not getattr(user, "empresa", None) or not user.empresa:
            raise FaclatamEmpresaRequiredError()

        tipo_documento = validated.get("tipo_documento")
        bodega = validated.get("bodega")
        if not tipo_documento or not bodega:
            raise ResolucionesValidationError(
                mensaje="tipo_documento y bodega son requeridos para Faclatam.",
                solucion="Indique tipo de documento y bodega.",
            )

        clase_documento = getattr(tipo_documento, "clase_documento", None)
        if clase_documento is None or not ResolucionRegistroFaclatam.soporta_registro(
            clase_documento
        ):
            raise ResolucionesValidationError(
                mensaje="El tipo de documento no está soportado para registro en Faclatam.",
                solucion=ResolucionesService._solucion_tipos_documento_electronico_resolucion(),
            )
        type_document_id = ResolucionRegistroFaclatam.get_type_document_id(
            clase_documento
        )
        if type_document_id is None:
            raise ResolucionesValidationError(
                mensaje="El tipo de documento no tiene type_document_id para Faclatam.",
                solucion="Use tipo de documento de factura venta, documento soporte o equivalente POS.",
            )
        if not validated.get("numero_resolucion"):
            raise ResolucionesValidationError(
                mensaje="numero_resolucion es requerido.",
                solucion="Indique numero_resolucion.",
            )

        contexto_callback = ResolucionesService._construir_contexto_callback_resolucion(
            validated, type_document_id
        )
        if type_document_id in TYPE_DOCUMENT_IDS_REQUIEREN_TECHNICAL_KEY:
            resolution_payload = ResolucionesService._construir_json_faclatam_para_cola(
                validated, type_document_id
            )
            company_id = user.empresa.id
            using_db = get_company_db_name(company_id) or "default"
            id_software = (
                ConfiguracionGeneral.get_text(
                    CONFIG_FACLATAM_SOFTWARE_ID_EMPRESA_PREFIX,
                    default="",
                    using_db=using_db,
                ).strip()
                or getattr(settings, "FACLATAM_ID_SOFTWARE", "")
                or ""
            )
            payload_para_cola = {
                "IDSoftware": id_software,
                "resolution_payload": resolution_payload,
            }
            endpoint = ENDPOINT_NUMBERING_RANGE
            method = "POST"
        else:
            payload_para_cola = ResolucionesService._construir_json_faclatam_para_cola(
                validated, type_document_id
            )
            endpoint = ENDPOINT_REGISTRAR_RESOLUCION
            method = METHOD_PUT

        result = ResolucionesService._encolar_registro_resolucion_faclatam(
            user,
            contexto_callback,
            payload_para_cola,
            endpoint,
            method,
            origen_consulta_crear=origen_consulta_crear,
        )
        if clase_documento == TipoDocumentoConstants.CLASE_FACTURA_VENTA:
            try:
                ResolucionesService._encolar_resoluciones_nc_nd_factura_venta(
                    user, validated
                )
            except FaclatamError as exc:
                logger.warning(
                    "Resolucion FV encolada, pero fallo el registro NC/ND en FacLatam: %s",
                    exc,
                )
        if origen_habilitacion_dian:
            logger.info(
                "Habilitación DIAN: resolución %s encolada en Faclatam peticion_id=%s",
                validated.get("numero_resolucion"),
                result.get("id"),
            )
        return result

    @staticmethod
    def _solicitar_nueva_resolucion_desde_consulta(
        user: "AbstractUser", db_name: str, data: Dict[str, Any]
    ) -> None:
        """
        Encola numbering-range (o config/resolution) con origen_consulta_crear.
        """
        tipo_documento_id = data.get("tipo_documento_id")
        bodega_id = data.get("bodega_id")
        if not tipo_documento_id or not bodega_id:
            raise ResolucionesValidationError(
                mensaje="tipo_documento_id y bodega_id son requeridos para solicitar nueva resolución.",
                solucion="Indique tipo_documento_id y bodega_id.",
            )
        try:
            tipo_documento = TipoDocumento.objects.using(db_name).get(
                pk=tipo_documento_id
            )
        except TipoDocumento.DoesNotExist:
            raise ResolucionesValidationError(
                mensaje="El tipo de documento no existe.",
                solucion="Indique un tipo_documento_id válido.",
            )
        try:
            bodega = Bodega.objects.using(db_name).get(pk=bodega_id)
        except Bodega.DoesNotExist:
            raise ResolucionesValidationError(
                mensaje="La bodega no existe.",
                solucion="Indique un bodega_id válido.",
            )
        fecha_expedicion = safe_parse_date(data.get("fecha_expedicion"))
        if not fecha_expedicion:
            raise ResolucionesValidationError(
                mensaje="fecha_expedicion es requerida (formato YYYY-MM-DD).",
                solucion="Indique fecha_expedicion.",
            )
        validated = {
            "tipo_documento": tipo_documento,
            "bodega": bodega,
            "numero_resolucion": str(data.get("numero_resolucion", "")).strip(),
            "fecha_expedicion": fecha_expedicion,
            "vigencia": int(data.get("vigencia", 0) or 0),
            "tipo": int(data.get("tipo", 0) or 0),
            "factura_inicial": int(data.get("factura_inicial", 0) or 0),
            "factura_final": int(data.get("factura_final", 0) or 0),
            "prefijo_facturacion": str(data.get("prefijo_facturacion", "")).strip()
            or getattr(bodega, "prefijo", "")
            or "",
        }
        ResolucionesService.encolar_registro_faclatam_desde_validated(
            user,
            validated,
            origen_consulta_crear=True,
        )

    @staticmethod
    def update_resolucion(
        user: "AbstractUser", resolucion_id: int, serializer
    ) -> Dict[str, Any]:
        """
        Actualizar resolución existente.
        """
        try:
            ResolucionesService.validate_permissions(user, "update")

            try:
                resolucion = Resolucion.objects.get(id=resolucion_id)
            except Resolucion.DoesNotExist:
                raise ResolucionesNotFoundError(resolucion_id)

            data = serializer.initial_data

            ResolucionesService.validate_required_fields(data)

            ResolucionesService.validate_unique_fields(data, exclude=resolucion_id)

            ResolucionesService.validate_foreign_keys(data)

            ResolucionesService.validate_business_rules(data)

            ResolucionesService.validate_unique_resolution_por_bodega_tipo_fecha(
                data, exclude=resolucion_id
            )

            serializer.is_valid(raise_exception=True)
            resolucion = serializer.save()

            response_serializer = ResolucionesSerializer(resolucion)

            return {
                "message": "Resolución modificada exitosamente",
                "data": response_serializer.data,
            }

        except (
            ResolucionesPermissionError,
            ResolucionesRequiredFieldError,
            ResolucionesNotFoundError,
            ResolucionesAlreadyExistsError,
            ResolucionesValidationError,
        ):
            raise
        except Exception as e:
            raise ResolucionesUpdateError(str(e))

    @staticmethod
    def delete_resolucion(user: "AbstractUser", resolucion_id: int) -> Dict[str, Any]:
        """
        Eliminar resolución.
        """
        try:
            ResolucionesService.validate_permissions(user, "delete")

            try:
                resolucion = Resolucion.objects.get(id=resolucion_id)
            except Resolucion.DoesNotExist:
                raise ResolucionesNotFoundError(resolucion_id)

            # Verificar si está en uso (documento resoluciones)
            if (
                hasattr(resolucion, "documentos_resoluciones")
                and resolucion.documentos_resoluciones.exists()
            ):
                raise ResolucionesInUseError()

            resolucion_data = {
                "id": resolucion.id,
            }

            resolucion.delete()

            return {
                "message": "Resolución eliminada exitosamente",
                "data": resolucion_data,
            }

        except (
            ResolucionesPermissionError,
            ResolucionesNotFoundError,
            ResolucionesInUseError,
        ):
            raise
        except Exception as e:
            raise ResolucionesDeleteError(str(e))

    @staticmethod
    def get_resolucion_by_id(
        user: "AbstractUser", resolucion_id: int
    ) -> Dict[str, Any]:
        """
        Obtener una resolución por ID.
        """
        try:
            ResolucionesService.validate_permissions(user, "read")

            try:
                resolucion = Resolucion.objects.get(id=resolucion_id)
            except Resolucion.DoesNotExist:
                raise ResolucionesNotFoundError(resolucion_id)

            serializer = ResolucionesSerializer(resolucion)

            return {
                "message": "Información de resolución",
                "data": serializer.data,
            }

        except (
            ResolucionesPermissionError,
            ResolucionesNotFoundError,
        ):
            raise
        except Exception as e:
            raise ResolucionesValidationError(str(e))

    @staticmethod
    def delete_all(request):
        """
        Eliminar todas las resoluciones usando el servicio genérico.
        """
        try:
            result = DeleteAllService.delete_all_safe(
                model_class=Resolucion,
                user=request.user,
                permission_name="inventory.delete_resoluciones",
                model_name_plural="resoluciones",
                request=request,
            )

            return result

        except Exception as e:
            raise ResolucionesDeleteError(str(e))
