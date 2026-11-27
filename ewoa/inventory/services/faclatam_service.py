"""
Servicio para manejar la lógica de negocio de Faclatam.
"""

import copy
import logging
import re
import time
import uuid
from datetime import datetime
from typing import Any, Dict, List, Optional, Tuple

import requests
from django.conf import settings
from django.db import transaction
from django.db.models import F
from django.utils import timezone
from django.utils.translation import gettext as _

from ewoa.core.models.configuracion_general import ConfiguracionGeneral
from ewoa.core.services.deployment_guards import assert_facturacion_electronica_enabled
from ewoa.core.models.suscriptor import TipoPersonaEmpresaChoices
from ewoa.core.services.company_db_resolver import (
    get_company_db_name,
    get_empresa_from_default,
)
from ewoa.inventory.aws.sqs_client import SQSClient
from ewoa.inventory.constants.documento_electronico_constants import (
    CONFIG_FACLATAM_SOFTWARE_ID_EMPRESA_PREFIX,
    CONFIG_FACLATAM_SOFTWARE_PIN_EMPRESA_PREFIX,
    CONFIG_FACLATAM_TOKEN_EMPRESA_PREFIX,
    CONFIG_HABILITACION_FACTURA_INICIAL,
    CONFIG_HABILITACION_NOTA_CREDITO_INICIAL,
    CONFIG_HABILITACION_NOTA_DEBITO_INICIAL,
    CONFIG_HABILITACION_REINTENTOS,
    CONFIG_HABILITACION_REINTENTOS_MAX,
    CONFIG_KEYS_HABILITACION,
    CONFIG_KEYSETPRUEBAS_PREFIX,
    ENDPOINT_CONFIG_ENVIRONMENT,
    ENDPOINT_CONFIG_SOFTWARE,
    ENDPOINT_CONFIG_SOFTWARE_EQDOCS,
    ENDPOINT_CONFIG_SOFTWARE_SUPPORT,
    ENDPOINT_CREDIT_NOTE,
    ENDPOINT_DEBIT_NOTE,
    ENDPOINT_INVOICE,
    GENERAR_NC_ND_DESDE_ESTA_SI_EXITO,
    METHOD_PUT,
    ORIGEN_PRUEBAS_HABILITACION,
    SOFTWARE_ID_DEFAULT,
    SOFTWARE_PIN_DEFAULT,
)
from ewoa.inventory.errors.errores_faclatam import (
    FaclatamDocumentoNotFoundError,
    FaclatamError,
    FaclatamPeticionNotFoundError,
    FaclatamValidationError,
)
from ewoa.inventory.models.documentos import Documento
from ewoa.inventory.models.faclatam import FaclatamPeticion, FaclatamPeticionEstado
from ewoa.inventory.utils.nit_dv import calcular_dv_nit

logger = logging.getLogger(__name__)


def resolve_company_id_for_faclatam(
    *,
    company_id: Optional[int] = None,
    user=None,
    using_db: Optional[str] = None,
) -> Optional[int]:
    """Resuelve SuscriptorEmpresa.id para encolar/callback Faclatam.

    Orden: parámetro explícito → user.empresa_id → user.empresa → alias empresa_N → fila en BD.
    """
    if company_id is not None:
        try:
            return int(company_id)
        except (TypeError, ValueError):
            pass

    if user is not None:
        uid = getattr(user, "empresa_id", None)
        if uid:
            return int(uid)
        empresa = getattr(user, "empresa", None)
        if empresa is not None and getattr(empresa, "id", None):
            return int(empresa.id)

    if using_db:
        db_alias = str(using_db).strip()
        if db_alias.startswith("empresa_"):
            suffix = db_alias.split("_", 1)[-1]
            try:
                return int(suffix)
            except ValueError:
                pass
        try:
            from ewoa.core.models.suscriptor import SuscriptorEmpresa

            empresa = SuscriptorEmpresa.objects.using(db_alias).first()
            if empresa:
                return int(empresa.id)
        except Exception:
            pass

    return None


def buscar_company_id_por_sqs_message_id(sqs_message_id: str) -> Optional[int]:
    """
    Fallback callback: localiza la empresa por sqs_message_id en FaclatamPeticion.
    """
    from ewoa.core.services.company_db_resolver import (
        CompanyDbResolver,
        get_empresas_activas_desde_admin,
    )

    if not sqs_message_id:
        return None
    for emp in get_empresas_activas_desde_admin():
        emp_id = emp.get("id")
        if not emp_id:
            continue
        try:
            db_name = CompanyDbResolver.resolve_company_db(emp_id)
            if (
                FaclatamPeticion.objects.using(db_name)
                .filter(sqs_message_id=sqs_message_id)
                .exists()
            ):
                return int(emp_id)
        except Exception:
            continue
    return None


# Plantilla fija para pruebas de habilitación (invoice). Tipos alineados con Postman/Faclatam (string/number/boolean).
PAYLOAD_PRUEBAS_HABILITACION_INVOICE_BASE: Dict[str, Any] = {
    "number": 990001148,
    "type_document_id": "1",
    "tarifaica": "0",
    "actividadeconomica": "6201",
    "date": "2024-10-03",
    "time": "21:15:11",
    "resolution_number": "18760000001",
    "establishment_name": "TORRE SOFTWARE",
    "prefix": "SETP",
    "sendmail": False,
    "notes": "Numero de Orden 48037 Fecha de Venta 20240802 211510",
    "payment_form": {
        "payment_form_id": "2",
        "payment_method_id": "10",
        "payment_due_date": "2024-10-03",
        "duration_measure": "0",
    },
    "customer": {
        "identification_number": 890001254,
        "name": "ESTRUCTURAS COYABRA SAS",
        "phone": "3116109981",
        "address": "CLL 11 NRO 21-73",
        "type_document_identification_id": 6,
        "type_regime_id": 2,
        "type_organization_id": 1,
        "municipality_id": 820,
        "dv": 8,
        "email": "prueba@gmail.com",
    },
    "order_reference": {
        "id_order": "A23061977FBC",
        "issue_date_order": "2020-10-01",
    },
    "allowance_charges": [
        {
            "discount_id": 1,
            "charge_indicator": False,
            "allowance_charge_reason": "DESCUENTO GENERAL",
            "amount": "50000.00",
            "base_amount": "1000000.00",
        }
    ],
    "legal_monetary_totals": {
        "line_extension_amount": "840336.134",
        "tax_exclusive_amount": "840336.134",
        "tax_inclusive_amount": "1000000.00",
        "allowance_total_amount": "50000.00",
        "payable_amount": "950000.00",
    },
    "with_holding_tax_total": [
        {
            "tax_id": 5,
            "tax_amount": "126050.042",
            "percent": "15",
            "taxable_amount": "840336.13",
        },
        {
            "tax_id": 6,
            "tax_amount": "29411.76",
            "percent": "3.50",
            "taxable_amount": "840336.13",
        },
    ],
    "tax_totals": [
        {
            "tax_id": 1,
            "tax_amount": "159663.865",
            "percent": "19",
            "taxable_amount": "840336.134",
        }
    ],
    "invoice_lines": [
        {
            "unit_measure_id": 70,
            "invoiced_quantity": "1",
            "line_extension_amount": "840336.134",
            "free_of_charge_indicator": False,
            "tax_totals": [
                {
                    "tax_id": 1,
                    "tax_amount": "159663.865",
                    "taxable_amount": "840336.134",
                    "percent": "19.00",
                }
            ],
            "description": "COMISION POR SERVICIOS",
            "notes": "ESTA ES UNA PRUEBA DE NOTA DE DETALLE DE LINEA.",
            "code": "COMISION",
            "type_item_identification_id": 4,
            "price_amount": "1000000.00",
            "base_quantity": "1",
        }
    ],
}


# --- Pruebas de habilitación: helpers (constantes en documento_electronico_constants) ---


ENDPOINTS_PRUEBAS_HABILITACION = (
    ENDPOINT_INVOICE,
    ENDPOINT_CREDIT_NOTE,
    ENDPOINT_DEBIT_NOTE,
)

# Claves solo para lógica ERP/callback; no deben ir al body de Faclatam/DIAN.
_FACLATAM_PAYLOAD_KEYS_SOLO_ERP = frozenset({GENERAR_NC_ND_DESDE_ESTA_SI_EXITO})


def sanitizar_payload_para_api_faclatam(
    payload: Optional[Dict[str, Any]]
) -> Dict[str, Any]:
    """
    Copia del payload sin metadatos internos del ERP.
    """
    if not payload:
        return {}
    out = dict(payload)
    for key in _FACLATAM_PAYLOAD_KEYS_SOLO_ERP:
        out.pop(key, None)
    return out


def id_software_habilitacion_empresa(company_id: int) -> str:
    """
    IDSoftware DIAN/Faclatam de la empresa (habilitacion_id_software).
    """
    using_db = get_company_db_name(company_id) or "default"
    return ConfiguracionGeneral.get_text(
        CONFIG_FACLATAM_SOFTWARE_ID_EMPRESA_PREFIX,
        default="",
        using_db=using_db,
    ).strip()


def _endpoint_base(endpoint: Optional[str]) -> str:
    """Extrae la base del endpoint (sin sufijo set pruebas).

    Ej: 'invoice/Prueba2026' -> 'invoice'; 'credit-note' -> 'credit-note'.
    """
    ep = (endpoint or "").strip()
    if "/" in ep:
        return ep.split("/")[0].strip()
    return ep


def es_peticion_pruebas_habilitacion(peticion: Any) -> bool:
    """Indica si la petición proviene de pruebas de habilitación (invoice, credit-note o
    debit-note sin documento).

    Acepta endpoint con o sin sufijo set pruebas (ej. invoice/Prueba2026 o invoice).
    """
    if getattr(peticion, "documento_id", None) is not None:
        return False
    endpoint = (getattr(peticion, "endpoint", None) or "").strip()
    if _endpoint_base(endpoint) not in ENDPOINTS_PRUEBAS_HABILITACION:
        return False
    payload = getattr(peticion, "payload", None) or {}
    return payload.get(ORIGEN_PRUEBAS_HABILITACION) is True


def es_invoice_pruebas_habilitacion(peticion: Any) -> bool:
    """
    True si la petición es de pruebas de habilitación y el endpoint base es invoice.
    """
    return (
        es_peticion_pruebas_habilitacion(peticion)
        and _endpoint_base(getattr(peticion, "endpoint", None) or "")
        == ENDPOINT_INVOICE
    )


TIPO_EVENTO_PRUEBAS_HABILITACION_FACTURA_SIGUIENTE = (
    "pruebas_habilitacion_siguiente_factura"
)


def construir_eventos_siguientes_facturas_pruebas_habilitacion(
    endpoint_invoice: str,
    cantidad_restantes: int,
) -> List[Dict[str, Any]]:
    """Cola de facturas 2..N para eventos_siguientes (envío secuencial tras cada éxito).

    La última factura del lote lleva generar_nc_nd_si_exito.
    """
    eventos: List[Dict[str, Any]] = []
    for idx in range(cantidad_restantes):
        es_ultima = idx == cantidad_restantes - 1
        eventos.append(
            {
                "tipo": TIPO_EVENTO_PRUEBAS_HABILITACION_FACTURA_SIGUIENTE,
                "endpoint": endpoint_invoice,
                "generar_nc_nd_si_exito": es_ultima,
            }
        )
    return eventos


def _es_evento_siguiente_factura_pruebas_habilitacion(evento: Dict[str, Any]) -> bool:
    return (evento or {}).get(
        "tipo"
    ) == TIPO_EVENTO_PRUEBAS_HABILITACION_FACTURA_SIGUIENTE


def encolar_siguiente_factura_pruebas_habilitacion(
    company_id: int,
    evento: Dict[str, Any],
    eventos_siguientes_tail: Optional[List[Dict[str, Any]]],
) -> Optional[Dict[str, Any]]:
    """
    Tras éxito de una factura de pruebas, encola la siguiente del lote.
    """
    endpoint = (evento.get("endpoint") or "").strip() or ENDPOINT_INVOICE
    incrementar_configs_habilitacion_si_error(company_id, endpoint)
    payload = construir_payload_pruebas_habilitacion_invoice(company_id)
    if evento.get("generar_nc_nd_si_exito"):
        payload[GENERAR_NC_ND_DESDE_ESTA_SI_EXITO] = True
    try:
        result = FaclatamService().crear_peticion_y_enviar_a_cola(
            payload=payload,
            endpoint=endpoint,
            company_id=company_id,
            eventos_siguientes=eventos_siguientes_tail or None,
        )
        logger.info(
            "[CALLBACK] Siguiente factura pruebas habilitación encolada - "
            "company_id=%s number=%s pendientes=%s",
            company_id,
            payload.get("number"),
            len(eventos_siguientes_tail or []),
        )
        return result
    except FaclatamError as exc:
        logger.warning(
            "[CALLBACK] No se pudo encolar siguiente factura pruebas - "
            "company_id=%s: %s",
            company_id,
            exc,
        )
        return None


def procesar_cadena_facturas_pruebas_habilitacion_tras_exito(
    peticion: Any,
    company_id: int,
) -> bool:
    """Si la petición exitosa es invoice de pruebas con eventos_siguientes, encola solo
    la siguiente factura.

    Returns True si encoló.
    """
    if not es_invoice_pruebas_habilitacion(peticion):
        return False
    eventos = getattr(peticion, "eventos_siguientes", None) or []
    if not isinstance(eventos, list) or not eventos:
        return False
    siguiente = eventos[0]
    if not _es_evento_siguiente_factura_pruebas_habilitacion(siguiente):
        return False
    tail = eventos[1:]
    encolar_siguiente_factura_pruebas_habilitacion(
        company_id,
        siguiente,
        tail if tail else None,
    )
    return True


def es_credit_note_pruebas_habilitacion(peticion: Any) -> bool:
    """
    True si la petición es de pruebas de habilitación y el endpoint base es credit-note.
    """
    return (
        es_peticion_pruebas_habilitacion(peticion)
        and _endpoint_base(getattr(peticion, "endpoint", None) or "")
        == ENDPOINT_CREDIT_NOTE
    )


CANTIDAD_FACTURAS_PRUEBAS_HABILITACION = 8
WIZARD_HABILITACION_ORIGEN_OCEANIC = "oceanic"


def wizard_habilitacion_origen_es_oceanic(company_id: int) -> bool:
    using_db = get_company_db_name(company_id) or "default"
    origen = (
        ConfiguracionGeneral.get_text(
            "wizard_habilitacion_origen_empresa",
            default="",
            using_db=using_db,
        )
        .strip()
        .lower()
    )
    return origen == WIZARD_HABILITACION_ORIGEN_OCEANIC


def empresa_tiene_set_pruebas_habilitacion_completo(company_id: int) -> bool:
    """
    8 FV + 1 NC + 1 ND en COMPLETADO para el set configurado.
    """
    from ewoa.inventory.models.faclatam import FaclatamPeticion, FaclatamPeticionEstado

    using_db = get_company_db_name(company_id) or "default"
    set_pruebas = ConfiguracionGeneral.get_text(
        CONFIG_KEYSETPRUEBAS_PREFIX,
        default="",
        using_db=using_db,
    ).strip()
    if not set_pruebas:
        return False

    base_qs = FaclatamPeticion.objects.using(using_db).filter(
        company_id=company_id,
        estado=FaclatamPeticionEstado.COMPLETADO,
        payload__origen_pruebas_habilitacion=True,
        endpoint__contains=set_pruebas,
    )
    facturas_ok = base_qs.filter(endpoint__startswith=f"{ENDPOINT_INVOICE}/").count()
    nc_ok = base_qs.filter(endpoint__startswith=f"{ENDPOINT_CREDIT_NOTE}/").count()
    nd_ok = base_qs.filter(endpoint__startswith=f"{ENDPOINT_DEBIT_NOTE}/").count()
    return (
        facturas_ok >= CANTIDAD_FACTURAS_PRUEBAS_HABILITACION
        and nc_ok >= 1
        and nd_ok >= 1
    )


def encolar_config_environment_produccion(company_id: int) -> None:
    """Encola config/environment (PUT) para producción (payload Oceanic).

    Solo debe invocarse cuando el usuario confirma el set de pruebas en el wizard.
    """
    from ewoa.inventory.services.faclatam_setup_secuencial_service import (
        paso_environment_produccion,
    )

    payload = paso_environment_produccion()["payload"]
    try:
        result = FaclatamService().crear_peticion_y_enviar_a_cola(
            payload=payload,
            endpoint=ENDPOINT_CONFIG_ENVIRONMENT,
            company_id=company_id,
            method=METHOD_PUT,
        )
        logger.info(
            "[CALLBACK] config/environment (producción) encolado - company_id=%s, peticion_id=%s",
            company_id,
            result.get("id"),
        )
    except FaclatamError:
        raise


def _inner_respuesta_dian(response_data: Dict) -> Dict:
    inner = response_data.get("response")
    if isinstance(inner, dict):
        return inner
    return response_data


def _respuesta_dian_error_por_is_valid(inner: Dict) -> Optional[bool]:
    is_valid = inner.get("IsValid") or inner.get("is_valid")
    if is_valid is None:
        return None
    lowered = str(is_valid).lower()
    if lowered in ("false", "0"):
        return True
    if lowered in ("true", "1"):
        return False
    return None


def _respuesta_dian_error_por_success_o_status(inner: Dict) -> bool:
    success = inner.get("success") or inner.get("Success")
    if success is False or (isinstance(success, str) and success.lower() == "false"):
        return True
    status_code = inner.get("StatusCode") or inner.get("status_code")
    if status_code is not None and str(status_code).strip() != "00":
        return True
    return False


def respuesta_dian_indica_error(response_data: Optional[Dict]) -> bool:
    """Indica si la respuesta de la DIAN/Faclatam corresponde a un error (documento
    rechazado o inválido).

    Reutilizable en callbacks y tests.
    """
    if not response_data:
        return False
    from ewoa.inventory.utils.faclatam_parsing import extraer_error_desde_response_dian

    mensaje_dian, _ = extraer_error_desde_response_dian(response_data)
    if mensaje_dian:
        return True
    inner = _inner_respuesta_dian(response_data)
    from ewoa.inventory.utils.faclatam_parsing import (
        es_dian_regla_90_documento_ya_validado,
    )

    if es_dian_regla_90_documento_ya_validado(inner):
        return False
    por_is_valid = _respuesta_dian_error_por_is_valid(inner)
    if por_is_valid is not None:
        return por_is_valid
    return _respuesta_dian_error_por_success_o_status(inner)


def debe_reintentar_pruebas_habilitacion(
    peticion: Any,
    callback_estado: str,
    response_data: Optional[Dict] = None,
) -> bool:
    """
    Indica si, ante un callback de pruebas de habilitación con error, debe incrementarse
    la config y reenviar la factura.
    """
    if not es_peticion_pruebas_habilitacion(peticion):
        return False
    estado = (callback_estado or "").strip().upper()
    if estado in (FaclatamPeticionEstado.ERROR, FaclatamPeticionEstado.TIMEOUT):
        return True
    return respuesta_dian_indica_error(response_data or {})


def _fecha_hora_actual_payload_faclatam() -> Tuple[str, str]:
    now = timezone.now()
    return now.strftime("%Y-%m-%d"), now.strftime("%H:%M:%S")


def _aplicar_numero_habilitacion_invoice_payload(
    company_id: int, payload: Dict[str, Any]
) -> None:
    valor = _obtener_valor_config_habilitacion(
        company_id, CONFIG_HABILITACION_FACTURA_INICIAL
    )
    if valor is not None:
        payload["number"] = valor


def _aplicar_id_software_payload_habilitacion(
    company_id: int, payload: Dict[str, Any]
) -> None:
    id_software = ConfiguracionGeneral.get_text(
        CONFIG_FACLATAM_SOFTWARE_ID_EMPRESA_PREFIX,
        default="",
        using_db=get_company_db_name(company_id) or "default",
    ).strip()
    if id_software:
        payload["IDSoftware"] = id_software


def construir_payload_pruebas_habilitacion_invoice(company_id: int) -> Dict[str, Any]:
    """Construye el payload para pruebas de habilitación (endpoint invoice).

    Formato alineado con Postman/Faclatam: mismos campos y orden (origen_pruebas_habilitacion,
    IDSoftware al final). Usa valores de ConfiguracionGeneral
    (habilitacion_factura_inicial, habilitacion_id_software) y fecha/hora del sistema.

    Args:
        company_id: ID de la empresa.

    Returns:
        Diccionario listo para enviar a la cola (invoice).
    """
    payload = copy.deepcopy(PAYLOAD_PRUEBAS_HABILITACION_INVOICE_BASE)
    payload["date"], payload["time"] = _fecha_hora_actual_payload_faclatam()
    _aplicar_numero_habilitacion_invoice_payload(company_id, payload)
    payload[ORIGEN_PRUEBAS_HABILITACION] = True
    _aplicar_id_software_payload_habilitacion(company_id, payload)
    return payload


# Plantillas para nota crédito y nota débito (pruebas habilitación).
PAYLOAD_PRUEBAS_HABILITACION_CREDIT_NOTE_BASE: Dict[str, Any] = {
    "billing_reference": {
        "number": "SETP990000954",
        "uuid": "baa5ea24ceafc503fe51bbb69364e8516322b8243788108ae55ae4c03c4b92a4188281895ec8993bc363faf38b74ec53",
        "issue_date": "2024-02-20",
    },
    "discrepancyresponsecode": 2,
    "discrepancyresponsedescription": "PRUEBA DE MOTIVO NOTA CREDITO",
    "notes": "PRUEBA DE NOTA CREDITO",
    "prefix": "NC",
    "number": 71,
    "type_document_id": 4,
    "date": "2024-08-28",
    "time": "06:00:13",
    "establishment_name": "TORRE SOFTWARE",
    "establishment_address": "BRR LIMONAR MZ 6 CS 3 ET 1 PISO 2",
    "establishment_phone": "3226563672",
    "establishment_municipality": 600,
    "sendmail": True,
    "sendmailtome": True,
    "seze": "2021-2017",
    "head_note": "PRUEBA DE TEXTO LIBRE ENCABEZADO REPRESENTACION GRAFICA FACTURA ELECTRONICA VALIDACION PREVIA DIAN",
    "foot_note": "PRUEBA DE TEXTO LIBRE PIE DE PAGINA REPRESENTACION GRAFICA FACTURA ELECTRONICA VALIDACION PREVIA DIAN",
    "customer": {
        "identification_number": 800135582,
        "dv": 7,
        "name": "FUNDACION ALEJANDRO LONDOÑO",
        "phone": "3105193539",
        "address": "CLL 4 NRO 33-90",
        "email": "gerencia@torresoftware.com",
        "merchant_registration": "0000000-00",
        "type_document_identification_id": 6,
        "type_organization_id": 1,
        "type_liability_id": 117,
        "municipality_id": 822,
        "type_regime_id": 1,
    },
    "allowance_charges": [
        {
            "discount_id": 1,
            "charge_indicator": False,
            "allowance_charge_reason": "DESCUENTO GENERAL",
            "amount": "50000.00",
            "base_amount": "1000000.00",
        }
    ],
    "legal_monetary_totals": {
        "line_extension_amount": "840336.134",
        "tax_exclusive_amount": "840336.134",
        "tax_inclusive_amount": "1000000.00",
        "allowance_total_amount": "50000.00",
        "payable_amount": "950000.00",
    },
    "tax_totals": [
        {
            "tax_id": 1,
            "tax_amount": "159663.865",
            "percent": "19",
            "taxable_amount": "840336.134",
        }
    ],
    "credit_note_lines": [
        {
            "unit_measure_id": 70,
            "invoiced_quantity": "1",
            "line_extension_amount": "840336.134",
            "free_of_charge_indicator": False,
            "tax_totals": [
                {
                    "tax_id": 1,
                    "tax_amount": "159663.865",
                    "taxable_amount": "840336.134",
                    "percent": "19.00",
                }
            ],
            "description": "COMISION POR SERVICIOS",
            "notes": "ESTA ES UNA PRUEBA DE NOTA DE DETALLE DE LINEA.",
            "code": "COMISION",
            "type_item_identification_id": 4,
            "price_amount": "1000000.00",
            "base_quantity": "1",
        }
    ],
}

PAYLOAD_PRUEBAS_HABILITACION_DEBIT_NOTE_BASE: Dict[str, Any] = {
    "billing_reference": {
        "number": "SETP990000597",
        "uuid": "808adf32c40eddf08a10a8c37c5cdb934994f0595bd97c3ac4ecb373b0f7924dde756836ab822d2d36c367214e56aec5",
        "issue_date": "2022-08-09",
    },
    "discrepancyresponsecode": 3,
    "discrepancyresponsedescription": "PRUEBA DE MOTIVO NOTA DEBITO",
    "notes": "PRUEBA DE NOTA DEBITO",
    "number": 41,
    "type_document_id": 5,
    "date": "2023-06-23",
    "time": "06:00:13",
    "establishment_name": "TORRE SOFTWARE",
    "establishment_address": "BRR LIMONAR MZ 6 CS 3 ET 1 PISO 2",
    "establishment_phone": "3226563672",
    "establishment_municipality": 600,
    "sendmail": True,
    "sendmailtome": True,
    "seze": "2021-2017",
    "head_note": "PRUEBA DE TEXTO LIBRE ENCABEZADO REPRESENTACION GRAFICA FACTURA ELECTRONICA VALIDACION PREVIA DIAN",
    "foot_note": "PRUEBA DE TEXTO LIBRE PIE DE PAGINA REPRESENTACION GRAFICA FACTURA ELECTRONICA VALIDACION PREVIA DIAN",
    "customer": {
        "identification_number": 900166483,
        "dv": 1,
        "name": "INVERSIONES DAVAL SAS",
        "phone": "3103891693",
        "address": "CLL 4 NRO 33-90",
        "email": "alexanderobandolondono@gmail.com",
        "merchant_registration": "0000000-00",
        "type_document_identification_id": 6,
        "type_organization_id": 1,
        "municipality_id": 822,
        "type_regime_id": 1,
    },
    "tax_totals": [
        {
            "tax_id": 1,
            "tax_amount": "159663.865",
            "percent": "19",
            "taxable_amount": "840336.134",
        }
    ],
    "requested_monetary_totals": {
        "line_extension_amount": "840336.134",
        "tax_exclusive_amount": "840336.134",
        "tax_inclusive_amount": "1000000.00",
        "payable_amount": "1000000.00",
    },
    "debit_note_lines": [
        {
            "unit_measure_id": 70,
            "invoiced_quantity": "1",
            "line_extension_amount": "840336.134",
            "free_of_charge_indicator": False,
            "tax_totals": [
                {
                    "tax_id": 1,
                    "tax_amount": "159663.865",
                    "taxable_amount": "840336.134",
                    "percent": "19.00",
                }
            ],
            "description": "COMISION POR SERVICIOS",
            "notes": "ESTA ES UNA PRUEBA DE NOTA DE DETALLE DE LINEA.",
            "code": "COMISION",
            "type_item_identification_id": 4,
            "price_amount": "840336.134",
            "base_quantity": "1",
        }
    ],
}


def _obtener_valor_config_habilitacion(
    company_id: int, config_key: str
) -> Optional[int]:
    """
    Obtiene valor_numero de una clave de habilitación para la empresa.
    """
    using_db = get_company_db_name(company_id) or "default"
    config = (
        ConfiguracionGeneral.objects.using(using_db)
        .filter(configuracion=config_key)
        .values("valor_numero")
        .first()
    )
    if config and config.get("valor_numero") is not None:
        return int(config["valor_numero"])
    return None


def _construir_payload_nota_pruebas_habilitacion(
    company_id: int,
    base_template: Dict[str, Any],
    config_key: str,
    billing_reference: Optional[Dict[str, str]] = None,
) -> Dict[str, Any]:
    """Construye un payload de nota (NC o ND) para pruebas de habilitación.

    Rellena date, time, number desde config y ORIGEN_PRUEBAS_HABILITACION. Si se pasa
    billing_reference, sobrescribe el de la plantilla (para notas desde factura).
    """
    payload = copy.deepcopy(base_template)
    now = timezone.now()
    payload["date"] = now.strftime("%Y-%m-%d")
    payload["time"] = now.strftime("%H:%M:%S")
    if billing_reference is not None:
        payload["billing_reference"] = billing_reference
    valor = _obtener_valor_config_habilitacion(company_id, config_key)
    if valor is not None:
        payload["number"] = valor
    payload[ORIGEN_PRUEBAS_HABILITACION] = True
    return payload


def construir_payload_pruebas_habilitacion_credit_note(
    company_id: int,
) -> Dict[str, Any]:
    """Construye el payload para pruebas de habilitación (endpoint credit-note).

    number desde ConfiguracionGeneral (habilitacion_nota_credito_inicial), date/time del
    sistema.
    """
    return _construir_payload_nota_pruebas_habilitacion(
        company_id,
        PAYLOAD_PRUEBAS_HABILITACION_CREDIT_NOTE_BASE,
        CONFIG_HABILITACION_NOTA_CREDITO_INICIAL,
    )


def construir_payload_pruebas_habilitacion_debit_note(
    company_id: int,
) -> Dict[str, Any]:
    """Construye el payload para pruebas de habilitación (endpoint debit-note).

    number desde ConfiguracionGeneral (habilitacion_nota_debito_inicial), date/time del
    sistema.
    """
    return _construir_payload_nota_pruebas_habilitacion(
        company_id,
        PAYLOAD_PRUEBAS_HABILITACION_DEBIT_NOTE_BASE,
        CONFIG_HABILITACION_NOTA_DEBITO_INICIAL,
    )


def _cufe_desde_nivel_respuesta_dian(data: Optional[Dict]) -> Any:
    if not data:
        return None
    return data.get("cufe") or data.get("CUFE") or data.get("cude") or data.get("CUDE")


def _extraer_cufe_respuesta(response_data: Optional[Dict]) -> str:
    """Extrae el CUFE de la respuesta DIAN/Faclatam (varios formatos posibles).

    para fv es cufe para notas es cude
    """
    if not response_data:
        return ""
    cufe = _cufe_desde_nivel_respuesta_dian(response_data)
    if not cufe:
        cufe = _cufe_desde_nivel_respuesta_dian(response_data.get("response"))
    if isinstance(cufe, str):
        return cufe.strip()
    return ""


def _billing_reference_desde_factura(
    factura_number: int, prefix: str, cufe: str, issue_date: str
) -> Dict[str, str]:
    """
    Armado de billing_reference para NC/ND que referencian una factura (formato PHP).
    """
    return {
        "number": f"#{prefix}{factura_number}",
        "uuid": cufe,
        "issue_date": issue_date,
    }


def construir_payload_nc_pruebas_desde_factura(
    company_id: int,
    factura_number: int,
    prefix: str,
    cufe: str,
    issue_date: str,
) -> Dict[str, Any]:
    """
    Arma el payload de nota crédito de pruebas referenciando la factura (como en PHP).
    billing_reference = factura (number, uuid=cufe, issue_date); number NC desde config.
    """
    return _construir_payload_nota_pruebas_habilitacion(
        company_id,
        PAYLOAD_PRUEBAS_HABILITACION_CREDIT_NOTE_BASE,
        CONFIG_HABILITACION_NOTA_CREDITO_INICIAL,
        billing_reference=_billing_reference_desde_factura(
            factura_number, prefix, cufe, issue_date
        ),
    )


def construir_payload_nd_pruebas_desde_factura(
    company_id: int,
    factura_number: int,
    prefix: str,
    cufe: str,
    issue_date: str,
) -> Dict[str, Any]:
    """
    Arma el payload de nota débito de pruebas referenciando la factura (como en PHP).
    billing_reference = factura; number ND desde config.
    """
    return _construir_payload_nota_pruebas_habilitacion(
        company_id,
        PAYLOAD_PRUEBAS_HABILITACION_DEBIT_NOTE_BASE,
        CONFIG_HABILITACION_NOTA_DEBITO_INICIAL,
        billing_reference=_billing_reference_desde_factura(
            factura_number, prefix, cufe, issue_date
        ),
    )


def _endpoint_con_sufijo_set(endpoint_base: str, suffix: str) -> str:
    """
    Devuelve endpoint_base o endpoint_base/suffix si suffix no está vacío.
    """
    return f"{endpoint_base}/{suffix}" if suffix else endpoint_base


def encolar_nc_nd_pruebas_habilitacion_desde_factura(
    company_id: int,
    peticion: Any,
    response_data: Optional[Dict],
) -> None:
    """Cuando una factura de pruebas de habilitación (marcada para ello) responde éxito,
    encola 1 NC y 1 ND armadas desde esa factura (billing_reference con number, cufe,
    issue_date).

    Usa el mismo endpoint con set pruebas que la factura (credit-note/set, debit-
    note/set). Tras encolar, incrementa config de nota crédito y nota débito para la
    próxima vez.
    """
    payload_factura = getattr(peticion, "payload", None) or {}
    endpoint_full = (getattr(peticion, "endpoint", None) or "").strip()
    suffix = endpoint_full.split("/", 1)[1].strip() if "/" in endpoint_full else ""

    factura_number = payload_factura.get("number")
    prefix = (payload_factura.get("prefix") or "SETP").strip()
    issue_date = (
        payload_factura.get("date") or timezone.now().strftime("%Y-%m-%d")
    ).strip()
    cufe = _extraer_cufe_respuesta(response_data)

    if factura_number is None or not cufe:
        logger.warning(
            "[CALLBACK] No se encolan NC/ND: falta number en payload o CUFE en respuesta - company_id=%s",
            company_id,
        )
        return

    num = int(factura_number)
    notas = [
        (
            _endpoint_con_sufijo_set(ENDPOINT_CREDIT_NOTE, suffix),
            CONFIG_HABILITACION_NOTA_CREDITO_INICIAL,
            "NC",
            construir_payload_nc_pruebas_desde_factura(
                company_id, num, prefix, cufe, issue_date
            ),
        ),
        (
            _endpoint_con_sufijo_set(ENDPOINT_DEBIT_NOTE, suffix),
            CONFIG_HABILITACION_NOTA_DEBITO_INICIAL,
            "ND",
            construir_payload_nd_pruebas_desde_factura(
                company_id, num, prefix, cufe, issue_date
            ),
        ),
    ]

    try:
        service = FaclatamService()
        for endpoint, config_key, label, payload in notas:
            r = service.crear_peticion_y_enviar_a_cola(
                payload=payload,
                endpoint=endpoint,
                company_id=company_id,
            )
            _incrementar_valor_config_habilitacion(company_id, config_key)
            logger.info(
                "[CALLBACK] %s pruebas encolada desde factura %s - company_id=%s, peticion_id=%s",
                label,
                factura_number,
                company_id,
                r.get("id"),
            )
    except FaclatamError as e:
        logger.warning(
            "[CALLBACK] Error al encolar NC/ND desde factura - company_id=%s: %s",
            company_id,
            e,
        )


def _incrementar_valor_config_habilitacion(company_id: int, config_key: str) -> None:
    """
    Incrementa en 1 el valor_numero de la config de habilitación (para próxima NC/ND).
    """
    using_db = get_company_db_name(company_id) or "default"
    updated = (
        ConfiguracionGeneral.objects.using(using_db)
        .filter(configuracion=config_key, valor_numero__isnull=False)
        .update(valor_numero=F("valor_numero") + 1)
    )
    if updated:
        logger.info(
            "[CALLBACK] Config habilitación incrementada (uso) - key=%s, company_id=%s",
            config_key,
            company_id,
        )


# Endpoint -> clave config a incrementar cuando ese tipo falla
_ENDPOINT_A_CONFIG_INCREMENTAR = {
    ENDPOINT_INVOICE: CONFIG_HABILITACION_FACTURA_INICIAL,
    ENDPOINT_CREDIT_NOTE: CONFIG_HABILITACION_NOTA_CREDITO_INICIAL,
    ENDPOINT_DEBIT_NOTE: CONFIG_HABILITACION_NOTA_DEBITO_INICIAL,
}


def incrementar_configs_habilitacion_si_error(
    company_id: int, endpoint: Optional[str] = None
) -> None:
    """Incrementa en 1 la configuración de habilitación que corresponde al endpoint que.

    falló (invoice -> factura_inicial, credit-note -> nota_credito_inicial, debit-note
    -> nota_debito_inicial). Si endpoint es None o no reconocido, incrementa las tres
    (comportamiento conservador).

    Args:
        company_id: ID de la empresa.
        endpoint: "invoice" | "credit-note" | "debit-note"; si no se pasa, se incrementan las tres.
    """
    using_db = get_company_db_name(company_id) or "default"
    base = _endpoint_base(endpoint)
    keys_to_update = (
        [_ENDPOINT_A_CONFIG_INCREMENTAR[base]]
        if base in _ENDPOINT_A_CONFIG_INCREMENTAR
        else list(CONFIG_KEYS_HABILITACION)
    )
    for config_key in keys_to_update:
        updated = (
            ConfiguracionGeneral.objects.using(using_db)
            .filter(configuracion=config_key, valor_numero__isnull=False)
            .update(valor_numero=F("valor_numero") + 1)
        )
        if updated:
            logger.info(
                "[CALLBACK] Config habilitación incrementada (error DIAN) - key=%s, company_id=%s",
                config_key,
                company_id,
            )


def _construir_payload_pruebas_habilitacion_por_endpoint(
    company_id: int, endpoint: str
) -> Optional[Dict[str, Any]]:
    """
    Devuelve el payload de pruebas de habilitación según el endpoint (base o con set
    pruebas); None si no aplica.
    """
    base = _endpoint_base(endpoint)
    if base == ENDPOINT_INVOICE:
        return construir_payload_pruebas_habilitacion_invoice(company_id)
    if base == ENDPOINT_CREDIT_NOTE:
        return construir_payload_pruebas_habilitacion_credit_note(company_id)
    if base == ENDPOINT_DEBIT_NOTE:
        return construir_payload_pruebas_habilitacion_debit_note(company_id)
    return None


def _obtener_reintentos_habilitacion(company_id: int) -> int:
    """
    Valor actual de habilitacion_reintentos (0 si no existe).
    """
    using_db = get_company_db_name(company_id) or "default"
    row = (
        ConfiguracionGeneral.objects.using(using_db)
        .filter(configuracion=CONFIG_HABILITACION_REINTENTOS)
        .values("valor_numero")
        .first()
    )
    if row is None or row.get("valor_numero") is None:
        return 0
    try:
        return int(row["valor_numero"])
    except (TypeError, ValueError):
        return 0


def _incrementar_reintentos_habilitacion(company_id: int) -> int:
    """
    Incrementa habilitacion_reintentos en 1; devuelve el valor después de incrementar.
    """
    using_db = get_company_db_name(company_id) or "default"
    obj, _ = ConfiguracionGeneral.objects.using(using_db).get_or_create(
        configuracion=CONFIG_HABILITACION_REINTENTOS,
        defaults={"valor_numero": 0},
    )
    if obj.valor_numero is None:
        obj.valor_numero = 0
    obj.valor_numero = (obj.valor_numero or 0) + 1
    obj.save(using=using_db, update_fields=["valor_numero"])
    return obj.valor_numero


def _notificar_reintentos_habilitacion_agotados(company_id: int) -> None:
    try:
        from ewoa.core.services.notification_service import enviar_notificacion_empresa

        enviar_notificacion_empresa(
            empresa_id=company_id,
            titulo="Pruebas de habilitación",
            mensaje=(
                "Se completaron los intentos permitidos. "
                "Por favor vuelva a ejecutar las pruebas de habilitación."
            ),
            nivel="warning",
        )
    except Exception as e:
        logger.warning(
            "[CALLBACK] No se pudo enviar notificación WebSocket (reintentos agotados): %s",
            e,
        )


def _reenviar_pruebas_habilitacion_tras_error(
    company_id: int,
    endpoint_uso: str,
) -> Optional[Dict[str, Any]]:
    incrementar_configs_habilitacion_si_error(company_id, endpoint_uso)
    payload = _construir_payload_pruebas_habilitacion_por_endpoint(
        company_id, endpoint_uso
    )
    if payload is None:
        logger.warning(
            "[CALLBACK] Endpoint pruebas habilitación no reconocido, no se reencola: %s",
            endpoint_uso,
        )
        return None
    try:
        result = FaclatamService().crear_peticion_y_enviar_a_cola(
            payload=payload,
            endpoint=endpoint_uso,
            company_id=company_id,
        )
        logger.info(
            "[CALLBACK] Reenvío pruebas habilitación encolado - company_id=%s, peticion_id=%s",
            company_id,
            result.get("peticion_id"),
        )
        return result
    except FaclatamError as e:
        logger.warning(
            "[CALLBACK] No se pudo reencolar pruebas habilitación - company_id=%s: %s",
            company_id,
            e,
        )
        return None


def procesar_error_pruebas_habilitacion(
    company_id: int,
    endpoint: Optional[str] = None,
) -> Optional[Dict[str, Any]]:
    """Tras error en pruebas de habilitación: si el contador de reintentos < 5, lo
    incrementa, incrementa la config del tipo que falló y reencola el envío. Si ya llegó
    a 5, no reencola y envía notificación WebSocket para que el usuario vuelva a
    ejecutar las pruebas.

    Args:
        company_id: ID de la empresa.
        endpoint: Mismo endpoint que se usó en la petición (p. ej. peticion.endpoint).
                  Si no se pasa, se usa ENDPOINT_INVOICE.

    Returns:
        Resultado de crear_peticion_y_enviar_a_cola si el reenvío se encoló; None si falló o si se alcanzó el límite.
    """
    reintentos = _obtener_reintentos_habilitacion(company_id)
    if reintentos >= CONFIG_HABILITACION_REINTENTOS_MAX:
        logger.info(
            "[CALLBACK] Pruebas habilitación: se alcanzó el límite de reintentos (%s), no se reencola - company_id=%s",
            CONFIG_HABILITACION_REINTENTOS_MAX,
            company_id,
        )
        _notificar_reintentos_habilitacion_agotados(company_id)
        return None

    _incrementar_reintentos_habilitacion(company_id)

    endpoint_uso = (endpoint or "").strip() or ENDPOINT_INVOICE
    return _reenviar_pruebas_habilitacion_tras_error(company_id, endpoint_uso)


class FaclatamService:
    """
    Servicio para manejar la lógica de negocio de Faclatam con AWS SQS.
    """

    def __init__(self, use_url: Optional[bool] = True):
        self.sqs_client = SQSClient()
        self.use_url = use_url

    def enviar_a_cola(
        self,
        payload: Dict,
        endpoint: str,
        *,
        company_id: Optional[int] = None,
        peticion_id: Optional[str] = None,
        documento_id: Optional[int] = None,
        method: str = "POST",
        **extra: Any,
    ) -> Dict:
        """Método genérico para encolar cualquier petición en SQS.

        Todas las peticiones (documentos, certificados, etc.) usan la misma estructura de mensaje; no hace
        falta una función por cada tipo.

        Args:
            payload: Cuerpo de la petición (lo que el worker procesará).
            endpoint: Sufijo del endpoint (ej. "invoice", "config/certificate").
            company_id: Opcional. ID de la empresa.
            peticion_id: Opcional. Si no se pasa, se genera un UUID (certificados, etc.).
            documento_id: Opcional. Solo para peticiones de documento; se añade al mensaje.
            method: Método HTTP para la llamada a la API (GET, POST, PUT, DELETE). Default POST.
            **extra: Cualquier otro campo a incluir en el mensaje (ej. intentos).

        Si existe configuración general con clave faclatam_token_empresa (leída de la BD de la empresa
        del usuario) se envía como callback_token en todas las peticiones; la Lambda lo usa en X-Faclatam-Token.

        Returns:
            {"peticion_id": str, "sqs_message_id": str}

        Raises:
            FaclatamError: Si falla el envío a SQS.
        """
        if company_id is None:
            raise FaclatamValidationError(
                campo="company_id",
                mensaje="company_id es obligatorio para encolar peticiones Faclatam",
            )
        peticion_id = peticion_id or str(uuid.uuid4())
        callback_url = getattr(settings, "FACLATAM_CALLBACK_URL", "")
        mensaje = {
            "peticion_id": peticion_id,
            "company_id": company_id,
            "payload": payload,
            "timestamp": timezone.now().isoformat(),
            "intentos": extra.get("intentos", 0),
            "callback_url": callback_url,
            "endpoint": endpoint.strip(),
            "use_url": self.use_url,
            "method": (method or "POST").strip().upper(),
            **{k: v for k, v in extra.items() if k not in ("intentos", "method")},
        }
        if company_id is not None:
            config_key = f"{CONFIG_FACLATAM_TOKEN_EMPRESA_PREFIX}"
            using_db = get_company_db_name(company_id) or "default"
            callback_token = ConfiguracionGeneral.get_text(
                config_key, default="", using_db=using_db
            ).strip()
            if callback_token:
                mensaje["callback_token"] = callback_token
        if documento_id is not None:
            mensaje["documento_id"] = documento_id
        try:
            response = self.sqs_client.enviar_mensaje(mensaje)
            sqs_message_id = response.get("MessageId")
            logger.info(
                "Mensaje enviado a SQS endpoint=%s peticion_id=%s company_id=%s",
                endpoint,
                peticion_id,
                company_id,
            )
            return {"peticion_id": peticion_id, "sqs_message_id": sqs_message_id}
        except Exception as e:
            logger.exception("Error al enviar a SQS: %s", e)
            raise FaclatamError(
                message=f"Error al encolar en SQS: {e!s}",
                code="FAC_004",
            ) from e

    @staticmethod
    def _resolver_alias_bd_faclatam_peticion(
        company_id: Optional[int],
        using_db: Optional[str],
    ) -> str:
        from ewoa.core.routers import DynamicDatabaseRouter

        router = DynamicDatabaseRouter()
        db_to_use = router.db_for_write(FaclatamPeticion)
        if using_db:
            return using_db
        if company_id is not None:
            db_empresa = get_company_db_name(company_id)
            if db_empresa:
                return db_empresa
        return db_to_use

    def crear_peticion_y_enviar_a_cola(
        self,
        payload: Dict,
        endpoint: str,
        *,
        company_id: Optional[int] = None,
        documento_id: Optional[int] = None,
        using_db: Optional[str] = None,
        method: str = "POST",
        payload_para_cola: Optional[Dict] = None,
        eventos_siguientes: Optional[List[Dict]] = None,
    ) -> Dict:
        """Flujo único: siempre crea FaclatamPeticion en BD y luego envía a SQS.

        Sirve para documentos (documento_id obligatorio) y certificados/otros
        (documento_id=None). Si payload_para_cola se indica (ej. resoluciones), se
        guarda payload en la petición y a la cola se envía payload_para_cola.

        Args:
            payload: Cuerpo a guardar en la petición (y a la cola si no hay payload_para_cola).
            endpoint: Sufijo del endpoint (ej. "invoice", "config/certificate").
            company_id: ID de la empresa.
            documento_id: Opcional. Si no se pasa (certificados), la petición queda sin documento.
            using_db: Alias de BD donde está el documento (opcional). Si se pasa, se usa para documento y transacción.
            method: Método HTTP. Default POST.
            payload_para_cola: Opcional. Si se pasa, a SQS se envía esto; en la petición se guarda payload.
            eventos_siguientes: Opcional. Lista de eventos DIAN a encolar tras el callback
                (cada uno {"tipo": int, "tipo_rechazo": int|None}). Para envío secuencial uno por uno.
            Si existe config general faclatam_token_empresa_{company_id}, se envía como callback_token a la cola.

        Returns:
            {"id": int, "estado": str, "sqs_message_id": str, "created_at": str, "documento_id": int|None}
        """
        db_to_use = FaclatamService._resolver_alias_bd_faclatam_peticion(
            company_id, using_db
        )

        company_id = resolve_company_id_for_faclatam(
            company_id=company_id,
            using_db=db_to_use,
        )
        if company_id is None:
            raise FaclatamValidationError(
                campo="company_id",
                mensaje="No se pudo determinar company_id para la petición Faclatam",
            )

        documento = None
        if documento_id is not None:
            try:
                documento = Documento.objects.using(db_to_use).get(id=documento_id)
            except Documento.DoesNotExist:
                raise FaclatamDocumentoNotFoundError()

        # Si se pasa payload_para_cola, también incluirlo en el payload guardado
        # para que el callback pueda acceder a contexto_callback y otros metadatos
        payload_guardar = payload.copy() if payload else {}
        if payload_para_cola is not None:
            # Incluir payload_para_cola en el payload guardado para acceso en callback
            payload_guardar.update(payload_para_cola)

        with transaction.atomic(using=db_to_use):
            create_kwargs = {
                "documento": documento,
                "company_id": company_id,
                "estado": FaclatamPeticionEstado.PENDIENTE,
                "payload": payload_guardar,
                "endpoint": endpoint.strip() or None,
            }
            if eventos_siguientes is not None:
                create_kwargs["eventos_siguientes"] = eventos_siguientes
            peticion = FaclatamPeticion.objects.using(db_to_use).create(**create_kwargs)
            logger.info(
                "FaclatamPeticion creado id=%s endpoint=%s DB=%s payload_keys=%s",
                peticion.id,
                endpoint,
                db_to_use,
                list(payload_guardar.keys()),
            )

        payload_a_enviar = sanitizar_payload_para_api_faclatam(
            payload_para_cola if payload_para_cola is not None else payload
        )
        if payload_para_cola is not None:
            logger.info(
                "Enviando a SQS solo payload Faclatam (payload_para_cola), peticion_id=%s: %s",
                peticion.id,
                payload_a_enviar,
            )
        try:
            result = self.enviar_a_cola(
                payload=payload_a_enviar,
                endpoint=endpoint,
                company_id=company_id,
                peticion_id=str(peticion.id),
                documento_id=documento_id,
                method=method,
            )
            sqs_message_id = result["sqs_message_id"]
            peticion.sqs_message_id = sqs_message_id
            peticion.save(
                using=db_to_use, update_fields=["sqs_message_id", "updated_at"]
            )
            logger.info(
                "FaclatamPeticion %s actualizado sqs_message_id en DB %s",
                peticion.id,
                db_to_use,
            )
        except FaclatamError:
            raise
        except Exception as e:
            logger.exception("Error al enviar petición %s a SQS: %s", peticion.id, e)
            peticion.marcar_como_error(f"Error al enviar a SQS: {e!s}")
            raise FaclatamError(
                message=f"Error al encolar: {e!s}",
                code="FAC_004",
            ) from e

        return {
            "id": peticion.id,
            "estado": peticion.estado,
            "sqs_message_id": sqs_message_id,
            "created_at": peticion.created_at.isoformat(),
            "documento_id": documento_id,
        }

    def enviar_peticion(
        self,
        documento_id: int,
        payload: Dict,
        endpoint: Optional[str] = None,
        user=None,
        company_id: Optional[int] = None,
        using_db: Optional[str] = None,
        method: str = "POST",
        eventos_siguientes: Optional[List[Dict]] = None,
    ) -> Dict:
        """Encola una petición en AWS SQS para ser procesada por Faclatam/DIAN.

        Args:
            documento_id: ID del documento a procesar
            payload: Datos a enviar a Faclatam
            endpoint: Sufijo del endpoint API (ej. "invoice", "numbering-range").
                      Se combina con la base FACLATAM_API_ENDPOINT → /api/ubl2.1/<endpoint>.
                      Si no se pasa, se usa el del payload ("endpoint") o el por defecto.
            user: Usuario que envía la petición (opcional, para obtener company_id)
            company_id: ID de SuscriptorEmpresa (opcional). Si se pasa, se usa en lugar de user.empresa.id.
                        Útil para tareas programadas donde no hay usuario.
            using_db: Alias de BD donde está el documento (opcional). Para reenvío multi-BD.
            method: Método HTTP para la API (GET, POST, PUT, DELETE). Default POST.
            eventos_siguientes: Opcional. Lista de eventos DIAN a encolar tras el callback (envío secuencial).

        Returns:
            Dict con información de la petición creada

        Raises:
            FaclatamDocumentoNotFoundError: Si el documento no existe
            FaclatamValidationError: Si hay errores de validación
        """
        assert_facturacion_electronica_enabled()
        # Validar que el documento existe
        qs = Documento.objects.filter(id=documento_id)
        if using_db:
            qs = qs.using(using_db)
        try:
            documento = qs.get()
        except Documento.DoesNotExist:
            raise FaclatamDocumentoNotFoundError()

        # Validar payload
        if not payload:
            raise FaclatamValidationError(
                campo="payload", mensaje="El payload no puede estar vacío"
            )

        endpoint_suffix = (
            (endpoint or "").strip()
            or (payload.get("endpoint") or "").strip()
            or "invoice"
        )
        resolved_company_id = resolve_company_id_for_faclatam(
            company_id=company_id,
            user=user,
            using_db=using_db,
        )

        result = self.crear_peticion_y_enviar_a_cola(
            payload=payload,
            endpoint=endpoint_suffix,
            company_id=resolved_company_id,
            documento_id=documento_id,
            using_db=using_db,
            method=method,
            eventos_siguientes=eventos_siguientes,
        )

        return {
            "id": result["id"],
            "documento_id": documento_id,
            "estado": result["estado"],
            "sqs_message_id": result["sqs_message_id"],
            "created_at": result["created_at"],
        }

    ENDPOINT_NUMBERING_RANGE = "numbering-range"
    """
    Sufijo del endpoint para consultar rangos de numeración (technical_key).
    """

    @staticmethod
    def _post_numbering_range_y_parsear_json(
        url: str,
        headers: Dict[str, str],
        body: Dict[str, Any],
        timeout: int,
        *,
        contexto_log: str = "numbering-range",
    ) -> Optional[Dict[str, Any]]:
        try:
            resp = requests.post(
                url,
                json=body,
                headers=headers,
                timeout=timeout,
            )
            resp.raise_for_status()
            return resp.json() if resp.text else {}
        except requests.HTTPError as e:
            body_preview = (
                e.response.text[:500] if e.response and e.response.text else ""
            )
            logger.warning(
                "%s HTTP error %s: %s. Body: %s",
                contexto_log,
                e.response.status_code if e.response else "",
                e,
                body_preview,
            )
            return None
        except requests.RequestException as e:
            logger.warning(
                "%s request falló url=%s error=%s",
                contexto_log,
                url,
                e,
                exc_info=False,
            )
            return None
        except (ValueError, TypeError) as e:
            logger.warning("%s respuesta no es JSON válido: %s", contexto_log, e)
            return None

    @staticmethod
    def _url_numbering_range_faclatam(api_url: str) -> str:
        base = (api_url or "").rstrip("/")
        return f"{base}/api/ubl2.1/{FaclatamService.ENDPOINT_NUMBERING_RANGE}"

    @staticmethod
    def _headers_bearer_numbering_range(api_key: str) -> Dict[str, str]:
        return {
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
            "Accept": "application/json",
        }

    @staticmethod
    def obtener_technical_key_desde_numbering_range(
        numero_resolucion: str,
        prefix: str = "",
    ) -> Optional[str]:
        """Consulta la API Faclatam numbering-range para obtener la technical_key de la
        resolución. Se envía IDSoftware en el body y el token en headers.

        La DIAN/Faclatam puede devolver:
        - Una lista directamente cuando hay dos o más resoluciones: [{...}, {...}]
        - Un objeto con la lista en una clave (data, numberingRanges, etc.)

        Args:
            numero_resolucion: Número de resolución a buscar.
            prefix: Prefijo (opcional) para afinar la búsqueda.

        Returns:
            technical_key si se encuentra en la respuesta; None si no hay respuesta
            válida o no se encuentra coincidencia.
        """
        api_url = (getattr(settings, "FACLATAM_API_URL", "") or "").rstrip("/")
        api_key = getattr(settings, "FACLATAM_API_KEY", "") or ""
        id_software = getattr(settings, "FACLATAM_ID_SOFTWARE", "") or ""
        timeout = getattr(settings, "FACLATAM_TIMEOUT", 60)

        if not api_url or not api_key or not id_software:
            logger.warning(
                "FACLATAM_API_URL, FACLATAM_API_KEY o FACLATAM_ID_SOFTWARE no configurados"
            )
            return None

        url = FaclatamService._url_numbering_range_faclatam(api_url)
        headers = FaclatamService._headers_bearer_numbering_range(api_key)
        body = {"IDSoftware": id_software}

        logger.info(
            "[numbering-range] Llamando a url=%s (resolution=%s)",
            url,
            numero_resolucion,
        )
        data = FaclatamService._post_numbering_range_y_parsear_json(
            url,
            headers,
            body,
            timeout,
            contexto_log="[numbering-range]",
        )
        if data is None:
            return None
        import json as _json

        _full = _json.dumps(data, ensure_ascii=False) if data else "(vacío)"
        logger.info("[numbering-range] Respuesta completa recibida: %s", _full)
        _preview = _full[:2000] + ("..." if len(_full) > 2000 else "")
        logger.info("[numbering-range] Preview: %s", _preview)

        return FaclatamService.extraer_technical_key_desde_respuesta_numbering_range(
            data, (numero_resolucion or "").strip(), (prefix or "").strip()
        )

    @staticmethod
    def _buscar_number_range_response_recursivo(obj: Any, depth: int = 0) -> Any:
        if depth > 15:
            return None
        if isinstance(obj, dict):
            if "NumberRangeResponse" in obj:
                return obj["NumberRangeResponse"]
            for v in obj.values():
                r = FaclatamService._buscar_number_range_response_recursivo(
                    v, depth + 1
                )
                if r is not None:
                    return r
        elif isinstance(obj, list):
            for v in obj:
                r = FaclatamService._buscar_number_range_response_recursivo(
                    v, depth + 1
                )
                if r is not None:
                    return r
        return None

    @staticmethod
    def _extraer_items_respuesta_numbering_range(data: Any) -> List[Dict[str, Any]]:
        """Extrae la lista de items (resoluciones/rangos) de una respuesta del endpoint
        numbering-range de Faclatam/DIAN.

        Retorna lista de dicts tal como vienen.
        """
        if not data:
            return []
        items: List[Dict[str, Any]] = []

        if isinstance(data, list):
            items = [i for i in data if isinstance(i, dict)]
        elif isinstance(data, dict):
            root = (
                data.get("ResponseDian")
                or data.get("data")
                or data.get("response")
                or data
            )
            rlist = (root.get("Envelope") or {}).get("Body") or {}
            rlist = (rlist.get("GetNumberingRangeResponse") or {}).get(
                "GetNumberingRangeResult"
            ) or {}
            rlist = rlist.get("ResponseList") or {}
            nr = rlist.get("NumberRangeResponse") or (
                FaclatamService._buscar_number_range_response_recursivo(data)
            )
            if nr is not None:
                items = (
                    [nr]
                    if isinstance(nr, dict)
                    else [i for i in nr if isinstance(i, dict)]
                )
            if not items:
                for key in (
                    "data",
                    "numberingRanges",
                    "NumberingRanges",
                    "ranges",
                    "items",
                    "results",
                ):
                    val = data.get(key)
                    if isinstance(val, list):
                        items = [i for i in val if isinstance(i, dict)]
                        break
        return items

    @staticmethod
    def _valor_campo_item_numbering_range(
        item: Dict[str, Any], key: str, *alt_keys: str
    ) -> Any:
        for k in (key,) + alt_keys:
            v = item.get(k)
            if v is not None and v != "":
                return v
        return None

    @staticmethod
    def encontrar_item_resolucion_numbering_range(
        data: Any,
        numero_resolucion: str,
        prefix: str = "",
    ) -> Optional[Dict[str, Any]]:
        """
        Localiza el ítem DIAN de una resolución (aunque TechnicalKey sea nil).
        """
        if not data:
            return None
        items = FaclatamService._extraer_items_respuesta_numbering_range(data)
        num_norm = (numero_resolucion or "").strip()
        prefix_norm = (prefix or "").strip().upper()
        for item in items:
            if not isinstance(item, dict):
                continue
            res_num = (
                item.get("ResolutionNumber")
                or item.get("resolutionNumber")
                or item.get("resolution_number")
                or item.get("Resolution")
                or item.get("resolution")
                or ""
            )
            if not FaclatamService._numero_resolucion_coincide_dian(res_num, num_norm):
                continue
            if prefix_norm:
                item_prefix = (
                    item.get("Prefix")
                    or item.get("prefix")
                    or item.get("prefijo")
                    or ""
                )
                item_prefix = str(item_prefix).strip().upper()
                if item_prefix and item_prefix != prefix_norm:
                    continue
            return item
        return None

    @staticmethod
    def _technical_key_normalizado_item_numbering_range(
        technical_key_raw: Any,
    ) -> Optional[str]:
        if isinstance(technical_key_raw, dict):
            return (
                technical_key_raw.get("_value") or technical_key_raw.get("#text") or ""
            ).strip() or None
        if isinstance(technical_key_raw, str) and (technical_key_raw or "").strip():
            return technical_key_raw.strip()
        return None

    @staticmethod
    def _vigencia_meses_entre_fechas_resolucion(
        valid_date_from_raw: Any,
        valid_date_to_raw: Any,
    ) -> Optional[int]:
        if not valid_date_from_raw or not valid_date_to_raw:
            return None
        try:
            s_from = str(valid_date_from_raw).strip()[:10]
            s_to = str(valid_date_to_raw).strip()[:10]
            d_from = datetime.strptime(s_from, "%Y-%m-%d").date()
            d_to = datetime.strptime(s_to, "%Y-%m-%d").date()
            return (d_to.year - d_from.year) * 12 + (d_to.month - d_from.month)
        except (ValueError, TypeError):
            return None

    @staticmethod
    def _normalizar_item_resolucion_dian(item: Dict[str, Any]) -> Dict[str, Any]:
        """
        Convierte un item de la respuesta numbering-range a un dict plano para el front.
        """
        _val = FaclatamService._valor_campo_item_numbering_range

        technical_key = _val(item, "technical_key", "technicalKey", "TechnicalKey")
        technical_key = FaclatamService._technical_key_normalizado_item_numbering_range(
            technical_key
        )

        valid_date_from_raw = _val(
            item,
            "ValidDateFrom",
            "validDateFrom",
            "valid_date_from",
            "fecha_desde_vigencia",
        )
        valid_date_to_raw = _val(
            item,
            "ValidDateTo",
            "validDateTo",
            "valid_date_to",
            "fecha_hasta_vigencia",
        )
        vigencia_meses = FaclatamService._vigencia_meses_entre_fechas_resolucion(
            valid_date_from_raw, valid_date_to_raw
        )

        return {
            "numero_resolucion": _val(
                item,
                "ResolutionNumber",
                "resolutionNumber",
                "resolution_number",
                "Resolution",
                "resolution",
            )
            or "",
            "prefijo": _val(item, "Prefix", "prefix", "prefijo") or "",
            "factura_inicial": _val(item, "From", "from", "FromNumber"),
            "factura_final": _val(item, "To", "to", "ToNumber"),
            "fecha_desde": valid_date_from_raw,
            "fecha_hasta": valid_date_to_raw,
            "valid_date_from": valid_date_from_raw,
            "valid_date_to": valid_date_to_raw,
            "vigencia": vigencia_meses,
            "technical_key": technical_key,
        }

    @staticmethod
    def _credenciales_numbering_range_por_empresa(
        company_id: Optional[int],
    ) -> Tuple[str, str, str]:
        api_url = (
            getattr(settings, "URL_BASE_FACLATAM", "")
            or getattr(settings, "FACLATAM_API_URL", "")
            or ""
        ).rstrip("/")
        api_key = ""
        id_software = ""
        if company_id:
            using_db = get_company_db_name(company_id) or "default"
            api_key = ConfiguracionGeneral.get_text(
                CONFIG_FACLATAM_TOKEN_EMPRESA_PREFIX,
                default="",
                using_db=using_db,
            ).strip()
            id_software = ConfiguracionGeneral.get_text(
                CONFIG_FACLATAM_SOFTWARE_ID_EMPRESA_PREFIX,
                default="",
                using_db=using_db,
            ).strip()
        return api_url, api_key, id_software

    @staticmethod
    def _numero_resolucion_coincide_dian(api_val: Any, numero: str) -> bool:
        our = (numero or "").strip()
        if not our:
            return False
        s = (str(api_val).strip() if api_val is not None else "") or ""
        if s == our:
            return True
        if s.isdigit() and our.isdigit() and int(s) == int(our):
            return True
        return False

    @staticmethod
    def _technical_key_desde_item_numbering_range(
        item: Dict[str, Any]
    ) -> Optional[str]:
        key = item.get("TechnicalKey") or item.get("technical_key")
        if (
            isinstance(key, dict)
            and (key.get("_attributes") or {}).get("nil") == "true"
        ):
            return None
        if isinstance(key, str) and key.strip():
            return key.strip()
        if key is not None and not isinstance(key, dict):
            return str(key).strip()
        return None

    @staticmethod
    def consultar_resoluciones_desde_numbering_range(
        company_id: Optional[int] = None,
    ) -> List[Dict[str, Any]]:
        """Consulta el endpoint numbering-range de Faclatam para obtener la lista de
        resoluciones que tiene la DIAN para la empresa. Es la fuente para el endpoint
        consultar-crear-resoluciones-dian (solo esas se pasan al front).

        Args:
            company_id: ID de la empresa; si se pasa, se usa el token de
                ConfiguracionGeneral (BD empresa) si existe; si no, FACLATAM_API_KEY.

        Returns:
            Lista de dicts normalizados (numero_resolucion, prefijo, factura_inicial,
            factura_final, technical_key, etc.). Lista vacía si falla la llamada.
        """
        api_url, api_key, id_software = (
            FaclatamService._credenciales_numbering_range_por_empresa(company_id)
        )
        timeout = getattr(settings, "FACLATAM_TIMEOUT", 60)

        if not api_url or not api_key or not id_software:
            logger.warning(
                "[numbering-range] consultar_resoluciones: FACLATAM_API_URL o "
                "ConfiguracionGeneral (faclatam_token_empresa, faclatam_software_id_empresa) no configurados"
            )
            return []

        url = FaclatamService._url_numbering_range_faclatam(api_url)
        headers = FaclatamService._headers_bearer_numbering_range(api_key)
        body = {"IDSoftware": id_software}

        data = FaclatamService._post_numbering_range_y_parsear_json(
            url,
            headers,
            body,
            timeout,
            contexto_log="[numbering-range] consultar_resoluciones",
        )
        if data is None:
            return []

        items = FaclatamService._extraer_items_respuesta_numbering_range(data)
        return [FaclatamService._normalizar_item_resolucion_dian(i) for i in items]

    _TECHNICAL_KEY_KEYS = ("technical_key", "technicalKey")

    @staticmethod
    def _get_technical_key_from_dict(data: Dict) -> Optional[str]:
        """
        Obtiene technical_key de un dict por claves estándar.
        """
        for key in FaclatamService._TECHNICAL_KEY_KEYS:
            v = data.get(key)
            if isinstance(v, str) and v.strip():
                return v.strip()
        return None

    @staticmethod
    def get_technical_key_para_resolucion(
        response_data: Any,
        numero_resolucion: str = "",
        prefix: str = "",
    ) -> Optional[str]:
        """Obtiene technical_key desde cualquier forma de respuesta (raíz,
        response.resolution, DIAN).

        Reutilizable en callbacks de numbering-range y config/resolution.
        """
        if not response_data or not isinstance(response_data, dict):
            return None
        tk = FaclatamService._get_technical_key_from_dict(response_data)
        if tk:
            return tk
        resolution_obj = response_data.get("resolution") or {}
        if isinstance(resolution_obj, dict):
            tk = FaclatamService._get_technical_key_from_dict(resolution_obj)
            if tk:
                return tk
        return FaclatamService.extraer_technical_key_desde_respuesta_numbering_range(
            response_data, (numero_resolucion or "").strip(), (prefix or "").strip()
        )

    @staticmethod
    def extraer_technical_key_desde_respuesta_numbering_range(
        data: Any, numero_resolucion: str, prefix: str = ""
    ) -> Optional[str]:
        """
        Extrae technical_key de una respuesta ya obtenida del endpoint numbering-range
        (para usar en el callback cuando el Lambda solo llama a numbering-range y
        devuelve esa respuesta).
        """
        if isinstance(data, dict):
            for k in ("technical_key", "technicalKey", "TechnicalKey"):
                if isinstance(data.get(k), str) and data[k].strip():
                    return data[k].strip()
        item = FaclatamService.encontrar_item_resolucion_numbering_range(
            data, numero_resolucion, prefix
        )
        if not item:
            return None
        return FaclatamService._technical_key_desde_item_numbering_range(item)

    @staticmethod
    def consultar_estado(peticion_id: int) -> Dict:
        """Consulta el estado de una petición.

        Args:
            peticion_id: ID de la petición

        Returns:
            Dict con información del estado de la petición

        Raises:
            FaclatamPeticionNotFoundError: Si la petición no existe
        """
        try:
            peticion = FaclatamPeticion.objects.get(id=peticion_id)
            logger.info(
                f"Petición {peticion_id} encontrada: estado={peticion.estado}, "
                f"sqs_message_id={peticion.sqs_message_id}, company_id={peticion.company_id}"
            )
        except FaclatamPeticion.DoesNotExist:
            logger.warning(f"Petición {peticion_id} no encontrada")
            raise FaclatamPeticionNotFoundError()

        return {
            "id": peticion.id,
            "documento_id": peticion.documento_id,
            "estado": peticion.estado,
            "endpoint": peticion.endpoint,
            "intentos": peticion.intentos,
            "max_intentos": peticion.max_intentos,
            "respuesta": peticion.respuesta,
            "error_mensaje": peticion.error_mensaje,
            "created_at": peticion.created_at.isoformat(),
            "updated_at": peticion.updated_at.isoformat(),
            "procesado_at": (
                peticion.procesado_at.isoformat() if peticion.procesado_at else None
            ),
        }

    @staticmethod
    def obtener_peticiones_pendientes() -> list:
        """
        Obtiene todas las peticiones pendientes.
        """
        return list(
            FaclatamPeticion.objects.filter(
                estado=FaclatamPeticionEstado.PENDIENTE
            ).order_by("created_at")
        )

    @staticmethod
    def consultar_eventos_cufe_por_cola(
        cufe: str, user=None, documento_id: Optional[int] = None
    ) -> Dict:
        """Consulta eventos por CUFE usando la cola SQS (asíncrono).

        Crea una petición en BD y la envía a la cola para procesamiento asíncrono.

        Args:
            cufe: CUFE del documento electrónico
            user: Usuario que realiza la consulta (opcional, para obtener company_id)
            documento_id: ID del documento si existe localmente (opcional)

        Returns:
            Dict con información de la petición creada (id, estado, sqs_message_id)

        Raises:
            FaclatamValidationError: Si el CUFE es inválido
        """
        cufe = (cufe or "").strip()
        if not cufe:
            raise FaclatamValidationError(
                campo="cufe",
                mensaje=_("CUFE es requerido"),
            )

        # Construir endpoint con CUFE: status/events-document/{cufe}
        endpoint = f"status/events-document/{cufe}"

        # Payload para la consulta
        payload = {"document_reference": {"cufe": cufe}}

        company_id = None
        if user and hasattr(user, "empresa") and user.empresa:
            company_id = user.empresa.id

        service = FaclatamService()
        result = service.crear_peticion_y_enviar_a_cola(
            payload=payload,
            endpoint=endpoint,
            company_id=company_id,
            documento_id=documento_id,
            method="POST",
        )

        logger.info(
            "Consulta eventos CUFE encolada - peticion_id=%s cufe=%s documento_id=%s",
            result["id"],
            cufe[:20],
            documento_id,
        )

        return result

    @staticmethod
    def consultar_eventos_cufe(
        cufe: str, user=None, documento_id: Optional[int] = None
    ) -> Dict:
        """Consulta los eventos registrados en DIAN para un documento por CUFE usando
        SQS (asíncrono). La respuesta se procesará en el callback de Faclatam.

        Args:
            cufe: CUFE del documento electrónico
            user: Usuario autenticado (requerido para obtener company_id)
            documento_id: ID del documento si existe localmente (opcional)

        Returns:
            Dict con información de la petición encolada (id, estado, sqs_message_id)

        Raises:
            FaclatamValidationError: Si el CUFE es inválido o el usuario no está proporcionado
        """
        cufe = (cufe or "").strip()
        if not cufe:
            raise FaclatamValidationError(
                campo="cufe",
                mensaje=_("CUFE es requerido"),
            )

        if not user:
            raise FaclatamValidationError(
                campo="user",
                mensaje="Usuario es requerido para consultar eventos por CUFE usando SQS",
            )

        return FaclatamService.consultar_eventos_cufe_por_cola(
            cufe=cufe,
            user=user,
            documento_id=documento_id,
        )

    @staticmethod
    def _type_document_identification_id_empresa(tipo_persona: Optional[str]) -> int:
        """
        Faclatam config empresa: natural → 3, jurídica → 6.
        """
        if str(tipo_persona or "").lower() == TipoPersonaEmpresaChoices.JURIDICA:
            return 6
        return 3

    @staticmethod
    def _payload_empresa_desde_row(row: Dict[str, Any]) -> Dict[str, Any]:
        """Construye el dict base para Faclatam (Anexo 1) desde un dict con campos de
        SuscriptorEmpresa (p.

        ej. obtenido con .values()).
        """
        direccion = (row.get("direccion") or "Altura 123, Bogotá, Colombia").strip()
        telefono = (row.get("telefono") or "3178901234").strip()
        tipo_persona = row.get("tipo_persona")
        es_juridica = (
            str(tipo_persona or "").lower() == TipoPersonaEmpresaChoices.JURIDICA
        )
        return {
            "type_document_identification_id": FaclatamService._type_document_identification_id_empresa(
                tipo_persona
            ),
            "type_organization_id": 1 if es_juridica else 2,
            "type_regime_id": 1,  # 1=Responsable de IVA (ajustar si hay régimen)
            "type_liability_id": 117,  # No aplica
            "business_name": (row.get("razon_social") or "").strip(),
            "merchant_registration": "0000000-00",
            "municipality_id": 832,
            "address": direccion,
            "phone": telefono,
            "email": (row.get("email") or "").strip(),
        }

    @staticmethod
    def _aplicar_validated_data_payload_empresa(
        payload: Dict[str, Any],
        validated_data: Optional[Dict[str, Any]],
    ) -> Dict[str, Any]:
        if not validated_data:
            return payload
        result = dict(payload)
        for key in (
            "type_document_identification_id",
            "type_organization_id",
            "type_regime_id",
            "type_liability_id",
            "business_name",
            "merchant_registration",
            "municipality_id",
            "address",
            "phone",
            "email",
        ):
            if key in validated_data:
                result[key] = validated_data[key]
        return result

    @staticmethod
    def _base_payload_empresa_desde_usuario(user: Any) -> Dict[str, Any]:
        if not user or not getattr(user, "empresa_id", None):
            return {}
        empresa = get_empresa_from_default(user.empresa_id)
        if not empresa:
            raise FaclatamValidationError(
                "No se encontró la empresa del usuario en la base de datos."
            )
        row = {
            "razon_social": empresa.razon_social or "",
            "email": empresa.email or "",
            "direccion": (empresa.direccion or "").strip(),
            "telefono": (empresa.telefono or "").strip(),
            "tipo_persona": getattr(empresa, "tipo_persona", None)
            or TipoPersonaEmpresaChoices.NATURAL,
        }
        return FaclatamService._payload_empresa_desde_row(row)

    @staticmethod
    def _endpoint_config_empresa_por_nit(nit: str) -> str:
        nit_digits = re.sub(r"\D", "", str(nit)) or "0"
        dv = calcular_dv_nit(nit_digits) if nit_digits != "0" else "0"
        return f"config/{nit_digits}/{dv}"

    @staticmethod
    def _credenciales_software_setup_por_empresa(
        company_id: int,
    ) -> Tuple[str, Any]:
        using_db = get_company_db_name(company_id) or "default"
        software_id = ConfiguracionGeneral.get_text(
            CONFIG_FACLATAM_SOFTWARE_ID_EMPRESA_PREFIX,
            default="",
            using_db=using_db,
        ).strip()
        software_pin = ConfiguracionGeneral.get_text(
            CONFIG_FACLATAM_SOFTWARE_PIN_EMPRESA_PREFIX,
            default="",
            using_db=using_db,
        ).strip()
        if not software_id:
            software_id = SOFTWARE_ID_DEFAULT
        if not software_pin:
            software_pin = SOFTWARE_PIN_DEFAULT
        return software_id, software_pin

    def _encolar_configuracion_software_setup(
        self,
        company_id: int,
        software_id: str,
        software_pin: Any,
    ) -> List[Dict[str, Any]]:
        software_results: List[Dict[str, Any]] = []
        for payload_sw, endpoint_sw in FaclatamService._payloads_endpoints_software(
            software_id, software_pin
        ):
            r = self.crear_peticion_y_enviar_a_cola(
                payload=payload_sw,
                endpoint=endpoint_sw,
                company_id=company_id,
                method=METHOD_PUT,
            )
            software_results.append(
                {
                    "endpoint": endpoint_sw,
                    "peticion_id": r.get("peticion_id"),
                    "sqs_message_id": r.get("sqs_message_id"),
                }
            )
        return software_results

    @staticmethod
    def _respuesta_encolar_setup_completo_faclatam(
        r_empresa: Dict[str, Any],
        endpoint_empresa: str,
        software_results: List[Dict[str, Any]],
        r_resoluciones: Any,
    ) -> Dict[str, Any]:
        return {
            "message": (
                "Configuración inicial encolada: empresa, 3 software, 3 resoluciones de pruebas. "
                "Opcional: enviar certificado (archivo + password) en el mismo request."
            ),
            "empresa": {
                "endpoint": endpoint_empresa,
                "peticion_id": r_empresa.get("peticion_id"),
                "sqs_message_id": r_empresa.get("sqs_message_id"),
            },
            "software": software_results,
            "resoluciones": r_resoluciones,
        }

    @staticmethod
    def construir_payload_empresa_faclatam(
        validated_data: Optional[Dict[str, Any]] = None,
        user: Optional[Any] = None,
    ) -> Dict[str, Any]:
        """
        Construye el JSON para configurar empresa en Faclatam (Anexo 1).
        - Si se pasa `user` (usuario logueado), se cargan los datos de la empresa
          desde la BD default (SuscriptorEmpresa) y se usan como base.
        - Cualquier clave en `validated_data` sobrescribe la base.
        - Si no se pasa `user` o el usuario no tiene empresa, todos los campos
          deben venir en `validated_data` (mismo formato que ConfigurarEmpresaFaclatamSerializer).
        """
        base = FaclatamService._base_payload_empresa_desde_usuario(user) if user else {}

        if not base and (not validated_data or not validated_data.keys()):
            raise FaclatamValidationError(
                "Indique usuario con empresa o envíe todos los campos del payload (type_document_identification_id, type_organization_id, type_regime_id, type_liability_id, business_name, municipality_id, address, phone, email)."
            )

        return FaclatamService._aplicar_validated_data_payload_empresa(
            dict(base), validated_data
        )

    @staticmethod
    def _payloads_endpoints_software(
        software_id: str, software_pin: str
    ) -> List[Tuple[Dict[str, Any], str]]:
        """Retorna los 3 (payload, endpoint) para configurar software:

        Factura venta, Doc. Equivalente POS, Doc. Soporte. Reutilizable por vista y
        setup completo.
        """
        return [
            (
                {"id": software_id, "pin": software_pin},
                ENDPOINT_CONFIG_SOFTWARE,
            ),
            (
                {"ideqdocs": software_id, "pineqdocs": software_pin},
                ENDPOINT_CONFIG_SOFTWARE_EQDOCS,
            ),
            (
                {
                    "idsupportdocument": software_id,
                    "pinsupportdocument": software_pin,
                },
                ENDPOINT_CONFIG_SOFTWARE_SUPPORT,
            ),
        ]

    @staticmethod
    def get_payload_endpoint_software(
        tipo: str, software_id: str, software_pin: str
    ) -> Tuple[Dict[str, Any], str]:
        """Retorna (payload, endpoint) para un tipo de configuración de software.

        tipo: "factura" | "eqdocs" | "soporte". Por defecto factura.
        """
        tipos_map = {
            "factura": 0,
            "eqdocs": 1,
            "soporte": 2,
        }
        idx = tipos_map.get((tipo or "").strip().lower(), 0)
        lista = FaclatamService._payloads_endpoints_software(software_id, software_pin)
        return lista[min(idx, len(lista) - 1)]

    def encolar_setup_completo_faclatam(
        self,
        user: Any,
        validated_data_empresa: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        """Encola en un solo flujo: 1) configurar empresa, 2) los 3 configurar software,
        3) las 3 resoluciones de pruebas. No incluye certificado (requiere subir archivo
        por separado).

        Args:
            user: Usuario con empresa asignada (user.empresa_id).
            validated_data_empresa: Datos opcionales para sobrescribir payload de empresa (mismo formato que ConfigurarEmpresaFaclatamSerializer).

        Returns:
            Dict con empresa, software (lista de 3), resoluciones y message.

        Raises:
            FaclatamValidationError: Si el usuario no tiene empresa.
            FaclatamError: Si falla el envío a SQS.
        """
        company_id = getattr(user, "empresa_id", None)
        if not company_id:
            raise FaclatamValidationError(
                "El usuario no tiene empresa asignada. Necesita empresa para el setup completo."
            )

        payload_empresa = FaclatamService.construir_payload_empresa_faclatam(
            validated_data=validated_data_empresa or {},
            user=user,
        )
        empresa = get_empresa_from_default(company_id)
        nit = (empresa.nit or "") if empresa else ""
        endpoint_empresa = FaclatamService._endpoint_config_empresa_por_nit(nit)

        r_empresa = self.crear_peticion_y_enviar_a_cola(
            payload=payload_empresa,
            endpoint=endpoint_empresa,
            company_id=company_id,
        )

        software_id, software_pin = (
            FaclatamService._credenciales_software_setup_por_empresa(company_id)
        )
        software_results = self._encolar_configuracion_software_setup(
            company_id, software_id, software_pin
        )

        from ewoa.inventory.services.resolucion_pruebas_faclatam_service import (
            ResolucionPruebasFaclatamService,
        )

        r_resoluciones = (
            ResolucionPruebasFaclatamService().registrar_resolucion_pruebas(user)
        )

        return FaclatamService._respuesta_encolar_setup_completo_faclatam(
            r_empresa,
            endpoint_empresa,
            software_results,
            r_resoluciones,
        )
