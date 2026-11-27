"""
Servicio para reenvío programado de facturación electrónica (documentos en estado ERROR).

Usado por el management command reenviar_facturacion_electronica_errores y por el
comando del admin que recorre todas las empresas.
"""

import logging
from typing import Any, Dict, Optional

from django.contrib.auth import get_user_model
from django.utils import timezone

from ewoa.core.models.suscriptor import SuscriptorEmpresa
from ewoa.core.services.deployment_guards import assert_facturacion_electronica_enabled
from ewoa.inventory.constants.tipo_documento_constants import TipoDocumentoConstants
from ewoa.inventory.models.documentos import DocumentoElectronico, EstadoEnvioChoices
from ewoa.inventory.services.documento_electronico_services import (
    DocumentoElectronicoService,
)
from ewoa.inventory.services.faclatam_service import FaclatamService
from ewoa.inventory.services.folio_resumen_service import (
    obtener_avisos_folios,
    obtener_proximo_inc_folio_disponible,
    obtener_totales_folios,
)

User = get_user_model()
logger = logging.getLogger(__name__)


def obtener_company_id_desde_db(using_db: str = "default") -> Optional[int]:
    """
    Obtiene el ID de SuscriptorEmpresa desde la BD indicada.
    En la BD de una empresa suele haber un solo registro de SuscriptorEmpresa.

    Returns:
        company_id (SuscriptorEmpresa.id) o None si no hay registro.
    """
    try:
        empresa = SuscriptorEmpresa.objects.using(using_db).first()
        return empresa.id if empresa else None
    except Exception as e:
        logger.warning("No se pudo obtener company_id desde BD %s: %s", using_db, e)
        return None


def ejecutar_envio_facturacion_electronica(
    documento_id: int,
    db_name: str = "default",
    user: Optional[User] = None,
    company_id_override: Optional[int] = None,
) -> Dict[str, Any]:
    """
    Ejecuta la misma lógica que el endpoint enviar_facturacion_electronica:
    valida documento, asigna folio si falta, carga datos, envía a Faclatam y marca ENVIANDO.

    Puede usarse con usuario (desde la API) o sin usuario (tarea programada), en cuyo caso
    se obtiene company_id desde SuscriptorEmpresa en la BD.

    Args:
        documento_id: ID del documento a enviar
        db_name: Alias de la base de datos (default para una sola BD por proceso)
        user: Usuario opcional; si no se pasa, se usa validación sin permisos y company_id desde BD
        company_id_override: Solo con ``user is None``: SuscriptorEmpresa.id para SQS/callback Faclatam.
            Si no se pasa, se mantiene el comportamiento anterior (primer registro en esa BD).

    Returns:
        Dict con resultado del envío (data, avisos_folios, etc.)

    Raises:
        Las mismas excepciones que validar_documento_para_envio / enviar_peticion
    """
    assert_facturacion_electronica_enabled()
    if user is not None:
        documento_obj, documento_electronico = (
            DocumentoElectronicoService.validar_documento_para_envio(user, documento_id)
        )
        from ewoa.core.services.company_db_resolver import get_company_db_name

        db_name = get_company_db_name(getattr(user, "empresa_id", None)) or "default"
        company_id = getattr(user, "empresa_id", None)
    else:
        documento_obj, documento_electronico = (
            DocumentoElectronicoService.validar_documento_para_envio_sin_permisos(
                documento_id, using_db=db_name
            )
        )
        company_id = (
            company_id_override
            if company_id_override is not None
            else obtener_company_id_desde_db(db_name)
        )

    if not documento_electronico.inc_folio_id:
        inc_folio = obtener_proximo_inc_folio_disponible(db_name)
        if inc_folio is None:
            from ewoa.inventory.errors.errores_documento_electronico import (
                DocumentoElectronicoSinFoliosDisponiblesError,
            )

            raise DocumentoElectronicoSinFoliosDisponiblesError()
        documento_electronico.inc_folio = inc_folio
        # Usar update() para no disparar signals de auditoría (evita consultas a BD equivocada)
        DocumentoElectronico.objects.using(db_name).filter(
            pk=documento_electronico.pk
        ).update(inc_folio=inc_folio, updated_at=timezone.now())

    servicio = DocumentoElectronicoService(documento_obj, documento_electronico)
    datos_factura = servicio.cargar_datos_para_envio()

    clase_doc = documento_obj.tipo_de_documento.clase_documento
    endpoint = (
        "invoice"
        if clase_doc == TipoDocumentoConstants.CLASE_FACTURA_VENTA
        else "credit-note"
    )

    service = FaclatamService()
    result = service.enviar_peticion(
        documento_id=int(documento_id),
        payload=datos_factura,
        endpoint=endpoint,
        user=user,
        company_id=company_id,
        using_db=db_name,
    )

    # Usar update() para no disparar signals de auditoría (evita consultas a BD equivocada)
    DocumentoElectronico.objects.using(db_name).filter(
        pk=documento_electronico.pk
    ).update(
        estado_envio=EstadoEnvioChoices.ENVIANDO,
        updated_at=timezone.now(),
    )

    totales = obtener_totales_folios(db_name)
    just_used_last = totales.folios_disponibles == 0
    avisos = obtener_avisos_folios(db_name, just_used_last_folio=just_used_last)

    if isinstance(result, dict):
        result["avisos_folios"] = avisos
    else:
        result = {"data": result, "avisos_folios": avisos}

    return result
