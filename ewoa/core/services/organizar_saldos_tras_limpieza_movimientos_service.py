"""Organiza saldos de inventario tras limpieza admin (fn_verificar_organizar_saldos)."""

from __future__ import annotations

import logging
from collections import defaultdict

from django.contrib.auth import get_user_model
from django.db import connections, transaction
from django.db.models.functions import ExtractMonth, ExtractYear
from django.utils import timezone

from ewoa.core.tenant_transaction import resolve_tenant_db_alias
from ewoa.inventory.models.documentos import DocumentoItem, SaldoProducto

logger = logging.getLogger(__name__)

_MODO_ORGANIZAR = "Verificar y organizar"


class OrganizarSaldosTrasLimpiezaMovimientosService:
    """
    Recalcula costo/saldo en ine_saldo_producto según documentos vivos.

    Tras borrar movimientos de prueba suele quedar costo incoherente aunque los
    triggers hayan revertido cantidades; la función SQL alinea sistema vs calculado.
    """

    @classmethod
    def ejecutar(cls, empresa_id: int) -> int:
        db_alias = resolve_tenant_db_alias()
        usuario_id = cls._usuario_tenant(db_alias, empresa_id)
        if not usuario_id:
            logger.warning(
                "Organizar saldos post-limpieza: sin usuario en tenant empresa_id=%s",
                empresa_id,
            )
            return 0

        grupos = cls._agrupar_periodos_bodegas()
        if not grupos:
            return 0

        ejecutados = 0
        with transaction.atomic(using=db_alias):
            for idx, (anio, mes, bodegas) in enumerate(grupos):
                ident = cls._identificador_proceso(idx)
                cls._llamar_fn(db_alias, anio, mes, bodegas, usuario_id, ident)
                ejecutados += 1

        logger.info(
            "Organizar saldos post-limpieza empresa_id=%s periodos=%s",
            empresa_id,
            ejecutados,
        )
        return ejecutados

    @staticmethod
    def _usuario_tenant(db_alias: str, empresa_id: int) -> int | None:
        User = get_user_model()
        prefijo = f"{int(empresa_id)}_"
        uid = (
            User.objects.using(db_alias)
            .filter(username__startswith=prefijo)
            .order_by("id")
            .values_list("id", flat=True)
            .first()
        )
        if uid:
            return int(uid)
        fallback = (
            User.objects.using(db_alias)
            .order_by("id")
            .values_list("id", flat=True)
            .first()
        )
        return int(fallback) if fallback else None

    @staticmethod
    def _agrupar_periodos_bodegas() -> list[tuple[int, int, list[int]]]:
        buckets: dict[tuple[int, int], set[int]] = defaultdict(set)

        items = (
            DocumentoItem.objects.filter(
                documento__anulado=False,
                documento__tipo_de_documento__afecta_inventario=True,
                producto__maneja_existencias=True,
            )
            .annotate(
                anio=ExtractYear("documento__fecha"),
                mes=ExtractMonth("documento__fecha"),
            )
            .values_list("anio", "mes", "bodega_id")
            .distinct()
        )
        saldos = SaldoProducto.objects.values_list("anio", "mes", "bodega_id").distinct()

        for anio, mes, bodega_id in list(items) + list(saldos):
            if anio and mes and bodega_id:
                buckets[(int(anio), int(mes))].add(int(bodega_id))

        return [
            (anio, mes, sorted(bodegas))
            for (anio, mes), bodegas in sorted(buckets.items())
        ]

    @staticmethod
    def _identificador_proceso(indice: int) -> str:
        base = timezone.now().strftime("%Y%m%d%H%M%S")
        if indice <= 0:
            return base
        suffix = f"{indice % 100:02d}"
        return f"{base[:12]}{suffix}"

    @staticmethod
    def _llamar_fn(
        db_alias: str,
        anio: int,
        mes: int,
        bodegas: list[int],
        usuario_id: int,
        identificador: str,
    ) -> None:
        with connections[db_alias].cursor() as cursor:
            cursor.execute(
                """
                SELECT fn_verificar_organizar_saldos(
                    %s::INTEGER,
                    %s::INTEGER,
                    %s::BIGINT[],
                    NULL::BIGINT,
                    %s::TEXT,
                    %s::TEXT,
                    %s::BIGINT
                )
                """,
                [anio, mes, bodegas, _MODO_ORGANIZAR, identificador, usuario_id],
            )
