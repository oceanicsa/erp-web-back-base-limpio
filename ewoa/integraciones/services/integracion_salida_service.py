"""
Lectura síncrona (Salida) — subset spec fase 1 sin OAuth2 (misma firma HMAC).
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from django.core.exceptions import FieldError
from django.db.models import Q
from django.db.utils import OperationalError

from ewoa.common.models.tercero import Tercero
from ewoa.integraciones.constants import SALIDA_PAGE_SIZE_DEFECTO, SALIDA_PAGE_SIZE_MAX
from ewoa.integraciones.errors.errores_integracion import (
    IntegracionTransitorioError,
    IntegracionValidacionError,
)
from ewoa.integraciones.registry.entidades import (
    ENTIDAD_DOCUMENTOS,
    ENTIDAD_PRODUCTOS,
    ENTIDAD_RECIBOS_CAJA,
    ENTIDAD_TERCEROS,
)
from ewoa.integraciones.services.tenant_ejecucion import (
    alias_bd_empresa,
    bind_tenant_integracion,
)
from ewoa.inventory.models.documentos import Documento
from ewoa.inventory.models.productos import Producto


class IntegracionSalidaService:
    @staticmethod
    def _parse_entero_positivo(
        raw: str | None,
        *,
        campo: str,
        default: int,
        maximo: int | None = None,
    ) -> int:
        if isinstance(raw, (list, tuple)):
            raw = raw[0] if raw else None
        if raw is None or raw == "":
            valor = default
        else:
            try:
                valor = int(str(raw).strip())
            except (TypeError, ValueError):
                raise IntegracionValidacionError(
                    f"El parámetro {campo} debe ser un entero"
                ) from None
        if valor < 1:
            raise IntegracionValidacionError(
                f"El parámetro {campo} debe ser mayor o igual a 1"
            )
        if maximo is not None:
            return min(maximo, valor)
        return valor

    @classmethod
    def listar(
        cls,
        *,
        empresa,
        entidad: str,
        params: dict[str, str],
    ) -> dict[str, Any]:
        bind_tenant_integracion(empresa)
        alias_bd_empresa(empresa.id)
        page = cls._parse_entero_positivo(
            params.get("page"),
            campo="page",
            default=1,
        )
        page_size = cls._parse_entero_positivo(
            params.get("pageSize"),
            campo="pageSize",
            default=SALIDA_PAGE_SIZE_DEFECTO,
            maximo=SALIDA_PAGE_SIZE_MAX,
        )

        try:
            if entidad == ENTIDAD_TERCEROS:
                return cls._listar_terceros(page, page_size, params)
            if entidad == ENTIDAD_PRODUCTOS:
                return cls._listar_productos(page, page_size, params)
            if entidad == ENTIDAD_DOCUMENTOS:
                return cls._listar_documentos(page, page_size, params)
            if entidad == ENTIDAD_RECIBOS_CAJA:
                return cls._listar_recibos_caja(page, page_size, params)
            raise IntegracionValidacionError(
                f"Entidad de salida no soportada: {entidad}"
            )
        except (FieldError, OperationalError) as exc:
            raise IntegracionTransitorioError(
                "Error al consultar datos de salida",
                code="INTEGRACION_SALIDA",
            ) from exc

    @classmethod
    def _meta(cls, page: int, page_size: int, total: int, entidad: str) -> dict:
        total_pages = max(1, (total + page_size - 1) // page_size)
        return {
            "page": page,
            "pageSize": page_size,
            "total": total,
            "totalPages": total_pages,
            "schemaVersion": f"{entidad}.v1",
        }

    @classmethod
    def _listar_terceros(
        cls, page: int, page_size: int, params: dict[str, str]
    ) -> dict[str, Any]:
        qs = Tercero.objects.filter(activo=True)
        q = (params.get("q") or "").strip()
        if q:
            qs = qs.filter(Q(identificacion__icontains=q) | Q(descripcion__icontains=q))
        since = params.get("updated_since")
        if since:
            dt = _parse_since(since)
            if dt:
                qs = qs.filter(updated_at__gte=dt)
        total = qs.count()
        offset = (page - 1) * page_size
        rows = qs.order_by("id")[offset : offset + page_size]
        data = [
            {
                "identificacion": t.identificacion,
                "descripcion": t.descripcion,
                "es_cliente": t.es_cliente,
                "es_proveedor": t.es_proveedor,
                "activo": t.activo,
                "actualizado_en": t.updated_at.isoformat() if t.updated_at else None,
            }
            for t in rows
        ]
        return {
            "data": data,
            "meta": cls._meta(page, page_size, total, ENTIDAD_TERCEROS),
        }

    @classmethod
    def _listar_productos(
        cls, page: int, page_size: int, params: dict[str, str]
    ) -> dict[str, Any]:
        qs = Producto.objects.filter(activo=True)
        q = (params.get("q") or "").strip()
        if q:
            qs = qs.filter(Q(codigo__icontains=q) | Q(descripcion__icontains=q))
        since = params.get("updated_since")
        if since:
            dt = _parse_since(since)
            if dt:
                qs = qs.filter(updated_at__gte=dt)
        total = qs.count()
        offset = (page - 1) * page_size
        rows = qs.order_by("id")[offset : offset + page_size]
        data = [
            {
                "codigo": p.codigo,
                "descripcion": p.descripcion,
                "activo": p.activo,
            }
            for p in rows
        ]
        return {
            "data": data,
            "meta": cls._meta(page, page_size, total, ENTIDAD_PRODUCTOS),
        }

    @classmethod
    def _listar_documentos(
        cls, page: int, page_size: int, params: dict[str, str]
    ) -> dict[str, Any]:
        qs = Documento.objects.filter(anulado=False)
        fd = params.get("fecha_desde")
        fh = params.get("fecha_hasta")
        if fd:
            qs = qs.filter(fecha__gte=fd)
        if fh:
            qs = qs.filter(fecha__lte=fh)
        since = params.get("updated_since")
        if since:
            dt = _parse_since(since)
            if dt:
                qs = qs.filter(updated_at__gte=dt)
        total = qs.count()
        offset = (page - 1) * page_size
        rows = qs.select_related("tipo_de_documento").order_by("-fecha")[
            offset : offset + page_size
        ]
        data = [
            {
                "id": d.id,
                "tipo_documento": d.tipo_de_documento.codigo,
                "prefijo": d.prefijo,
                "numero": d.numero_documento,
                "fecha": str(d.fecha),
                "documento_externo": d.documento_externo or "",
            }
            for d in rows
        ]
        return {
            "data": data,
            "meta": cls._meta(page, page_size, total, ENTIDAD_DOCUMENTOS),
        }

    @classmethod
    def _listar_recibos_caja(
        cls, page: int, page_size: int, params: dict[str, str]
    ) -> dict[str, Any]:
        from ewoa.cxc.models import ReciboCaja

        qs = ReciboCaja.objects.filter(anulado=False)
        since = params.get("updated_since")
        if since:
            dt = _parse_since(since)
            if dt:
                qs = qs.filter(updated_at__gte=dt)
        total = qs.count()
        offset = (page - 1) * page_size
        rows = qs.order_by("-fecha")[offset : offset + page_size]
        data = [
            {
                "id": r.id,
                "tipo_documento": r.tipo_documento_recibo,
                "fecha": str(r.fecha),
                "tercero_id": r.tercero_id,
                "saldo_cartera": str(r.saldo_cartera),
            }
            for r in rows
        ]
        return {
            "data": data,
            "meta": cls._meta(page, page_size, total, ENTIDAD_RECIBOS_CAJA),
        }


def _parse_since(value: str) -> datetime | None:
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
