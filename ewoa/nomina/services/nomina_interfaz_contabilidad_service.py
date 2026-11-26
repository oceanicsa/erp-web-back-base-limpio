"""
Encola reversión contable al devolver nómina a borrador.
"""

from __future__ import annotations

from typing import Any

from ewoa.contabilidad.constants.eventos_contabilidad import ORIGEN_NOMINA
from ewoa.contabilidad.services.reversion_interfaz_contabilidad_service import (
    ReversionInterfazContabilidadService,
)
from ewoa.nomina.models.liquidacion import NominaEncabezado


class NominaInterfazContabilidadService:
    @classmethod
    def encolar_reversion_si_aplica(
        cls,
        user,
        encabezado: NominaEncabezado,
    ) -> dict[str, Any]:
        return ReversionInterfazContabilidadService.encolar_si_aplica(
            user,
            origen=ORIGEN_NOMINA,
            referencia_id=encabezado.pk,
        )
