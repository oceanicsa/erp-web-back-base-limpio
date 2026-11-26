"""
Consulta estado nómina electrónica (zipkey / CUNE) vía cola.
"""

from __future__ import annotations

from typing import Any, Dict, Optional

from ewoa.inventory.services.faclatam_service import FaclatamService
from ewoa.nomina.models.nomina_electronica import NominaElectronica
from ewoa.nomina.services.faclatam.constants import NEL_PAYLOAD_META_ID


class NominaFaclatamConsultaService:
    def __init__(self, *, company_id: int, using_db: Optional[str] = None):
        self.company_id = company_id
        self.using_db = using_db

    def encolar_consulta_zipkey(
        self,
        doc: NominaElectronica,
        zipkey: str,
    ) -> Dict[str, Any]:
        payload = {
            "sendmail": False,
            "sendmailtome": False,
            "is_payroll": True,
            NEL_PAYLOAD_META_ID: doc.id,
        }
        endpoint = f"status/zip/{zipkey}"
        service = FaclatamService()
        return service.crear_peticion_y_enviar_a_cola(
            payload=payload,
            endpoint=endpoint,
            company_id=self.company_id,
            documento_id=None,
            using_db=self.using_db,
            payload_para_cola=payload,
        )

    def encolar_consulta_cune(
        self,
        doc: NominaElectronica,
        cune: str,
    ) -> Dict[str, Any]:
        payload = {
            "sendmail": False,
            "atacheddocument_name_prefix": "",
            "is_payroll": True,
            NEL_PAYLOAD_META_ID: doc.id,
        }
        endpoint = f"status/document/{cune}"
        service = FaclatamService()
        return service.crear_peticion_y_enviar_a_cola(
            payload=payload,
            endpoint=endpoint,
            company_id=self.company_id,
            documento_id=None,
            using_db=self.using_db,
            payload_para_cola=payload,
        )

    @staticmethod
    def consultar_peticion(peticion_id: int) -> Dict[str, Any]:
        return FaclatamService.consultar_estado(peticion_id)
