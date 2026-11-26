"""Limpieza de tablas de saldo de inventario tras borrar documentos (admin)."""

from __future__ import annotations

from dataclasses import dataclass

from django.db.models import Exists, OuterRef, Q

from ewoa.inventory.models.documentos import (
    Documento,
    DocumentoItem,
    SaldoProducto,
    SaldoProductoLog,
    TmpSaldosVerificacion,
)


@dataclass
class LimpiezaSaldosInventarioResultado:
    saldos_producto: int = 0
    saldos_producto_log: int = 0
    tmp_saldos_verificacion: int = 0

    def total(self) -> int:
        return (
            self.saldos_producto
            + self.saldos_producto_log
            + self.tmp_saldos_verificacion
        )


class LimpiarSaldosInventarioTrasMovimientosService:
    """
    Elimina filas de saldo que ya no tienen ítems de documento vivos que las
    respalden (mismo producto, bodega, año y mes de la fecha del documento).

    No toca maestros (productos). Se invoca al final de la limpieza de movimientos
    del admin, después de borrar documentos de inventario eliminables.
    """

    @classmethod
    def ejecutar(cls) -> LimpiezaSaldosInventarioResultado:
        resultado = LimpiezaSaldosInventarioResultado()
        resultado.saldos_producto = cls._eliminar_saldos_producto_huerfanos()
        resultado.saldos_producto_log = cls._eliminar_logs_saldo_obsoletos()
        resultado.tmp_saldos_verificacion = cls._vaciar_tmp_saldos_verificacion()
        return resultado

    @classmethod
    def ejecutar_y_organizar(cls, empresa_id: int) -> LimpiezaSaldosInventarioResultado:
        resultado = cls.ejecutar()
        from ewoa.core.services.organizar_saldos_tras_limpieza_movimientos_service import (
            OrganizarSaldosTrasLimpiezaMovimientosService,
        )

        OrganizarSaldosTrasLimpiezaMovimientosService.ejecutar(empresa_id)
        return resultado

    @staticmethod
    def _items_inventario_vivos_para_saldo():
        return DocumentoItem.objects.filter(
            producto_id=OuterRef("producto_id"),
            bodega_id=OuterRef("bodega_id"),
            documento__anulado=False,
            documento__tipo_de_documento__afecta_inventario=True,
            documento__fecha__year=OuterRef("anio"),
            documento__fecha__month=OuterRef("mes"),
        )

    @classmethod
    def _eliminar_saldos_producto_huerfanos(cls) -> int:
        qs = SaldoProducto.objects.filter(
            ~Exists(cls._items_inventario_vivos_para_saldo())
        )
        n, _ = qs.delete()
        return n

    @classmethod
    def _eliminar_logs_saldo_obsoletos(cls) -> int:
        documento_ids = Documento.objects.values("id")
        qs = SaldoProductoLog.objects.filter(
            Q(documento_id__isnull=True) | ~Q(documento_id__in=documento_ids)
        )
        n, _ = qs.delete()
        return n

    @staticmethod
    def _vaciar_tmp_saldos_verificacion() -> int:
        n, _ = TmpSaldosVerificacion.objects.all().delete()
        return n
