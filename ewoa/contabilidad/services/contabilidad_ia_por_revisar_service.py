"""
Cola por revisar — contabilización IA.
"""

from __future__ import annotations

from decimal import Decimal
from typing import Any

from django.contrib.auth.models import AbstractUser

from ewoa.contabilidad.models.contabilidad_ia_por_revisar import (
    ContabilidadIaPorRevisar,
    EstadoContabilidadIaPorRevisarChoices,
)
from ewoa.contabilidad.services.contabilidad_metodo_ia_service import (
    ContabilidadMetodoIaService,
)
from ewoa.cxc.models.recibo import (
    EstadoInterfazContabilidadChoices as EstadoInterfazCxcChoices,
)
from ewoa.cxc.models.recibo import ReciboCaja
from ewoa.inventory.models.documentos import (
    Documento,
    EstadoInterfazContabilidadChoices,
)


class ContabilidadIaPorRevisarService:
    @staticmethod
    def _total_recibo_para_cola(recibo: ReciboCaja) -> Decimal:
        """Entrada efectiva del recibo (tesorería + anticipo aplicado).

        No suma valor_excedente: ya está en valor_recibido de cobros.
        """
        total = Decimal(str(recibo.valor_anticipo_aplicado or 0))
        for mov in recibo.cuentas_bancarias.all():
            total += Decimal(str(mov.valor_recibido or 0))
        if total <= 0:
            for det in recibo.facturas_pagadas.all():
                total += Decimal(str(det.valor_pagado or 0))
        return total

    @classmethod
    def listar(cls, user: AbstractUser) -> list[dict[str, Any]]:
        ContabilidadMetodoIaService._assert_perm(  # pylint: disable=protected-access
            user, "consultar"
        )
        filas = ContabilidadIaPorRevisar.objects.filter(resuelto=False).order_by(
            "-created_at"
        )[:500]
        return [cls.serializar_fila(f) for f in filas]

    @staticmethod
    def serializar_fila(fila: ContabilidadIaPorRevisar) -> dict[str, Any]:
        return {
            "origen": fila.origen,
            "documento_id": fila.documento_id,
            "tipo": fila.tipo,
            "numero": fila.numero,
            "fecha": fila.fecha.isoformat() if fila.fecha else "",
            "tercero": fila.tercero,
            "total": float(fila.total),
            "pregunta_al_contador": fila.pregunta_al_contador,
            "estado": fila.estado,
        }

    @classmethod
    def registrar_inventario(
        cls,
        documento: Documento,
        *,
        pregunta: str | None,
        estado: str = EstadoContabilidadIaPorRevisarChoices.POR_REVISAR,
    ) -> ContabilidadIaPorRevisar:
        tercero = getattr(documento, "tercero", None)
        nombre_tercero = ""
        if tercero is not None:
            nombre_tercero = str(getattr(tercero, "descripcion", "") or "")
        tipo_doc = getattr(documento.tipo_de_documento, "codigo", "")
        numero = f"{documento.prefijo or ''}{documento.numero_documento or ''}"
        fila, _ = ContabilidadIaPorRevisar.objects.update_or_create(
            origen="inventario",
            documento_id=documento.pk,
            resuelto=False,
            defaults={
                "tipo": tipo_doc,
                "numero": numero,
                "fecha": documento.fecha,
                "tercero": nombre_tercero,
                "total": Decimal(str(documento.tot_gran_total or 0)),
                "pregunta_al_contador": pregunta,
                "estado": estado,
            },
        )
        documento.estado_interfaz_contabilidad = (
            EstadoInterfazContabilidadChoices.PENDIENTE_CONTABILIDAD
        )
        documento.save(update_fields=["estado_interfaz_contabilidad"])
        return fila

    @classmethod
    def registrar_cxc(
        cls,
        recibo: ReciboCaja,
        *,
        pregunta: str | None,
        estado: str = EstadoContabilidadIaPorRevisarChoices.POR_REVISAR,
    ) -> ContabilidadIaPorRevisar:
        tercero = getattr(recibo, "tercero", None)
        nombre_tercero = ""
        if tercero is not None:
            nombre_tercero = str(getattr(tercero, "descripcion", "") or "")
        numero = str(recibo.numero_recibo or "")
        total = cls._total_recibo_para_cola(recibo)
        fila, _ = ContabilidadIaPorRevisar.objects.update_or_create(
            origen="cxc",
            documento_id=recibo.pk,
            resuelto=False,
            defaults={
                "tipo": str(recibo.tipo_documento_recibo or ""),
                "numero": numero,
                "fecha": recibo.fecha,
                "tercero": nombre_tercero,
                "total": total,
                "pregunta_al_contador": pregunta,
                "estado": estado,
            },
        )
        recibo.estado_interfaz_contabilidad = (
            EstadoInterfazCxcChoices.PENDIENTE_CONTABILIDAD
        )
        recibo.save(update_fields=["estado_interfaz_contabilidad", "updated_at"])
        return fila
