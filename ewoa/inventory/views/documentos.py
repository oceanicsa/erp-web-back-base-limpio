# pylint: disable=too-many-return-statements,too-many-locals,too-many-ancestors
# pylint: disable=too-many-public-methods,broad-exception-caught
# pylint: disable=logging-fstring-interpolation,arguments-differ,raise-missing-from
# pylint: disable=redefined-outer-name,reimported,protected-access
import base64
import logging
import re

from django.core.files.uploadedfile import SimpleUploadedFile
from django.db.models import Prefetch
from django.http import FileResponse
from django.utils.translation import gettext as _
from django_filters import rest_framework as rf_filters
from rest_framework import status
from rest_framework.decorators import action
from rest_framework.filters import OrderingFilter
from rest_framework.parsers import FormParser, MultiPartParser
from rest_framework.permissions import DjangoModelPermissions
from rest_framework.response import Response

from ewoa.common.errors.errores_periodo import PeriodoClosedError, PeriodoNotFoundError
from ewoa.common.errors.errores_tercero import (
    TerceroContratoInactiveError,
    TerceroContratoInvalidDataError,
    TerceroContratoNotFoundError,
    TerceroInactiveError,
    TerceroNotFoundError,
)
from ewoa.common.errors.errores_vendedor import (
    VendedorInactiveError,
    VendedorNotFoundError,
)
from ewoa.common.views.common import CustomPageNumberPagination
from ewoa.contabilidad.services.contabilizar_documento_manual_service import (
    ContabilizarDocumentoManualError,
    ContabilizarDocumentoManualService,
)
from ewoa.contabilidad.services.revertir_contabilidad_documento_manual_service import (
    RevertirContabilidadDocumentoManualService,
)
from ewoa.core.models.mixins import SearchableMixin
from ewoa.core.permissions.plan_permissions import (
    CertificadoDigitalVigentePermission,
    EmpresaHabilitadaDianPermission,
    FacturacionPlanPermission,
    PlanActivoPermission,
    RequireModuloFacturacionPermission,
)
from ewoa.core.services.company_db_resolver import get_company_db_name
from ewoa.core.utils.exporter_excel_pdf import exportar_desde_request
from ewoa.core.utils.viewsets import CustomModelViewSet
from ewoa.cxc.errors.errores_documento_interfaz_cxc import (
    DocumentoInterfazCxcConMovimientosError,
    DocumentoInterfazCxcError,
)
from ewoa.cxp.errors.errores_cxp import CxpError
from ewoa.importer.models.inventory import (
    ImportarInventoryDocumento,
    ImportarInventoryDocumentoItem,
)
from ewoa.inventory.api.filters import DocumentoFilter
from ewoa.inventory.constants.tipo_documento_constants import TipoDocumentoConstants
from ewoa.inventory.errors.errores_adjunto import (
    AdjuntoInvalidError,
    AdjuntoNotFoundError,
    AdjuntoPermissionError,
    AdjuntoRequiredFieldError,
)
from ewoa.inventory.errors.errores_consecutivo import (
    ConsecutivoCreateError,
    ConsecutivoFueraDeRangoError,
    ConsecutivoNoExisteError,
    ConsecutivoResolucionVencidaError,
)
from ewoa.inventory.errors.errores_documento import (
    DocumentoAlreadyExistsError,
    DocumentoAnuladoError,
    DocumentoCreateError,
    DocumentoDatosNoCuadranError,
    DocumentoDeleteError,
    DocumentoEnviadoDianError,
    DocumentoEnvioCorreoError,
    DocumentoEstadoEdicionCerradaError,
    DocumentoGeneracionPdfError,
    DocumentoImpresionTirillaError,
    DocumentoInterfazCxcBloqueaMutacionError,
    DocumentoInterfazCxpBloqueaMutacionError,
    DocumentoInUseError,
    DocumentoInvalidDataError,
    DocumentoNoPagadoError,
    DocumentoNoResolucionError,
    DocumentoNotEditableError,
    DocumentoNotFoundError,
    DocumentoPagadoError,
    DocumentoPagarPermissionError,
    DocumentoPeriodoCerradoError,
    DocumentoPermissionError,
    DocumentoRequiredFieldError,
    DocumentoTarifaBolsaError,
    DocumentoTipoDocumentoInactivoError,
    DocumentoTipoDocumentoNoPermitidoUsuarioError,
    DocumentoUpdateError,
    DocumentoWhatsappLimiteAgotadoError,
    DocumentoWhatsappMicroservicioError,
    DocumentoWhatsappNoEnviadoDianError,
    DocumentoWhatsappSinTelefonoError,
    DocumentoWhatsappYaEnviadoError,
    VerificacionTotalesErrorInesperadoError,
    VerificacionTotalesPeriodoCerradoError,
    VerificacionTotalesPeriodoNoExisteError,
)
from ewoa.inventory.errors.errores_documento_electronico import (
    DocumentoElectronicoAnuladoError,
    DocumentoElectronicoClaseNoSoportadaError,
    DocumentoElectronicoEstadoInvalidoError,
    DocumentoElectronicoFacturaOrigenAnuladaError,
    DocumentoElectronicoFacturaOrigenNoEnviadaError,
    DocumentoElectronicoFacturaOrigenNoExisteError,
    DocumentoElectronicoFoliosInsuficientesError,
    DocumentoElectronicoNoElectronicoError,
    DocumentoElectronicoNoExisteError,
    DocumentoElectronicoNoPagadoError,
    DocumentoElectronicoResolucionNoEncontradaError,
    DocumentoElectronicoSinFoliosDisponiblesError,
    DocumentoElectronicoSinItemsError,
    DocumentoElectronicoXmlNoDisponibleError,
    MotivoNotaDianRequiredError,
    TipoOperacionDianRequiredError,
)
from ewoa.inventory.errors.errores_documento_generacion import DocumentoGeneracionError
from ewoa.inventory.errors.errores_documento_item import (
    DocumentoItemAiuError,
    DocumentoItemCreateError,
    DocumentoItemDescuentoRequeridoError,
    DocumentoItemDescuentoRestringidoError,
    DocumentoItemInUseError,
    DocumentoItemItemNotFoundError,
    DocumentoItemNotFoundError,
    DocumentoItemPermissionError,
    DocumentoItemRequiredFieldError,
    DocumentoItemSinItemsError,
)
from ewoa.inventory.errors.errores_faclatam import (
    FaclatamDocumentoNotFoundError,
    FaclatamError,
    FaclatamValidationError,
)
from ewoa.inventory.errors.errores_forma_pago import (
    FormaPagoInactiveError,
    FormaPagoNotFoundError,
)
from ewoa.inventory.errors.errores_saldos import (
    SaldoProductoLogPermissionError,
    SaldoProductoPermissionError,
    TmpSaldosVerificacionPermissionError,
    VerificacionSaldosAnioInvalidoError,
    VerificacionSaldosBodegasInvalidasError,
    VerificacionSaldosErrorInesperadoError,
    VerificacionSaldosErrorSQLError,
    VerificacionSaldosIdentificadorInvalidoError,
    VerificacionSaldosMesInvalidoError,
    VerificacionSaldosPeriodoCerradoError,
    VerificacionSaldosPeriodoNoExisteError,
    VerificacionSaldosPeriodoPosteriorCerradoError,
    VerificacionSaldosProductoInvalidoError,
)
from ewoa.inventory.errors.errores_separado_abono import (
    SeparadoAbonoNotFoundError,
    SeparadoAbonoPermissionError,
    SeparadoAbonoReglaNegocioError,
)
from ewoa.inventory.errors.errores_tipo_documento import TipoDocumentoInactiveError
from ewoa.inventory.models.documentos import (
    Documento,
    DocumentoElectronico,
    DocumentoElectronicoEnvioWhatsapp,
    DocumentoItem,
    DocumentosAdjuntos,
    EstadoEnvioChoices,
    SaldoProducto,
    SaldoProductoLog,
    TmpSaldosVerificacion,
)
from ewoa.inventory.models.evento_documento_electronico import (
    DocumentoElectronicoEvento,
    DocumentoElectronicoLogEvento,
)
from ewoa.inventory.models.faclatam import FaclatamCallbackLog
from ewoa.inventory.serializers.documentos import (
    DocumentoElectronicoSerializer,
    DocumentoItemReadSerializer,
    DocumentoItemSerializer,
    DocumentoMovimientoSerializer,
    DocumentoReadSerializer,
    DocumentoSerializer,
    SaldoProductoLogSerializer,
    SaldoProductoSerializer,
    TmpSaldosVerificacionSerializer,
)
from ewoa.inventory.services.consulta_eventos_cufe_service import (
    ConsultaEventosCufeError,
    ConsultaEventosCufeService,
)
from ewoa.inventory.services.documento_adjunto_services import DocumentoAdjuntoService
from ewoa.inventory.services.documento_aiu_services import DocumentoAiuService
from ewoa.inventory.services.documento_desde_xml_service import (
    DocumentoDesdeXmlError,
    DocumentoDesdeXmlService,
    TerceroNoExisteError,
)
from ewoa.inventory.services.documento_electronico_services import (
    DocumentoElectronicoService,
)
from ewoa.inventory.services.documento_exportacion_services import (
    DocumentoExportacionService,
)
from ewoa.inventory.services.documento_impresion_service import (
    DocumentoImpresionService,
)
from ewoa.inventory.services.documento_item_services import DocumentoItemService
from ewoa.inventory.services.documento_movimiento_services import (
    DocumentoMovimientoService,
)
from ewoa.inventory.services.documento_services import DocumentoService
from ewoa.inventory.services.faclatam_service import FaclatamService
from ewoa.inventory.services.folio_resumen_service import (
    obtener_avisos_folios,
    obtener_proximo_inc_folio_disponible,
    obtener_totales_folios,
)
from ewoa.inventory.services.saldos_services import (
    SaldoProductoLogService,
    SaldoProductoService,
    TmpSaldosVerificacionService,
)
from ewoa.inventory.services.separado_abono_service import SeparadoAbonoService
from ewoa.inventory.services.whatsapp_envio_service import WhatsappEnvioService
from ewoa.inventory.utils.faclatam_parsing import (
    extraer_error_desde_response_dian,
    parse_error_mensaje_faclatam,
)
from ewoa.inventory.utils.s3_adjuntos import upload_adjunto_to_s3
from ewoa.inventory.utils.xml_cabecera import (
    extraer_xml_desde_archivo,
    obtener_datos_cabecera_xml,
    parsear_xml_a_dict,
)
from ewoa.utils.permissions import get_dynamic_permissions

logger = logging.getLogger(__name__)


def _dict_tipo_rechazo_informacion_electronica(tipo_rechazo):
    if not tipo_rechazo:
        return None
    return {
        "id": tipo_rechazo.id,
        "codigo": tipo_rechazo.codigo,
        "descripcion": tipo_rechazo.descripcion,
    }


def _serializar_evento_informacion_electronica(evento):
    return {
        "id": evento.id,
        "tipo_evento": evento.tipo_evento,
        "tipo_evento_display": evento.get_tipo_evento_display(),
        "fecha_envio": (evento.fecha_envio.isoformat() if evento.fecha_envio else None),
        "respuesta": evento.respuesta,
        "tipo_rechazo": _dict_tipo_rechazo_informacion_electronica(evento.tipo_rechazo),
    }


def _serializar_log_evento_informacion_electronica(log):
    return {
        "id": log.id,
        "tipo_evento": log.tipo_evento,
        "tipo_evento_display": log.get_tipo_evento_display(),
        "fecha_hora": log.fecha_hora.isoformat() if log.fecha_hora else None,
        "exito": log.exito,
        "mensaje_respuesta": log.mensaje_respuesta,
        "payload_enviado": log.payload_enviado,
        "response_recibido": log.response_recibido,
        "tipo_rechazo": _dict_tipo_rechazo_informacion_electronica(log.tipo_rechazo),
    }


def _error_faclatam_desde_callback_payload(payload: dict):
    raw_error = payload.get("error_mensaje") or ""
    mensaje_legible, error_parseado = parse_error_mensaje_faclatam(raw_error)
    if mensaje_legible:
        return mensaje_legible, error_parseado
    mensaje_dian, lista_dian = extraer_error_desde_response_dian(
        payload.get("response") or {}
    )
    if not mensaje_dian:
        return "", error_parseado
    error_parseado = (
        {
            "message": mensaje_dian,
            "errors": {"ResponseDian": lista_dian},
        }
        if lista_dian
        else {"message": mensaje_dian}
    )
    return mensaje_dian, error_parseado


def _serializar_faclatam_callback_log_informacion_electronica(log):
    payload = log.payload or {}
    mensaje_legible, error_parseado = _error_faclatam_desde_callback_payload(payload)
    peticion_payload = (log.peticion.payload if log.peticion else None) or {}
    return {
        "id": log.id,
        "created_at": log.created_at.isoformat() if log.created_at else None,
        "estado": log.estado,
        "endpoint": log.endpoint,
        "sqs_message_id": log.sqs_message_id,
        "payload": payload,
        "peticion_payload": peticion_payload,
        "error_mensaje_legible": mensaje_legible or None,
        "error_parseado": error_parseado or None,
    }


def _cargar_documento_electronico_informacion(documento_obj):
    documento_electronico = None
    eventos = []
    eventos_logs = []
    try:
        documento_electronico = DocumentoElectronico.objects.select_related(
            "motivo_nota_dian",
            "tipo_de_operacion_dian",
            "motivo_nota_cd_dian",
            "motivo_nota_ds_dian",
        ).get(documento=documento_obj)
        eventos = list(
            DocumentoElectronicoEvento.objects.filter(
                documento_electronico=documento_electronico
            )
            .select_related("tipo_rechazo")
            .order_by("-fecha_envio")
        )
        eventos_logs = list(
            DocumentoElectronicoLogEvento.objects.filter(documento=documento_obj)
            .select_related("tipo_rechazo")
            .order_by("-fecha_hora")
        )
    except DocumentoElectronico.DoesNotExist:
        pass
    return documento_electronico, eventos, eventos_logs


def _documento_data_informacion_electronica(documento_obj, documento_respuesta: dict):
    documento_data = documento_respuesta.get("data", {})
    if not documento_obj or not documento_obj.tipo_de_documento:
        return documento_data if isinstance(documento_data, dict) else {}

    tipo_doc = documento_obj.tipo_de_documento
    tipo_doc_data = {
        "id": tipo_doc.id,
        "descripcion": tipo_doc.descripcion,
        "clase_documento": tipo_doc.clase_documento,
        "es_documento_electronico": tipo_doc.es_documento_electronico,
    }
    if isinstance(documento_data, dict):
        documento_data["tipo_de_documento"] = tipo_doc_data
        return documento_data
    return {**documento_respuesta.get("data", {}), "tipo_de_documento": tipo_doc_data}


def _envios_whatsapp_informacion_electronica(documento_electronico):
    if not documento_electronico:
        return []
    envios = []
    for envio in DocumentoElectronicoEnvioWhatsapp.objects.filter(
        documento_electronico=documento_electronico
    ).order_by("-created_at")[:20]:
        envios.append(
            {
                "id": envio.id,
                "telefono_destino": envio.telefono_destino,
                "exito": envio.exito,
                "mensaje": envio.mensaje,
                "created_at": (
                    envio.created_at.isoformat() if envio.created_at else None
                ),
            }
        )
    return envios


def _respuesta_error_consulta_eventos_solo_factura_venta():
    return Response(
        {
            "mensaje": (
                "La consulta de eventos de recepción electrónica "
                "solo aplica a Factura de Venta (emisor)."
            ),
            "solucion": (
                "Use esta opción en facturas de venta a crédito enviadas a DIAN."
            ),
        },
        status=status.HTTP_400_BAD_REQUEST,
    )


def _documento_id_consulta_eventos_cufe(cufe: str):
    try:
        documento_electronico = (
            DocumentoElectronico.objects.filter(cufe=cufe)
            .select_related("documento__tipo_de_documento")
            .first()
        )
        if not documento_electronico:
            return None, None
        tipo_doc = documento_electronico.documento.tipo_de_documento
        if (
            not tipo_doc
            or tipo_doc.clase_documento != TipoDocumentoConstants.CLASE_FACTURA_VENTA
        ):
            return None, _respuesta_error_consulta_eventos_solo_factura_venta()
        return documento_electronico.documento.id, None
    except Exception:
        return None, None


def _estado_general_eventos_cufe(banderas: dict) -> str:
    if banderas.get("tiene_reclamo"):
        return "RECLAMADO"
    if banderas.get("tiene_aceptacion_expresa"):
        return "ACEPTADO_EXPRESO"
    if banderas.get("tiene_aceptacion_tacita"):
        return "ACEPTADO_TACITO"
    if banderas.get("tiene_recibo_bien"):
        return "RECIBIDO"
    if banderas.get("tiene_acuse"):
        return "ACUSE_RECIBIDO"
    return "PENDIENTE"


def _aplicar_tipo_evento_a_banderas_cufe(tipo_evento: int, banderas: dict) -> None:
    from ewoa.inventory.constants.evento_documento_electronico_constants import (
        ACEPTACION_EXPRESA,
        ACEPTACION_TACITA,
        ACUSE_RECIBIDO,
        RECIBO_BIEN,
        RECLAMO,
    )

    if tipo_evento == ACUSE_RECIBIDO:
        banderas["tiene_acuse"] = True
    elif tipo_evento == RECLAMO:
        banderas["tiene_reclamo"] = True
    elif tipo_evento == RECIBO_BIEN:
        banderas["tiene_recibo_bien"] = True
    elif tipo_evento == ACEPTACION_EXPRESA:
        banderas["tiene_aceptacion_expresa"] = True
    elif tipo_evento == ACEPTACION_TACITA:
        banderas["tiene_aceptacion_tacita"] = True


def _eventos_cufe_desde_respuesta_faclatam(events, mapear_codigo_fn):
    banderas = {
        "tiene_acuse": False,
        "tiene_recibo_bien": False,
        "tiene_aceptacion_expresa": False,
        "tiene_aceptacion_tacita": False,
        "tiene_reclamo": False,
    }
    eventos_data = []
    for evento in events:
        dian_code = evento.get("dian_code")
        fecha_str = evento.get("date") or ""
        tipo_evento = mapear_codigo_fn(dian_code)
        eventos_data.append(
            {
                "dian_code": dian_code,
                "date": fecha_str,
                "tipo_evento": tipo_evento,
            }
        )
        _aplicar_tipo_evento_a_banderas_cufe(tipo_evento, banderas)
    estado_general = _estado_general_eventos_cufe(banderas)
    return eventos_data, estado_general, banderas


def _dict_documento_info_consulta_eventos_cufe(doc_elec) -> dict:
    documento = doc_elec.documento
    tipo = documento.tipo_de_documento
    return {
        "id": documento.id,
        "prefijo": documento.prefijo,
        "numero_documento": documento.numero_documento,
        "cufe": doc_elec.cufe,
        "estado_envio": doc_elec.estado_envio,
        "estado_envio_display": doc_elec.get_estado_envio_display(),
        "fecha_hora_envio": (
            doc_elec.fecha_hora_envio.isoformat() if doc_elec.fecha_hora_envio else None
        ),
        "fecha_hora_aceptacion": (
            doc_elec.fecha_hora_aceptacion.isoformat()
            if doc_elec.fecha_hora_aceptacion
            else None
        ),
        "tipo_documento": tipo.descripcion if tipo else None,
        "es_compra": tipo.es_entrada() if tipo else None,
        "es_venta": tipo.es_salida() if tipo else None,
    }


def _documento_info_consulta_eventos_cufe(user, cufe: str):
    try:
        doc_elec = (
            DocumentoElectronico.objects.select_related("documento__tipo_de_documento")
            .filter(cufe=cufe)
            .first()
        )
        if not doc_elec:
            return None
        DocumentoService.get_documento_by_id(user, doc_elec.documento.id)
        return _dict_documento_info_consulta_eventos_cufe(doc_elec)
    except (DocumentoPermissionError, DocumentoNotFoundError):
        return None
    except Exception:
        return None


def _faclatam_peticion_cufe_por_id(peticion_id):
    from ewoa.core.routers import DynamicDatabaseRouter
    from ewoa.inventory.models.faclatam import FaclatamPeticion

    router = DynamicDatabaseRouter()
    db_to_read = router.db_for_read(FaclatamPeticion)
    return FaclatamPeticion.objects.using(db_to_read).get(id=peticion_id)


def _respuesta_eventos_cufe_completada(
    *,
    response_data: dict,
    cufe: str,
    peticion_id,
    request,
    mapear_codigo_fn,
):
    events = response_data.get("events", [])
    eventos_data, estado_general, banderas = _eventos_cufe_desde_respuesta_faclatam(
        events, mapear_codigo_fn
    )
    documento_info = _documento_info_consulta_eventos_cufe(request.user, cufe)
    logger.info(
        "✅ Respuesta recibida de Faclatam (desde cola) - Eventos: %d",
        len(events),
    )
    return Response(
        {
            "message": response_data.get(
                "message", "Eventos consultados correctamente"
            ),
            "data": {
                "eventos": eventos_data,
                "total": len(eventos_data),
                "documento": documento_info,
                "cufe": cufe,
                "estado_general": estado_general,
                "resumen_eventos": banderas,
                "peticion_id": peticion_id,
                "procesado_por_cola": True,
            },
        },
        status=status.HTTP_200_OK,
    )


def _respuesta_poll_eventos_cufe(
    *,
    peticion_id,
    estado_peticion: dict,
    cufe: str,
    request,
    mapear_codigo_fn,
):
    from ewoa.inventory.models.faclatam import FaclatamPeticionEstado

    estado = estado_peticion.get("estado")
    if estado == FaclatamPeticionEstado.COMPLETADO:
        peticion = _faclatam_peticion_cufe_por_id(peticion_id)
        if peticion.respuesta:
            return _respuesta_eventos_cufe_completada(
                response_data=peticion.respuesta,
                cufe=cufe,
                peticion_id=peticion_id,
                request=request,
                mapear_codigo_fn=mapear_codigo_fn,
            )
        return None
    if estado in (
        FaclatamPeticionEstado.ERROR,
        FaclatamPeticionEstado.TIMEOUT,
    ):
        error_msg = estado_peticion.get(
            "mensaje_error", f"Error procesando petición: {estado}"
        )
        return Response(
            {"mensaje": error_msg, "peticion_id": peticion_id},
            status=status.HTTP_400_BAD_REQUEST,
        )
    return None


def _respuesta_202_consulta_eventos_cufe_pendiente(
    *,
    peticion_id,
    result: dict,
    cufe: str,
    documento_id_consulta,
):
    nota = (
        "Consulte el estado de la petición usando GET "
        "/api/inventario/faclatam/{peticion_id}/ para obtener los eventos "
        "cuando estén disponibles"
    )
    return Response(
        {
            "message": (
                "Se ha iniciado la consulta de eventos del documento, "
                "se actualizará en un momento.."
            ),
            "data": {
                "peticion_id": peticion_id,
                "sqs_message_id": result.get("sqs_message_id"),
                "estado": result.get("estado"),
                "created_at": result.get("created_at"),
                "cufe": cufe,
                "documento_id": documento_id_consulta,
                "nota": nota,
            },
        },
        status=status.HTTP_202_ACCEPTED,
    )


def _documento_obj_informacion_electronica(pk):
    try:
        return Documento.objects.select_related(
            "tipo_de_documento",
            "tercero",
            "direccion_despacho",
            "despacho_ciudad",
            "forma_de_pago",
            "vendedor",
            "usuario",
        ).get(id=pk)
    except Documento.DoesNotExist:
        raise DocumentoNotFoundError()


def _payload_informacion_electronica(pk, documento_obj):
    documento = {
        "message": "Documento obtenido exitosamente",
        "data": DocumentoReadSerializer(documento_obj).data,
    }
    documento_electronico, eventos, eventos_logs = (
        _cargar_documento_electronico_informacion(documento_obj)
    )
    from ewoa.inventory.serializers.documentos import (
        DocumentoElectronicoInformacionSerializer,
    )

    info_electronica = None
    if documento_electronico:
        info_electronica = DocumentoElectronicoInformacionSerializer(
            documento_electronico
        ).data

    callback_logs_data = []
    try:
        callback_logs = (
            FaclatamCallbackLog.objects.filter(document_id=pk)
            .select_related("peticion")
            .order_by("-created_at")
        )
        callback_logs_data = [
            _serializar_faclatam_callback_log_informacion_electronica(log)
            for log in callback_logs
        ]
    except Exception as e:
        logger.warning(
            "No se pudieron cargar logs de callback para documento %s: %s",
            pk,
            str(e),
        )

    sugerencias_eventos = None
    if documento_electronico:
        from ewoa.inventory.validators.evento_secuencia_validator import (
            EventoSecuenciaValidator,
        )

        sugerencias_eventos = EventoSecuenciaValidator(
            documento_electronico
        ).obtener_sugerencias_ui()

    return {
        "documento": _documento_data_informacion_electronica(documento_obj, documento),
        "informacion_electronica": info_electronica,
        "eventos": [
            _serializar_evento_informacion_electronica(evento) for evento in eventos
        ],
        "eventos_logs": [
            _serializar_log_evento_informacion_electronica(log) for log in eventos_logs
        ],
        "callback_logs": callback_logs_data,
        "envios_whatsapp": _envios_whatsapp_informacion_electronica(
            documento_electronico
        ),
        "sugerencias_eventos": sugerencias_eventos,
    }


def _response_send_email_error(
    message: str,
    code: str,
    field: str,
    *,
    detail_message: str | None = None,
    http_status=status.HTTP_400_BAD_REQUEST,
):
    return Response(
        {
            "message": message,
            "errors": [
                {
                    "code": code,
                    "message": detail_message or message,
                    "field": field,
                }
            ],
        },
        status=http_status,
    )


def _prefix_y_numero_send_email(documento_electronico, documento):
    consecutivo = (documento_electronico.consecutivo_documento or "").strip()
    match = re.match(r"^(\D*)(\d+)$", consecutivo)
    if match:
        return match.group(1) or "", match.group(2)
    return consecutivo, str(documento.numero_documento)


def _company_id_desde_usuario(user):
    empresa_id = getattr(user, "empresa_id", None)
    if empresa_id:
        return empresa_id
    empresa = getattr(user, "empresa", None)
    return empresa.id if empresa else None


def _archivo_subido_request(request):
    return request.FILES.get("archivo") or (
        request.FILES.get("file")
        or (list(request.FILES.values())[0] if request.FILES else None)
    )


def _validar_payload_importar_documentos_seleccionados(data: dict):
    documentos_validados = data.get("documentos_validados", [])
    filas_seleccionadas = data.get("filas_seleccionadas", [])
    if not documentos_validados or not isinstance(documentos_validados, list):
        return None, Response(
            {
                "mensaje": "Debe proporcionar la lista de documentos validados",
                "solucion": "",
            },
            status=status.HTTP_400_BAD_REQUEST,
        )
    if not filas_seleccionadas or not isinstance(filas_seleccionadas, list):
        return None, Response(
            {
                "mensaje": (
                    "Debe proporcionar una lista de números de fila seleccionadas"
                ),
                "solucion": "",
            },
            status=status.HTTP_400_BAD_REQUEST,
        )
    return (documentos_validados, filas_seleccionadas), None


def _response_archivo_xml_faltante():
    return Response(
        {"mensaje": "Debe enviar un archivo .xml o .zip", "solucion": ""},
        status=status.HTTP_400_BAD_REQUEST,
    )


def _archivo_xml_request_o_error(request):
    archivo = _archivo_subido_request(request)
    if not archivo:
        return None, _response_archivo_xml_faltante()
    return archivo, None


def _bodega_id_opcional_desde_data(data):
    bodega_id = data.get("bodega_id") or data.get("bodega")
    if bodega_id in ("", None):
        return None, None
    try:
        return int(bodega_id), None
    except (TypeError, ValueError):
        return None, Response(
            {
                "mensaje": "bodega_id inválido",
                "solucion": "Envíe un entero o omita el campo.",
            },
            status=status.HTTP_400_BAD_REQUEST,
        )


def _tipo_documento_id_requerido_desde_data(data):
    tipo_documento_id = data.get("tipo_de_documento")
    if not tipo_documento_id:
        return None, Response(
            {"mensaje": "Debe enviar tipo_de_documento", "solucion": ""},
            status=status.HTTP_400_BAD_REQUEST,
        )
    return int(tipo_documento_id), None


def _tipo_documento_id_opcional_desde_data(data):
    tipo_documento_id = data.get("tipo_de_documento")
    if tipo_documento_id in ("", None):
        return None, None
    try:
        return int(tipo_documento_id), None
    except (TypeError, ValueError):
        return None, Response(
            {
                "mensaje": "tipo_de_documento inválido",
                "solucion": "Envíe un entero o omita el campo.",
            },
            status=status.HTTP_400_BAD_REQUEST,
        )


def _validar_extension_xml_o_zip(archivo):
    nombre = archivo.name or "archivo"
    ext = nombre.rsplit(".", 1)[-1].lower() if "." in nombre else ""
    if ext not in ("xml", "zip"):
        return Response(
            {"mensaje": "El archivo debe ser .xml o .zip", "solucion": ""},
            status=status.HTTP_400_BAD_REQUEST,
        )
    return None


def _validar_documento_para_asociar_xml(documento):
    if not documento.es_documento_electronico():
        return Response(
            {
                "mensaje": "El documento no es electrónico",
                "solucion": "Solo se puede asociar XML a documentos electrónicos.",
            },
            status=status.HTTP_400_BAD_REQUEST,
        )
    if documento.anulado:
        return Response(
            {"mensaje": "El documento está anulado", "solucion": ""},
            status=status.HTTP_400_BAD_REQUEST,
        )
    if not documento.en_estado_edicion():
        return Response(
            {
                "mensaje": "El documento no está en edición",
                "solucion": (
                    "Solo se puede asociar XML a documentos en estado de edición."
                ),
            },
            status=status.HTTP_400_BAD_REQUEST,
        )
    return None


def _parsear_xml_upload_o_error(archivo):
    try:
        xml_str, nombre_xml = extraer_xml_desde_archivo(archivo)
        data_dict = parsear_xml_a_dict(xml_str)
    except ValueError as e:
        return None, Response(
            {
                "mensaje": str(e),
                "solucion": (
                    "Suba un XML UBL DIAN válido (.xml) o un ZIP con el XML. "
                    "Evite PDF, HTML o archivos corruptos."
                ),
            },
            status=status.HTTP_400_BAD_REQUEST,
        )
    cabecera = obtener_datos_cabecera_xml(data_dict)
    return (xml_str, nombre_xml, cabecera), None


def _faclatam_endpoint_por_clase_documento(clase_doc):
    if clase_doc == TipoDocumentoConstants.CLASE_FACTURA_VENTA:
        return "invoice"
    return "credit-note"


def _error_item_envio_masivo_desde_excepcion(doc_id, exc):
    detail = getattr(exc, "detail", None)
    if isinstance(detail, dict):
        error_msg = detail.get("message", str(exc))
        error_code = None
        err_list = detail.get("errors")
        if err_list and isinstance(err_list[0], dict):
            error_code = err_list[0].get("code")
    else:
        error_msg = str(exc)
        error_code = None
    return {"documento_id": doc_id, "error": error_msg, "code": error_code}


def _error_folio_masivo_sin_disponibilidad(doc_id):
    return {
        "documento_id": doc_id,
        "error": (
            "No hay folios disponibles para enviar este documento. "
            "Adquiera un paquete de folios."
        ),
        "code": "DOCELEC_017",
    }


def _asignar_inc_folio_masivo_si_falta(documento_electronico, db_name, doc_id):
    if documento_electronico.inc_folio_id:
        return None
    inc_folio = obtener_proximo_inc_folio_disponible(db_name)
    if inc_folio is None:
        return _error_folio_masivo_sin_disponibilidad(doc_id)
    documento_electronico.inc_folio = inc_folio
    documento_electronico.save(update_fields=["inc_folio", "updated_at"])
    return None


def _asignar_proximo_inc_folio_o_error(documento_electronico, db_name):
    if documento_electronico.inc_folio_id:
        return
    inc_folio = obtener_proximo_inc_folio_disponible(db_name)
    if inc_folio is None:
        raise DocumentoElectronicoSinFoliosDisponiblesError()
    documento_electronico.inc_folio = inc_folio
    documento_electronico.save(update_fields=["inc_folio", "updated_at"])


def _enriquecer_errores_envio_masivo_con_prefijo(viewset, errores):
    if not errores:
        return
    doc_ids_error = [
        e["documento_id"] for e in errores if isinstance(e.get("documento_id"), int)
    ]
    if not doc_ids_error:
        return
    qs = (
        viewset.get_queryset()
        .filter(id__in=doc_ids_error)
        .values("id", "prefijo", "numero_documento")
    )
    doc_info = {
        row["id"]: {
            "prefijo": row.get("prefijo") or "",
            "numero": str(row.get("numero_documento") or ""),
        }
        for row in qs
    }
    for e in errores:
        info = doc_info.get(e["documento_id"], {})
        e["prefijo"] = info.get("prefijo", "")
        e["numero"] = info.get("numero", "")


def _enviar_un_documento_masivo_electronico(request, doc_id, db_name):
    documento_obj, documento_electronico = (
        DocumentoElectronicoService.validar_documento_para_envio(request.user, doc_id)
    )
    folio_error = _asignar_inc_folio_masivo_si_falta(
        documento_electronico, db_name, doc_id
    )
    if folio_error:
        return None, folio_error
    servicio = DocumentoElectronicoService(documento_obj, documento_electronico)
    datos_factura = servicio.cargar_datos_para_envio()
    clase_doc = documento_obj.tipo_de_documento.clase_documento
    endpoint = _faclatam_endpoint_por_clase_documento(clase_doc)
    FaclatamService().enviar_peticion(
        documento_id=doc_id,
        payload=datos_factura,
        endpoint=endpoint,
        user=request.user,
    )
    return (
        {
            "documento_id": doc_id,
            "prefijo": documento_obj.prefijo or "",
            "numero": str(documento_obj.numero_documento or ""),
        },
        None,
    )


class DocumentoViewSet(SearchableMixin, CustomModelViewSet):
    serializer_class = DocumentoSerializer
    read_serializer_class = DocumentoReadSerializer
    queryset = (
        Documento.objects.select_related(
            "tipo_de_documento",
            "factura_origen__tipo_de_documento",
            "tercero",
            "direccion_despacho",
            "despacho_ciudad",
            "forma_de_pago",
            "vendedor",
            "usuario",
            "mesa",
            "operador_crediticio",
        )
        .prefetch_related(
            "documentos_pagos__forma_pago",
            Prefetch(
                "documentos_electronicos",
                queryset=DocumentoElectronico.objects.only(
                    "id",
                    "documento_id",
                    "estado_envio",
                    "motivo_nota_dian_id",
                    "tipo_de_operacion_dian_id",
                    "created_at",
                ).order_by("-created_at"),
            ),
        )
        .all()
    )
    permission_classes = [DjangoModelPermissions]
    filter_backends = (rf_filters.DjangoFilterBackend, OrderingFilter)
    filterset_class = DocumentoFilter
    pagination_class = CustomPageNumberPagination
    search_fields = ["prefijo", "numero_documento"]
    import_model = ImportarInventoryDocumento
    search_date_fields = ["created_at"]
    service_class = DocumentoService

    def get_permissions(self):
        """
        Exige plan activo y módulo Facturación para todo el viewset.
        """
        return [
            PlanActivoPermission(),
            RequireModuloFacturacionPermission(),
            *super().get_permissions(),
        ]

    def get_serializer_class(self):
        if self.action in ["list", "retrieve"]:
            return self.read_serializer_class
        return self.serializer_class

    def get_queryset(self):
        """Sobrescribe get_queryset para que el FilterSet tenga prioridad sobre el
        SearchableMixin cuando se use el parámetro 'search'.

        Si hay un FilterSet configurado que maneja 'search', no lo procesa el
        SearchableMixin.
        """
        # Si hay un FilterSet configurado y tiene un campo 'search',
        # temporalmente deshabilitar search_fields para que el FilterSet
        # maneje el parámetro 'search'
        if (
            hasattr(self, "filterset_class")
            and self.filterset_class
            and hasattr(self.filterset_class, "Meta")
            and "search" in self.filterset_class.Meta.fields
            and self.request.query_params.get("search")
        ):
            # Guardar search_fields original
            original_search_fields = self.search_fields
            # Vaciar search_fields: SearchableMixin no debe procesar 'search'.
            self.search_fields = []
            try:
                queryset = super().get_queryset()
            finally:
                # Restaurar search_fields original
                self.search_fields = original_search_fields
        else:
            # Comportamiento normal del SearchableMixin
            queryset = super().get_queryset()
        return DocumentoService.filtrar_queryset_por_bodega_usuario(
            self.request.user, queryset
        )

    def create(self, request):
        """
        Crear documento.
        """
        try:
            serializer = DocumentoSerializer(data=request.data)
            result = DocumentoService.crear_documento(request.user, serializer)
            return Response(result, status=status.HTTP_201_CREATED)

        except (
            DocumentoPermissionError,
            DocumentoRequiredFieldError,
            DocumentoAlreadyExistsError,
            DocumentoCreateError,
            DocumentoNoResolucionError,
            ConsecutivoNoExisteError,
            ConsecutivoFueraDeRangoError,
            ConsecutivoResolucionVencidaError,
            ConsecutivoCreateError,
            PeriodoClosedError,
            TipoDocumentoInactiveError,
            TipoOperacionDianRequiredError,
            MotivoNotaDianRequiredError,
            DocumentoTipoDocumentoNoPermitidoUsuarioError,
        ) as e:
            return Response(e.detail, status=e.status_code)

    def update(self, request, pk=None, partial=False):
        """
        Modificar documento.
        """
        try:
            instance = self.get_object()
            serializer = DocumentoSerializer(
                instance, data=request.data, partial=partial
            )
            result = DocumentoService.update_documento(request.user, pk, serializer)
            return Response(result, status=status.HTTP_200_OK)

        except (
            DocumentoPermissionError,
            DocumentoRequiredFieldError,
            DocumentoAlreadyExistsError,
            DocumentoUpdateError,
            DocumentoNotFoundError,
            DocumentoNoResolucionError,
            DocumentoInterfazCxcBloqueaMutacionError,
        ) as e:
            return Response(e.detail, status=e.status_code)

    def destroy(self, request, pk=None):
        """
        Eliminar documento.
        """
        try:
            result = DocumentoService.delete_documento(request.user, pk)
            return Response(result, status=status.HTTP_200_OK)

        except (
            DocumentoPermissionError,
            DocumentoNotFoundError,
            DocumentoInUseError,
            DocumentoDeleteError,
            DocumentoInterfazCxcBloqueaMutacionError,
            DocumentoGeneracionError,
        ) as e:
            return Response(e.detail, status=e.status_code)

    def list(self, request, *args, **kwargs):
        """
        Listar documentos con validación de permisos.
        """
        try:
            # Validar permisos antes de listar
            DocumentoService.validate_permissions(request.user, "read")
            # Si tiene permisos, usar el método por defecto
            return super().list(request, *args, **kwargs)
        except DocumentoPermissionError as e:
            return Response(e.detail, status=e.status_code)

    @action(
        detail=False,
        methods=["get"],
        permission_classes=[
            get_dynamic_permissions(["inventory.add_documento"], methods=["GET"])
        ],
        url_path="siguiente-numero",
    )
    def siguiente_numero(self, request):
        """
        Siguiente número sugerido para alta de documento (tabla de consecutivos).
        """
        try:
            tipo_documento_id = request.query_params.get("tipo_de_documento")
            prefijo = request.query_params.get("prefijo")
            fecha = request.query_params.get("fecha")
            if not tipo_documento_id or not prefijo or not fecha:
                return Response(
                    {
                        "message": (
                            "Parámetros requeridos: tipo_de_documento, "
                            "prefijo, fecha"
                        ),
                        "solucion": (
                            "Envíe tipo_de_documento, prefijo y fecha " "(YYYY-MM-DD)."
                        ),
                    },
                    status=status.HTTP_400_BAD_REQUEST,
                )
            numero = DocumentoService.obtener_numero_documento_sugerido(
                request.user,
                int(tipo_documento_id),
                str(prefijo).strip(),
                fecha,
            )
            return Response(
                {
                    "message": "Número sugerido",
                    "data": {"numero_documento": numero},
                },
                status=status.HTTP_200_OK,
            )
        except (
            DocumentoPermissionError,
            DocumentoRequiredFieldError,
            DocumentoTipoDocumentoInactivoError,
            ConsecutivoNoExisteError,
            ConsecutivoFueraDeRangoError,
            ConsecutivoResolucionVencidaError,
            ConsecutivoCreateError,
        ) as e:
            return Response(e.detail, status=e.status_code)

    @action(
        detail=False,
        methods=["post"],
        permission_classes=[
            get_dynamic_permissions(["inventory.add_documento"], methods=["POST"])
        ],
        url_path="validar-excel",
        parser_classes=[MultiPartParser, FormParser],
    )
    def validar_excel_documentos(self, request):
        """
        Valida un archivo Excel con documentos electrónicos y retorna lista de
        documentos validados.
        """
        from ewoa.inventory.services.importar_documento_electronico_service import (
            ImportarDocumentoElectronicoService,
        )

        try:
            archivo = _archivo_subido_request(request)

            if not archivo:
                return Response(
                    {
                        "mensaje": "No se proporcionó archivo",
                        "solucion": "Seleccione un archivo Excel",
                    },
                    status=status.HTTP_400_BAD_REQUEST,
                )

            if not archivo.name.endswith((".xlsx", ".xls")):
                return Response(
                    {
                        "mensaje": "El archivo debe ser Excel (.xlsx o .xls)",
                        "solucion": "",
                    },
                    status=status.HTTP_400_BAD_REQUEST,
                )

            servicio = ImportarDocumentoElectronicoService(request.user)
            documentos_validados = servicio.validar_excel(archivo)

            return Response(
                {
                    "message": "Validación completada",
                    "data": documentos_validados,
                },
                status=status.HTTP_200_OK,
            )

        except ValueError as e:
            return Response(
                {
                    "mensaje": str(e),
                    "solucion": "Verifique el formato del archivo Excel",
                },
                status=status.HTTP_400_BAD_REQUEST,
            )
        except Exception as e:
            logger.error(f"Error al validar Excel: {str(e)}", exc_info=True)
            return Response(
                {"mensaje": f"Error al procesar el archivo: {str(e)}", "solucion": ""},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR,
            )

    @action(
        detail=False,
        methods=["post"],
        permission_classes=[
            get_dynamic_permissions(["inventory.add_documento"], methods=["POST"])
        ],
        url_path="importar-documentos",
    )
    def importar_documentos_seleccionados(self, request):
        """
        Importa los documentos seleccionados desde la validación previa.
        """
        from ewoa.inventory.services.importar_documento_electronico_service import (
            ImportarDocumentoElectronicoService,
        )

        try:
            logger.info("Recibida petición de importación. User: %s", request.user.id)
            payload, error_resp = _validar_payload_importar_documentos_seleccionados(
                request.data
            )
            if error_resp is not None:
                return error_resp
            documentos_validados, filas_seleccionadas = payload

            servicio = ImportarDocumentoElectronicoService(request.user)
            logger.info("Iniciando servicio de importación...")
            resultado = servicio.importar_documentos_seleccionados(
                documentos_validados, filas_seleccionadas
            )
            logger.info(f"Servicio completado. Resultado: {resultado}")

            response_data = {
                "message": "Importación completada",
                "data": resultado,
            }
            logger.info(f"Enviando respuesta: {response_data}")

            return Response(
                response_data,
                status=status.HTTP_200_OK,
            )

        except Exception as e:
            logger.error(f"Error al importar documentos: {str(e)}", exc_info=True)
            return Response(
                {"mensaje": f"Error al importar documentos: {str(e)}", "solucion": ""},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR,
            )

    @action(
        detail=True,
        methods=["get"],
        permission_classes=[
            get_dynamic_permissions(["inventory.view_documento"], methods=["GET"])
        ],
        url_path="get-correo-tercero",
    )
    def get_correo_tercero(self, request, pk=None):
        """
        Obtiene el correo del tercero del documento.
        """
        try:
            result = DocumentoService.get_correo_tercero(request.user, pk)
            return Response(result, status=status.HTTP_200_OK)
        except (DocumentoPermissionError, DocumentoNotFoundError) as e:
            return Response(e.detail, status=e.status_code)
        except Exception as e:
            logger.error(
                f"Error al obtener correo del tercero: {str(e)}", exc_info=True
            )
            return Response(
                {
                    "mensaje": f"Error al obtener correo del tercero: {str(e)}",
                    "solucion": "",
                },
                status=status.HTTP_500_INTERNAL_SERVER_ERROR,
            )

    @action(
        detail=True,
        methods=["get"],
        permission_classes=[
            get_dynamic_permissions(["inventory.view_documento"], methods=["GET"])
        ],
        url_path="informacion-electronica",
    )
    def informacion_electronica(self, request, pk=None):
        """
        Obtiene toda la información electrónica de un documento.
        """
        try:
            DocumentoService.validate_permissions(request.user, "read")
            documento_obj = _documento_obj_informacion_electronica(pk)
            return Response(
                _payload_informacion_electronica(pk, documento_obj),
                status=status.HTTP_200_OK,
            )

        except (DocumentoPermissionError, DocumentoNotFoundError) as e:
            return Response(e.detail, status=e.status_code)
        except Exception as e:
            logger.error(
                f"Error al obtener información electrónica: {str(e)}", exc_info=True
            )
            return Response(
                {
                    "mensaje": f"Error al obtener información electrónica: {str(e)}",
                    "solucion": "",
                },
                status=status.HTTP_500_INTERNAL_SERVER_ERROR,
            )

    @action(
        detail=True,
        methods=["get"],
        permission_classes=[
            get_dynamic_permissions(["inventory.view_documento"], methods=["GET"])
        ],
        url_path="informacion-electronica/qr",
    )
    def informacion_electronica_qr(self, request, pk=None):
        """
        Devuelve QRStr DIAN si el documento fue autorizado correctamente.
        """
        try:
            DocumentoService.get_documento_by_id(request.user, pk)
            documento_electronico = (
                DocumentoElectronico.objects.filter(documento_id=pk)
                .order_by("-created_at")
                .first()
            )
            qr_str = DocumentoElectronicoService.obtener_qr_str_si_procesado(
                documento_electronico
            )
            if not qr_str:
                return Response(
                    {"detail": "QR DIAN no disponible para este documento."},
                    status=status.HTTP_404_NOT_FOUND,
                )
            return Response(
                {"QRStr": qr_str, "qr_str": qr_str},
                status=status.HTTP_200_OK,
            )
        except (DocumentoPermissionError, DocumentoNotFoundError) as e:
            return Response(e.detail, status=e.status_code)
        except Exception as e:
            logger.error(
                "Error al obtener QR DIAN del documento %s: %s",
                pk,
                str(e),
                exc_info=True,
            )
            return Response(
                {
                    "mensaje": f"Error al obtener QR DIAN: {str(e)}",
                    "solucion": "",
                },
                status=status.HTTP_500_INTERNAL_SERVER_ERROR,
            )

    @action(
        detail=True,
        methods=["get"],
        permission_classes=[
            get_dynamic_permissions(["inventory.view_documento"], methods=["GET"])
        ],
        url_path="descargar-xml-electronico",
    )
    def descargar_xml_electronico(self, request, pk=None):
        """
        Descarga el XML UBL DIAN almacenado para el documento electrónico.
        """
        try:
            content, filename, content_type = (
                DocumentoElectronicoService.descargar_xml_documento(
                    user=request.user,
                    documento_id=int(pk),
                )
            )
            response = FileResponse(
                content,
                content_type=content_type,
                as_attachment=True,
                filename=filename,
            )
            response["Content-Disposition"] = f'attachment; filename="{filename}"'
            return response
        except (
            DocumentoPermissionError,
            DocumentoNotFoundError,
            DocumentoElectronicoXmlNoDisponibleError,
        ) as e:
            return Response(e.detail, status=e.status_code)

    @action(
        detail=True,
        methods=["get"],
        permission_classes=[
            get_dynamic_permissions(["inventory.view_documento"], methods=["GET"])
        ],
        url_path="es-eliminable",
    )
    def es_eliminable(self, request, pk=None):
        """
        Validar si el documento se puede eliminar.
        """
        try:
            result = DocumentoService.verificar_documento_eliminable(request.user, pk)
            return Response(result, status=status.HTTP_200_OK)
        except (
            DocumentoPermissionError,
            DocumentoNotFoundError,
            DocumentoPeriodoCerradoError,
            DocumentoTipoDocumentoInactivoError,
            DocumentoInterfazCxcBloqueaMutacionError,
            DocumentoInterfazCxpBloqueaMutacionError,
            DocumentoEstadoEdicionCerradaError,
            DocumentoAnuladoError,
            DocumentoEnviadoDianError,
            DocumentoDeleteError,
        ) as e:
            return Response(e.detail, status=e.status_code)

    @action(
        detail=True,
        methods=["get"],
        permission_classes=[
            get_dynamic_permissions(["inventory.view_documento"], methods=["GET"])
        ],
        url_path="es-editable",
    )
    def es_editable(self, request, pk=None):
        """
        Validar si el documento se puede editar.
        """
        try:
            result = DocumentoService.verificar_documento_editable(request.user, pk)
            return Response(result, status=status.HTTP_200_OK)
        except (
            DocumentoPermissionError,
            DocumentoNotFoundError,
            DocumentoPeriodoCerradoError,
            DocumentoTipoDocumentoInactivoError,
            DocumentoEstadoEdicionCerradaError,
            DocumentoAnuladoError,
            DocumentoEnviadoDianError,
            DocumentoInterfazCxcBloqueaMutacionError,
        ) as e:
            return Response(e.detail, status=e.status_code)

    @action(
        detail=True,
        methods=["post"],
        permission_classes=[
            get_dynamic_permissions(["inventory.add_documento"], methods=["POST"])
        ],
    )
    def duplicar(self, request, pk=None):
        """
        Duplicar un documento existente.
        """
        try:
            result = DocumentoService.duplicar_documento(request.user, pk, request.data)
            return Response(result, status=status.HTTP_200_OK)
        except (
            DocumentoPermissionError,
            DocumentoNotFoundError,
            DocumentoNotEditableError,
            DocumentoAnuladoError,
            DocumentoAlreadyExistsError,
            DocumentoPeriodoCerradoError,
            TerceroNotFoundError,
            TerceroInactiveError,
            FormaPagoNotFoundError,
            FormaPagoInactiveError,
            VendedorNotFoundError,
            VendedorInactiveError,
        ) as e:
            return Response(e.detail, status=e.status_code)

    @action(
        detail=True,
        methods=["post"],
        permission_classes=[
            get_dynamic_permissions(["inventory.change_documento"], methods=["POST"])
        ],
    )
    def anular(self, request, pk=None):
        """
        Anular un documento existente.
        """
        try:
            result = DocumentoService.anular_documento(request.user, pk)
            return Response(result, status=status.HTTP_200_OK)
        except (
            DocumentoPermissionError,
            DocumentoNotFoundError,
            DocumentoAnuladoError,
            DocumentoNotEditableError,
            PeriodoClosedError,
            DocumentoInterfazCxcBloqueaMutacionError,
            DocumentoGeneracionError,
        ) as e:
            return Response(e.detail, status=e.status_code)

    @action(
        detail=True,
        methods=["post"],
        permission_classes=[
            get_dynamic_permissions(["inventory.change_documento"], methods=["POST"])
        ],
        url_path="registrar-bolsas",
    )
    def registrar_bolsas(self, request, pk=None):
        """
        Registrar cantidad de bolsas en un documento.
        """
        try:
            cantidad_de_bolsas = request.data.get("cantidad_de_bolsas")
            result = DocumentoService.registrar_bolsas(
                request.user, pk, cantidad_de_bolsas
            )
            return Response(result, status=status.HTTP_200_OK)
        except (
            DocumentoPermissionError,
            DocumentoRequiredFieldError,
            DocumentoNotFoundError,
            DocumentoAnuladoError,
            DocumentoNotEditableError,
            DocumentoCreateError,
            TipoDocumentoInactiveError,
            DocumentoTarifaBolsaError,
        ) as e:
            return Response(e.detail, status=e.status_code)

    @action(
        detail=True,
        methods=["post"],
        permission_classes=[
            get_dynamic_permissions(["inventory.change_documento"], methods=["POST"])
        ],
        url_path="registrar-domicilio",
    )
    def registrar_domicilio(self, request, pk=None):
        """
        Registrar / limpiar domicilio en un documento (suma a tot_gran_total).
        """
        try:
            from ewoa.common.errors.errores_domiciliario import (
                DomiciliarioInactiveError,
                DomiciliarioNotFoundError,
            )

            result = DocumentoService.registrar_domicilio(
                request.user, pk, request.data or {}
            )
            return Response(result, status=status.HTTP_200_OK)
        except (
            DocumentoPermissionError,
            DocumentoNotFoundError,
            DocumentoAnuladoError,
            DocumentoNotEditableError,
            DocumentoDatosNoCuadranError,
            DocumentoUpdateError,
            TipoDocumentoInactiveError,
            DomiciliarioNotFoundError,
            DomiciliarioInactiveError,
        ) as e:
            return Response(e.detail, status=e.status_code)

    @action(
        detail=True,
        methods=["post"],
        permission_classes=[
            get_dynamic_permissions(["inventory.change_documento"], methods=["POST"])
        ],
        url_path="registrar-flete",
    )
    def registrar_flete(self, request, pk=None):
        """
        Registrar valor de flete en un documento (mismo modelo que bolsas).
        """
        try:
            valor_flete = request.data.get("valor_flete")
            result = DocumentoService.registrar_flete(request.user, pk, valor_flete)
            return Response(result, status=status.HTTP_200_OK)
        except (
            DocumentoPermissionError,
            DocumentoRequiredFieldError,
            DocumentoNotFoundError,
            DocumentoAnuladoError,
            DocumentoNotEditableError,
            DocumentoCreateError,
            TipoDocumentoInactiveError,
            DocumentoDatosNoCuadranError,
            DocumentoUpdateError,
        ) as e:
            return Response(e.detail, status=e.status_code)

    @action(
        detail=False,
        methods=["get"],
        permission_classes=[
            get_dynamic_permissions(["inventory.view_documento"], methods=["GET"])
        ],
    )
    def exportar(self, request):
        return exportar_desde_request(
            request, Documento, tipo_export="excel", order_by="numero_documento"
        )

    @action(
        detail=False,
        methods=["get"],
        permission_classes=[
            get_dynamic_permissions(["inventory.view_documento"], methods=["GET"])
        ],
    )
    def imprimir(self, request):
        """
        Imprime lista de documentos (reporte genérico)
        """
        return exportar_desde_request(request, Documento, order_by="numero_documento")

    @action(
        detail=True,
        methods=["post"],
        permission_classes=[
            get_dynamic_permissions(["inventory.view_documento"], methods=["POST"])
        ],
    )
    def email(self, request, pk=None):
        """
        Enviar documento por email.
        """
        try:
            result = DocumentoService.enviar_documento_por_email(
                user=request.user, documento_id=pk, request=request, data=request.data
            )
            return Response(result, status=status.HTTP_200_OK)

        except (
            DocumentoPermissionError,
            DocumentoNotFoundError,
            DocumentoRequiredFieldError,
            DocumentoGeneracionPdfError,
            DocumentoEnvioCorreoError,
        ) as e:
            return Response(e.detail, status=e.status_code)

    @action(
        detail=True,
        methods=["post"],
        permission_classes=[
            get_dynamic_permissions(["inventory.view_documento"], methods=["POST"])
        ],
        url_path="send-email",
    )
    def send_email(self, request, pk=None):
        """
        Envía el documento por correo vía Faclatam (endpoint send-email).
        """
        try:
            alternate_email = request.data.get("alternate_email")
            if not alternate_email or not str(alternate_email).strip():
                return _response_send_email_error(
                    "El campo alternate_email es requerido",
                    "SEND_EMAIL_001",
                    "alternate_email",
                    detail_message="alternate_email es requerido",
                )

            documento = Documento.objects.filter(id=pk).first()
            if not documento:
                raise DocumentoNotFoundError()

            documento_electronico = DocumentoElectronico.objects.filter(
                documento_id=pk
            ).first()
            if not documento_electronico:
                msg = (
                    "Se requiere documento electrónico para send-email. "
                    "El prefijo se toma de consecutivo_documento."
                )
                return _response_send_email_error(
                    "El documento no tiene registro electrónico",
                    "SEND_EMAIL_002",
                    "document_id",
                    detail_message=msg,
                )

            prefix, number = _prefix_y_numero_send_email(
                documento_electronico, documento
            )
            pdf_bytes, _ = DocumentoImpresionService.obtener_pdf_bytes(
                documento_id=int(pk), request=request
            )
            payload = {
                "alternate_email": str(alternate_email).strip(),
                "number": str(number),
                "prefix": prefix,
                "base64graphicrepresentation": base64.b64encode(pdf_bytes).decode(
                    "ascii"
                ),
            }

            service = FaclatamService()
            company_id = _company_id_desde_usuario(request.user)
            using_db = get_company_db_name(company_id) if company_id else None
            result = service.enviar_peticion(
                documento_id=int(pk),
                payload=payload,
                endpoint="send-email",
                user=request.user,
                company_id=company_id,
                using_db=using_db,
            )
            return Response(result, status=status.HTTP_202_ACCEPTED)

        except DocumentoNotFoundError as e:
            return Response(e.detail, status=e.status_code)
        except ValueError as e:
            return _response_send_email_error(
                "No se pudo generar el PDF del documento",
                "SEND_EMAIL_003",
                "base64graphicrepresentation",
                detail_message=str(e),
            )
        except (
            FaclatamDocumentoNotFoundError,
            FaclatamValidationError,
        ) as e:
            return Response(e.detail, status=e.status_code)
        except FaclatamError as e:
            return Response(e.detail, status=e.status_code)
        except Exception as e:
            logger.exception("Error inesperado en send_email: %s", str(e))
            return Response(
                {
                    "message": "Error inesperado al enviar correo por Faclatam",
                    "error": str(e),
                },
                status=status.HTTP_500_INTERNAL_SERVER_ERROR,
            )

    @action(
        detail=True,
        methods=["get"],
        permission_classes=[
            get_dynamic_permissions(["inventory.view_documento"], methods=["GET"])
        ],
        url_path="whatsapp-disponible",
    )
    def whatsapp_disponible(self, request, pk=None):
        """
        Indica si el documento puede enviarse por WhatsApp (teléfono, DIAN, cupo).
        """
        try:
            result = WhatsappEnvioService.obtener_disponibilidad(
                user=request.user,
                documento_id=int(pk),
            )
            return Response(result, status=status.HTTP_200_OK)
        except (DocumentoPermissionError, DocumentoNotFoundError) as e:
            return Response(e.detail, status=e.status_code)
        except Exception as e:
            logger.exception("Error en whatsapp_disponible: %s", e)
            return Response(
                {"message": f"Error al consultar disponibilidad WhatsApp: {e}"},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR,
            )

    @action(
        detail=True,
        methods=["post"],
        permission_classes=[
            get_dynamic_permissions(["inventory.view_documento"], methods=["POST"])
        ],
        url_path="enviar-whatsapp",
    )
    def enviar_whatsapp(self, request, pk=None):
        """Envía el PDF del documento electrónico por WhatsApp vía microservicio.

        Llamada síncrona: responde éxito o error al usuario.
        """
        try:
            telefono_destino = (request.data or {}).get("telefono")
            result = WhatsappEnvioService.enviar(
                user=request.user,
                documento_id=int(pk),
                request=request,
                telefono_destino=telefono_destino,
            )
            return Response(result, status=status.HTTP_200_OK)
        except (
            DocumentoPermissionError,
            DocumentoNotFoundError,
            DocumentoWhatsappSinTelefonoError,
            DocumentoWhatsappNoEnviadoDianError,
            DocumentoWhatsappLimiteAgotadoError,
            DocumentoWhatsappYaEnviadoError,
            DocumentoWhatsappMicroservicioError,
        ) as e:
            return Response(e.detail, status=e.status_code)
        except Exception as e:
            logger.exception("Error inesperado en enviar_whatsapp: %s", e)
            return Response(
                {
                    "message": "Error inesperado al enviar por WhatsApp",
                    "error": str(e),
                },
                status=status.HTTP_500_INTERNAL_SERVER_ERROR,
            )

    @action(
        detail=True,
        methods=["get"],
        permission_classes=[
            get_dynamic_permissions(["inventory.view_documento"], methods=["GET"])
        ],
        url_path="retencion",
    )
    def retencion_detalle(self, request, pk=None):
        """
        Paso 1 — detalle de retención para tooltip / panel (FV/FC/DS).
        """
        try:
            from ewoa.inventory.services.retenciones.retencion_manual_service import (
                RetencionManualService,
            )

            result = RetencionManualService.obtener_detalle(
                request.user,
                int(pk),
                simular_automatica=str(request.query_params.get("simular", "")).lower()
                in ("1", "true", "yes"),
            )
            return Response(result, status=status.HTTP_200_OK)
        except (
            DocumentoPermissionError,
            DocumentoNotFoundError,
            DocumentoInvalidDataError,
        ) as e:
            return Response(e.detail, status=e.status_code)
        except Exception as e:
            logger.exception("Error en retencion_detalle: %s", e)
            return Response(
                {"message": f"Error al consultar retención: {e}"},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR,
            )

    @action(
        detail=True,
        methods=["post", "patch"],
        permission_classes=[
            get_dynamic_permissions(
                ["inventory.change_documento"], methods=["POST", "PATCH"]
            )
        ],
        url_path="retencion-manual",
    )
    def retencion_manual(self, request, pk=None):
        """Paso 2 — captura retención manual (totales y/o impuestos[]).

        El paso 3 (reimputar CT) corre siempre en el servicio si hay asiento; el front
        no debe (ni puede) desactivarlo.
        """
        try:
            from ewoa.inventory.serializers.retencion_manual import (
                RetencionManualWriteSerializer,
            )
            from ewoa.inventory.services.retenciones.retencion_manual_service import (
                RetencionManualService,
            )

            serializer = RetencionManualWriteSerializer(data=request.data)
            serializer.is_valid(raise_exception=True)
            data = serializer.validated_data
            result = RetencionManualService.aplicar_manual(
                request.user,
                int(pk),
                tot_valor_retefuente=data.get("tot_valor_retefuente"),
                tot_valor_reteica=data.get("tot_valor_reteica"),
                impuestos=data.get("impuestos"),
                motivo=data.get("motivo") or None,
            )
            return Response(result, status=status.HTTP_200_OK)
        except (
            DocumentoPermissionError,
            DocumentoNotFoundError,
            DocumentoInvalidDataError,
            DocumentoAnuladoError,
            PeriodoClosedError,
            PeriodoNotFoundError,
        ) as e:
            return Response(e.detail, status=e.status_code)
        except Exception as e:
            logger.exception("Error en retencion_manual: %s", e)
            return Response(
                {"message": f"Error al aplicar retención manual: {e}"},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR,
            )

    @action(
        detail=True,
        methods=["post"],
        permission_classes=[
            get_dynamic_permissions(["inventory.change_documento"], methods=["POST"])
        ],
        url_path="retencion/recalcular",
    )
    def retencion_recalcular(self, request, pk=None):
        """
        Paso 3 — reimputar retención en asiento CT (terceros + FP neta).
        """
        try:
            from ewoa.inventory.serializers.retencion_manual import (
                RetencionManualWriteSerializer,
            )
            from ewoa.inventory.services.retenciones.retencion_manual_service import (
                RetencionManualService,
            )

            serializer = RetencionManualWriteSerializer(data=request.data or {})
            serializer.is_valid(raise_exception=True)
            data = serializer.validated_data
            kwargs = {
                "motivo": data.get("motivo") or "Reimputación de retención (paso 3).",
                "recalcular_asiento": True,
            }
            if data.get("impuestos") is not None:
                kwargs["impuestos"] = data["impuestos"]
            elif (
                data.get("tot_valor_retefuente") is not None
                and data.get("tot_valor_reteica") is not None
            ):
                kwargs["tot_valor_retefuente"] = data["tot_valor_retefuente"]
                kwargs["tot_valor_reteica"] = data["tot_valor_reteica"]
            else:
                doc = Documento.objects.filter(pk=int(pk)).first()
                if doc is None:
                    raise DocumentoNotFoundError()
                kwargs["tot_valor_retefuente"] = doc.tot_valor_retefuente or 0
                kwargs["tot_valor_reteica"] = doc.tot_valor_reteica or 0

            result = RetencionManualService.aplicar_manual(
                request.user, int(pk), **kwargs
            )
            return Response(result, status=status.HTTP_200_OK)
        except (
            DocumentoPermissionError,
            DocumentoNotFoundError,
            DocumentoInvalidDataError,
            DocumentoAnuladoError,
            PeriodoClosedError,
            PeriodoNotFoundError,
        ) as e:
            return Response(e.detail, status=e.status_code)
        except Exception as e:
            logger.exception("Error en retencion_recalcular: %s", e)
            return Response(
                {"message": f"Error al reimputar retención: {e}"},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR,
            )

    @action(
        detail=True,
        methods=["get"],
        permission_classes=[
            get_dynamic_permissions(["inventory.view_documento"], methods=["GET"])
        ],
        url_path="imprimir",
    )
    def imprimir_documento(self, request, pk=None):

        try:
            variante = request.query_params.get("variante", "ESTANDAR").upper()
            formato_override = request.query_params.get("formato", None)
            informe = request.query_params.get("informe", None)
            if formato_override:
                formato_override = formato_override.upper()

            return DocumentoImpresionService.imprimir_documento(
                documento_id=pk,
                request=request,
                variante=variante,
                formato_override=formato_override,
                informe=informe,
            )
        except DocumentoNotFoundError as e:
            return Response(e.detail, status=e.status_code)
        except DocumentoImpresionTirillaError as e:
            return Response(e.detail, status=e.status_code)
        except Exception as e:
            return Response(
                {
                    "message": "Error al generar el PDF del documento",
                    "error": str(e),
                    "code": "DOCINV_PDF_001",
                },
                status=status.HTTP_500_INTERNAL_SERVER_ERROR,
            )

    def _guardar_preferencia_imprimir(self, request):
        """
        Guardar preferencia de impresión del usuario.
        """
        imprimir = request.data.get("imprimir", False)
        DocumentoService._guardar_preferencia_imprimir(request.user, imprimir)

    @action(
        detail=False,
        methods=["get"],
        permission_classes=[
            get_dynamic_permissions(["inventory.view_documento"], methods=["GET"])
        ],
        url_path="formatos-impresion",
    )
    def obtener_formatos_impresion(self, request):

        formatos = DocumentoImpresionService.obtener_formatos_disponibles()
        return Response(
            {
                "formatos": formatos,
                "variantes": [
                    {"codigo": "ESTANDAR", "nombre": "Estándar"},
                    {"codigo": "COMPACTO", "nombre": "Compacto"},
                    {"codigo": "DETALLADO", "nombre": "Detallado"},
                ],
            },
            status=status.HTTP_200_OK,
        )

    @action(
        detail=False,
        methods=["get"],
        permission_classes=[
            get_dynamic_permissions(["inventory.view_documento"], methods=["GET"])
        ],
    )
    def obtener_campos_importar(self, request):
        return self._get_campos_importar(request)

    @action(
        detail=False,
        methods=["get"],
        permission_classes=[
            get_dynamic_permissions(["inventory.view_documento"], methods=["GET"])
        ],
    )
    def obtener_excel_base_importar(self, request):
        return self._get_excel_base_importar(request)

    @action(
        detail=False,
        methods=["post"],
        permission_classes=[
            get_dynamic_permissions(["inventory.add_documento"], methods=["POST"])
        ],
    )
    def importar(self, request):
        return self._importar(request)

    @action(
        detail=False,
        methods=["post"],
        permission_classes=[
            get_dynamic_permissions(["inventory.change_documento"], methods=["POST"])
        ],
        url_path="recalcular-totales",
    )
    def recalcular_totales(self, request):
        """
        Verificar y recalcular totales de documentos.
        """
        try:
            result = DocumentoService.verificar_recalcular_totales(
                request.user, request.data
            )
            return Response(result, status=status.HTTP_201_CREATED)
        except (
            DocumentoPermissionError,
            DocumentoRequiredFieldError,
            DocumentoInvalidDataError,
            VerificacionTotalesPeriodoNoExisteError,
            VerificacionTotalesPeriodoCerradoError,
            VerificacionTotalesErrorInesperadoError,
        ) as e:
            return Response(e.detail, status=e.status_code)

    @action(
        detail=False,
        methods=["get"],
        permission_classes=[
            get_dynamic_permissions(["inventory.view_documento"], methods=["GET"])
        ],
        url_path="pagar-documento-data",
    )
    def obtener_datos_para_pagar_documento(self, request):
        """
        Obtener datos para realizar pago del documento.
        """
        try:
            result = DocumentoService.obtener_datos_para_pagar_documento(
                user=request.user
            )
            return Response(result, status=status.HTTP_200_OK)
        except DocumentoPagarPermissionError as e:
            return Response(e.detail, status=e.status_code)

    @action(
        detail=False,
        methods=["get"],
        permission_classes=[
            get_dynamic_permissions(["inventory.view_documento"], methods=["GET"])
        ],
        url_path="documento-tipo-forma-pago-data",
    )
    def obtener_datos_formas_pago_por_tipo_operacion(self, request):
        """
        Obtener formas de pago activas filtradas por compra o venta.
        """
        try:
            result = DocumentoService.obtener_datos_formas_pago_por_tipo_operacion(
                user=request.user,
                tipo_operacion=request.query_params.get("tipo_operacion", ""),
            )
            return Response(result, status=status.HTTP_200_OK)
        except (DocumentoPagarPermissionError, DocumentoInvalidDataError) as e:
            return Response(e.detail, status=e.status_code)

    @action(
        detail=True,
        methods=["post"],
        permission_classes=[
            get_dynamic_permissions(["inventory.add_documentopago"], methods=["POST"])
        ],
        url_path="pagar",
    )
    def pagar(self, request, pk=None):
        """
        Pagar un documento.
        """
        try:
            result = DocumentoService.pagar_documento(
                user=request.user,
                documento_id=pk,
                data=request.data,
                request=request,
                postergar_erp_pyme_hasta_vista=True,
            )

            imprimir = request.data.get("imprimir", False)
            self._guardar_preferencia_imprimir(request)
            dian_listo_para_imprimir = (
                DocumentoService.esperar_dian_tras_pago_si_factura_electronica(int(pk))
            )
            erp_pyme = None
            if imprimir:
                try:
                    response = DocumentoImpresionService.imprimir_documento_tras_pago(
                        int(pk), request
                    )
                except Exception as exc:
                    logger.exception(
                        "Pago OK pero falló impresión documento_id=%s: %s",
                        pk,
                        exc,
                    )
                    response = Response(result, status=status.HTTP_200_OK)
                    data = result.setdefault("data", {})
                    data["aviso_impresion_fallo"] = (
                        "El pago se registró, pero no se pudo generar el PDF. "
                        "Imprima de nuevo desde el menú del documento."
                    )
                    erp_pyme = (
                        DocumentoService.enviar_erp_pyme_inventario_tras_pago_por_id(
                            request.user, int(pk)
                        )
                    )
                    data["erp_pyme"] = erp_pyme
                    if erp_pyme is not None:
                        import json

                        from ewoa.inventory.constants.documento_constants import (
                            HEADER_ERP_PYME,
                        )

                        response[HEADER_ERP_PYME] = json.dumps(erp_pyme)
                    return response
                if not dian_listo_para_imprimir:
                    from ewoa.inventory.constants.documento_constants import (
                        HEADER_POS_IMPRIMIR_DIAN_DESDE_HISTORIAL,
                    )

                    response[HEADER_POS_IMPRIMIR_DIAN_DESDE_HISTORIAL] = "1"
                if (result.get("data") or {}).get(
                    "fecha_actualizada_envio_electronico"
                ):
                    from ewoa.inventory.constants.documento_constants import (
                        HEADER_FECHA_ACTUALIZADA_ENVIO_ELECTRONICO,
                    )

                    response[HEADER_FECHA_ACTUALIZADA_ENVIO_ELECTRONICO] = "1"
                milestone = (result.get("data") or {}).get("milestone") or {}
                if milestone.get("first_sale"):
                    from ewoa.inventory.constants.documento_constants import (
                        HEADER_MILESTONE_PRIMERA_VENTA,
                    )

                    response[HEADER_MILESTONE_PRIMERA_VENTA] = "1"
                racha = (result.get("data") or {}).get("racha_ventas") or {}
                if racha.get("completada_reciente"):
                    from ewoa.inventory.constants.documento_constants import (
                        HEADER_RACHA_VENTAS_COMPLETADA,
                    )

                    response[HEADER_RACHA_VENTAS_COMPLETADA] = "1"
                erp_pyme = DocumentoService.enviar_erp_pyme_inventario_tras_pago_por_id(
                    request.user, int(pk)
                )
                result.setdefault("data", {})["erp_pyme"] = erp_pyme
                if erp_pyme is not None:
                    import json

                    from ewoa.inventory.constants.documento_constants import (
                        HEADER_ERP_PYME,
                    )

                    response[HEADER_ERP_PYME] = json.dumps(erp_pyme)
                return response

            erp_pyme = DocumentoService.enviar_erp_pyme_inventario_tras_pago_por_id(
                request.user, int(pk)
            )
            result.setdefault("data", {})["erp_pyme"] = erp_pyme
            response = Response(result, status=status.HTTP_200_OK)
            if erp_pyme is not None:
                import json

                from ewoa.inventory.constants.documento_constants import HEADER_ERP_PYME

                response[HEADER_ERP_PYME] = json.dumps(erp_pyme)
            return response
        except (
            DocumentoPagarPermissionError,
            DocumentoNotFoundError,
            DocumentoAnuladoError,
            DocumentoPagadoError,
            DocumentoItemSinItemsError,
            DocumentoDatosNoCuadranError,
            FormaPagoInactiveError,
            FormaPagoNotFoundError,
            DocumentoEnviadoDianError,
            DocumentoInterfazCxcError,
        ) as e:
            logger.warning(
                "pagar documento id=%s: %s %s",
                pk,
                type(e).__name__,
                e.detail,
                exc_info=False,
            )
            return Response(e.detail, status=e.status_code)

    @action(
        detail=True,
        methods=["get"],
        permission_classes=[
            get_dynamic_permissions(["inventory.view_documentopago"], methods=["GET"])
        ],
        url_path="separado-abonos",
    )
    def listar_separado_abonos(self, request, pk=None):
        try:
            result = SeparadoAbonoService.listar_abonos(request.user, int(pk))
            return Response(result, status=status.HTTP_200_OK)
        except (
            SeparadoAbonoPermissionError,
            DocumentoNotFoundError,
        ) as e:
            return Response(e.detail, status=e.status_code)

    @action(
        detail=True,
        methods=["post"],
        permission_classes=[
            get_dynamic_permissions(["inventory.add_documentopago"], methods=["POST"])
        ],
        url_path="registrar-separado-abono",
    )
    def registrar_separado_abono(self, request, pk=None):
        try:
            result = SeparadoAbonoService.registrar_abono(
                request.user, int(pk), request.data
            )
            return Response(result, status=status.HTTP_201_CREATED)
        except (
            SeparadoAbonoPermissionError,
            SeparadoAbonoReglaNegocioError,
            DocumentoNotFoundError,
            DocumentoAnuladoError,
            FormaPagoInactiveError,
        ) as e:
            return Response(e.detail, status=e.status_code)

    @action(
        detail=True,
        methods=["post"],
        permission_classes=[
            get_dynamic_permissions(
                ["inventory.change_documentopago"], methods=["POST"]
            )
        ],
        url_path="anular-separado-abono",
    )
    def anular_separado_abono(self, request, pk=None):
        abono_id = request.data.get("abono_id")
        if not abono_id:
            return Response(
                {
                    "message": "abono_id es obligatorio",
                    "errors": [
                        {
                            "code": "SEPAB_003",
                            "field": "abono_id",
                            "message": "abono_id es obligatorio",
                            "solution": "Envíe el id del abono a anular.",
                        }
                    ],
                },
                status=status.HTTP_400_BAD_REQUEST,
            )
        try:
            result = SeparadoAbonoService.anular_abono(
                request.user,
                int(pk),
                int(abono_id),
                str(request.data.get("observacion") or ""),
            )
            return Response(result, status=status.HTTP_200_OK)
        except (
            SeparadoAbonoPermissionError,
            SeparadoAbonoNotFoundError,
            SeparadoAbonoReglaNegocioError,
            DocumentoNotFoundError,
            DocumentoAnuladoError,
        ) as e:
            return Response(e.detail, status=e.status_code)

    @action(
        detail=True,
        methods=["get"],
        permission_classes=[
            get_dynamic_permissions(["inventory.view_documentopago"], methods=["GET"])
        ],
        url_path="separado-abono-recibo-pdf",
    )
    def separado_abono_recibo_pdf(self, request, pk=None):
        try:
            return SeparadoAbonoService.pdf_tirilla_abono(
                request.user, int(pk), request
            )
        except (
            SeparadoAbonoPermissionError,
            SeparadoAbonoNotFoundError,
            SeparadoAbonoReglaNegocioError,
        ) as e:
            return Response(e.detail, status=e.status_code)

    @action(
        detail=True,
        methods=["get"],
        permission_classes=[
            get_dynamic_permissions(["inventory.view_documento"], methods=["GET"])
        ],
        url_path="separado-tipos-destino-fv",
    )
    def separado_tipos_destino_fv(self, request, pk=None):
        try:
            from ewoa.inventory.services.separado_documento_service import (
                SeparadoDocumentoService,
            )

            result = SeparadoDocumentoService.listar_tipos_destino_factura_venta(
                int(pk)
            )
            return Response(result, status=status.HTTP_200_OK)
        except (
            SeparadoAbonoReglaNegocioError,
            DocumentoNotFoundError,
        ) as e:
            return Response(e.detail, status=e.status_code)

    @action(
        detail=True,
        methods=["post"],
        permission_classes=[
            get_dynamic_permissions(["inventory.change_documento"], methods=["POST"])
        ],
        url_path="contabilizar",
    )
    def contabilizar(self, request, pk=None):
        try:
            result = ContabilizarDocumentoManualService.ejecutar(request.user, int(pk))
        except ContabilizarDocumentoManualError as exc:
            return Response(exc.detail, status=exc.status_code)
        return Response(result, status=status.HTTP_200_OK)

    @action(
        detail=True,
        methods=["post"],
        permission_classes=[
            get_dynamic_permissions(["inventory.change_documento"], methods=["POST"])
        ],
        url_path="revertir-contabilidad",
    )
    def revertir_contabilidad(self, request, pk=None):
        try:
            result = RevertirContabilidadDocumentoManualService.ejecutar(
                request.user,
                int(pk),
            )
        except ContabilizarDocumentoManualError as exc:
            return Response(exc.detail, status=exc.status_code)
        return Response(result, status=status.HTTP_200_OK)

    @action(
        detail=True,
        methods=["post"],
        permission_classes=[
            get_dynamic_permissions(["inventory.change_documento"], methods=["POST"])
        ],
        url_path="cerrar_edicion",
    )
    def cerrar_edicion(self, request, pk=None):
        try:
            result = DocumentoService.cerrar_edicion(request.user, int(pk))
            return Response(result, status=status.HTTP_200_OK)
        except (
            DocumentoPermissionError,
            DocumentoNotFoundError,
            DocumentoAnuladoError,
            DocumentoItemSinItemsError,
            DocumentoDeleteError,
            DocumentoInvalidDataError,
            CxpError,
            DocumentoInterfazCxcConMovimientosError,
        ) as e:
            return Response(e.detail, status=e.status_code)

    @action(
        detail=True,
        methods=["post"],
        permission_classes=[
            get_dynamic_permissions(["inventory.change_documento"], methods=["POST"])
        ],
        url_path="abrir_edicion",
    )
    def abrir_edicion(self, request, pk=None):
        try:
            result = DocumentoService.abrir_edicion(request.user, int(pk))
            return Response(result, status=status.HTTP_200_OK)
        except (
            DocumentoPermissionError,
            DocumentoNotFoundError,
            DocumentoDeleteError,
            DocumentoInvalidDataError,
            CxpError,
            DocumentoInterfazCxcConMovimientosError,
        ) as e:
            return Response(e.detail, status=e.status_code)

    @action(
        detail=True,
        methods=["post"],
        permission_classes=[
            get_dynamic_permissions(
                ["inventory.delete_documentopago"], methods=["POST"]
            )
        ],
        url_path="pago-revertir",
    )
    def revertir_pago(self, request, pk=None):
        """
        Revertir el pago de un documento.
        """
        try:
            result = DocumentoService.revertir_pago(
                user=request.user, documento_id=pk, request=request
            )
            return Response(result, status=status.HTTP_200_OK)
        except (
            DocumentoPagarPermissionError,
            DocumentoNotFoundError,
            DocumentoAnuladoError,
            DocumentoNoPagadoError,
            DocumentoInvalidDataError,
            CxpError,
            DocumentoInterfazCxcConMovimientosError,
            DocumentoDeleteError,
        ) as e:
            return Response(e.detail, status=e.status_code)

    @action(
        detail=False,
        methods=["post"],
        permission_classes=[
            get_dynamic_permissions(["inventory.change_documento"], methods=["POST"])
        ],
        url_path="adjunto",
        parser_classes=[MultiPartParser, FormParser],
    )
    def adjuntar_archivos(self, request):
        """
        Adjuntar archivos a un documento.
        """
        try:
            documento_id = request.data.get("documento")
            if not documento_id:
                raise AdjuntoRequiredFieldError(campo="documento")

            # Obtener archivos del request
            archivos = []
            for key in request.FILES:
                archivos.extend(request.FILES.getlist(key))

            if not archivos:
                raise AdjuntoRequiredFieldError(campo="archivo")

            observaciones = request.data.get("observaciones", "")

            result = DocumentoAdjuntoService.adjuntar_archivos(
                user=request.user,
                documento_id=int(documento_id),
                archivos=archivos,
                observaciones=observaciones,
                request=request,
            )

            return Response(result, status=status.HTTP_201_CREATED)
        except (
            AdjuntoPermissionError,
            AdjuntoRequiredFieldError,
            DocumentoNotFoundError,
            DocumentoAnuladoError,
            DocumentoEstadoEdicionCerradaError,
            AdjuntoInvalidError,
        ) as e:
            return Response(e.detail, status=e.status_code)

    @action(
        detail=True,
        methods=["post"],
        permission_classes=[
            get_dynamic_permissions(["inventory.change_documento"], methods=["POST"])
        ],
        url_path="asociar-xml",
        parser_classes=[MultiPartParser, FormParser],
    )
    def asociar_xml(self, request, pk=None):
        """
        Asociar archivo XML a un documento electrónico cargado.
        """
        try:
            documento = Documento.objects.get(id=pk)
        except Documento.DoesNotExist:
            return Response(
                {"mensaje": "Documento no encontrado", "solucion": ""},
                status=status.HTTP_404_NOT_FOUND,
            )

        error_resp = _validar_documento_para_asociar_xml(documento)
        if error_resp is not None:
            return error_resp

        archivo, error_resp = _archivo_xml_request_o_error(request)
        if error_resp is not None:
            return error_resp

        error_resp = _validar_extension_xml_o_zip(archivo)
        if error_resp is not None:
            return error_resp

        parsed, error_resp = _parsear_xml_upload_o_error(archivo)
        if error_resp is not None:
            return error_resp
        xml_str, nombre_xml, cabecera = parsed
        cufe = cabecera.get("cufe", "").strip() or None

        xml_file = SimpleUploadedFile(
            nombre_xml or "documento.xml",
            xml_str.encode("utf-8"),
            content_type="application/xml",
        )
        s3_key = upload_adjunto_to_s3(
            xml_file, request.user, documento.id, nombre_xml or "documento.xml"
        )
        if not s3_key:
            return Response(
                {"mensaje": "Error al subir el archivo a S3", "solucion": ""},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR,
            )

        DocumentosAdjuntos.objects.create(
            documento=documento,
            titulo="XML documento electrónico",
            extension="xml",
            recurso=s3_key,
            observaciones="",
            usuario=request.user,
        )

        documento_electronico, created = DocumentoElectronico.objects.get_or_create(
            documento=documento,
            defaults={"documento_xml": xml_str, "cufe": cufe},
        )
        if not created:
            documento_electronico.documento_xml = xml_str
            documento_electronico.cufe = cufe
            documento_electronico.save(update_fields=["documento_xml", "cufe"])

        return Response(
            {
                "message": "XML asociado correctamente",
                "data": {"documento_id": documento.id, "cufe": cufe},
            },
            status=status.HTTP_200_OK,
        )

    @action(
        detail=True,
        methods=["post"],
        permission_classes=[
            get_dynamic_permissions(["inventory.change_documento"], methods=["POST"])
        ],
        url_path="consultar-eventos-cufe",
    )
    def consultar_eventos_cufe(self, request, pk=None):
        """
        Consulta eventos DIAN registrados para el documento por CUFE y sincroniza
        localmente.
        """
        try:
            result = ConsultaEventosCufeService(
                documento_id=int(pk), user=request.user
            ).consultar()
            return Response(
                {"message": result.get("message", "OK"), "data": result},
                status=status.HTTP_200_OK,
            )
        except ConsultaEventosCufeError as e:
            return Response(
                {
                    "mensaje": e.mensaje,
                    "solucion": getattr(e, "solucion", "") or "",
                    "detalle": e.detalle,
                },
                status=status.HTTP_400_BAD_REQUEST,
            )

    @action(
        detail=False,
        methods=["post"],
        permission_classes=[
            get_dynamic_permissions(["inventory.view_documento"], methods=["POST"])
        ],
        url_path="consultar-eventos-por-cufe",
    )
    def consultar_eventos_por_cufe(self, request):
        """
        Consulta eventos DIAN registrados para un documento usando solo el CUFE
        directamente en Faclatam.
        """
        cufe = request.data.get("cufe", "").strip()

        if not cufe:
            return Response(
                {
                    "mensaje": _("CUFE es requerido"),
                    "solucion": _("Proporcione un CUFE válido"),
                },
                status=status.HTTP_400_BAD_REQUEST,
            )

        try:
            import time

            from ewoa.inventory.services.faclatam_service import FaclatamService

            logger.info(
                "🔍 Consultando eventos por CUFE desde endpoint - CUFE: %s", cufe
            )

            documento_id_consulta, error_resp = _documento_id_consulta_eventos_cufe(
                cufe
            )
            if error_resp is not None:
                return error_resp

            result = FaclatamService.consultar_eventos_cufe_por_cola(
                cufe=cufe,
                user=request.user,
                documento_id=documento_id_consulta,
            )

            peticion_id = result.get("id")
            logger.info(
                "✅ Consulta eventos CUFE encolada - peticion_id=%s", peticion_id
            )

            max_wait_seconds = 10
            poll_interval = 0.5
            waited = 0
            mapear = self._mapear_codigo_dian_a_tipo_evento

            while waited < max_wait_seconds:
                try:
                    estado_peticion = FaclatamService.consultar_estado(peticion_id)
                    respuesta = _respuesta_poll_eventos_cufe(
                        peticion_id=peticion_id,
                        estado_peticion=estado_peticion,
                        cufe=cufe,
                        request=request,
                        mapear_codigo_fn=mapear,
                    )
                    if respuesta is not None:
                        return respuesta
                except Exception:
                    pass

                time.sleep(poll_interval)
                waited += poll_interval

            return _respuesta_202_consulta_eventos_cufe_pendiente(
                peticion_id=peticion_id,
                result=result,
                cufe=cufe,
                documento_id_consulta=documento_id_consulta,
            )
        except (FaclatamError, FaclatamValidationError) as e:
            detalle = {}
            if hasattr(e, "detail"):
                detalle = e.detail
            elif hasattr(e, "mensaje"):
                detalle = {"mensaje": e.mensaje}
            return Response(
                {"mensaje": str(e), "solucion": "", "detalle": detalle},
                status=status.HTTP_400_BAD_REQUEST,
            )
        except Exception as e:
            logger.error(
                f"Error al consultar eventos por CUFE: {str(e)}", exc_info=True
            )
            return Response(
                {"mensaje": f"Error al consultar eventos: {str(e)}", "solucion": ""},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR,
            )

    def _mapear_codigo_dian_a_tipo_evento(self, dian_code: str) -> int:
        """
        Mapea código DIAN a tipo de evento interno.
        """
        from ewoa.inventory.models.evento_documento_electronico import (
            TipoEventoDianChoices,
        )

        mapeo = {
            "030": TipoEventoDianChoices.ACUSE_RECIBIDO,
            "031": TipoEventoDianChoices.RECLAMO,
            "032": TipoEventoDianChoices.RECIBO_BIEN,
            "033": TipoEventoDianChoices.ACEPTACION_EXPRESA,
            "034": TipoEventoDianChoices.ACEPTACION_TACITA,
        }
        return mapeo.get(dian_code, 0)

    @action(
        detail=False,
        methods=["post"],
        permission_classes=[
            get_dynamic_permissions(["inventory.add_documento"], methods=["POST"])
        ],
        url_path="crear-desde-xml",
        parser_classes=[MultiPartParser, FormParser],
    )
    def crear_desde_xml(self, request):
        """
        Crear documento (cabecera) desde archivo XML.
        """
        try:
            archivo, error_resp = _archivo_xml_request_o_error(request)
            if error_resp is not None:
                return error_resp

            tipo_documento_id, error_resp = _tipo_documento_id_requerido_desde_data(
                request.data
            )
            if error_resp is not None:
                return error_resp

            prefijo = request.data.get("prefijo") or None
            bodega_id, error_resp = _bodega_id_opcional_desde_data(request.data)
            if error_resp is not None:
                return error_resp

            result = DocumentoDesdeXmlService.crear_documento_desde_xml(
                user=request.user,
                archivo=archivo,
                tipo_documento_id=tipo_documento_id,
                prefijo=prefijo,
                bodega_id=bodega_id,
            )
            return Response(result, status=status.HTTP_201_CREATED)
        except (TerceroNoExisteError, DocumentoDesdeXmlError) as e:
            return Response(e.detail, status=e.status_code)
        except (
            DocumentoPermissionError,
            DocumentoRequiredFieldError,
            DocumentoAlreadyExistsError,
            DocumentoCreateError,
            DocumentoNoResolucionError,
            ConsecutivoNoExisteError,
            ConsecutivoFueraDeRangoError,
            ConsecutivoResolucionVencidaError,
            ConsecutivoCreateError,
            PeriodoClosedError,
            TipoDocumentoInactiveError,
            TipoOperacionDianRequiredError,
            MotivoNotaDianRequiredError,
            DocumentoTipoDocumentoNoPermitidoUsuarioError,
        ) as e:
            return Response(e.detail, status=e.status_code)
        except ValueError as e:
            return Response(
                {"mensaje": str(e), "solucion": ""},
                status=status.HTTP_400_BAD_REQUEST,
            )

    @action(
        detail=False,
        methods=["post"],
        permission_classes=[
            get_dynamic_permissions(["inventory.add_documento"], methods=["POST"])
        ],
        url_path="procesar-xml-compra",
        parser_classes=[MultiPartParser, FormParser],
    )
    def procesar_xml_compra(self, request):
        """
        Preview XML compra: cabecera + ítems + estado de mapeo (no crea factura).
        """
        try:
            archivo, error_resp = _archivo_xml_request_o_error(request)
            if error_resp is not None:
                return error_resp

            tipo_documento_id, error_resp = _tipo_documento_id_opcional_desde_data(
                request.data
            )
            if error_resp is not None:
                return error_resp

            result = DocumentoDesdeXmlService.procesar_xml_compra(
                user=request.user,
                archivo=archivo,
                tipo_documento_id=tipo_documento_id,
            )
            return Response(result, status=status.HTTP_200_OK)
        except (TerceroNoExisteError, DocumentoDesdeXmlError) as e:
            return Response(e.detail, status=e.status_code)
        except ValueError as e:
            return Response(
                {"mensaje": str(e), "solucion": ""},
                status=status.HTTP_400_BAD_REQUEST,
            )

    @action(
        detail=False,
        methods=["post"],
        permission_classes=[
            get_dynamic_permissions(["inventory.add_documento"], methods=["POST"])
        ],
        url_path="confirmar-xml-compra",
        parser_classes=[MultiPartParser, FormParser],
    )
    def confirmar_xml_compra(self, request):
        """
        Crea FC de compra con cabecera + ítems desde XML (mapeos previos u overrides).
        """
        try:
            archivo, error_resp = _archivo_xml_request_o_error(request)
            if error_resp is not None:
                return error_resp

            tipo_documento_id, error_resp = _tipo_documento_id_requerido_desde_data(
                request.data
            )
            if error_resp is not None:
                return error_resp

            prefijo = request.data.get("prefijo") or None
            bodega_id, error_resp = _bodega_id_opcional_desde_data(request.data)
            if error_resp is not None:
                return error_resp

            overrides = DocumentoDesdeXmlService.parsear_overrides_mapeo(
                request.data.get("mapeos")
            )
            result = DocumentoDesdeXmlService.confirmar_xml_compra(
                user=request.user,
                archivo=archivo,
                tipo_documento_id=tipo_documento_id,
                prefijo=prefijo,
                bodega_id=bodega_id,
                overrides=overrides,
            )
            return Response(result, status=status.HTTP_201_CREATED)
        except (TerceroNoExisteError, DocumentoDesdeXmlError) as e:
            return Response(e.detail, status=e.status_code)
        except (
            DocumentoPermissionError,
            DocumentoRequiredFieldError,
            DocumentoAlreadyExistsError,
            DocumentoCreateError,
            DocumentoNoResolucionError,
            ConsecutivoNoExisteError,
            ConsecutivoFueraDeRangoError,
            ConsecutivoResolucionVencidaError,
            ConsecutivoCreateError,
            PeriodoClosedError,
            TipoDocumentoInactiveError,
            TipoOperacionDianRequiredError,
            MotivoNotaDianRequiredError,
            DocumentoTipoDocumentoNoPermitidoUsuarioError,
            DocumentoItemCreateError,
            DocumentoItemPermissionError,
        ) as e:
            return Response(e.detail, status=e.status_code)
        except ValueError as e:
            return Response(
                {"mensaje": str(e), "solucion": ""},
                status=status.HTTP_400_BAD_REQUEST,
            )

    @action(
        detail=True,
        methods=["post"],
        permission_classes=[
            get_dynamic_permissions(
                ["inventory.add_documento", "inventory.add_documentoitem"],
                methods=["POST"],
            )
        ],
        url_path="importar-items-xml",
        parser_classes=[MultiPartParser, FormParser],
    )
    def importar_items_xml(self, request, pk=None):
        """
        Importa ítems del XML a una FC existente (en edición).
        """
        try:
            archivo = request.FILES.get("archivo") or (
                request.FILES.get("file")
                or (list(request.FILES.values())[0] if request.FILES else None)
            )
            if not archivo:
                return Response(
                    {"mensaje": "Debe enviar un archivo .xml o .zip", "solucion": ""},
                    status=status.HTTP_400_BAD_REQUEST,
                )

            bodega_id = request.data.get("bodega_id") or request.data.get("bodega")
            if bodega_id in ("", None):
                bodega_id = None
            else:
                try:
                    bodega_id = int(bodega_id)
                except (TypeError, ValueError):
                    return Response(
                        {
                            "mensaje": "bodega_id inválido",
                            "solucion": "Envíe un entero o omita el campo.",
                        },
                        status=status.HTTP_400_BAD_REQUEST,
                    )

            overrides = DocumentoDesdeXmlService.parsear_overrides_mapeo(
                request.data.get("mapeos")
            )
            result = DocumentoDesdeXmlService.importar_items_xml_a_documento(
                user=request.user,
                documento_id=int(pk),
                archivo=archivo,
                bodega_id=bodega_id,
                overrides=overrides,
            )
            return Response(result, status=status.HTTP_200_OK)
        except (TerceroNoExisteError, DocumentoDesdeXmlError) as e:
            return Response(e.detail, status=e.status_code)
        except (
            DocumentoItemCreateError,
            DocumentoItemPermissionError,
        ) as e:
            return Response(e.detail, status=e.status_code)
        except ValueError as e:
            return Response(
                {"mensaje": str(e), "solucion": ""},
                status=status.HTTP_400_BAD_REQUEST,
            )

    @action(
        detail=False,
        methods=["put"],
        permission_classes=[
            get_dynamic_permissions(["inventory.change_documento"], methods=["PUT"])
        ],
        url_path="adjunto/(?P<adjunto_id>[^/.]+)",
    )
    def actualizar_adjunto(self, request, adjunto_id=None):
        """
        Actualizar datos de un adjunto.
        """
        try:
            result = DocumentoAdjuntoService.actualizar_adjunto(
                user=request.user,
                adjunto_id=int(adjunto_id),
                data=request.data,
                request=request,
            )
            return Response(result, status=status.HTTP_200_OK)
        except (
            AdjuntoPermissionError,
            AdjuntoNotFoundError,
            DocumentoNotFoundError,
            DocumentoAnuladoError,
            DocumentoEstadoEdicionCerradaError,
        ) as e:
            return Response(e.detail, status=e.status_code)

    @action(
        detail=False,
        methods=["delete"],
        permission_classes=[
            get_dynamic_permissions(["inventory.change_documento"], methods=["DELETE"])
        ],
        url_path="adjunto-eliminar/(?P<adjunto_id>[^/.]+)",
    )
    def eliminar_adjunto(self, request, adjunto_id=None):
        """
        Eliminar un adjunto.
        """
        try:
            result = DocumentoAdjuntoService.eliminar_adjunto(
                user=request.user, adjunto_id=int(adjunto_id), request=request
            )
            return Response(result, status=status.HTTP_200_OK)
        except (
            AdjuntoPermissionError,
            AdjuntoNotFoundError,
            DocumentoNotFoundError,
            DocumentoAnuladoError,
            DocumentoEstadoEdicionCerradaError,
        ) as e:
            return Response(e.detail, status=e.status_code)

    @action(
        detail=False,
        methods=["get"],
        permission_classes=[
            get_dynamic_permissions(["inventory.view_documento"], methods=["GET"])
        ],
        url_path="adjunto-obtener",
    )
    def obtener_adjuntos(self, request):
        """
        Obtener adjuntos de un documento.
        """
        try:
            documento_id = request.query_params.get("documento")
            if not documento_id:
                raise AdjuntoRequiredFieldError(campo="documento")

            result = DocumentoAdjuntoService.obtener_adjuntos_documento(
                user=request.user, documento_id=int(documento_id)
            )
            return Response(result, status=status.HTTP_200_OK)
        except (
            AdjuntoPermissionError,
            AdjuntoRequiredFieldError,
            DocumentoNotFoundError,
        ) as e:
            return Response(e.detail, status=e.status_code)

    @action(
        detail=False,
        methods=["get"],
        permission_classes=[
            get_dynamic_permissions(["inventory.view_documento"], methods=["GET"])
        ],
        url_path="adjunto-descargar/(?P<adjunto_id>[^/.]+)",
    )
    def descargar_adjunto(self, request, adjunto_id=None):
        """
        Descargar un adjunto.
        """
        try:
            file_buffer, filename, content_type = (
                DocumentoAdjuntoService.descargar_adjunto(
                    user=request.user, adjunto_id=int(adjunto_id)
                )
            )

            response = FileResponse(
                file_buffer, content_type=content_type, as_attachment=True
            )
            response["Content-Disposition"] = f'attachment; filename="{filename}"'
            return response
        except (AdjuntoPermissionError, AdjuntoNotFoundError) as e:
            return Response(e.detail, status=e.status_code)

    @action(
        detail=True,
        methods=["post"],
        permission_classes=[
            get_dynamic_permissions(["inventory.change_documento"], methods=["POST"])
        ],
        url_path="registrar_aiu",
    )
    def registrar_aiu(self, request, pk=None):
        """
        Registrar AIU a un documento.
        """
        try:
            contrato_id = request.data.get("contrato")
            if not contrato_id:
                raise DocumentoRequiredFieldError(campo="contrato")

            # Validar que contrato_id sea un entero válido
            try:
                contrato_id_int = int(contrato_id)
            except (ValueError, TypeError):
                raise DocumentoRequiredFieldError(campo="contrato")

            # Validar que pk sea un entero válido
            try:
                documento_id_int = int(pk)
            except (ValueError, TypeError):
                raise DocumentoNotFoundError()

            result = DocumentoAiuService.registrar_aiu(
                user=request.user,
                documento_id=documento_id_int,
                contrato_id=contrato_id_int,
                request=request,
            )
            return Response(result, status=status.HTTP_201_CREATED)
        except (
            DocumentoPermissionError,
            DocumentoRequiredFieldError,
            DocumentoNotFoundError,
            DocumentoAnuladoError,
            DocumentoEstadoEdicionCerradaError,
            TerceroContratoNotFoundError,
            TerceroContratoInactiveError,
            TerceroContratoInvalidDataError,
            DocumentoItemAiuError,
        ) as e:
            return Response(e.detail, status=e.status_code)

    @action(
        detail=True,
        methods=["delete"],
        permission_classes=[
            get_dynamic_permissions(["inventory.change_documento"], methods=["DELETE"])
        ],
        url_path="eliminar_aiu",
    )
    def eliminar_aiu(self, request, pk=None):
        """
        Eliminar AIU de un documento.
        """
        try:
            # Validar que pk sea un entero válido
            try:
                documento_id_int = int(pk)
            except (ValueError, TypeError):
                raise DocumentoNotFoundError()

            result = DocumentoAiuService.eliminar_aiu(
                user=request.user, documento_id=documento_id_int, request=request
            )
            return Response(result, status=status.HTTP_200_OK)
        except (
            DocumentoPermissionError,
            DocumentoNotFoundError,
            DocumentoAnuladoError,
            DocumentoEstadoEdicionCerradaError,
            DocumentoItemAiuError,
            PeriodoClosedError,
        ) as e:
            return Response(e.detail, status=e.status_code)

    @action(
        detail=True,
        methods=["post"],
        permission_classes=[
            get_dynamic_permissions(["inventory.change_documento"], methods=["POST"])
        ],
        url_path="exportacion-data",
    )
    def exportacion_data(self, request, pk=None):
        """
        Registrar información de exportación de un documento.
        """
        try:
            # Validar que pk sea un entero válido
            try:
                documento_id_int = int(pk)
            except (ValueError, TypeError):
                raise DocumentoNotFoundError()

            result = DocumentoExportacionService.registrar_exportacion(
                user=request.user, documento_id=documento_id_int, data=request.data
            )
            return Response(result, status=status.HTTP_200_OK)
        except (
            DocumentoPermissionError,
            DocumentoNotFoundError,
            DocumentoRequiredFieldError,
            DocumentoInvalidDataError,
        ) as e:
            return Response(e.detail, status=e.status_code)

    @action(
        detail=False,
        methods=["get"],
        permission_classes=[
            get_dynamic_permissions(["inventory.view_documento"], methods=["GET"])
        ],
        url_path="movimientos",
    )
    def movimientos(self, request):
        """
        Consultar movimientos de documentos de inventario (Auxiliar) paginados.
        """
        try:
            parametros = DocumentoMovimientoService._validar_y_convertir_parametros(
                request
            )

            queryset = DocumentoMovimientoService.consultar_movimientos_queryset(
                user=request.user,
                **parametros,
            )

            page = self.paginate_queryset(queryset)
            if page is not None:
                serializer = DocumentoMovimientoSerializer(page, many=True)
                return self.get_paginated_response(serializer.data)

            serializer = DocumentoMovimientoSerializer(queryset, many=True)
            return Response(
                {"message": "Resultado Consulta Movimiento", "data": serializer.data},
                status=status.HTTP_200_OK,
            )

        except (
            DocumentoPermissionError,
            DocumentoRequiredFieldError,
            DocumentoInvalidDataError,
        ) as e:
            return Response(e.detail, status=e.status_code)

    @action(
        detail=True,
        methods=["get"],
        permission_classes=[
            get_dynamic_permissions(["inventory.view_documento"], methods=["GET"])
        ],
        url_path="informacion-data-exportacion",
    )
    def informacion_data_exportacion(self, request, pk=None):
        """
        Consultar información de exportación de un documento.
        """
        try:
            result = DocumentoExportacionService.consultar_informacion_exportacion(
                user=request.user, documento_id=pk
            )
            return Response(result, status=status.HTTP_200_OK)
        except (
            DocumentoPermissionError,
            DocumentoNotFoundError,
            DocumentoInvalidDataError,
        ) as e:
            return Response(e.detail, status=e.status_code)

    @action(
        detail=False,
        methods=["get"],
        permission_classes=[
            get_dynamic_permissions(["inventory.view_documento"], methods=["GET"])
        ],
        url_path="listar-envio-masivo",
    )
    def listar_envio_masivo(self, request):
        """
        Listar documentos electrónicos para envío masivo con filtros.
        """
        fecha_desde = request.query_params.get("fecha_desde")
        fecha_hasta = request.query_params.get("fecha_hasta")
        estado = request.query_params.get("estado", "todos")
        tipo_documento_ids_param = request.query_params.get("tipo_documento_ids")

        if not fecha_desde or not fecha_hasta:
            return Response(
                {
                    "message": "fecha_desde y fecha_hasta son requeridos",
                    "errors": [
                        {
                            "code": "DOCINV_ENVIO_MASIVO_001",
                            "message": "Debe proporcionar fecha_desde y fecha_hasta.",
                            "field": "filtros",
                        }
                    ],
                },
                status=status.HTTP_400_BAD_REQUEST,
            )

        queryset = (
            Documento.objects.filter(
                tipo_de_documento__es_documento_electronico=True,
                anulado=False,
                fecha__gte=fecha_desde,
                fecha__lte=fecha_hasta,
            )
            .filter(documentos_electronicos__isnull=False)
            .select_related("tercero", "tipo_de_documento")
            .prefetch_related("documentos_electronicos")
            .distinct()
        )

        if tipo_documento_ids_param:
            try:
                ids = [
                    int(x.strip())
                    for x in tipo_documento_ids_param.split(",")
                    if x.strip()
                ]
                if ids:
                    queryset = queryset.filter(tipo_de_documento_id__in=ids)
            except ValueError:
                pass

        estado_map = {
            "todos": [
                EstadoEnvioChoices.SIN_ENVIAR,
                EstadoEnvioChoices.ENVIANDO,
                EstadoEnvioChoices.ENVIADO,
                EstadoEnvioChoices.ERROR,
            ],
            "pendiente": [EstadoEnvioChoices.SIN_ENVIAR, EstadoEnvioChoices.ENVIANDO],
            "error": [EstadoEnvioChoices.ERROR],
        }
        estados_filtro = estado_map.get(estado.lower(), estado_map["todos"])
        queryset = queryset.filter(
            documentos_electronicos__estado_envio__in=estados_filtro
        ).distinct()

        resultados = []
        for doc in queryset.order_by("-fecha", "-numero_documento"):
            doc_electronico = next(iter(doc.documentos_electronicos.all()), None)
            if not doc_electronico:
                continue
            puede_enviar = doc_electronico.estado_envio in [
                EstadoEnvioChoices.SIN_ENVIAR,
                EstadoEnvioChoices.ENVIANDO,
                EstadoEnvioChoices.ERROR,
            ]
            resultados.append(
                {
                    "id": doc.id,
                    "prefijo": doc.prefijo or "",
                    "numero_documento": (
                        str(doc.numero_documento) if doc.numero_documento else ""
                    ),
                    "fecha": doc.fecha.isoformat() if doc.fecha else None,
                    "tercero_nit": doc.tercero.identificacion if doc.tercero else "",
                    "tercero_nombre": (
                        doc.tercero.nombre_persona_o_empresa if doc.tercero else ""
                    ),
                    "tot_gran_total": (
                        str(doc.tot_gran_total) if doc.tot_gran_total else "0"
                    ),
                    "estado_envio": EstadoEnvioChoices(
                        doc_electronico.estado_envio
                    ).label,
                    "response_resultado": doc_electronico.response_resultado or "",
                    "puede_enviar": puede_enviar,
                }
            )

        return Response({"data": resultados}, status=status.HTTP_200_OK)

    @action(
        detail=False,
        methods=["post"],
        permission_classes=[
            get_dynamic_permissions(["inventory.change_documento"], methods=["POST"]),
            CertificadoDigitalVigentePermission,
            EmpresaHabilitadaDianPermission,
        ],
        url_path="enviar-masivo",
    )
    def enviar_masivo(self, request):
        """
        Enviar múltiples documentos a facturación electrónica.
        """
        documento_ids = request.data.get("documento_ids", [])
        if not documento_ids or not isinstance(documento_ids, list):
            return Response(
                {
                    "message": "documento_ids es requerido y debe ser una lista",
                    "errors": [
                        {
                            "code": "DOCINV_ENVIO_MASIVO_002",
                            "message": (
                                "Debe proporcionar documento_ids como " "lista de IDs."
                            ),
                            "field": "documento_ids",
                        }
                    ],
                },
                status=status.HTTP_400_BAD_REQUEST,
            )

        db_name = (
            get_company_db_name(getattr(request.user, "empresa_id", None)) or "default"
        )
        totales = obtener_totales_folios(db_name)
        if totales.folios_disponibles < len(documento_ids):
            return Response(
                DocumentoElectronicoFoliosInsuficientesError(
                    disponibles=totales.folios_disponibles,
                    solicitados=len(documento_ids),
                ).detail,
                status=status.HTTP_400_BAD_REQUEST,
            )

        enviados = []
        errores = []

        for doc_id in documento_ids:
            try:
                doc_id = int(doc_id)
            except (ValueError, TypeError):
                errores.append(
                    {
                        "documento_id": doc_id,
                        "error": "ID inválido",
                        "code": "INVALID_ID",
                    }
                )
                continue

            try:
                enviado, error_item = _enviar_un_documento_masivo_electronico(
                    request, doc_id, db_name
                )
                if error_item:
                    errores.append(error_item)
                    continue
                enviados.append(enviado)
            except (
                DocumentoPermissionError,
                DocumentoNotFoundError,
                DocumentoElectronicoNoElectronicoError,
                DocumentoElectronicoAnuladoError,
                DocumentoElectronicoNoPagadoError,
                DocumentoElectronicoSinItemsError,
                DocumentoElectronicoNoExisteError,
                DocumentoElectronicoEstadoInvalidoError,
                DocumentoElectronicoFacturaOrigenNoExisteError,
                DocumentoElectronicoFacturaOrigenAnuladaError,
                DocumentoElectronicoFacturaOrigenNoEnviadaError,
                DocumentoElectronicoResolucionNoEncontradaError,
                DocumentoElectronicoClaseNoSoportadaError,
                DocumentoElectronicoSinFoliosDisponiblesError,
                FaclatamDocumentoNotFoundError,
                FaclatamValidationError,
                FaclatamError,
            ) as e:
                errores.append(_error_item_envio_masivo_desde_excepcion(doc_id, e))
            except Exception as e:
                logger.exception(
                    "Error inesperado al enviar documento %s: %s", doc_id, e
                )
                errores.append(
                    {
                        "documento_id": doc_id,
                        "error": str(e),
                        "code": "DOC_ELEC_000",
                    }
                )

        _enriquecer_errores_envio_masivo_con_prefijo(self, errores)

        totales = obtener_totales_folios(db_name)
        just_used_last = totales.folios_disponibles == 0
        return Response(
            {
                "enviados": enviados,
                "errores": errores,
                "total_enviados": len(enviados),
                "total_errores": len(errores),
                "avisos_folios": obtener_avisos_folios(
                    db_name, just_used_last_folio=just_used_last
                ),
            },
            status=status.HTTP_200_OK,
        )

    @action(
        detail=False,
        methods=["post"],
        permission_classes=[
            get_dynamic_permissions(["inventory.change_documento"], methods=["POST"])
        ],
        url_path="actualizar-fecha-masivo",
    )
    def actualizar_fecha_masivo(self, request):
        """
        Actualizar fecha de múltiples documentos electrónicos (solo pendiente/error).
        """
        from datetime import datetime

        documento_ids = request.data.get("documento_ids", [])
        fecha_nueva_str = request.data.get("fecha_nueva")
        fecha_consulta_desde_str = request.data.get("fecha_consulta_desde")

        if not documento_ids or not isinstance(documento_ids, list):
            return Response(
                {
                    "message": "documento_ids es requerido y debe ser una lista",
                    "errors": [
                        {
                            "code": "DOCINV_ACTUALIZAR_FECHA_001",
                            "message": (
                                "Debe proporcionar documento_ids como " "lista de IDs."
                            ),
                            "field": "documento_ids",
                        }
                    ],
                },
                status=status.HTTP_400_BAD_REQUEST,
            )

        if not fecha_nueva_str:
            return Response(
                {
                    "message": "fecha_nueva es requerida",
                    "errors": [
                        {
                            "code": "DOCINV_ACTUALIZAR_FECHA_002",
                            "message": "Debe proporcionar fecha_nueva.",
                            "field": "fecha_nueva",
                        }
                    ],
                },
                status=status.HTTP_400_BAD_REQUEST,
            )

        if not fecha_consulta_desde_str:
            return Response(
                {
                    "message": "fecha_consulta_desde es requerida",
                    "errors": [
                        {
                            "code": "DOCINV_ACTUALIZAR_FECHA_003",
                            "message": "Debe proporcionar fecha_consulta_desde.",
                            "field": "fecha_consulta_desde",
                        }
                    ],
                },
                status=status.HTTP_400_BAD_REQUEST,
            )

        try:
            fecha_nueva = datetime.strptime(fecha_nueva_str, "%Y-%m-%d").date()
        except (ValueError, TypeError):
            return Response(
                {
                    "message": "fecha_nueva tiene formato inválido",
                    "errors": [
                        {
                            "code": "DOCINV_ACTUALIZAR_FECHA_004",
                            "message": "fecha_nueva debe estar en formato YYYY-MM-DD.",
                            "field": "fecha_nueva",
                        }
                    ],
                },
                status=status.HTTP_400_BAD_REQUEST,
            )

        try:
            fecha_consulta_desde = datetime.strptime(
                fecha_consulta_desde_str, "%Y-%m-%d"
            ).date()
        except (ValueError, TypeError):
            return Response(
                {
                    "message": "fecha_consulta_desde tiene formato inválido",
                    "errors": [
                        {
                            "code": "DOCINV_ACTUALIZAR_FECHA_005",
                            "message": (
                                "fecha_consulta_desde debe estar en "
                                "formato YYYY-MM-DD."
                            ),
                            "field": "fecha_consulta_desde",
                        }
                    ],
                },
                status=status.HTTP_400_BAD_REQUEST,
            )

        if (
            fecha_nueva.year != fecha_consulta_desde.year
            or fecha_nueva.month != fecha_consulta_desde.month
        ):
            return Response(
                {
                    "message": (
                        "fecha_nueva debe estar en el mismo mes que "
                        "fecha_consulta_desde"
                    ),
                    "errors": [
                        {
                            "code": "DOCINV_ACTUALIZAR_FECHA_006",
                            "message": (
                                "La fecha a asignar debe ser del mismo mes "
                                "que se está consultando."
                            ),
                            "field": "fecha_nueva",
                        }
                    ],
                },
                status=status.HTTP_400_BAD_REQUEST,
            )

        estados_permitidos = [
            EstadoEnvioChoices.SIN_ENVIAR,
            EstadoEnvioChoices.ENVIANDO,
            EstadoEnvioChoices.ERROR,
        ]

        actualizados = []
        errores = []

        for doc_id in documento_ids:
            try:
                doc_id = int(doc_id)
            except (ValueError, TypeError):
                errores.append(
                    {
                        "documento_id": doc_id,
                        "error": "ID inválido",
                        "code": "INVALID_ID",
                    }
                )
                continue

            try:
                doc = (
                    Documento.objects.select_related("tercero")
                    .prefetch_related("documentos_electronicos")
                    .get(
                        id=doc_id,
                        anulado=False,
                        tipo_de_documento__es_documento_electronico=True,
                    )
                )
            except Documento.DoesNotExist:
                errores.append(
                    {
                        "documento_id": doc_id,
                        "error": "Documento no encontrado o no aplica",
                        "code": "DOC_NOT_FOUND",
                    }
                )
                continue

            doc_electronico = next(iter(doc.documentos_electronicos.all()), None)
            if not doc_electronico:
                errores.append(
                    {
                        "documento_id": doc_id,
                        "error": "Documento no tiene facturación electrónica",
                        "code": "NO_DOC_ELEC",
                    }
                )
                continue

            if doc_electronico.estado_envio not in estados_permitidos:
                errores.append(
                    {
                        "documento_id": doc_id,
                        "error": (
                            "Solo se pueden actualizar documentos en "
                            "estado Pendiente o Error"
                        ),
                        "code": "ESTADO_INVALIDO",
                    }
                )
                continue

            try:
                doc.fecha = fecha_nueva
                doc.save()

                actualizados.append(
                    {
                        "documento_id": doc_id,
                        "prefijo": doc.prefijo or "",
                        "numero": str(doc.numero_documento or ""),
                    }
                )
            except Exception as e:
                logger.exception(
                    "Error inesperado al actualizar fecha documento %s: %s", doc_id, e
                )
                errores.append(
                    {
                        "documento_id": doc_id,
                        "error": str(e),
                        "code": "DOC_ACTUALIZAR_FECHA_000",
                    }
                )

        return Response(
            {
                "actualizados": actualizados,
                "errores": errores,
                "total_actualizados": len(actualizados),
                "total_errores": len(errores),
            },
            status=status.HTTP_200_OK,
        )

    @action(
        detail=True,
        methods=["post"],
        permission_classes=[
            get_dynamic_permissions(["inventory.change_documento"], methods=["POST"]),
            PlanActivoPermission,
            FacturacionPlanPermission,
            CertificadoDigitalVigentePermission,
            EmpresaHabilitadaDianPermission,
        ],
        url_path="enviar-facturacion-electronica",
    )
    def enviar_facturacion_electronica(self, request, pk=None):
        """Enviar facturación electrónica de un documento.

        La restricción de plan de prueba (trial) se aplica por permisos:
        PlanActivoPermission + FacturacionPlanPermission. Si el plan es trial, no se
        llega aquí (403 con is_plan_error).
        """
        try:
            # Validar documento y obtener instancias
            documento_obj, documento_electronico = (
                DocumentoElectronicoService.validar_documento_para_envio(
                    request.user, pk
                )
            )

            db_name = (
                get_company_db_name(getattr(request.user, "empresa_id", None))
                or "default"
            )

            _asignar_proximo_inc_folio_o_error(documento_electronico, db_name)

            servicio = DocumentoElectronicoService(documento_obj, documento_electronico)
            datos_factura = servicio.cargar_datos_para_envio()

            clase_doc = documento_obj.tipo_de_documento.clase_documento
            endpoint = _faclatam_endpoint_por_clase_documento(clase_doc)

            service = FaclatamService()
            result = service.enviar_peticion(
                documento_id=int(pk),
                payload=datos_factura,
                endpoint=endpoint,
                user=request.user,
            )
            documento_electronico.estado_envio = EstadoEnvioChoices.ENVIANDO
            documento_electronico.save()
            totales = obtener_totales_folios(db_name)
            just_used_last = totales.folios_disponibles == 0
            if isinstance(result, dict):
                result["avisos_folios"] = obtener_avisos_folios(
                    db_name, just_used_last_folio=just_used_last
                )
            else:
                result = {
                    "data": result,
                    "avisos_folios": obtener_avisos_folios(
                        db_name, just_used_last_folio=just_used_last
                    ),
                }
            return Response(result, status=status.HTTP_202_ACCEPTED)

        except (
            DocumentoPermissionError,
            DocumentoNotFoundError,
            DocumentoElectronicoNoElectronicoError,
            DocumentoElectronicoAnuladoError,
            DocumentoElectronicoNoPagadoError,
            DocumentoElectronicoSinItemsError,
            DocumentoElectronicoNoExisteError,
            DocumentoElectronicoEstadoInvalidoError,
            DocumentoElectronicoFacturaOrigenNoExisteError,
            DocumentoElectronicoFacturaOrigenAnuladaError,
            DocumentoElectronicoFacturaOrigenNoEnviadaError,
            DocumentoElectronicoResolucionNoEncontradaError,
            DocumentoElectronicoClaseNoSoportadaError,
            DocumentoElectronicoSinFoliosDisponiblesError,
        ) as e:
            return Response(e.detail, status=e.status_code)
        except (
            FaclatamDocumentoNotFoundError,
            FaclatamValidationError,
        ) as e:
            return Response(e.detail, status=e.status_code)
        except FaclatamError as e:
            return Response(e.detail, status=e.status_code)
        except Exception as e:
            logger.error(
                "Error inesperado al enviar facturación electrónica: %s", str(e)
            )
            import traceback

            logger.error(traceback.format_exc())
            return Response(
                {
                    "message": f"Error inesperado: {str(e)}",
                    "errors": [
                        {"code": "DOC_ELEC_000", "message": str(e), "field": "general"}
                    ],
                },
                status=status.HTTP_500_INTERNAL_SERVER_ERROR,
            )

    @action(
        detail=True,
        methods=["post"],
        permission_classes=[
            get_dynamic_permissions(["inventory.change_documento"], methods=["POST"]),
            CertificadoDigitalVigentePermission,
            EmpresaHabilitadaDianPermission,
        ],
        url_path="evento-doc-electronico",
    )
    def evento_doc_electronico(self, request, pk=None):
        """
        Enviar eventos electrónicos DIAN asociados a un documento electrónico.
        """
        from ewoa.inventory.errors.errores_evento_documento_electronico import (
            EventoDocumentoElectronicoError,
        )
        from ewoa.inventory.models.evento_documento_electronico import (
            TipoEventoDianChoices,
        )
        from ewoa.inventory.serializers.evento_documento_electronico import (
            EventoDocElectronicoRequestSerializer,
        )
        from ewoa.inventory.services.evento_documento_electronico_service import (
            EventoDocumentoElectronicoService,
        )

        # Validar que el documento existe y pertenece al queryset (empresa/permisos)
        documento = self.get_object()

        serializer = EventoDocElectronicoRequestSerializer(data=request.data)
        if not serializer.is_valid():
            return Response(
                {
                    "message": "Error de validación",
                    "errors": serializer.errors,
                },
                status=status.HTTP_400_BAD_REQUEST,
            )

        eventos = serializer.validated_data.get("eventos", [])
        tiene_acuse_recibido = any(
            int(e.get("tipo", 0)) == TipoEventoDianChoices.ACUSE_RECIBIDO
            for e in eventos
        )
        if tiene_acuse_recibido:
            db_name = (
                get_company_db_name(getattr(request.user, "empresa_id", None))
                or "default"
            )
            totales = obtener_totales_folios(db_name)
            if totales.folios_disponibles < 1:
                return Response(
                    DocumentoElectronicoSinFoliosDisponiblesError().detail,
                    status=status.HTTP_400_BAD_REQUEST,
                )

        try:
            service = EventoDocumentoElectronicoService(
                documento_id=documento.id, user=request.user
            )
            usar_xml = serializer.validated_data.get("usar_xml", False)
            result = service.enviar_eventos(
                eventos=serializer.validated_data["eventos"], usar_xml=usar_xml
            )
        except EventoDocumentoElectronicoError as e:
            return Response(e.detail, status=e.status_code)
        except (ValueError, TypeError) as e:
            return Response(
                {
                    "message": "Parámetros inválidos",
                    "errors": [{"code": "INVALID_INPUT", "message": str(e)}],
                },
                status=status.HTTP_400_BAD_REQUEST,
            )

        if result["errores"]:
            first_error = result["errores"][0]
            return Response(
                {
                    "message": first_error.get("error", "Error al enviar eventos"),
                    "errors": result["errores"],
                    "enviados": result.get("enviados", []),
                    "data": result["data"],
                },
                status=status.HTTP_400_BAD_REQUEST,
            )

        db_name = (
            get_company_db_name(getattr(request.user, "empresa_id", None)) or "default"
        )
        totales = obtener_totales_folios(db_name)
        just_used_last = totales.folios_disponibles == 0
        return Response(
            {
                "message": "Evento enviado exitosamente",
                "data": {
                    **result["data"],
                    "enviados": result.get("enviados", []),
                },
                "avisos_folios": obtener_avisos_folios(
                    db_name, just_used_last_folio=just_used_last
                ),
            },
            status=status.HTTP_201_CREATED,
        )

    @action(
        detail=False,
        methods=["post"],
        permission_classes=[
            get_dynamic_permissions(["inventory.add_documento"], methods=["POST"])
        ],
        url_path="leer-factura",
        parser_classes=[MultiPartParser, FormParser],
    )
    def leer_factura(self, request):
        """Lee una factura de compra (foto o PDF) con IA y retorna datos pre-llenados.

        No crea ningún Documento ni DocumentoItem. Solo extrae y pre-llena. Consume 1
        cupo del límite mensual de lecturas configurado en ConfiguracionGeneral.
        """
        from ewoa.inventory.serializers.factura_lectura_serializer import (
            FacturaLecturaInputSerializer,
            FacturaLecturaOutputSerializer,
        )
        from ewoa.inventory.services.factura_lectura_ia_service import (
            FacturaCupoAgotadoError,
            FacturaLecturaError,
            FacturaLecturaIaService,
            FacturaLecturaInactivaError,
        )

        input_serializer = FacturaLecturaInputSerializer(data=request.data)
        if not input_serializer.is_valid():
            return Response(input_serializer.errors, status=status.HTTP_400_BAD_REQUEST)

        archivo = input_serializer.validated_data["archivo"]

        try:
            resultado = FacturaLecturaIaService.leer_factura(
                archivo=archivo,
                user=request.user,
            )
            return Response(
                FacturaLecturaOutputSerializer.from_resultado(resultado),
                status=status.HTTP_200_OK,
            )
        except FacturaCupoAgotadoError as exc:
            return Response(
                {
                    "mensaje": exc.mensaje,
                    "solucion": "Contacte al administrador para ampliar el límite.",
                },
                status=status.HTTP_429_TOO_MANY_REQUESTS,
            )
        except FacturaLecturaInactivaError as exc:
            return Response(
                {
                    "mensaje": exc.mensaje,
                    "solucion": (
                        "Contacte a soporte para activar la lectura de "
                        "facturas con IA."
                    ),
                },
                status=status.HTTP_403_FORBIDDEN,
            )
        except FacturaLecturaError as exc:
            return Response(
                {
                    "mensaje": exc.mensaje,
                    "solucion": "Verifique el archivo e intente de nuevo.",
                },
                status=status.HTTP_400_BAD_REQUEST,
            )
        except RuntimeError as exc:
            logger.error("Error en leer_factura: %s", exc)
            return Response(
                {
                    "mensaje": "No pudimos procesar el archivo en este momento.",
                    "solucion": (
                        "Intenta con una imagen (JPG o PNG). Si usas PDF y el error "
                        "continúa, contacta a soporte."
                    ),
                },
                status=status.HTTP_503_SERVICE_UNAVAILABLE,
            )
        except Exception:
            logger.exception("Error inesperado en leer_factura.")
            return Response(
                {
                    "mensaje": "No pudimos leer la factura.",
                    "solucion": (
                        "Intenta de nuevo en unos minutos o contacta a " "soporte."
                    ),
                },
                status=status.HTTP_500_INTERNAL_SERVER_ERROR,
            )


class DocumentoItemViewSet(SearchableMixin, CustomModelViewSet):
    serializer_class = DocumentoItemSerializer
    read_serializer_class = DocumentoItemReadSerializer
    queryset = DocumentoItem.objects.select_related(
        "documento",
        "bodega",
        "producto",
        "centro_costo",
        "tercero",
        "impuesto_iva",
        "impuesto_inc",
        "bodega_destino",
    ).all()
    permission_classes = [DjangoModelPermissions]
    filter_backends = (rf_filters.DjangoFilterBackend, OrderingFilter)
    pagination_class = CustomPageNumberPagination
    search_fields = ["numero_item"]
    import_model = ImportarInventoryDocumentoItem
    search_date_fields = ["created_at"]
    service_class = DocumentoItemService

    def get_serializer_class(self):
        if self.action in ["list", "retrieve"]:
            return self.read_serializer_class
        return self.serializer_class

    def list(self, request):
        """
        Obtener items de un documento específico o listar todos los items.
        """
        try:
            # Aceptar tanto 'documento' como 'documento_id' para compatibilidad
            documento_id = request.query_params.get(
                "documento_id"
            ) or request.query_params.get("documento")
            if documento_id:
                result = DocumentoItemService.get_items_by_documento(
                    user=request.user, documento_id=int(documento_id)
                )
            else:
                return super().list(request)
            return Response(result, status=status.HTTP_200_OK)
        except (DocumentoItemPermissionError, DocumentoItemNotFoundError) as e:
            return Response(e.detail, status=e.status_code)

    def retrieve(self, request, pk=None):
        try:
            result = DocumentoItemService.get_item_by_id(request.user, pk)
            return Response(result, status=status.HTTP_200_OK)
        except (DocumentoItemPermissionError, DocumentoItemNotFoundError) as e:
            return Response(e.detail, status=e.status_code)

    def create(self, request):
        try:
            logger.info(
                "[items-documento-inv] POST entrada | user_id=%s cantidad_request=%s "
                "producto_request=%s documento_request=%s payload=%s",
                getattr(request.user, "id", None),
                request.data.get("cantidad"),
                request.data.get("producto"),
                request.data.get("documento"),
                dict(request.data),
            )
            serializer = DocumentoItemSerializer(data=request.data)
            result = DocumentoItemService.crear_item(request.user, serializer)
            return Response(result, status=status.HTTP_201_CREATED)
        except (
            DocumentoItemPermissionError,
            DocumentoItemRequiredFieldError,
            DocumentoItemCreateError,
            DocumentoItemDescuentoRequeridoError,
            DocumentoItemDescuentoRestringidoError,
        ) as e:
            return Response(e.detail, status=e.status_code)

    def update(self, request, pk=None, partial=False):
        try:
            logger.info(
                "[items-documento-inv] PATCH/PUT entrada | item_id=%s "
                "partial=%s user_id=%s cantidad_request=%s "
                "producto_request=%s documento_request=%s payload=%s",
                pk,
                partial,
                getattr(request.user, "id", None),
                request.data.get("cantidad"),
                request.data.get("producto"),
                request.data.get("documento"),
                dict(request.data),
            )
            instance = self.get_object()
            serializer = DocumentoItemSerializer(
                instance, data=request.data, partial=partial
            )
            result = DocumentoItemService.update_item(request.user, pk, serializer)
            data_resp = result.get("data") if isinstance(result, dict) else {}
            logger.info(
                "[items-documento-inv] PATCH/PUT salida OK | item_id=%s "
                "cantidad_respuesta=%s producto_respuesta=%s documento_respuesta=%s",
                pk,
                data_resp.get("cantidad") if isinstance(data_resp, dict) else None,
                data_resp.get("producto") if isinstance(data_resp, dict) else None,
                data_resp.get("documento") if isinstance(data_resp, dict) else None,
            )
            return Response(result, status=status.HTTP_200_OK)
        except (
            DocumentoItemPermissionError,
            DocumentoItemItemNotFoundError,
            DocumentoItemRequiredFieldError,
            DocumentoItemCreateError,
        ) as e:
            return Response(e.detail, status=e.status_code)
        except DocumentoGeneracionError as e:
            return Response(e.detail, status=e.status_code)

    def destroy(self, request, pk=None):
        try:
            result = DocumentoItemService.delete_item(request.user, pk)
            return Response(result, status=status.HTTP_200_OK)
        except (
            DocumentoItemPermissionError,
            DocumentoItemItemNotFoundError,
            DocumentoItemInUseError,
            DocumentoGeneracionError,
        ) as e:
            return Response(e.detail, status=e.status_code)

    @action(
        detail=False,
        methods=["get"],
        permission_classes=[
            get_dynamic_permissions(["inventory.view_documentoitem"], methods=["GET"])
        ],
    )
    def exportar(self, request):
        return exportar_desde_request(
            request, DocumentoItem, tipo_export="excel", order_by="numero_item"
        )

    @action(
        detail=False,
        methods=["get"],
        permission_classes=[
            get_dynamic_permissions(["inventory.view_documentoitem"], methods=["GET"])
        ],
    )
    def imprimir(self, request):
        return exportar_desde_request(request, DocumentoItem, order_by="numero_item")

    @action(
        detail=False,
        methods=["get"],
        permission_classes=[
            get_dynamic_permissions(["inventory.view_documentoitem"], methods=["GET"])
        ],
    )
    def obtener_campos_importar(self, request):
        return self._get_campos_importar(request)

    @action(
        detail=False,
        methods=["get"],
        permission_classes=[
            get_dynamic_permissions(["inventory.view_documentoitem"], methods=["GET"])
        ],
    )
    def obtener_excel_base_importar(self, request):
        return self._get_excel_base_importar(request)

    @action(
        detail=False,
        methods=["post"],
        permission_classes=[
            get_dynamic_permissions(["inventory.add_documentoitem"], methods=["POST"])
        ],
    )
    def importar(self, request):
        return self._importar(request)


class SaldoProductoViewSet(CustomModelViewSet, SearchableMixin):
    serializer_class = SaldoProductoSerializer
    queryset = SaldoProducto.objects.select_related("producto", "bodega").all()
    search_fields = [
        "producto__descripcion",
        "bodega__descripcion",
    ]
    search_date_fields = ["created_at"]
    permission_classes = [DjangoModelPermissions]
    filter_backends = (rf_filters.DjangoFilterBackend, OrderingFilter)
    pagination_class = CustomPageNumberPagination
    pagination_class = CustomPageNumberPagination
    service_class = SaldoProductoService

    def list(self, request):
        try:
            SaldoProductoService.validate_permissions(request.user, "read")
            return super().list(request)
        except SaldoProductoPermissionError as e:
            return Response(e.detail, status=e.status_code)

    def retrieve(self, request, pk=None):
        try:
            SaldoProductoService.validate_permissions(request.user, "read")
            return super().retrieve(request, pk)
        except SaldoProductoPermissionError as e:
            return Response(e.detail, status=e.status_code)


class SaldoProductoLogViewSet(CustomModelViewSet, SearchableMixin):
    serializer_class = SaldoProductoLogSerializer
    queryset = SaldoProductoLog.objects.select_related(
        "documento_item", "documento", "producto", "bodega", "bodega_destino"
    ).all()
    search_fields = [
        "producto__descripcion",
        "bodega__descripcion",
        "documento__numero_documento",
        "accion",
        "contexto",
        "mensaje",
    ]
    search_date_fields = ["timestamp"]
    permission_classes = [DjangoModelPermissions]
    filter_backends = (rf_filters.DjangoFilterBackend, OrderingFilter)
    pagination_class = CustomPageNumberPagination
    service_class = SaldoProductoLogService

    def list(self, request):
        try:
            SaldoProductoLogService.validate_permissions(request.user, "read")
            return super().list(request)
        except SaldoProductoLogPermissionError as e:
            return Response(e.detail, status=e.status_code)

    def retrieve(self, request, pk=None):
        try:
            SaldoProductoLogService.validate_permissions(request.user, "read")
            return super().retrieve(request, pk)
        except SaldoProductoLogPermissionError as e:
            return Response(e.detail, status=e.status_code)


class TmpSaldosVerificacionViewSet(CustomModelViewSet, SearchableMixin):
    serializer_class = TmpSaldosVerificacionSerializer
    queryset = TmpSaldosVerificacion.objects.select_related(
        "usuario", "bodega", "producto"
    ).all()
    search_fields = [
        "producto__descripcion",
        "bodega__descripcion",
        "identificador",
        "anio",
        "mes",
    ]
    search_date_fields = ["created_at"]
    permission_classes = [DjangoModelPermissions]
    filter_backends = (rf_filters.DjangoFilterBackend, OrderingFilter)
    pagination_class = CustomPageNumberPagination
    service_class = TmpSaldosVerificacionService

    def list(self, request):
        try:
            TmpSaldosVerificacionService.validate_permissions(request.user, "read")
            return super().list(request)
        except TmpSaldosVerificacionPermissionError as e:
            return Response(e.detail, status=e.status_code)

    def retrieve(self, request, pk=None):
        try:
            TmpSaldosVerificacionService.validate_permissions(request.user, "read")
            return super().retrieve(request, pk)
        except TmpSaldosVerificacionPermissionError as e:
            return Response(e.detail, status=e.status_code)

    @action(
        detail=False,
        methods=["post"],
        permission_classes=[
            get_dynamic_permissions(
                ["inventory.add_tmpsaldosverificacion"], methods=["POST"]
            )
        ],
        url_path="verificar",
    )
    def verificar(self, request):
        """Ejecutar el proceso de verificación de saldos.

        Request body:
        {
            "año": 2025,
            "mes": 10,
            "bodegas": [1, 2, 3],
            "producto": 123,  // opcional
            "corregir_saldos": false,  // true: verificar y organizar
            "identificador": "20251119143000"  // formato YYYYMMDDHHMMSS
        }

        Response:
        {
            "message": "Verificación realizada",
            "data": [
                {
                    "anio": 2025,
                    "mes": 10,
                    "bodega": 1,
                    "bodega_desc": "Bodega Principal",
                    "producto": 123,
                    "producto_desc": "Producto X",
                    "saldo_sistema": 100.0,
                    "costo_sistema": 10000.0,
                    "saldo_calculado": 105.0,
                    "costo_calculado": 10500.0,
                    "saldo_ajuste": 5.0,
                    "costo_ajuste": 500.0
                }
            ]
        }
        """
        try:
            result = TmpSaldosVerificacionService.verificar_saldos(
                request.user, request.data
            )
            return Response(result, status=status.HTTP_200_OK)
        except (
            TmpSaldosVerificacionPermissionError,
            VerificacionSaldosAnioInvalidoError,
            VerificacionSaldosMesInvalidoError,
            VerificacionSaldosBodegasInvalidasError,
            VerificacionSaldosProductoInvalidoError,
            VerificacionSaldosIdentificadorInvalidoError,
            VerificacionSaldosPeriodoNoExisteError,
            VerificacionSaldosPeriodoCerradoError,
            VerificacionSaldosPeriodoPosteriorCerradoError,
            VerificacionSaldosErrorSQLError,
            VerificacionSaldosErrorInesperadoError,
        ) as e:
            return Response(e.detail, status=e.status_code)


class DocumentoElectronicoViewSet(CustomModelViewSet, SearchableMixin):
    serializer_class = DocumentoElectronicoSerializer
    queryset = DocumentoElectronico.objects.select_related("documento").all()
    search_fields = ["documento__numero_documento"]
    search_date_fields = ["created_at"]
    permission_classes = [DjangoModelPermissions]
    filter_backends = (rf_filters.DjangoFilterBackend, OrderingFilter)
    pagination_class = CustomPageNumberPagination
    service_class = DocumentoElectronicoService
