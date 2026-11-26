"""
Registro automático de resolución nómina (Apidian tipos 9 y 10) en FacLatam.
"""

from __future__ import annotations

import logging
from typing import Dict, Tuple

from django.utils.translation import gettext as _

from ewoa.core.models.configuracion_general import ConfiguracionGeneral
from ewoa.inventory.constants.documento_electronico_constants import (
    CONFIG_FACLATAM_SOFTWARE_ID_EMPRESA_PREFIX,
    ENDPOINT_CONFIG_ENVIRONMENT,
    ENDPOINT_REGISTRAR_RESOLUCION,
    METHOD_PUT,
)
from ewoa.inventory.services.faclatam_service import FaclatamService
from ewoa.nomina.errors.errores_nomina import NominaError
from ewoa.nomina.services.faclatam.constants import (
    CONFIG_NEL_AMBIENTE,
    CONFIG_NEL_PREFIJO,
    CONFIG_NEL_RESOLUCION_DESDE,
    CONFIG_NEL_RESOLUCION_FACLATAM_STAMP,
    CONFIG_NEL_RESOLUCION_HASTA,
    NEL_AMBIENTE_HABILITACION,
    NEL_PREFIJO_DEFAULT,
    NEL_RESOLUCION_DESDE_DEFAULT,
    NEL_RESOLUCION_HASTA_HABILITACION,
    NEL_RESOLUCION_HASTA_PROD,
    TYPE_DOC_NOMINA_AJUSTE,
    TYPE_DOC_NOMINA_INDIVIDUAL,
)

logger = logging.getLogger(__name__)

_TYPE_IDS_NEL_RESOLUCION = (
    TYPE_DOC_NOMINA_INDIVIDUAL,
    TYPE_DOC_NOMINA_AJUSTE,
)


def _leer_entero_config(clave: str, *, using_db: str, default: int) -> int:
    raw = ConfiguracionGeneral.get_text(clave, default="", using_db=using_db).strip()
    if not raw:
        return default
    try:
        return int(raw)
    except ValueError:
        return default


def _rango_consecutivos_nomina(using_db: str) -> Tuple[int, int]:
    desde = _leer_entero_config(
        CONFIG_NEL_RESOLUCION_DESDE,
        using_db=using_db,
        default=NEL_RESOLUCION_DESDE_DEFAULT,
    )
    ambiente = ConfiguracionGeneral.get_text(
        CONFIG_NEL_AMBIENTE,
        default="",
        using_db=using_db,
    ).strip()
    habilitacion = ambiente == NEL_AMBIENTE_HABILITACION
    hasta_default = (
        NEL_RESOLUCION_HASTA_HABILITACION if habilitacion else NEL_RESOLUCION_HASTA_PROD
    )
    hasta = _leer_entero_config(
        CONFIG_NEL_RESOLUCION_HASTA,
        using_db=using_db,
        default=hasta_default,
    )
    hasta = max(hasta, desde)
    return desde, hasta


def _prefijo_nomina(using_db: str) -> str:
    return (
        ConfiguracionGeneral.get_text(
            CONFIG_NEL_PREFIJO,
            default=NEL_PREFIJO_DEFAULT,
            using_db=using_db,
        ).strip()
        or NEL_PREFIJO_DEFAULT
    )


def _payroll_type_environment_id(using_db: str) -> int:
    ambiente = ConfiguracionGeneral.get_text(
        CONFIG_NEL_AMBIENTE,
        default="",
        using_db=using_db,
    ).strip()
    if ambiente == NEL_AMBIENTE_HABILITACION:
        return 2
    return 1


def _stamp_resolucion(prefijo: str, desde: int, hasta: int, *, payroll_env: int) -> str:
    tipos = ",".join(str(t) for t in _TYPE_IDS_NEL_RESOLUCION)
    return f"{prefijo}|{desde}|{hasta}|{tipos}|env{payroll_env}"


def _encolar_ambiente_nomina(
    *,
    company_id: int,
    using_db: str,
    payroll_env: int,
    service: FaclatamService,
) -> None:
    payload = {"payroll_type_environment_id": payroll_env, "nomina": payroll_env}
    service.crear_peticion_y_enviar_a_cola(
        payload=payload,
        endpoint=ENDPOINT_CONFIG_ENVIRONMENT,
        company_id=company_id,
        documento_id=None,
        using_db=using_db,
        method=METHOD_PUT,
    )
    logger.info(
        "[NEL] Ambiente nómina FacLatam encolado company_id=%s env=%s",
        company_id,
        payroll_env,
    )


def _guardar_stamp(stamp: str, *, using_db: str) -> None:
    ConfiguracionGeneral.objects.using(using_db).update_or_create(
        configuracion=CONFIG_NEL_RESOLUCION_FACLATAM_STAMP,
        defaults={"valor_texto": stamp},
    )


def _payload_resolucion_nomina(
    *,
    type_document_id: int,
    prefijo: str,
    desde: int,
    hasta: int,
    id_software: str,
) -> Dict:
    payload = {
        "type_document_id": type_document_id,
        "prefix": prefijo,
        "from": desde,
        "to": hasta,
    }
    if id_software:
        payload["IDSoftware"] = id_software
    return payload


def asegurar_resolucion_nomina_en_faclatam(
    *,
    company_id: int,
    using_db: str,
) -> None:
    """Encola PUT config/resolution para tipos 9 (nómina) y 10 (nota ajuste).

    Idempotente: no reenvía si prefijo/rango/tipos no cambiaron en configuración.
    """
    prefijo = _prefijo_nomina(using_db)
    desde, hasta = _rango_consecutivos_nomina(using_db)
    payroll_env = _payroll_type_environment_id(using_db)
    stamp = _stamp_resolucion(prefijo, desde, hasta, payroll_env=payroll_env)
    previo = ConfiguracionGeneral.get_text(
        CONFIG_NEL_RESOLUCION_FACLATAM_STAMP,
        default="",
        using_db=using_db,
    ).strip()
    if previo == stamp:
        return

    id_software = ConfiguracionGeneral.get_text(
        CONFIG_FACLATAM_SOFTWARE_ID_EMPRESA_PREFIX,
        default="",
        using_db=using_db,
    ).strip()
    service = FaclatamService()
    try:
        _encolar_ambiente_nomina(
            company_id=company_id,
            using_db=using_db,
            payroll_env=payroll_env,
            service=service,
        )
        for type_document_id in _TYPE_IDS_NEL_RESOLUCION:
            payload = _payload_resolucion_nomina(
                type_document_id=type_document_id,
                prefijo=prefijo,
                desde=desde,
                hasta=hasta,
                id_software=id_software,
            )
            service.crear_peticion_y_enviar_a_cola(
                payload=payload,
                endpoint=ENDPOINT_REGISTRAR_RESOLUCION,
                company_id=company_id,
                documento_id=None,
                using_db=using_db,
                method=METHOD_PUT,
            )
            logger.info(
                "[NEL] Resolución FacLatam encolada type_document_id=%s "
                "company_id=%s prefijo=%s",
                type_document_id,
                company_id,
                prefijo,
            )
    except Exception as exc:  # pylint: disable=broad-exception-caught
        raise NominaError(
            code="NEL_012",
            message=_("No se pudo registrar la resolución de nómina en FacLatam"),
            solution=_("Verifique token, software y cola FacLatam; reintente el envío"),
            field="faclatam",
        ) from exc

    _guardar_stamp(stamp, using_db=using_db)
