"""Servicio para registrar resolución de pruebas de habilitación en Faclatam (vía cola SQS)."""

import logging
from typing import Any, Dict, List

from ewoa.inventory.errors.errores_faclatam import (
    FaclatamEmpresaRequiredError,
    FaclatamError,
)
from ewoa.inventory.services.faclatam_service import (
    FaclatamService,
    id_software_habilitacion_empresa,
)

logger = logging.getLogger(__name__)


def _payloads_resoluciones_pruebas() -> List[Dict[str, Any]]:
    """
    Las 3 resoluciones de pruebas, cada una con su estructura exacta.
    Se envían en 3 peticiones separadas (1 → factura venta, 2 → nota débito, 3 → nota crédito).
    """
    return [
        {
            "type_document_id": 1,
            "prefix": "SETP",
            "resolution": "18760000001",
            "resolution_date": "2019-01-19",
            "technical_key": "fc8eac422eba16e22ffd8c6f94b3f40a6e38162c",
            "from": 990000000,
            "to": 995000000,
            "generated_to_date": 0,
            "date_from": "2019-01-19",
            "date_to": "2030-01-19",
        },
        {
            "type_document_id": 4,
            "from": 1,
            "to": 500,
            "prefix": "SETP",
        },
        {
            "type_document_id": 5,
            "from": 1,
            "to": 500,
            "prefix": "SETP",
        },
    ]


class ResolucionPruebasFaclatamService:
    """Servicio para registrar resolución de pruebas en Faclatam (3 peticiones separadas a SQS)."""

    def registrar_resolucion_pruebas(self, user) -> Dict:
        """
        Crea 3 peticiones distintas: una por cada resolución de pruebas (factura venta,
        nota débito, nota crédito). Cada una se envía por separado a la cola SQS.

        Returns:
            {"message": str, "data": {"peticiones": [resultado1, resultado2, resultado3]}}

        Raises:
            FaclatamEmpresaRequiredError: Usuario sin empresa.
            FaclatamError: Error al encolar alguna petición.
        """
        if not getattr(user, "empresa", None) or not user.empresa:
            raise FaclatamEmpresaRequiredError()

        company_id = user.empresa.id
        endpoint = "config/resolution"
        method = "PUT"
        service = FaclatamService()
        peticiones = []
        id_software = id_software_habilitacion_empresa(company_id)

        for payload in _payloads_resoluciones_pruebas():
            payload_resolucion = dict(payload)
            if id_software:
                payload_resolucion["IDSoftware"] = id_software
            result = service.crear_peticion_y_enviar_a_cola(
                payload=payload_resolucion,
                endpoint=endpoint,
                company_id=company_id,
                documento_id=None,
                method=method,
            )
            logger.info(
                "Resolución pruebas: petición id=%s company_id=%s type_document_id=%s",
                result["id"],
                company_id,
                payload.get("type_document_id"),
            )
            peticiones.append(
                {
                    "id": result["id"],
                    "estado": result["estado"],
                    "sqs_message_id": result["sqs_message_id"],
                    "created_at": result["created_at"],
                    "type_document_id": payload.get("type_document_id"),
                }
            )

        return {
            "message": "Resolución de pruebas de habilitación enviadas correctamente. Se procesarán de forma asíncrona.",
            "data": {"peticiones": peticiones},
        }
