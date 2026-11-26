"""
Servicio para construir el endpoint compuesto:
GET /api/pos/mesas-bodega
"""

from __future__ import annotations

import re
from datetime import date
from typing import Any

from django.db import transaction
from django.db.models import Prefetch, Q, QuerySet
from django.utils import timezone

from ewoa.core.tenant_transaction import resolve_tenant_db_alias
from ewoa.inventory.errors.errores_bodega import BodegaNotFoundError
from ewoa.inventory.models.bodega import Bodega
from ewoa.inventory.models.documentos import Documento, EstadoEdicionChoices
from ewoa.pos.errors.errores_seccion_bodega import (
    PosSeccionBodegaDatoInvalidoError,
    PosSeccionBodegaNotFoundError,
    PosSeccionBodegaRequiredFieldError,
)
from ewoa.pos.models.bodega_secciones import (
    PosBodegaConfiguracion,
    PosSeccionBodega,
    PosSeccionMesa,
)
from ewoa.pos.services.seccion_bodega_services import PosSeccionBodegaService
from ewoa.pos.services.seccion_mesa_services import PosSeccionMesaService
from ewoa.pos.utils.coercion import is_blank
from ewoa.pos.utils.fecha_operativa import obtener_fecha_operativa_pos

# pylint: disable=no-member


_NATURAL_SORT_CHUNK_RE = re.compile(r"(\d+|\D+)")


def _natural_sort_key(value: str) -> tuple[tuple[int, int | str], ...]:
    """Clave para orden DIS1, DIS2, DIS10 (no lexicográfico DIS1, DIS10, DIS2)."""
    parts = _NATURAL_SORT_CHUNK_RE.findall(str(value or ""))
    if not parts:
        return ((1, str(value or "").lower()),)

    key: list[tuple[int, int | str]] = []
    for part in parts:
        if part.isdigit():
            key.append((0, int(part)))
        else:
            key.append((1, part.lower()))
    return tuple(key)


def _q_documento_fecha_operativa(fecha_dia: date) -> Q:
    """Misma ventana de fecha que POS item-documento y estado de mesas."""
    return Q(fecha_cierre=fecha_dia) | Q(fecha_cierre__isnull=True, fecha=fecha_dia)


def _tenant_db_alias(user) -> str:
    """Alias BD tenant del usuario (misma fuente que atomic_tenant)."""
    return resolve_tenant_db_alias(user)


class MesasBodegaService:
    @staticmethod
    def _parse_int(value: Any, campo: str) -> int:
        try:
            parsed = int(value)
        except (TypeError, ValueError) as exc:
            raise PosSeccionBodegaDatoInvalidoError(campo=campo) from exc
        return parsed

    @staticmethod
    def _is_blank(value: Any) -> bool:
        return is_blank(value)

    @staticmethod
    def _build_mesa_dict(mesa: PosSeccionMesa) -> dict:
        return {
            "id": mesa.id,
            "descripcion": mesa.descripcion,
            "capacidad": mesa.capacidad,
            "activo": mesa.activo,
        }

    @staticmethod
    def _build_seccion_dict(
        seccion: PosSeccionBodega, mesas: list[PosSeccionMesa]
    ) -> dict:
        return {
            "id": seccion.id,
            "descripcion": seccion.descripcion,
            "ubicacion": seccion.ubicacion or "",
            "capacidad_mesas": seccion.capacidad_mesas,
            "activo": seccion.activo,
            "mesas": [MesasBodegaService._build_mesa_dict(m) for m in mesas],
        }

    @staticmethod
    def get_secciones_con_mesas(user, bodega_id: int | str | None) -> dict:
        # Permisos: secciones + mesas
        PosSeccionBodegaService.validate_permissions(user, "read")
        PosSeccionMesaService.validate_permissions(user, "read")

        if MesasBodegaService._is_blank(bodega_id):
            raise PosSeccionBodegaRequiredFieldError(campo="bodega")

        bodega_id_int = MesasBodegaService._parse_int(bodega_id, campo="bodega")

        bodega = Bodega.objects.filter(id=bodega_id_int).first()
        if not bodega:
            raise BodegaNotFoundError()

        secciones: QuerySet[PosSeccionBodega] = (
            PosSeccionBodega.objects.filter(bodega=bodega)
            .prefetch_related(
                Prefetch(
                    "secciones_mesa",
                    queryset=PosSeccionMesa.objects.all(),
                )
            )
            .order_by("descripcion")
        )

        if not secciones.exists():
            raise PosSeccionBodegaNotFoundError()

        # Sección predeterminada desde la configuración de bodega (si existe),
        # si no, tomamos la primera sección.
        seccion_predeterminada_id = secciones.first().id
        cfg = (
            PosBodegaConfiguracion.objects.filter(bodega=bodega)
            .select_related("seccion_bodega")
            .first()
        )
        if cfg and cfg.seccion_bodega_id and cfg.seccion_bodega:
            # Seguridad: la sección configurada debe pertenecer a la bodega consultada.
            if cfg.seccion_bodega.bodega_id == bodega.id:
                seccion_predeterminada_id = cfg.seccion_bodega_id

        result_secciones: list[dict[str, Any]] = []
        for seccion in secciones:
            mesas = sorted(
                seccion.secciones_mesa.all(),
                key=lambda m: _natural_sort_key(m.descripcion or ""),
            )
            result_secciones.append(
                MesasBodegaService._build_seccion_dict(seccion, mesas)
            )

        return {
            "seccion_predeterminada": seccion_predeterminada_id,
            "secciones": result_secciones,
        }

    @staticmethod
    def get_estado_mesas(user, bodega_id: int | str | None) -> dict:
        """
        Retorna las mesas con documentos abiertos (EN_EDICION, no anulados)
        para la bodega indicada en la fecha operativa actual.
        """
        PosSeccionBodegaService.validate_permissions(user, "read")

        if MesasBodegaService._is_blank(bodega_id):
            raise PosSeccionBodegaRequiredFieldError(campo="bodega")

        bodega_id_int = MesasBodegaService._parse_int(bodega_id, campo="bodega")
        db_alias = _tenant_db_alias(user)

        bodega = Bodega.objects.using(db_alias).filter(id=bodega_id_int).first()
        if not bodega:
            raise BodegaNotFoundError()

        fecha_dia = obtener_fecha_operativa_pos(user=user, bodega_id=bodega_id_int)
        filtro_fecha = _q_documento_fecha_operativa(fecha_dia)

        from django.db.models import Exists, OuterRef

        from ewoa.inventory.models.documentos import DocumentoItem

        items_en_doc = DocumentoItem.objects.filter(documento_id=OuterRef("pk"))
        docs = (
            Documento.objects.using(db_alias)
            .filter(
                filtro_fecha,
                estado_edicion=EstadoEdicionChoices.EN_EDICION,
                anulado=False,
                mesa__isnull=False,
                mesa__seccion_bodega__bodega_id=bodega_id_int,
            )
            .filter(Exists(items_en_doc))
            .exclude(qr_awaiting_payment=True)
            .select_related("mesa")
            .order_by("-id")
        )

        mesas_abiertas: list[dict[str, Any]] = []
        seen_mesa_ids: set[int] = set()
        for doc in docs:
            mesa_id = doc.mesa_id
            if mesa_id in seen_mesa_ids:
                continue
            seen_mesa_ids.add(mesa_id)
            mesas_abiertas.append(
                {
                    "mesa_id": mesa_id,
                    "documento_id": doc.id,
                    "qr_pending_review": bool(getattr(doc, "qr_pending_review", False)),
                    # HU-04: Touch resalta pedidos ya pagados por QR (Wompi).
                    "qr_pagado": bool(getattr(doc, "qr_pagado", False)),
                }
            )

        return {"mesas": mesas_abiertas}

    @staticmethod
    def dismiss_qr_resalte(user, *, mesa_id: Any, bodega_id: Any) -> dict[str, Any]:
        """
        Cerrar pedido QR pagado en Touch: quita resalte, cierra edición y libera
        la mesa para que el comensal pueda abrir cuenta nueva.
        """
        if MesasBodegaService._is_blank(bodega_id):
            raise PosSeccionBodegaRequiredFieldError(campo="bodega")
        if MesasBodegaService._is_blank(mesa_id):
            raise PosSeccionBodegaRequiredFieldError(campo="mesa_id")

        bodega_id_int = MesasBodegaService._parse_int(bodega_id, campo="bodega")
        mesa_id_int = MesasBodegaService._parse_int(mesa_id, campo="mesa_id")
        db_alias = _tenant_db_alias(user)

        with transaction.atomic(using=db_alias):
            bodega = Bodega.objects.using(db_alias).filter(id=bodega_id_int).first()
            if not bodega:
                raise BodegaNotFoundError()

            mesa = (
                PosSeccionMesa.objects.using(db_alias)
                .filter(id=mesa_id_int, seccion_bodega__bodega_id=bodega_id_int)
                .first()
            )
            if not mesa:
                raise PosSeccionBodegaNotFoundError()

            fecha_dia = obtener_fecha_operativa_pos(user=user, bodega_id=bodega_id_int)
            filtro_fecha = _q_documento_fecha_operativa(fecha_dia)

            documento = (
                Documento.objects.using(db_alias)
                .select_for_update()
                .filter(
                    filtro_fecha,
                    mesa_id=mesa_id_int,
                    anulado=False,
                    qr_pagado=True,
                    estado_edicion=EstadoEdicionChoices.EN_EDICION,
                )
                .order_by("-id")
                .first()
            )
            if not documento:
                return {
                    "mesa_id": mesa_id_int,
                    "documento_id": None,
                    "dismissed": False,
                }

            documento_id = documento.id
            mesa_nombre = mesa.descripcion or ""
            updated = (
                Documento.objects.using(db_alias)
                .filter(
                    pk=documento_id,
                    estado_edicion=EstadoEdicionChoices.EN_EDICION,
                    qr_pagado=True,
                )
                .update(
                    qr_pending_review=False,
                    estado_edicion=EstadoEdicionChoices.EDICION_CERRADA,
                    updated_at=timezone.now(),
                )
            )
            if updated != 1:
                return {
                    "mesa_id": mesa_id_int,
                    "documento_id": documento_id,
                    "dismissed": False,
                }

        from ewoa.core.middleware import get_current_empresa
        from ewoa.core.services.notification_service import (
            enviar_qr_table_updated_empresa,
        )

        empresa = get_current_empresa()
        empresa_id = getattr(empresa, "id", None)
        if empresa_id:
            enviar_qr_table_updated_empresa(
                empresa_id,
                mesa_id=mesa_id_int,
                mesa_nombre=mesa_nombre,
                documento_id=documento_id,
                pending_review=False,
                qr_pagado=True,
            )

        return {
            "mesa_id": mesa_id_int,
            "documento_id": documento_id,
            "dismissed": True,
        }
