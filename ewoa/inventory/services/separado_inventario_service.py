"""Compromiso de inventario para documentos clase Separado."""

from __future__ import annotations

from decimal import Decimal
from typing import Dict, Optional, Tuple

from django.db.models import Sum

from ewoa.core.models.configuracion_general import ConfiguracionGeneral
from ewoa.inventory.constants.separado_constants import (
    EstadoInventarioCompromisoChoices,
    MotivoLiberacionCompromisoChoices,
)
from ewoa.inventory.constants.tipo_documento_constants import TipoDocumentoConstants
from ewoa.inventory.errors.errores_separado import SeparadoInventarioInsuficienteError
from ewoa.inventory.models.documentos import (
    Documento,
    DocumentoItem,
    EstadoSeparadoChoices,
    SaldoProducto,
)
from ewoa.inventory.models.productos import Producto
from ewoa.inventory.models.bodega import Bodega
from ewoa.inventory.models.separado import DocumentoInventarioCompromiso


class SeparadoInventarioService:
    @staticmethod
    def documento_compromete_inventario(documento: Documento) -> bool:
        tipo = documento.tipo_de_documento
        return bool(tipo.compromete_inventario) and not tipo.afecta_inventario

    @staticmethod
    def cantidad_comprometida_activa(
        producto_id: int,
        bodega_id: int,
        *,
        excluir_documento_id: Optional[int] = None,
    ) -> Decimal:
        filtros = {
            "producto_id": producto_id,
            "bodega_id": bodega_id,
            "estado": EstadoInventarioCompromisoChoices.ACTIVO,
        }
        qs = DocumentoInventarioCompromiso.objects.filter(**filtros)
        if excluir_documento_id:
            qs = qs.exclude(documento_id=excluir_documento_id)
        total = qs.aggregate(s=Sum("cantidad")).get("s") or Decimal("0")
        return Decimal(str(total))

    @staticmethod
    def existencia_fisica_periodo(
        anio: int,
        mes: int,
        bodega_id: int,
        producto_id: int,
    ) -> Decimal:
        saldo = (
            SaldoProducto.objects.filter(
                anio=anio,
                mes=mes,
                bodega_id=bodega_id,
                producto_id=producto_id,
            )
            .only("saldo_total")
            .first()
        )
        if saldo and saldo.saldo_total is not None:
            return Decimal(str(saldo.saldo_total))
        return Decimal("0")

    @classmethod
    def cantidad_en_otras_lineas_documento(
        cls,
        documento_id: int,
        producto_id: int,
        bodega_id: int,
        *,
        excluir_item_id: Optional[int] = None,
    ) -> Decimal:
        qs = DocumentoItem.objects.filter(
            documento_id=documento_id,
            producto_id=producto_id,
            bodega_id=bodega_id,
        )
        if excluir_item_id:
            qs = qs.exclude(id=excluir_item_id)
        total = qs.aggregate(s=Sum("cantidad")).get("s") or Decimal("0")
        return Decimal(str(total))

    @classmethod
    def cantidad_disponible_para_separado(
        cls,
        *,
        anio: int,
        mes: int,
        bodega_id: int,
        producto_id: int,
        excluir_documento_id: Optional[int] = None,
        reserva_adicional_mismo_documento: Decimal = Decimal("0"),
    ) -> Decimal:
        fisico = cls.existencia_fisica_periodo(anio, mes, bodega_id, producto_id)
        comprometido = cls.cantidad_comprometida_activa(
            producto_id,
            bodega_id,
            excluir_documento_id=excluir_documento_id,
        )
        return (
            fisico
            - comprometido
            - Decimal(str(reserva_adicional_mismo_documento or 0))
        )

    @classmethod
    def cantidad_disponible_para_venta_con_compromisos(
        cls,
        *,
        anio: int,
        mes: int,
        bodega_id: int,
        producto_id: int,
        excluir_compromiso_documento_id: Optional[int] = None,
    ) -> Decimal:
        """Físico menos compromisos activos (opcional: excluir un separado origen)."""
        fisico = cls.existencia_fisica_periodo(anio, mes, bodega_id, producto_id)
        comprometido = cls.cantidad_comprometida_activa(
            producto_id,
            bodega_id,
            excluir_documento_id=excluir_compromiso_documento_id,
        )
        return fisico - comprometido

    @classmethod
    def validar_disponible_para_linea(
        cls,
        documento: Documento,
        producto_id: int,
        bodega_id: int,
        cantidad: Decimal,
        *,
        reserva_adicional_mismo_documento: Optional[Decimal] = None,
        excluir_item_id: Optional[int] = None,
    ) -> None:
        if not cls.documento_compromete_inventario(documento):
            return
        if not ConfiguracionGeneral.no_permitir_ventas_sin_existencias():
            return

        producto = (
            Producto.objects.filter(id=producto_id).only("maneja_existencias").first()
        )
        if not producto or not producto.maneja_existencias:
            return
        bodega = Bodega.objects.filter(id=bodega_id).only("maneja_existencias").first()
        if not bodega or not bodega.maneja_existencias:
            return

        if reserva_adicional_mismo_documento is None:
            reserva_adicional_mismo_documento = (
                cls.cantidad_en_otras_lineas_documento(
                    documento.id,
                    producto_id,
                    bodega_id,
                    excluir_item_id=excluir_item_id,
                )
            )

        disponible = cls.cantidad_disponible_para_separado(
            anio=documento.fecha.year,
            mes=documento.fecha.month,
            bodega_id=bodega_id,
            producto_id=producto_id,
            excluir_documento_id=documento.id,
            reserva_adicional_mismo_documento=reserva_adicional_mismo_documento,
        )
        if disponible < cantidad:
            raise SeparadoInventarioInsuficienteError(disponible=disponible)

    @classmethod
    def comprometer_documento_cerrado(cls, documento: Documento) -> None:
        if not cls.documento_compromete_inventario(documento):
            return
        if documento.anulado:
            return
        if documento.estado_separado == EstadoSeparadoChoices.FACTURADO:
            return

        items = DocumentoItem.objects.filter(documento_id=documento.id).select_related(
            "producto", "bodega"
        )
        acumulado: Dict[Tuple[int, int], Decimal] = {}
        for item in items.order_by("id"):
            cantidad = Decimal(str(item.cantidad or 0))
            if cantidad <= 0:
                continue
            key = (item.producto_id, item.bodega_id)
            reserva_previa = acumulado.get(key, Decimal("0"))
            cls.validar_disponible_para_linea(
                documento,
                item.producto_id,
                item.bodega_id,
                cantidad,
                reserva_adicional_mismo_documento=reserva_previa,
                excluir_item_id=item.id,
            )
            compromiso, created = DocumentoInventarioCompromiso.objects.get_or_create(
                documento_item_id=item.id,
                defaults={
                    "documento_id": documento.id,
                    "producto_id": item.producto_id,
                    "bodega_id": item.bodega_id,
                    "cantidad": cantidad,
                    "estado": EstadoInventarioCompromisoChoices.ACTIVO,
                },
            )
            if not created:
                if compromiso.estado == EstadoInventarioCompromisoChoices.CONSUMIDO:
                    continue
                delta = cantidad - Decimal(str(compromiso.cantidad or 0))
                if delta > 0:
                    cls.validar_disponible_para_linea(
                        documento,
                        item.producto_id,
                        item.bodega_id,
                        delta,
                        reserva_adicional_mismo_documento=reserva_previa,
                        excluir_item_id=item.id,
                    )
                compromiso.producto_id = item.producto_id
                compromiso.bodega_id = item.bodega_id
                compromiso.cantidad = cantidad
                if compromiso.estado != EstadoInventarioCompromisoChoices.ACTIVO:
                    compromiso.estado = EstadoInventarioCompromisoChoices.ACTIVO
                    compromiso.motivo_liberacion = ""
                compromiso.save(
                    update_fields=[
                        "producto_id",
                        "bodega_id",
                        "cantidad",
                        "estado",
                        "motivo_liberacion",
                        "updated_at",
                    ]
                )
            acumulado[key] = reserva_previa + cantidad

    @classmethod
    def liberar_compromisos_documento(
        cls,
        documento: Documento,
        motivo: str,
    ) -> None:
        if not TipoDocumentoConstants.es_clase_separado(
            documento.tipo_de_documento.clase_documento
        ):
            return
        (
            DocumentoInventarioCompromiso.objects.filter(
                documento_id=documento.id,
                estado=EstadoInventarioCompromisoChoices.ACTIVO,
            ).update(
                estado=EstadoInventarioCompromisoChoices.LIBERADO,
                motivo_liberacion=motivo,
            )
        )

    @classmethod
    def consumir_compromisos_al_facturar(cls, documento: Documento) -> None:
        (
            DocumentoInventarioCompromiso.objects.filter(
                documento_id=documento.id,
                estado=EstadoInventarioCompromisoChoices.ACTIVO,
            ).update(
                estado=EstadoInventarioCompromisoChoices.CONSUMIDO,
                motivo_liberacion=MotivoLiberacionCompromisoChoices.FACTURACION,
            )
        )

    @classmethod
    def reactivar_compromisos_consumidos(cls, documento: Documento) -> None:
        (
            DocumentoInventarioCompromiso.objects.filter(
                documento_id=documento.id,
                estado=EstadoInventarioCompromisoChoices.CONSUMIDO,
            ).update(
                estado=EstadoInventarioCompromisoChoices.ACTIVO,
                motivo_liberacion="",
            )
        )
