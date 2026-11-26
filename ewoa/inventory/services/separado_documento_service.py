"""
Reglas de negocio del documento Separado (estados, facturación).
"""

from __future__ import annotations

from decimal import Decimal
from typing import Any, Dict, List, Optional

from django.db.models import Sum
from django.utils.translation import gettext as _

from ewoa.inventory.constants.tipo_documento_constants import TipoDocumentoConstants
from ewoa.inventory.errors.errores_documento import DocumentoNotFoundError
from ewoa.inventory.errors.errores_separado import SeparadoEstadoInvalidoError
from ewoa.inventory.errors.errores_separado_abono import SeparadoAbonoReglaNegocioError
from ewoa.inventory.models.documentos import (
    Documento,
    EstadoPagoChoices,
    EstadoSeparadoChoices,
)
from ewoa.inventory.models.separado import (
    DocumentoSeparadoAbono,
    TipoDocumentoGeneracionDestino,
)
from ewoa.inventory.models.tipo_documento import TipoDocumento
from ewoa.inventory.services.separado_inventario_service import (
    SeparadoInventarioService,
)


class SeparadoDocumentoService:
    @staticmethod
    def es_documento_separado(documento: Documento) -> bool:
        return TipoDocumentoConstants.es_clase_separado(
            documento.tipo_de_documento.clase_documento
        )

    @classmethod
    def total_abonado_vigente(cls, documento_id: int) -> Decimal:
        total = (
            DocumentoSeparadoAbono.objects.filter(
                documento_id=documento_id,
                anulado=False,
            ).aggregate(s=Sum("valor"))
        ).get("s") or Decimal("0")
        return Decimal(str(total))

    @classmethod
    def saldo_pendiente(cls, documento: Documento) -> Decimal:
        total_doc = Decimal(str(documento.tot_gran_total or 0))
        abonado = cls.total_abonado_vigente(documento.id)
        pendiente = total_doc - abonado
        if pendiente < 0:
            return Decimal("0")
        return pendiente

    @classmethod
    def inicializar_estado_al_cerrar_edicion(cls, documento: Documento) -> None:
        if not cls.es_documento_separado(documento):
            return
        if documento.estado_separado is not None:
            return
        documento.estado_separado = EstadoSeparadoChoices.ACTIVO
        documento.save(update_fields=["estado_separado", "updated_at"])

    @classmethod
    def marcar_cancelado_por_anulacion(cls, documento: Documento) -> None:
        if not cls.es_documento_separado(documento):
            return
        if documento.estado_separado in (
            EstadoSeparadoChoices.FACTURADO,
            EstadoSeparadoChoices.CANCELADO,
        ):
            return
        documento.estado_separado = EstadoSeparadoChoices.CANCELADO
        documento.save(update_fields=["estado_separado", "updated_at"])
        from ewoa.inventory.constants.separado_constants import (
            MotivoLiberacionCompromisoChoices,
        )

        SeparadoInventarioService.liberar_compromisos_documento(
            documento,
            motivo=MotivoLiberacionCompromisoChoices.ANULACION,
        )

    @classmethod
    def validar_origen_listo_para_facturar(cls, documento: Documento) -> None:
        if not cls.es_documento_separado(documento):
            return
        if documento.estado_separado != EstadoSeparadoChoices.COMPLETADO:
            raise SeparadoEstadoInvalidoError(
                mensaje=_(
                    "Solo un separado completado (saldo en cero) "
                    "puede convertirse a factura de venta."
                ),
            )
        saldo = cls.saldo_pendiente(documento)
        if saldo > 0:
            raise SeparadoEstadoInvalidoError(
                mensaje=_(
                    "El separado tiene saldo pendiente de %(saldo)s. "
                    "Registre abonos hasta cubrir el total."
                )
                % {"saldo": saldo},
            )

    @classmethod
    def marcar_facturado(
        cls,
        documento_origen: Documento,
        documento_factura: Documento,
    ) -> None:
        if not cls.es_documento_separado(documento_origen):
            return
        SeparadoInventarioService.consumir_compromisos_al_facturar(documento_origen)
        documento_origen.estado_separado = EstadoSeparadoChoices.FACTURADO
        documento_origen.documento_factura_separado_id = documento_factura.id
        documento_origen.estado_pago = EstadoPagoChoices.PAGADO
        documento_origen.save(
            update_fields=[
                "estado_separado",
                "documento_factura_separado",
                "estado_pago",
                "updated_at",
            ]
        )

    @classmethod
    def tipos_destino_permitidos_ids(cls, tipo_origen_id: int) -> Optional[list[int]]:
        """None = sin restricción explícita (cualquier FV activa)."""
        ids = list(
            TipoDocumentoGeneracionDestino.objects.filter(
                tipo_documento_origen_id=tipo_origen_id
            ).values_list("tipo_documento_destino_id", flat=True)
        )
        if not ids:
            return None
        return ids

    @classmethod
    def queryset_tipos_destino_factura_venta(cls, tipo_origen: TipoDocumento):
        clases_cierre = (
            TipoDocumentoConstants.CLASE_FACTURA_VENTA,
            TipoDocumentoConstants.CLASE_REMISION_VENTA,
        )
        base = TipoDocumento.objects.filter(
            activo=True,
            clase_documento__in=clases_cierre,
        )
        permitidos = cls.tipos_destino_permitidos_ids(tipo_origen.id)
        if permitidos is not None:
            base = base.filter(id__in=permitidos)
        return base.order_by("codigo")

    @classmethod
    def listar_tipos_destino_factura_venta(cls, documento_id: int) -> Dict[str, Any]:
        try:
            documento = Documento.objects.select_related("tipo_de_documento").get(
                id=documento_id
            )
        except Documento.DoesNotExist:
            raise DocumentoNotFoundError()
        if not cls.es_documento_separado(documento):
            raise SeparadoAbonoReglaNegocioError(
                "SEPAB_020",
                "El documento no es un separado.",
                "Use un documento de clase Separado.",
                "documento_id",
            )
        tipos: List[Dict[str, Any]] = []
        for tipo in cls.queryset_tipos_destino_factura_venta(
            documento.tipo_de_documento
        ):
            tipos.append(
                {
                    "id": tipo.id,
                    "codigo": tipo.codigo,
                    "descripcion": tipo.descripcion,
                    "clase_documento": tipo.clase_documento,
                }
            )
        return {
            "message": _(
                "Tipos de documento permitidos para cerrar el separado "
                "(factura de venta o remisión)"
            ),
            "data": tipos,
        }

    @classmethod
    def recalcular_estado_por_abonos(cls, documento: Documento) -> None:
        if not cls.es_documento_separado(documento):
            return
        if documento.estado_separado in (
            EstadoSeparadoChoices.FACTURADO,
            EstadoSeparadoChoices.CANCELADO,
        ):
            return
        saldo = cls.saldo_pendiente(documento)
        nuevo = (
            EstadoSeparadoChoices.COMPLETADO
            if saldo <= 0
            else EstadoSeparadoChoices.ACTIVO
        )
        update_fields = []
        if documento.estado_separado != nuevo:
            documento.estado_separado = nuevo
            update_fields.append("estado_separado")
        pago = (
            EstadoPagoChoices.PAGADO
            if nuevo == EstadoSeparadoChoices.COMPLETADO
            else EstadoPagoChoices.SIN_PAGAR
        )
        if documento.estado_pago != pago:
            documento.estado_pago = pago
            update_fields.append("estado_pago")
        if update_fields:
            update_fields.append("updated_at")
            documento.save(update_fields=update_fields)

    @classmethod
    def validar_tipo_destino_permitido(
        cls,
        tipo_origen: TipoDocumento,
        tipo_destino_id: int,
    ) -> None:
        permitidos = cls.tipos_destino_permitidos_ids(tipo_origen.id)
        if permitidos is None:
            return
        if int(tipo_destino_id) not in permitidos:
            raise SeparadoAbonoReglaNegocioError(
                "SEPAB_060",
                "El tipo de factura de venta no está permitido para este separado.",
                "Elija un tipo de la lista de destinos configurados.",
                "tipo_documento_destino_id",
            )

    @classmethod
    def cerrar_factura_generada_desde_separado(
        cls,
        user,
        origen: Documento,
        destino: Documento,
    ) -> Documento:
        """
        Aplica abonos, cierra la FV (CxC/CTB) y marca el separado facturado.
        """
        from ewoa.inventory.services.documento_services import DocumentoService

        cls.aplicar_abonos_como_pagos_en_factura(origen, destino, user)
        destino.refresh_from_db()
        DocumentoService.cerrar_edicion(user, destino.id)
        destino.refresh_from_db()
        if destino.en_estado_edicion():
            raise SeparadoAbonoReglaNegocioError(
                "SEPAB_080",
                "La factura generada quedó en edición.",
                "Cierre la factura de venta e intente de nuevo.",
                "documento_destino_id",
            )
        cls.marcar_facturado(origen, destino)
        return destino

    @classmethod
    def aplicar_abonos_como_pagos_en_factura(
        cls,
        origen: Documento,
        destino: Documento,
        user,
    ) -> None:
        """
        Aplica abonos como pagos contables en FV nueva (no suma en cuadre caja).
        """
        from collections import defaultdict

        from ewoa.inventory.models.documentos import DocumentoPago

        if destino.documentos_pagos.exists():
            raise SeparadoAbonoReglaNegocioError(
                "SEPAB_070",
                "La factura destino ya tiene pagos registrados.",
                "Genere una factura nueva o revierta los pagos existentes.",
                "documento_destino_id",
            )
        abonos = DocumentoSeparadoAbono.objects.filter(
            documento_id=origen.id,
            anulado=False,
        )
        if not abonos.exists():
            return
        por_fp: dict[int, Decimal] = defaultdict(lambda: Decimal("0"))
        for abono in abonos:
            por_fp[abono.forma_pago_id] += Decimal(str(abono.valor))
        for fp_id, total in por_fp.items():
            DocumentoPago.objects.create(
                documento=destino,
                forma_pago_id=fp_id,
                valor_pago=total,
                usuario=user,
                es_aplicacion_abono_separado=True,
            )
        total_abonado = sum(por_fp.values(), Decimal("0"))
        total_doc = Decimal(str(destino.tot_gran_total or 0))
        if total_abonado >= total_doc and total_doc > 0:
            destino.estado_pago = EstadoPagoChoices.PAGADO
            destino.save(update_fields=["estado_pago", "updated_at"])

    @classmethod
    def limpiar_pagos_aplicacion_en_factura(cls, documento_factura_id: int) -> None:
        from ewoa.inventory.models.documentos import DocumentoPago

        DocumentoPago.objects.filter(
            documento_id=documento_factura_id,
            es_aplicacion_abono_separado=True,
        ).delete()

    @classmethod
    def revertir_origen_tras_liberar_factura(cls, documento_factura_id: int) -> None:
        origen = (
            Documento.objects.select_related("tipo_de_documento")
            .filter(documento_factura_separado_id=documento_factura_id)
            .first()
        )
        if not origen or not cls.es_documento_separado(origen):
            return
        cls.limpiar_pagos_aplicacion_en_factura(documento_factura_id)
        destino = Documento.objects.filter(id=documento_factura_id).first()
        if (
            destino
            and not destino.documentos_pagos.filter(
                es_aplicacion_abono_separado=False
            ).exists()
        ):
            destino.estado_pago = EstadoPagoChoices.SIN_PAGAR
            destino.save(update_fields=["estado_pago", "updated_at"])
        origen.documento_factura_separado_id = None
        saldo = cls.saldo_pendiente(origen)
        origen.estado_separado = (
            EstadoSeparadoChoices.COMPLETADO
            if saldo <= 0
            else EstadoSeparadoChoices.ACTIVO
        )
        origen.estado_pago = (
            EstadoPagoChoices.PAGADO if saldo <= 0 else EstadoPagoChoices.SIN_PAGAR
        )
        origen.save(
            update_fields=[
                "documento_factura_separado",
                "estado_separado",
                "estado_pago",
                "updated_at",
            ]
        )
        SeparadoInventarioService.reactivar_compromisos_consumidos(origen)
