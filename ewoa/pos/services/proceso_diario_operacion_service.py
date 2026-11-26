"""
Configuración Proceso diario (retail/restaurante) y validaciones de caja unificada.
"""

from __future__ import annotations

from typing import Any, Optional

from django.db import ProgrammingError

from ewoa.core.models.configuracion_general import ConfiguracionGeneral
from ewoa.inventory.constants.tipo_documento_constants import TipoDocumentoConstants
from ewoa.inventory.errors.errores_documento import DocumentoInvalidDataError
from ewoa.inventory.models.tipo_documento import TipoDocumento
from ewoa.pos.constants import (
    CONFIG_PROCESO_DIARIO_TIPO_OPERACION,
    CONFIG_UNIFICACION_POS_FACTURACION_UI,
    CONFIG_USA_PROCESO_DIARIO,
    TIPO_OPERACION_RESTAURANTE,
    TIPO_OPERACION_RETAIL,
)
from ewoa.pos.models.control_diario import PosControlDiario
from ewoa.pos.services.validaciones_comunes import (
    obtener_fecha_control_diario_aperturado_o_error,
)

_CLASES_VENTA_AFECTAN_CAJA = (
    TipoDocumentoConstants.CLASE_FACTURA_VENTA,
    TipoDocumentoConstants.CLASE_NC_FACTURA_VENTA,
    TipoDocumentoConstants.CLASE_ND_FACTURA_VENTA,
)


class ProcesoDiarioOperacionService:
    """Lectura de flags y reglas de negocio proceso diario."""

    @staticmethod
    def usa_proceso_diario(*, using_db: Optional[str] = None) -> bool:
        return ConfiguracionGeneral.get_bool(
            CONFIG_USA_PROCESO_DIARIO,
            default=False,
            using_db=using_db,
        )

    @staticmethod
    def tipo_operacion(*, using_db: Optional[str] = None) -> str:
        if not ProcesoDiarioOperacionService.usa_proceso_diario(using_db=using_db):
            return TIPO_OPERACION_RETAIL
        raw = (
            ConfiguracionGeneral.get_text(
                CONFIG_PROCESO_DIARIO_TIPO_OPERACION,
                default=TIPO_OPERACION_RETAIL,
                using_db=using_db,
            )
            or TIPO_OPERACION_RETAIL
        ).strip().lower()
        if raw == TIPO_OPERACION_RESTAURANTE:
            return TIPO_OPERACION_RESTAURANTE
        return TIPO_OPERACION_RETAIL

    @staticmethod
    def es_modo_restaurante(*, using_db: Optional[str] = None) -> bool:
        return (
            ProcesoDiarioOperacionService.usa_proceso_diario(using_db=using_db)
            and ProcesoDiarioOperacionService.tipo_operacion(using_db=using_db)
            == TIPO_OPERACION_RESTAURANTE
        )

    @staticmethod
    def unificacion_ui_habilitada(*, using_db: Optional[str] = None) -> bool:
        return ConfiguracionGeneral.get_bool(
            CONFIG_UNIFICACION_POS_FACTURACION_UI,
            default=True,
            using_db=using_db,
        )

    @staticmethod
    def hay_historial_caja(*, using_db: Optional[str] = None) -> bool:
        """True si alguna caja del tenant tuvo apertura o cierre."""
        qs = PosControlDiario.objects.all()
        if using_db:
            qs = qs.using(using_db)
        try:
            return qs.exists()
        except ProgrammingError:
            # Tenant aún sin migrar POS (p. ej. finalize tras provisioning)
            return False

    @staticmethod
    def payload_para_front(*, using_db: Optional[str] = None) -> dict[str, Any]:
        return {
            "usa_proceso_diario": ProcesoDiarioOperacionService.usa_proceso_diario(
                using_db=using_db
            ),
            "tipo_operacion": ProcesoDiarioOperacionService.tipo_operacion(
                using_db=using_db
            ),
            "unificacion_pos_facturacion_habilitada": (
                ProcesoDiarioOperacionService.unificacion_ui_habilitada(
                    using_db=using_db
                )
            ),
            "hay_historial_caja": ProcesoDiarioOperacionService.hay_historial_caja(
                using_db=using_db
            ),
        }

    @staticmethod
    def clase_documento_afecta_caja(clase_documento: int) -> bool:
        return clase_documento in _CLASES_VENTA_AFECTAN_CAJA

    @staticmethod
    def tipo_afecta_caja(tipo: TipoDocumento) -> bool:
        return ProcesoDiarioOperacionService.clase_documento_afecta_caja(
            int(tipo.clase_documento)
        )

    @staticmethod
    def validar_dia_abierto_si_proceso_diario(
        user: Any,
        tipo_documento: TipoDocumento,
        *,
        using_db: Optional[str] = None,
    ) -> None:
        """
        Exige turno POS abierto en la bodega del usuario para FV/NC/ND venta.

        Con ``usa_proceso_diario`` activo aplica a venta manual (POS y diseño B).
        No aplica a facturación masiva en cola (usa ``omitir_validacion_dia_caja``).
        """
        if not ProcesoDiarioOperacionService.usa_proceso_diario(using_db=using_db):
            return
        if not ProcesoDiarioOperacionService.tipo_afecta_caja(tipo_documento):
            return
        bodega_id = getattr(user, "bodega_id", None)
        if not bodega_id:
            raise DocumentoInvalidDataError(
                mensaje="No hay día aperturado.",
                solucion=(
                    "Asigne una caja al usuario y abra el día operativo "
                    "antes de facturar."
                ),
                error_code="CONDIA_007",
            )
        obtener_fecha_control_diario_aperturado_o_error(int(bodega_id))
