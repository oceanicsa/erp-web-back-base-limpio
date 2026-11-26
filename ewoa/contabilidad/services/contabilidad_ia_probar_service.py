"""
Prueba de propuesta de asiento IA (configuración empresa).
"""

from __future__ import annotations

from typing import Any

from django.contrib.auth.models import AbstractUser

from ewoa.contabilidad.errors.errores_contabilidad_metodo_ia import (
    ContabilidadMetodoIaDatosInvalidosError,
)
from ewoa.contabilidad.models.contabilidad_metodo_ia import ContabilidadMetodoIa
from ewoa.contabilidad.services.contabilidad_ia_inventario_proponer import (
    ContabilidadIaInventarioProponerService,
)
from ewoa.contabilidad.services.contabilidad_ia_mapeo_asiento import mapear_asiento_llm
from ewoa.contabilidad.services.contabilidad_metodo_ia_service import (
    ContabilidadMetodoIaService,
)
from ewoa.inventory.models.documentos import Documento


class ContabilidadIaProbarService:
    @classmethod
    def probar(cls, user: AbstractUser) -> dict[str, Any]:
        ContabilidadMetodoIaService._assert_perm(  # pylint: disable=protected-access
            user, "modificar"
        )
        documento = (
            Documento.objects.select_related(
                "tipo_de_documento",
                "tercero",
                "forma_de_pago",
            )
            .order_by("-id")
            .first()
        )
        if documento is None:
            raise ContabilidadMetodoIaDatosInvalidosError(
                "No hay movimientos para probar la contabilización con IA.",
                field="documento",
            )
        cfg = ContabilidadMetodoIa.obtener_o_crear()
        propuesta = ContabilidadIaInventarioProponerService.proponer(documento, cfg)
        raw = propuesta.get("_resultado_raw") or {}
        mapeado = mapear_asiento_llm(raw, cfg.umbral)
        lineas_totales = propuesta.get("_lineas_propuesta") or []
        mapeado["lineas_fijas"] = len(
            [ln for ln in lineas_totales if (ln.regla_motor or {}).get("capa") != "ia"]
        )
        return mapeado
