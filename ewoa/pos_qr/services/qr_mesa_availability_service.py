"""
Disponibilidad de mesa para comensal QR (antes de mostrar menú).

Regla alineada con el mapa Touch: cuenta abierta del mesero (documento EN_EDICION
sin qr_awaiting_payment) bloquea el acceso al menú.
"""

from __future__ import annotations

from ewoa.inventory.models.documentos import Documento, EstadoEdicionChoices
from ewoa.pos.models.control_diario import PosControlDiario
from ewoa.pos.services.item_documento_services import PosItemDocumentoService
from ewoa.pos.utils.fecha_operativa import obtener_fecha_operativa_pos
from ewoa.pos_qr.errors.errores_qr_order import QrMesaOcupadaError


class QrMesaAvailabilityService:
    @staticmethod
    def mesa_ocupada_por_cuenta_mesero(
        *,
        mesa_id: int,
        bodega_id: int,
        actor,
    ) -> bool:
        control = (
            PosControlDiario.objects.filter(
                bodega_id=bodega_id,
                esta_aperturado=True,
            )
            .order_by("-fecha")
            .first()
        )
        if control:
            fecha_dia = control.fecha
        else:
            fecha_dia = obtener_fecha_operativa_pos(user=actor, bodega_id=bodega_id)

        filtro_fecha = PosItemDocumentoService._q_documento_abierto_fecha_operativa(
            fecha_dia
        )
        return (
            Documento.objects.filter(
                filtro_fecha,
                mesa_id=mesa_id,
                estado_edicion=EstadoEdicionChoices.EN_EDICION,
                anulado=False,
            )
            .exclude(qr_awaiting_payment=True)
            .exists()
        )

    @classmethod
    def assert_mesa_disponible_para_comensal(
        cls,
        *,
        mesa_id: int,
        bodega_id: int,
        actor,
    ) -> None:
        if cls.mesa_ocupada_por_cuenta_mesero(
            mesa_id=mesa_id,
            bodega_id=bodega_id,
            actor=actor,
        ):
            raise QrMesaOcupadaError()
