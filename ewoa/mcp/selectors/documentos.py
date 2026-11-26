"""Consultas de solo lectura sobre documentos de inventario."""

from __future__ import annotations

from datetime import date
from typing import Any

from django.db import router
from django.db.models import Avg, Count, Prefetch, QuerySet, Sum

from ewoa.inventory.constants.tipo_documento_constants import TipoDocumentoConstants
from ewoa.inventory.models.documentos import (
    Documento,
    DocumentoElectronico,
    DocumentoItem,
    EstadoEdicionChoices,
    EstadoEnvioChoices,
    EstadoPagoChoices,
)
from ewoa.mcp.utils.db_schema import campos_disponibles, filtrar_only

_CLASES_POR_TIPO = {
    "venta": TipoDocumentoConstants.get_clases_venta(),
    "compra": TipoDocumentoConstants.get_clases_compra(),
}

_CANDIDATOS_DOCUMENTO = (
    "id",
    "prefijo",
    "numero_documento",
    "fecha",
    "tercero_id",
    "anulado",
    "estado_pago",
    "estado_edicion",
    "tot_gran_total",
    "tipo_de_documento_id",
    "tipo_de_documento__clase_documento",
    "tipo_de_documento__descripcion",
    "vendedor_id",
    "vendedor__nombre",
    "forma_de_pago_id",
    "forma_de_pago__descripcion",
    "tercero__descripcion",
)

_CANDIDATOS_ELECTRONICO = ("id", "documento_id", "estado_envio")

_CANDIDATOS_ITEM = (
    "id",
    "documento_id",
    "numero_item",
    "producto_id",
    "producto__codigo",
    "producto__descripcion",
    "cantidad",
    "precio_unitario",
    "precio_total",
    "costo_unitario",
    "costo_total",
    "impuesto_iva_porcentaje",
)

_ESTADO_DIAN = {
    EstadoEnvioChoices.SIN_ENVIAR: "Sin enviar",
    EstadoEnvioChoices.ENVIANDO: "Enviando",
    EstadoEnvioChoices.ENVIADO: "Enviado",
    EstadoEnvioChoices.ERROR: "Error",
}

_ESTADO_PAGO = {
    EstadoPagoChoices.SIN_PAGAR: "Sin pagar",
    EstadoPagoChoices.PAGADO: "Pagado",
}


def campos_documento_only(db_alias: str | None = None) -> tuple[str, ...]:
    alias = db_alias or router.db_for_read(Documento)
    return filtrar_only(Documento, alias, _CANDIDATOS_DOCUMENTO)


def _campos_electronico_only(db_alias: str) -> tuple[str, ...]:
    return filtrar_only(DocumentoElectronico, db_alias, _CANDIDATOS_ELECTRONICO)


def consultar_facturas(
    *,
    clase: str = "venta",
    fecha_desde: date,
    fecha_hasta: date,
    tercero_id: int | None = None,
    vendedor_id: int | None = None,
    producto_id: int | None = None,
    numero_documento: int | None = None,
    prefijo: str | None = None,
    forma_de_pago_id: int | None = None,
    estado_pago: int | str | None = None,
    estado_dian: int | str | None = None,
    incluir_anuladas: bool = False,
    orden: str = "fecha_desc",
) -> QuerySet[Documento]:
    clases = _CLASES_POR_TIPO.get(clase)
    if clases is None:
        raise ValueError(f"Clase de documento no válida: {clase}")

    db_alias = router.db_for_read(Documento)
    campos_doc = campos_documento_only(db_alias)
    campos_elec = _campos_electronico_only(db_alias)

    consulta = (
        Documento.objects.filter(
            tipo_de_documento__clase_documento__in=clases,
            fecha__gte=fecha_desde,
            fecha__lte=fecha_hasta,
            estado_edicion=EstadoEdicionChoices.EDICION_CERRADA,
        )
        .select_related(
            "tipo_de_documento",
            "tercero",
            "vendedor",
            "forma_de_pago",
        )
        .only(*campos_doc)
        .prefetch_related(
            Prefetch(
                "documentos_electronicos",
                queryset=DocumentoElectronico.objects.only(*campos_elec).order_by(
                    "-id"
                ),
            )
        )
    )

    if not incluir_anuladas:
        consulta = consulta.filter(anulado=False)

    if tercero_id:
        consulta = consulta.filter(tercero_id=tercero_id)
    if vendedor_id:
        consulta = consulta.filter(vendedor_id=vendedor_id)
    if numero_documento:
        consulta = consulta.filter(numero_documento=numero_documento)
    if prefijo:
        consulta = consulta.filter(prefijo__iexact=prefijo.strip())
    if forma_de_pago_id:
        consulta = consulta.filter(forma_de_pago_id=forma_de_pago_id)
    if producto_id:
        consulta = consulta.filter(documentos_items__producto_id=producto_id).distinct()

    if estado_pago is not None:
        consulta = consulta.filter(estado_pago=_normalizar_estado_pago(estado_pago))

    if estado_dian is not None:
        valor_dian = _normalizar_estado_dian(estado_dian)
        consulta = consulta.filter(
            documentos_electronicos__estado_envio=valor_dian
        ).distinct()

    if orden == "fecha_asc":
        return consulta.order_by("fecha", "prefijo", "numero_documento")
    return consulta.order_by("-fecha", "-prefijo", "-numero_documento")


def _normalizar_estado_pago(valor: int | str) -> int:
    if isinstance(valor, int):
        return valor
    texto = str(valor).strip().lower()
    for clave, etiqueta in _ESTADO_PAGO.items():
        if texto == str(clave) or texto == etiqueta.lower():
            return clave
    raise ValueError(f"Estado de pago no válido: {valor}")


def _normalizar_estado_dian(valor: int | str) -> int:
    if isinstance(valor, int):
        return valor
    texto = str(valor).strip().lower()
    for clave, etiqueta in _ESTADO_DIAN.items():
        if texto == str(clave) or texto == etiqueta.lower():
            return clave
    raise ValueError(f"Estado DIAN no válido: {valor}")


def totales_facturas(consulta: QuerySet[Documento]) -> dict[str, Any]:
    agregados = consulta.aggregate(
        cantidad=Count("id"),
        sum_total=Sum("tot_gran_total"),
        promedio=Avg("tot_gran_total"),
    )
    return {
        "cantidad": agregados["cantidad"] or 0,
        "sum_total": float(agregados["sum_total"] or 0),
        "promedio": float(agregados["promedio"] or 0),
    }


def _campos_item_only(db_alias: str) -> tuple[str, ...]:
    return filtrar_only(DocumentoItem, db_alias, _CANDIDATOS_ITEM)


def obtener_por_id(
    documento_id: int, *, incluir_items: bool = False
) -> Documento | None:
    db_alias = router.db_for_read(Documento)
    campos_doc = campos_documento_only(db_alias)
    campos_elec = _campos_electronico_only(db_alias)

    prefetch: list[Any] = [
        Prefetch(
            "documentos_electronicos",
            queryset=DocumentoElectronico.objects.only(*campos_elec).order_by("-id"),
        )
    ]
    if incluir_items:
        campos_item = _campos_item_only(db_alias)
        prefetch.append(
            Prefetch(
                "documentos_items",
                queryset=DocumentoItem.objects.select_related("producto")
                .only(*campos_item)
                .order_by("numero_item"),
            )
        )

    return (
        Documento.objects.filter(pk=documento_id)
        .select_related(
            "tipo_de_documento",
            "tercero",
            "vendedor",
            "forma_de_pago",
        )
        .only(*campos_doc)
        .prefetch_related(*prefetch)
        .first()
    )


def consultar_cerrados_no_anulados(clase: str) -> QuerySet[Documento]:
    clases = _CLASES_POR_TIPO[clase]
    db_alias = router.db_for_read(Documento)
    campos_doc = campos_documento_only(db_alias)

    return (
        Documento.objects.filter(
            tipo_de_documento__clase_documento__in=clases,
            estado_edicion=EstadoEdicionChoices.EDICION_CERRADA,
            anulado=False,
        )
        .select_related("tipo_de_documento", "tercero", "vendedor", "forma_de_pago")
        .only(*campos_doc)
    )


def serializar_documento(
    documento: Documento,
    *,
    incluir_anulado: bool = True,
    incluir_dian: bool = True,
) -> dict[str, Any]:
    electronico = documento.documentos_electronicos.first() if incluir_dian else None
    estado_dian = (
        _ESTADO_DIAN.get(electronico.estado_envio, str(electronico.estado_envio))
        if electronico
        else "N/A"
    )

    fila: dict[str, Any] = {
        "id": documento.id,
        "tipo_documento": documento.tipo_de_documento.descripcion,
        "prefijo": documento.prefijo,
        "numero_documento": documento.numero_documento,
        "fecha": documento.fecha.isoformat(),
        "tercero_id": documento.tercero_id,
        "tercero": documento.tercero.descripcion if documento.tercero else "",
        "vendedor": documento.vendedor.nombre if documento.vendedor else "",
        "forma_de_pago": (
            documento.forma_de_pago.descripcion if documento.forma_de_pago else ""
        ),
        "total": float(documento.tot_gran_total),
        "estado_pago": _ESTADO_PAGO.get(
            documento.estado_pago, str(documento.estado_pago)
        ),
    }

    if incluir_dian:
        fila["estado_dian"] = estado_dian
    if incluir_anulado:
        fila["anulado"] = documento.anulado

    return fila


def serializar_item(
    item: DocumentoItem,
    *,
    incluir_costo: bool = False,
) -> dict[str, Any]:
    fila: dict[str, Any] = {
        "numero_item": item.numero_item,
        "producto_id": item.producto_id,
        "producto_codigo": item.producto.codigo if item.producto else "",
        "producto": item.producto.descripcion if item.producto else "",
        "cantidad": float(item.cantidad),
        "precio_unitario": float(item.precio_unitario),
        "precio_total": float(item.precio_total),
    }

    if incluir_costo:
        fila["costo_unitario"] = float(item.costo_unitario)
        fila["costo_total"] = float(item.costo_total)

    db_alias = router.db_for_read(DocumentoItem)
    if "impuesto_iva_porcentaje" in campos_disponibles(
        db_alias,
        DocumentoItem._meta.db_table,
        ("impuesto_iva_porcentaje",),
    ):
        if item.impuesto_iva_porcentaje is not None:
            fila["iva_porcentaje"] = float(item.impuesto_iva_porcentaje)

    return fila


def serializar_documento_detalle(
    documento: Documento,
    *,
    incluir_costo: bool = False,
) -> dict[str, Any]:
    fila = serializar_documento(documento)
    fila["lineas"] = [
        serializar_item(item, incluir_costo=incluir_costo)
        for item in documento.documentos_items.all()
    ]
    fila["cantidad_lineas"] = len(fila["lineas"])
    return fila
